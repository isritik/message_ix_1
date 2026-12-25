"""Energy trade that creates its own tanker demand (LNG pilot).

Layout, per traded commodity C (e.g. "LNG") and fuel F (e.g. "LNG"):

  exporter i:  C_shipped_exp_<j>   C/primary(i)  + C_tanker_capacity/shipped(i) * Mt-km
                                   -> C/shipped at importer j  (node_dest = j)
  exporter i:  C_tanker_F          F fuel(i) -> C_tanker_capacity/shipped(i)   [Mt-km]
                                   CO2 is counted here, once.
  importer j:  C_shipped_imp       C/shipped(j) -> C/secondary(j)
  every node:  C_bal               C/primary -> C/secondary  (domestic use, no ship)

The old global pool (C_exp, C_trd, C_imp) and any bilateral route techs are
switched off with bound_activity_up = 0, so nothing is deleted and the change
is easy to undo. Always apply this to a clone, never to the base scenario.

Units: commodity flows are GWa; tanker capacity is Mt-km; tanker activity is
Mt-km, so its fuel input is GWa per Mt-km.
"""

import pandas as pd
from message_ix import make_df

GLB = "R12_GLB"
MT_PER_GWA = {"LNG": 31.536e6 / 49.5 / 1e6}  # 1 GWa / 49.5 GJ/t = 0.637 Mt
CO2_MTC_PER_GWA = {"LNG": 0.4825}  # natural gas, 15.3 tC/TJ


def regions(scen):
    return [n for n in scen.set("node") if n.startswith("R12_") and n != GLB]


def short(node):
    return node.replace("R12_", "")


def add_par(scen, name, df):
    scen.add_par(name, df.drop_duplicates())


def add_shipped_trade(scen, commodity, distances, fuel_intensity, fuel="LNG",
                      fuel_level="primary", old_techs=(), invest_cost=None):
    """Add the shipped-trade layout for one commodity.

    distances: DataFrame with columns exporter, importer, distance_km (R12 names).
    fuel_intensity: GWa of fuel per Mt-km (calibrate with calibrate_fuel_intensity).
    old_techs: trade techs to switch off, e.g. ["LNG_exp", "LNG_imp", "LNG_trd"]
               plus the bilateral LNG route techs.
    """
    c = commodity
    cap = f"{c}_tanker_capacity"
    tanker = f"{c}_tanker_{fuel}"
    imp, bal = f"{c}_shipped_imp", f"{c}_bal"
    nodes = regions(scen)
    ya = scen.vintage_and_active_years()
    ya = ya[ya.year_vtg == ya.year_act]  # activity-only techs, one vintage per year
    years = ya.year_act.tolist()
    mtkm_per_gwa_per_km = MT_PER_GWA[c]

    exp_techs = {j: f"{c}_shipped_exp_{short(j)}" for j in nodes}
    for u in ("Mt-km", "Mt C", "GWa"):
        scen.platform.add_unit(u, "shipped trade")
    scen.check_out()
    for lvl in ("shipped", "bunker"):
        if lvl not in scen.set("level").tolist():
            scen.add_set("level", lvl)
    if cap not in scen.set("commodity").tolist():
        scen.add_set("commodity", cap)
    scen.add_set("technology", list(exp_techs.values()) + [tanker, imp, bal])

    yrs = dict(year_vtg=years, year_act=years, mode="M1", time="year")
    cin = dict(time_origin="year", **yrs)
    cout = dict(time_dest="year", **yrs)

    # take source and destination (commodity, level) from the old pool techs,
    # so the new layout plugs into exactly the same places
    src = scen.par("input", filters={"technology": f"{c}_exp", "commodity": c})
    src_lvl = src.level.iloc[0] if not src.empty else "primary"
    dst = scen.par("output", filters={"technology": f"{c}_imp"})
    dst_com, dst_lvl = (dst.commodity.iloc[0], dst.level.iloc[0]) if not dst.empty else (c, "secondary")

    for i in nodes:
        # exports, one tech per destination
        for j in nodes:
            if i == j:
                continue
            d = distances.loc[(distances.exporter == i) & (distances.importer == j), "distance_km"]
            if d.empty:
                continue
            t = exp_techs[j]
            add_par(scen, "input", make_df("input", node_loc=i, node_origin=i, technology=t,
                                           commodity=c, level=src_lvl, value=1.0,
                                           unit="GWa", **cin))
            add_par(scen, "input", make_df("input", node_loc=i, node_origin=i, technology=t,
                                           commodity=cap, level="shipped",
                                           value=mtkm_per_gwa_per_km * float(d.iloc[0]),
                                           unit="Mt-km", **cin))
            add_par(scen, "output", make_df("output", node_loc=i, node_dest=j, technology=t,
                                            commodity=c, level="shipped", value=1.0,
                                            unit="GWa", **cout))

        # tanker at the exporter: fuel -> Mt-km, CO2 counted here only
        add_par(scen, "input", make_df("input", node_loc=i, node_origin=i, technology=tanker,
                                       commodity=fuel, level=fuel_level, value=fuel_intensity,
                                       unit="GWa", **cin))
        add_par(scen, "output", make_df("output", node_loc=i, node_dest=i, technology=tanker,
                                        commodity=cap, level="shipped", value=1.0,
                                        unit="Mt-km", **cout))
        add_par(scen, "emission_factor", make_df(
            "emission_factor", node_loc=i, technology=tanker, year_vtg=years, year_act=years,
            mode="M1", emission="CO2", value=fuel_intensity * CO2_MTC_PER_GWA[fuel], unit="Mt C"))

        # imports and domestic balance
        for t, lvl_in in ((imp, "shipped"), (bal, src_lvl)):
            add_par(scen, "input", make_df("input", node_loc=i, node_origin=i, technology=t,
                                           commodity=c, level=lvl_in, value=1.0, unit="GWa",
                                           **cin))
            add_par(scen, "output", make_df("output", node_loc=i, node_dest=i, technology=t,
                                            commodity=dst_com, level=dst_lvl, value=1.0,
                                            unit="GWa", **cout))

    # copy the old import cost (regasification) onto the new import tech
    old_imp = f"{c}_imp"
    vc = scen.par("var_cost", filters={"technology": old_imp})
    if not vc.empty:
        vc = vc[vc.year_act.isin(years)].assign(technology=imp, mode="M1")
        add_par(scen, "var_cost", vc)

    # switch off the old trade techs (nothing deleted)
    for t in old_techs:
        locs = scen.par("output", filters={"technology": t}).node_loc.unique()
        for n in locs:
            for m in scen.par("output", filters={"technology": t, "node_loc": n})["mode"].unique():
                add_par(scen, "bound_activity_up", make_df(
                    "bound_activity_up", node_loc=n, technology=t, year_act=years,
                    mode=m, time="year", value=0.0, unit="GWa"))

    scen.commit(f"shipped trade layout for {c}")


def calibrate_fuel_intensity(distances, flows_2020, target_fuel_gwa, commodity="LNG"):
    """GWa of fuel per Mt-km so that 2020 tanker fuel equals target_fuel_gwa.

    flows_2020: DataFrame exporter, importer, value (GWa traded in 2020).
    Returns (fuel_intensity, total Mt-km in 2020).
    """
    m = flows_2020.merge(distances, on=["exporter", "importer"])
    mtkm = (m.value * m.distance_km * MT_PER_GWA[commodity]).sum()
    return target_fuel_gwa / mtkm, mtkm


def shipped_report(scen, commodity="LNG"):
    """Trade per route (GWa), Mt-km and tanker fuel per exporter, by year."""
    act = scen.var("ACT")
    exp = act[act.technology.str.startswith(f"{commodity}_shipped_exp_")]
    exp = exp.groupby(["node_loc", "technology", "year_act"]).lvl.sum().reset_index()
    tank = act[act.technology.str.startswith(f"{commodity}_tanker_")]
    tank = tank.groupby(["node_loc", "technology", "year_act"]).lvl.sum().reset_index()
    return exp, tank
