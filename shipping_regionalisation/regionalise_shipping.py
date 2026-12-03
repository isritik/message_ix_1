"""Regionalise shipping in MESSAGEix Materials R12 (SSP2 v6.6).

Turns the global shipping set-up (everything on R12_GLB) into a regional one,
with the "one rule" for every ship type (REBUILD.md section 4):

    shipping energy = part linked to MESSAGE trade (on the regional exporter)
                    + exogenous rest (MariTEAM demand, split over regions with
                      the gravity model)

Run build(scen, base, shares) on a checked-out clone of the base. Each step is
one function below, run in this order:

 1. add_new_sectors       chemical tankers and gas carriers as demand sectors
 2. link_cargo            cargo shipping moves from global trade to exporters
 3. set_demand            exogenous MariTEAM demand on R12_GLB
 4. split_demand          ... split over the 12 regions
 5. split_history         2015 bunker history split over the regions
 6. move_bunker_modes     bunker technologies: R12_GLB -> every region
 7. copy_bunker_limits    costs, lifetimes, start-up and growth limits
 8. add_regional_tobunker each region supplies its own bunker fuel
 9. move_shares_to_world  fuel-share constraints and IMO bound on World
10. add_electric_ships    battery-electric short-sea ships
"""

import numpy as np
import pandas as pd
from message_ix import make_df

GLB = "R12_GLB"
REGIONS = ["R12_AFR", "R12_CHN", "R12_EEU", "R12_FSU", "R12_LAM", "R12_MEA",
           "R12_NAM", "R12_PAO", "R12_PAS", "R12_RCPA", "R12_SAS", "R12_WEU"]
FMY = 2020  # first model year

# Exogenous sectors: shp_<type>_<haul>_<cohort>. Cargo sectors: linked to trade.
EXO = [f"shp_{t}_{h}_{c}" for t in ["bulk", "container", "general", "roro", "chemical", "LNG"]
       for h in ["short", "long"] for c in ["current", "future"]]
CARGO = ["shp_oil", "shp_solid", "shp_chemical", "shp_LNG"]
ALL_SECTORS = EXO + CARGO

# Share of the 2020 MariTEAM energy that stays exogenous (the rest is linked).
# Chemical and gas carriers are computed in link_cargo().
BULK_EXOGENOUS = 0.65

# Physical constants and data for the cargo links
GJ_PER_GWA = 3.1536e7
LHV_LIGHTOIL, LHV_ETHANOL = 43.0, 26.8  # GJ/t
GAS_CARRIER_SHARES = {"LNG": 0.652, "LPG and ethane": 0.258}
NH3_GJ_PER_TONNE = 1.94
LNG_TRADE_2020_GWA = 559.0  # real LNG trade in 2020
TRADE_TECHS = ["oil_trd", "loil_trd", "coal_trd", "trade_steel", "biomass_trd", "eth_trd", "trade_NH3", "trade_petro"]
HISTORIC_FACTORS = {1990: 0.547, 1995: 0.648, 2000: 0.773, 2005: 0.946, 2010: 0.909, 2015: 0.936}

# Bunker fuel: commodity -> (*_tobunker technology, regional source level by mode)
FUELS = {
    "fueloil": ("foil_tobunker", {"M1": "secondary"}),
    "lightoil": ("loil_tobunker", {"M1": "secondary"}),
    "LNG": ("LNG_tobunker", {"M1": "secondary", "M2": "primary"}),  # M1 imported, M2 domestic
    "methanol": ("meth_tobunker", {"M1": "secondary"}),
    "ethanol": ("eth_tobunker", {"M1": "secondary"}),
    "NH3": ("NH3_tobunker", {"M1": "secondary_material"}),
    "lh2": ("LH2_tobunker", {"M1": "secondary"}),
}
SHARES = ["share_fossil_foil", "share_fossil_LNG", "share_LH2"]


def bunker_techs(scen):
    return [t for t in scen.set("technology") if t.endswith("bunker") and not t.endswith("tobunker")]


def activity_2020(base, tec):
    act = base.var("ACT", filters={"technology": [tec], "year_act": [FMY]})
    return act["lvl"].sum()


# 1 ----------------------------------------------------------------------------
def add_new_sectors(scen):
    """Add chemical-tanker and gas-carrier sectors (by haul and cohort) and the
    gas-carrier cargo sector shp_LNG. Their bunker modes copy a template sector:
    the container sector of the same haul and cohort, and shp_chemical for shp_LNG."""
    new = {s: s.replace("chemical", "container").replace("LNG", "container")
           for s in EXO if "chemical" in s or "LNG" in s}
    new["shp_LNG"] = "shp_chemical"
    scen.add_set("commodity", list(new))
    scen.add_set("mode", list(new))
    techs = bunker_techs(scen)
    for par in ["input", "output", "emission_factor", "relation_activity", "addon_conversion", "addon_up",
                "bound_activity_up", "bound_activity_lo"]:
        node = "node" if par.startswith("addon") else "node_loc"
        df = scen.par(par, filters={"technology": techs, node: [GLB], "mode": list(new.values())})
        if df.empty:
            continue
        rows = []
        for sector, template in new.items():
            r = df[df["mode"] == template].assign(mode=sector)
            if par == "output":
                r["commodity"] = sector
            rows.append(r)
        scen.add_par(par, pd.concat(rows))
    for name in ["map_shares_commodity_share", "map_shares_commodity_total"]:
        df = scen.set(name)
        scen.add_set(name, pd.concat([df[df["mode"] == t].assign(mode=s, commodity=s) for s, t in new.items()]))
    print("new sectors:", list(new))


# 2 ----------------------------------------------------------------------------
def link_cargo(scen, base, target):
    """Cargo shipping input moves from the global trade technologies to the
    regional exporters. Coefficient = shipping energy per unit exported:

      oil tankers  oil_exp 84% / loil_exp 16% of the 2020 oil-tanker energy
      bulk         coal_exp, export_steel, biomass_exp (per unit of export)
      chemical     eth_exp, export_petro at the product-tanker rate per tonne
      gas carriers LNG_exp (real 2020 LNG trade), export_NH3 (per tonne),
                   gas_processing_petro (LPG and ethane proxy)

    Returns the exogenous factor per ship type (1 - linked / MariTEAM in 2020)
    and the coefficients (used for the history weights)."""
    loil = 0.16 * target["oil"] / activity_2020(base, "loil_exp")
    coef = {
        "oil_exp": ("shp_oil", 0.84 * target["oil"] / activity_2020(base, "oil_exp")),
        "loil_exp": ("shp_oil", loil),
        "coal_exp": ("shp_solid", 0.0177),
        "export_steel": ("shp_solid", 0.0539 / 1.01),  # per unit steel (trade_steel takes 1.01)
        "biomass_exp": ("shp_solid", 0.0177 * 24.0 / 16.0),  # coal rate x LHV coal / LHV wood
        "eth_exp": ("shp_chemical", loil * LHV_LIGHTOIL / LHV_ETHANOL),
        "export_petro": ("shp_chemical", loil * LHV_LIGHTOIL * 1e6 / GJ_PER_GWA),  # per Mt
        "LNG_exp": ("shp_LNG", GAS_CARRIER_SHARES["LNG"] * target["LNG"] / LNG_TRADE_2020_GWA),
        "export_NH3": ("shp_LNG", NH3_GJ_PER_TONNE * 1e6 / GJ_PER_GWA),  # per Mt
        "gas_processing_petro": ("shp_LNG", GAS_CARRIER_SHARES["LPG and ethane"] * target["LNG"]
                                 / activity_2020(base, "gas_processing_petro")),
    }

    scen.remove_par("input", scen.par("input", filters={"technology": TRADE_TECHS, "commodity": CARGO}))
    linked = dict.fromkeys(CARGO, 0.0)
    for tec, (sector, value) in coef.items():
        inp = scen.par("input", filters={"technology": [tec]})
        inp = inp[inp["node_loc"] != GLB]
        main = inp["commodity"].value_counts().index[0]  # the exported commodity
        rows = inp[inp["commodity"] == main].drop_duplicates(["node_loc", "year_vtg", "year_act", "mode", "time"])
        scen.add_par("input", rows.assign(commodity=sector, level="useful", node_origin=rows["node_loc"],
                                          value=value, unit="GWa"))
        linked[sector] += value * activity_2020(base, tec)
        print(f"cargo: {tec} -> {sector} {value:.4f} per unit")
    old = scen.par("demand", filters={"commodity": CARGO})
    if len(old):
        scen.remove_par("demand", old)

    factor = {"bulk": BULK_EXOGENOUS, "container": 1.0, "general": 1.0, "roro": 1.0,
              "chemical": 1 - linked["shp_chemical"] / target["chemical"],
              "LNG": 1 - linked["shp_LNG"] / target["LNG"]}
    print("linked energy 2020 (GWa):", {k: round(v, 2) for k, v in linked.items()})
    print("exogenous factors:", {k: round(v, 3) for k, v in factor.items()})
    return factor, coef


# 3 ----------------------------------------------------------------------------
def set_demand(scen, mariteam, factor):
    """Exogenous demand on R12_GLB for the 24 sectors: MariTEAM level x factor.
    Before 2020 only the current fleet, scaled with IMO historic factors."""
    template = scen.par("demand", filters={"node": GLB, "commodity": ["shp_container_long_current"]})
    years = sorted(template["year"].unique())
    mt = mariteam.reindex(sorted(set(mariteam.index) | {y for y in years if y >= FMY})).interpolate()
    rows = []
    for sector in EXO:
        ship_type, cohort = sector.split("_")[1], sector.split("_")[3]
        for y in years:
            if y >= FMY:
                value = mt.loc[y, sector] * factor[ship_type]
            elif cohort == "current":
                value = mt.loc[FMY, sector] * factor[ship_type] * HISTORIC_FACTORS.get(y, 1.0)
            else:
                value = 0.0
            rows.append((sector, y, value))
    new = pd.DataFrame(rows, columns=["commodity", "year", "value"])
    new = template.drop(columns=["commodity", "year", "value"]).iloc[[0]].merge(new, how="cross")
    old = scen.par("demand", filters={"node": GLB, "commodity": EXO})
    if len(old):
        scen.remove_par("demand", old)
    scen.add_par("demand", new[template.columns])
    print(f"exogenous demand {FMY}: {new.loc[new.year == FMY, 'value'].sum():.1f} GWa")


# 4 ----------------------------------------------------------------------------
def regional_share(shares, sector, year, node):
    """Gravity-model share of a region in a sector (ship type and haul) in a year."""
    ship_type, haul = sector.split("_")[1:3]
    years = sorted(shares.index.get_level_values("year").unique())
    y = max(v for v in years if v <= min(max(year, years[0]), years[-1]))
    return shares.get((f"{ship_type}_{haul}", y, node), 0.0)


def split_demand(scen, shares):
    """Each exogenous sector's R12_GLB demand x regional share -> each region."""
    d = scen.par("demand", filters={"node": GLB, "commodity": EXO})
    rows = [d.assign(node=n, value=d["value"] * [regional_share(shares, c, y, n)
                                                 for c, y in zip(d["commodity"], d["year"])])
            for n in REGIONS]
    new = pd.concat(rows)
    check = new.groupby(["commodity", "year"])["value"].sum() - d.set_index(["commodity", "year"])["value"]
    assert check.abs().max() < 1e-6, "regional demand does not add up to the global demand"
    scen.remove_par("demand", d)
    scen.add_par("demand", new)


# 5 ----------------------------------------------------------------------------
def split_history(scen, coef):
    """2015 bunker history goes to the regions by each region's share of all
    shipping energy: exogenous demand in 2020 + linked energy of its 2015 exports.
    Returns these weights; they also scale the absolute start-up limits."""
    hist = scen.par("historical_activity", filters={"technology": list(coef), "year_act": [2015]})
    w = {}
    for n in REGIONS:
        linked = sum(c * hist.loc[(hist.technology == t) & (hist.node_loc == n), "value"].sum()
                     for t, (_, c) in coef.items())
        exogenous = scen.par("demand", filters={"node": [n], "commodity": EXO, "year": [FMY]})["value"].sum()
        w[n] = linked + exogenous
    weight = {n: v / sum(w.values()) for n, v in w.items()}

    techs = bunker_techs(scen) + [tec for tec, _ in FUELS.values()]
    h = scen.par("historical_activity", filters={"technology": techs, "node_loc": [GLB]}).dropna()
    scen.remove_par("historical_activity", h)
    scen.add_par("historical_activity", pd.concat([h.assign(node_loc=n, value=h["value"] * weight[n])
                                                   for n in REGIONS]))
    print("region weights:", {k: round(v, 3) for k, v in weight.items()})
    return weight


# 6 ----------------------------------------------------------------------------
def move_bunker_modes(scen, shares, weight):
    """All bunker-technology parameters indexed by sector mode move from
    R12_GLB to every region. Fuel input now comes from the regional level
    "bunker"; emission relations still sum on R12_GLB. Activity bounds are
    scaled: by the regional share for exogenous sectors, by the region weight
    otherwise. Onboard-capture technologies keep their own regional bounds."""
    techs = bunker_techs(scen)
    for par in ["input", "output", "emission_factor", "relation_activity", "addon_conversion", "addon_up",
                "bound_activity_up", "bound_activity_lo"]:
        node = "node" if par.startswith("addon") else "node_loc"
        df = scen.par(par, filters={"technology": techs, node: [GLB]})
        is_bound = par.startswith("bound_")
        keep = set(scen.par(par, filters={"technology": techs, node: REGIONS})["technology"]) if is_bound else set()

        if is_bound:  # bounds on mode "all" (fuel introduction): to every region too
            alls = df[(df["mode"] == "all") & ~df["technology"].isin(keep)]
            if len(alls):
                scen.add_par(par, pd.concat([alls.assign(node_loc=n, value=alls["value"] * weight[n])
                                             for n in REGIONS]))

        df = df[df["mode"].isin(ALL_SECTORS)]
        if df.empty:
            continue
        src = df[~df["technology"].isin(keep)]
        rows = []
        for n in REGIONS:
            r = src.copy()
            r[node] = n
            for col in ["node_origin", "node_dest"]:
                if col in r:
                    r[col] = n
            if par == "input":
                r["level"] = "bunker"
            if is_bound:
                r["value"] *= [weight[n] if m in CARGO else regional_share(shares, m, y, n)
                               for m, y in zip(r["mode"], r["year_act"])]
            rows.append(r)
        scen.remove_par(par, df)
        scen.add_par(par, pd.concat(rows))
        print(f"{par}: {len(df)} R12_GLB rows moved to {len(REGIONS)} regions")


# 7 ----------------------------------------------------------------------------
def copy_bunker_limits(scen, weight):
    """Costs, lifetimes, capacity factors and growth limits are copied to every
    region; absolute start-up limits (GWa) are scaled by the region weight."""
    techs = bunker_techs(scen)
    for par in ["capacity_factor", "var_cost", "fix_cost", "inv_cost", "technical_lifetime",
                "growth_activity_up", "growth_activity_lo", "initial_activity_up", "initial_activity_lo"]:
        df = scen.par(par, filters={"technology": techs, "node_loc": [GLB]})
        keep = set(scen.par(par, filters={"technology": techs, "node_loc": REGIONS})["technology"])
        df = df[~df["technology"].isin(keep)]
        if df.empty:
            continue
        scale = par.startswith("initial_activity")
        scen.add_par(par, pd.concat([df.assign(node_loc=n, value=df["value"] * (weight[n] if scale else 1))
                                     for n in REGIONS]))


# 8 ----------------------------------------------------------------------------
def add_regional_tobunker(scen):
    """Each region gets its own *_tobunker: regional fuel (domestic output and
    imports) -> level "bunker", with the R12_GLB coefficients. LNG has two modes
    (imported LNG at secondary, domestic at primary). Fuel at "bunker" must balance."""
    scen.add_set("mode", ["M2"])
    for fuel, (tec, levels) in FUELS.items():
        inp = scen.par("input", filters={"technology": [tec], "node_loc": [GLB]})
        out = scen.par("output", filters={"technology": [tec], "node_loc": [GLB]})
        ins, outs = [], []
        for n in REGIONS:
            for mode, level in levels.items():
                exists = len(scen.par("output", filters={"node_dest": [n], "commodity": [fuel], "level": [level]}))
                if not exists:
                    print(f"  {tec}: no {fuel} at {level} in {n}, mode {mode} left out")
                    continue
                ins.append(inp.assign(node_loc=n, node_origin=n, level=level, mode=mode))
                outs.append(out.assign(node_loc=n, node_dest=n, level="bunker", mode=mode))
        scen.add_par("input", pd.concat(ins))
        scen.add_par("output", pd.concat(outs))
        for par in ["capacity_factor", "var_cost"]:
            df = scen.par(par, filters={"technology": [tec], "node_loc": [GLB]})
            if len(df):
                scen.add_par(par, pd.concat([df.assign(node_loc=n) for n in REGIONS]))
    scen.add_set("balance_equality", pd.DataFrame({"commodity": list(FUELS), "level": "bunker"}))


# 9 ----------------------------------------------------------------------------
def move_shares_to_world(scen):
    """Fuel-share constraints and the IMO emission bound move from R12_GLB to
    World (R12_GLB is a sibling of the regions, not their parent)."""
    for name in ["map_shares_commodity_share", "map_shares_commodity_total"]:
        df = scen.set(name)
        df = df[df["shares"].isin(SHARES)]
        new = [df[~df["mode"].isin(ALL_SECTORS)].assign(node_share="World")]
        new += [df[df["mode"].isin(ALL_SECTORS)].assign(node_share="World", node=n) for n in REGIONS]
        scen.remove_set(name, df)
        scen.add_set(name, pd.concat(new))
    for par in ["share_commodity_up", "share_commodity_lo"]:
        df = scen.par(par)
        df = df[df["shares"].isin(SHARES) & (df["node_share"] == GLB)]
        if len(df):
            scen.remove_par(par, df)
            scen.add_par(par, df.assign(node_share="World"))
    be = scen.par("bound_emission", filters={"node": [GLB], "type_tec": ["bunkers"]})
    if len(be):
        scen.remove_par("bound_emission", be)
        scen.add_par("bound_emission", be.assign(node="World"))


# 10 ---------------------------------------------------------------------------
def add_electric_ships(scen):
    """Battery-electric ships for short-haul new ships (bulk, container,
    general, ro-ro) from 2025, in every region:
      elec_tobunker: 1 final electricity -> 0.9 at "bunker" (charging), 10 USD/MWh
      elec_bunker:   0.5 bunker electricity -> 1 unit shipping
    Investment = battery (15 kWh/kW x 400/250/125/100 USD/kWh in 2025/30/50/60)
    + 400 USD/kW drivetrain; fixed cost 2%/yr; life 15 yr; capacity factor 0.6.
    Start-up 0.2 GWa per region, then at most +7.5%/yr. No CO2."""
    sectors = [f"shp_{t}_short_future" for t in ["bulk", "container", "general", "roro"]]
    scen.add_set("technology", ["elec_tobunker", "elec_bunker"])
    scen.add_set("balance_equality", pd.DataFrame({"commodity": ["electr"], "level": ["bunker"]}))
    years = sorted(y for y in scen.set("year") if y >= 2025)
    battery = np.interp(years, [2025, 2030, 2050, 2060], [400, 250, 125, 100])
    inv = dict(zip(years, battery * 15 + 400))
    yv = scen.vintage_and_active_years()
    yv = yv[(yv["year_vtg"] >= 2025) & (yv["year_act"] - yv["year_vtg"] < 15)]
    same = dict(year_vtg=years, year_act=years)
    for n in REGIONS:
        scen.add_par("input", make_df("input", node_loc=n, technology="elec_tobunker", mode="M1", node_origin=n,
                                      commodity="electr", level="final", time="year", time_origin="year",
                                      value=1.0, unit="-", **same))
        scen.add_par("output", make_df("output", node_loc=n, technology="elec_tobunker", mode="M1", node_dest=n,
                                       commodity="electr", level="bunker", time="year", time_dest="year",
                                       value=0.9, unit="-", **same))
        scen.add_par("var_cost", make_df("var_cost", node_loc=n, technology="elec_tobunker", mode="M1",
                                         time="year", value=87.6, unit="USD/kWa", **same))
        for s in sectors:
            scen.add_par("input", make_df("input", node_loc=n, technology="elec_bunker", mode=s, node_origin=n,
                                          commodity="electr", level="bunker", time="year", time_origin="year",
                                          value=0.5, unit="-", year_vtg=yv["year_vtg"], year_act=yv["year_act"]))
            scen.add_par("output", make_df("output", node_loc=n, technology="elec_bunker", mode=s, node_dest=n,
                                           commodity=s, level="useful", time="year", time_dest="year",
                                           value=1.0, unit="-", year_vtg=yv["year_vtg"], year_act=yv["year_act"]))
        scen.add_par("inv_cost", make_df("inv_cost", node_loc=n, technology="elec_bunker", year_vtg=years,
                                         value=[inv[y] for y in years], unit="USD/kW"))
        scen.add_par("fix_cost", make_df("fix_cost", node_loc=n, technology="elec_bunker",
                                         year_vtg=yv["year_vtg"], year_act=yv["year_act"],
                                         value=[0.02 * inv[y] for y in yv["year_vtg"]], unit="USD/kWa"))
        scen.add_par("technical_lifetime", make_df("technical_lifetime", node_loc=n, technology="elec_bunker",
                                                   year_vtg=years, value=15, unit="y"))
        scen.add_par("capacity_factor", make_df("capacity_factor", node_loc=n, technology="elec_bunker",
                                                year_vtg=yv["year_vtg"], year_act=yv["year_act"], time="year",
                                                value=0.6, unit="-"))
        scen.add_par("initial_activity_up", make_df("initial_activity_up", node_loc=n, technology="elec_bunker",
                                                    year_act=years, time="year", value=0.2, unit="GWa"))
        scen.add_par("growth_activity_up", make_df("growth_activity_up", node_loc=n, technology="elec_bunker",
                                                   year_act=years, time="year", value=0.075, unit="%"))
    # counted with the other ship fuels in the share constraints and in "bunkers"
    cat = scen.set("cat_tec")
    types = cat.loc[cat["type_tec"].str.startswith("maritime_fuel_total") | (cat["type_tec"] == "bunkers"),
                    "type_tec"].unique()
    scen.add_set("cat_tec", pd.DataFrame({"type_tec": types, "technology": "elec_bunker"}))


# ------------------------------------------------------------------------------
def build(scen, base, shares, mariteam):
    """Apply all steps. scen: checked-out clone of the base; base: the solved
    base (for 2020 trade); shares: gravity_shares.csv rows for one SSP;
    mariteam: mariteam_compiled.csv rows for that SSP, indexed by year."""
    shares = shares.assign(segment=shares["segment"] + "_" + shares["haul"]) \
        .set_index(["segment", "year", "node"])["share"]
    target = mariteam.loc[FMY].groupby(lambda c: c.split("_")[1]).sum()  # 2020 energy per ship type

    scen.add_set("level", "bunker")
    add_new_sectors(scen)
    factor, coef = link_cargo(scen, base, target)
    set_demand(scen, mariteam, factor)
    split_demand(scen, shares)
    weight = split_history(scen, coef)
    move_bunker_modes(scen, shares, weight)
    copy_bunker_limits(scen, weight)
    add_regional_tobunker(scen)
    move_shares_to_world(scen)
    add_electric_ships(scen)
