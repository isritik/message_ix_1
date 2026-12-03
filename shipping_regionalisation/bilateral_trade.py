"""Bilateral energy trade with distance-based shipping (phase 1: crude oil, oil
products, LNG, coal). After Shepard, van Ruijven & Zakeri (2022), Energies 15, 6171.

Global pool (now):  exporter -> R12_GLB pool (*_trd) -> importer
Bilateral (here):   exporter -> route technology <fuel>_trd_<DEST> -> importer

The exporter and importer technologies keep all their parameters (history,
growth limits, export limits, emissions). Only where the fuel goes changes:
  - *_exp delivers to its own region (level "export") instead of R12_GLB
  - one route technology per exporter and importer region moves the fuel
    from the exporter's "export" level to the importer's "import" level; it
    keeps the pool's trade cost and trade emissions
  - *_imp takes the fuel from its own region instead of R12_GLB

Shipping: each route needs shipping energy in proportion to its sea distance,
    shipping per unit traded = k x distance(origin, destination)
with one k per ship type, set so that the 2020 route flows need the same
shipping energy as before (MariTEAM 2020 calibration is kept). The 2020 route
flows are not observed in MESSAGE, so they are estimated with a doubly
constrained gravity model: MESSAGE's 2020 exports and imports as the totals,
distance^b as the pattern, b = distance coefficient of Diogo's gravity
regression for that ship type. Shipping is fuelled in the exporting region.
"""

import numpy as np
import pandas as pd

from gravity_shares import GRAVITY, DATA_DIR, iso_to_r12

GLB = "R12_GLB"
GM_COEFFICIENTS = GRAVITY.parent / "gm_coefficients.csv"
FMY = 2020

# fuel commodity: (export tech, pool tech, import tech, shipping sector, ship type in the gravity model)
FUELS = {
    "crudeoil": ("oil_exp", "oil_trd", "oil_imp", "shp_oil", "crude_oil_tankers"),
    "lightoil": ("loil_exp", "loil_trd", "loil_imp", "shp_oil", "oil_product_tankers"),
    "fueloil": ("foil_exp", "foil_trd", "foil_imp", "shp_oil", "oil_product_tankers"),
    "LNG": ("LNG_exp", "LNG_trd", "LNG_imp", "shp_LNG", "gas_tankers"),
    "coal": ("coal_exp", "coal_trd", "coal_imp", "shp_solid", "bulk_carriers"),
}
# 2020 linked shipping energy that each ship type keeps (GWa); product tankers
# carry light oil and fuel oil together
GROUPS = {"crude_oil_tankers": ["crudeoil"], "oil_product_tankers": ["lightoil", "fueloil"],
          "gas_tankers": ["LNG"], "bulk_carriers": ["coal"]}


def region_distances(ship_type):
    """Distance between R12 regions (km): CEPII country-pair distances weighted
    by the gravity model's 2025 shipping energy of that ship type."""
    m = iso_to_r12()
    dist = pd.read_csv(DATA_DIR / "bilateral_data.csv", usecols=["iso3_o", "iso3_d", "distw_harmonic"]) \
        .drop_duplicates(["iso3_o", "iso3_d"])
    g = pd.read_csv(GRAVITY, usecols=["iso3_o", "iso3_d", "ssp", "variable", "2025"])
    g = g[(g.ssp == "SSP2-Baseline") & (g.variable == f"energy_mj_{ship_type}")]
    d = dist.merge(g[["iso3_o", "iso3_d", "2025"]], how="left").fillna({"2025": 0.0})
    d["o"] = "R12_" + d["iso3_o"].map(m)
    d["d"] = "R12_" + d["iso3_d"].map(m)
    d = d.dropna(subset=["o", "d"])
    d = d[d.o != d.d]
    d["w"] = d["2025"] + 1e-9  # pairs without shipping still count a little
    return (d["distw_harmonic"] * d["w"]).groupby([d.o, d.d]).sum() / d["w"].groupby([d.o, d.d]).sum()


def gravity_flows(exports, imports, distance, b, iterations=200):
    """2020 route flows that match MESSAGE's exports and imports, with
    flow ~ distance^b (iterative proportional fitting); no flow within a region."""
    o_nodes, d_nodes = list(exports.index), list(imports.index)
    f = pd.DataFrame([[distance.get((o, d), np.nan) ** b if o != d else 0.0 for d in d_nodes] for o in o_nodes],
                     index=o_nodes, columns=d_nodes).fillna(0.0)
    imports = imports * exports.sum() / imports.sum()  # the pool is lossless: same totals
    for _ in range(iterations):
        f = f.mul((exports / f.sum(axis=1)).fillna(0), axis=0)
        f = f.mul((imports / f.sum(axis=0)).fillna(0), axis=1)
    return f


def bilateralise(scen, base):
    b = pd.read_csv(GM_COEFFICIENTS, index_col=0).loc["distw_harmonic_log"]
    act = base.var("ACT", filters={"year_act": [FMY]})
    flow, dist, k = {}, {}, {}

    # 1. 2020 route flows and the shipping per tonne-km factor k per ship type
    for ship_type, fuels in GROUPS.items():
        dist[ship_type] = region_distances(ship_type)
        tkm, target = 0.0, 0.0
        for fuel in fuels:
            exp, _, imp, sector, _ = FUELS[fuel]
            e = act[act.technology == exp].groupby("node_loc")["lvl"].sum()
            i = act[act.technology == imp].groupby("node_loc")["lvl"].sum()
            flow[fuel] = gravity_flows(e[e > 0], i[i > 0], dist[ship_type], b[f"{ship_type}_value"])
            tkm += sum(flow[fuel].loc[o, d] * dist[ship_type].get((o, d), 0.0)
                       for o in flow[fuel].index for d in flow[fuel].columns)
            # shipping energy the exporters needed so far (set by link_cargo)
            old = scen.par("input", filters={"technology": [exp], "commodity": [sector], "year_act": [FMY]})
            if len(old):
                target += (old.groupby("node_loc")["value"].first() * e).sum()
        k[ship_type] = target / tkm if tkm else 0.0
        print(f"{ship_type}: 2020 shipping {target:.2f} GWa over {tkm:.0f} GWa*km -> k = {k[ship_type]:.3e} per km")

    # 2. rewire each fuel: exporter -> route -> importer
    for fuel, (exp, trd, imp, sector, ship_type) in FUELS.items():
        out = scen.par("output", filters={"technology": [exp], "node_dest": [GLB]})
        scen.remove_par("output", out)
        scen.add_par("output", out.assign(node_dest=out["node_loc"]))
        inp = scen.par("input", filters={"technology": [imp], "node_origin": [GLB]})
        scen.remove_par("input", inp)
        scen.add_par("input", inp.assign(node_origin=inp["node_loc"]))
        old = scen.par("input", filters={"technology": [exp], "commodity": [sector]})
        if len(old):
            scen.remove_par("input", old)

        # pool technology: template for the routes, then switched off
        t_in = scen.par("input", filters={"technology": [trd], "commodity": [fuel]})
        t_out = scen.par("output", filters={"technology": [trd]})
        t_cost = scen.par("var_cost", filters={"technology": [trd]})
        t_rel = scen.par("relation_activity", filters={"technology": [trd]})
        for par in ["input", "output", "var_cost", "relation_activity", "capacity_factor", "historical_activity"]:
            df = scen.par(par, filters={"technology": [trd]})
            if len(df):
                scen.remove_par(par, df)

        exporters = sorted(scen.par("input", filters={"technology": [exp]})["node_loc"].unique())
        importers = sorted(inp["node_loc"].unique())
        routes = [(o, d) for o in exporters for d in importers if o != d]
        names = sorted({f"{trd}_{d.split('_')[1]}" for _, d in routes})
        scen.add_set("technology", names)
        rows = {"input": [], "output": [], "var_cost": [], "relation_activity": []}
        for o, d in routes:
            tec = f"{trd}_{d.split('_')[1]}"
            rows["input"].append(t_in.assign(technology=tec, node_loc=o, node_origin=o))
            rows["output"].append(t_out.assign(technology=tec, node_loc=o, node_dest=d))
            rows["var_cost"].append(t_cost.assign(technology=tec, node_loc=o))
            rows["relation_activity"].append(t_rel.assign(technology=tec, node_loc=o))
            km = dist[ship_type].get((o, d), np.nan)
            if k[ship_type] and not np.isnan(km):
                rows["input"].append(t_in.assign(technology=tec, node_loc=o, node_origin=o, commodity=sector,
                                                 level="useful", value=k[ship_type] * km, unit="GWa"))
        for par, r in rows.items():
            if r:
                scen.add_par(par, pd.concat(r))
        print(f"{fuel}: {len(routes)} routes ({len(exporters)} exporters x {len(importers)} importers)")

    # nothing else may still use the pool
    for fuel in FUELS:
        left = pd.concat([scen.par("output", filters={"commodity": [fuel], "node_dest": [GLB], "level": ["export"]}),
                          scen.par("input", filters={"commodity": [fuel], "node_origin": [GLB], "level": ["import"]})])
        assert left.empty, f"{fuel}: still uses the R12_GLB pool: {sorted(left.technology.unique())}"
    return flow, dist, k
