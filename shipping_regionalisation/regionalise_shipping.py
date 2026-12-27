"""Regionalise shipping in MESSAGEix Materials R12 (SSP2 v6.6).

Used by 3_build_and_solve.ipynb. Same logic as regionalise_shipping_v3.py (tag v3-dec-2026).
The 2015 bunker history is split by each region's 2020 need (split_history), so every
region can deliver its 2020 shipping; check_2020_room only checks this.

There is a choice of how cargo shipping is linked to MESSAGE trade:

  links="A"  one driver per cargo: the linked part follows MESSAGE trade,
             calibrated on MESSAGE's own 2020 trade
               oil tankers   oil_exp (crude, 84%), loil_exp + foil_exp (products, 16%)
               bulk          coal_exp, export_steel, biomass_exp (as before)
               gas carriers  LNG_exp (65.2% of gas carriers), export_NH3 (5.9%)
               chemical      no link (all exogenous)
             the rest of each ship type is exogenous (MariTEAM x gravity shares)
  links="A2" as A, but LNG and ammonia carriers keep physical coefficients
             (13.0 GWa / 559 GWa real LNG trade; 1.94 GJ per tonne ammonia) and
             the 2020 gap to MariTEAM is not made up with exogenous demand
  links="C"  no links at all: every ship type is exogenous, including oil
             tankers (new sectors shp_oil_<haul>_<cohort>)

Fixes compared with version 1 (regionalise_shipping_v1.py):
  - onboard capture (*_occ_bunker) blocked in 2020-2030 in every region, as in
    the base (the R12_GLB zero bounds were not copied before)
  - capture techs counted in the fuel-share constraints
  - bulk exogenous factor = 1 - linked / MariTEAM (was a fixed 0.65)
  - leftover R12_GLB emission relations of foil/loil_bunker (mode M1) removed
  - IMO cap (bound_emission on "bunkers") removed unless imo_cap=True
  - link coefficients per Mt carry the unit "GWa/Mt"

Run build(scen, base, shares, mariteam, links, imo_cap) on a checked-out clone
of the base. Each step is one function below, run in this order:

 1. add_new_sectors       chemical tankers, gas carriers (and oil tankers in C) as demand sectors
 2. link_cargo            cargo shipping moves from global trade to exporters (A) or is dropped (C)
 3. set_demand            exogenous MariTEAM demand on R12_GLB
 4. split_demand          ... split over the 12 regions
 5. split_history         2015 bunker history split over the regions by their 2020 need
 6. move_bunker_modes     bunker technologies: R12_GLB -> every region
 7. copy_bunker_limits    costs, lifetimes, start-up and growth limits
 8. add_regional_tobunker each region supplies its own bunker fuel
 9. move_shares_to_world  fuel-share constraints and IMO bound on World
10. add_electric_ships    battery-electric short-sea ships
11. add_capture_to_shares onboard capture counts in the fuel-share constraints
12. clean_up              leftover R12_GLB relations, IMO cap switch
    count_ship_co2_once   the CO2 of ship fuel is counted once, as in the base
13. checks and print-outs capture blocked before 2035, 2020 room per region, 2020 calibration
"""

import numpy as np
import pandas as pd
from message_ix import make_df

GLB = "R12_GLB"
REGIONS = ["R12_AFR", "R12_CHN", "R12_EEU", "R12_FSU", "R12_LAM", "R12_MEA",
           "R12_NAM", "R12_PAO", "R12_PAS", "R12_RCPA", "R12_SAS", "R12_WEU"]
FMY = 2020  # first model year

# Exogenous sectors: shp_<type>_<haul>_<cohort>. Cargo sectors: linked to trade.
# EXO and ALL_SECTORS are set by set_sectors() at the start of build(), because
# option C also has exogenous oil-tanker sectors.
EXO_TYPES = ["bulk", "container", "general", "roro", "chemical", "LNG"]
CARGO = ["shp_oil", "shp_solid", "shp_chemical", "shp_LNG"]
EXO, ALL_SECTORS = [], []


def set_sectors(links):
    """Exogenous sectors for this option (option C adds oil tankers)."""
    global EXO, ALL_SECTORS
    types = EXO_TYPES + (["oil"] if links == "C" else [])
    EXO = [f"shp_{t}_{h}_{c}" for t in types for h in ["short", "long"] for c in ["current", "future"]]
    ALL_SECTORS = EXO + CARGO


# Shares of the 2020 MariTEAM energy of a ship type carried by a linked cargo (option A)
OIL_CRUDE_SHARE = 0.84       # crude tankers; the other 16% are product tankers
GAS_CARRIER_SHARES = {"LNG": 0.652, "NH3": 0.059}  # the rest (LPG, ethane, petrochemical gases) is exogenous
# Physical coefficients for option A2
LNG_TRADE_2020_GWA = 559.0   # real LNG trade in 2020
NH3_GJ_PER_TONNE = 1.94      # gas-carrier fuel per tonne of ammonia shipped
GJ_PER_GWA = 3.1536e7
TRADE_TECHS = ["oil_trd", "loil_trd", "coal_trd", "trade_steel", "biomass_trd", "eth_trd", "trade_NH3", "trade_petro"]
OCC = ["foil_occ_bunker", "LNG_occ_bunker", "loil_occ_bunker"]  # onboard carbon capture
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
# Regional ship-fuel supply -> the export technology of the same fuel. Exports take the carbon of the fuel off the
# region (it was booked when the oil or gas was extracted), and the ship books it again. See count_ship_co2_once.
SAME_CARBON_AS = {"foil_tobunker": "foil_exp", "loil_tobunker": "loil_exp", "LNG_tobunker": "LNG_exp", "meth_tobunker": "meth_exp"}
CAPTURE_RATE = 0.5       # share of its own CO2 that a capture ship catches (carbon_capture, SSP2, in parameters_SSPs.yaml)
ELECTRIC_GROWTH = 0.025  # growth limit of electric ships per year, the same as the other ship fuels (0.075 in runs up to Dec 2026)


def bunker_techs(scen):
    return [t for t in scen.set("technology") if t.endswith("bunker") and not t.endswith("tobunker")]


def activity_2020(base, tec):
    act = base.var("ACT", filters={"technology": [tec], "year_act": [FMY]})
    return act["lvl"].sum()


# 1 ----------------------------------------------------------------------------
def add_new_sectors(scen):
    """Add chemical-tanker and gas-carrier sectors (by haul and cohort), in
    option C also oil-tanker sectors, and the gas-carrier cargo sector shp_LNG.
    Their bunker modes copy a template sector: the container sector of the same
    haul and cohort, and shp_chemical for shp_LNG."""
    new = {s: s.replace("chemical", "container").replace("LNG", "container").replace("oil", "container")
           for s in EXO if "chemical" in s or "LNG" in s or "_oil_" in s}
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
def link_coefficients(base, target, links):
    """Shipping energy (GWa) per unit exported. Returns {exporter: (cargo sector, coefficient, unit)}.
    Option A:  calibrated so that MESSAGE's own 2020 exports need the MariTEAM 2020
               energy of that cargo.
    Option A2: as A, but LNG and ammonia carriers use physical coefficients
               (LNG: real 2020 LNG trade; ammonia: 1.94 GJ per tonne). MESSAGE trades
               less than the real world in 2020, so 2020 gas-carrier fuel ends up
               below MariTEAM; that gap is NOT added as exogenous demand."""
    act = {t: activity_2020(base, t) for t in ["oil_exp", "loil_exp", "foil_exp", "LNG_exp", "export_NH3"]}
    products = (1 - OIL_CRUDE_SHARE) * target["oil"] / (act["loil_exp"] + act["foil_exp"])
    if links == "A2":
        lng = GAS_CARRIER_SHARES["LNG"] * target["LNG"] / LNG_TRADE_2020_GWA  # per GWa of LNG
        nh3 = NH3_GJ_PER_TONNE * 1e6 / GJ_PER_GWA  # per Mt of ammonia
    else:
        lng = GAS_CARRIER_SHARES["LNG"] * target["LNG"] / act["LNG_exp"]
        nh3 = GAS_CARRIER_SHARES["NH3"] * target["LNG"] / act["export_NH3"]
    return {
        # oil tankers: crude on oil_exp, products on light-oil and fuel-oil exports (same rate per GWa)
        "oil_exp": ("shp_oil", OIL_CRUDE_SHARE * target["oil"] / act["oil_exp"], "GWa"),
        "loil_exp": ("shp_oil", products, "GWa"),
        "foil_exp": ("shp_oil", products, "GWa"),
        # bulk carriers (as in version 1)
        "coal_exp": ("shp_solid", 0.0177, "GWa"),
        "export_steel": ("shp_solid", 0.0539 / 1.01, "GWa/Mt"),  # per Mt steel (trade_steel took 1.01)
        "biomass_exp": ("shp_solid", 0.0177 * 24.0 / 16.0, "GWa"),  # coal rate x LHV coal / LHV wood
        # gas carriers: LNG and ammonia carriers only
        "LNG_exp": ("shp_LNG", lng, "GWa"),
        "export_NH3": ("shp_LNG", nh3, "GWa/Mt"),
        # chemical tankers: no link (eth_exp is ethanol, export_petro is small)
    }


def link_cargo(scen, base, target, links):
    """Cargo shipping input is removed from the global trade technologies.
    Option A: it is put on the regional exporters (link_coefficients).
    Option C: no links; all shipping is exogenous demand.

    Returns the exogenous factor per ship type (1 - linked / MariTEAM in 2020)
    and the coefficients (used for the history weights)."""
    # 1. remove every cargo shipping input (the global trade techs had them in the base)
    old = scen.par("input", filters={"commodity": CARGO})
    print("removing cargo shipping inputs from:", sorted(old["technology"].unique()))
    scen.remove_par("input", old)

    # 2. option A: shipping input on the exporters
    coef = link_coefficients(base, target, links) if links in ("A", "A2") else {}
    for unit in {u for _, _, u in coef.values()} - set(scen.platform.units()):
        scen.platform.add_unit(unit, "shipping energy per Mt exported")
    linked = dict.fromkeys(CARGO, 0.0)
    for tec, (sector, value, unit) in coef.items():
        inp = scen.par("input", filters={"technology": [tec]})
        inp = inp[inp["node_loc"] != GLB]
        main = inp["commodity"].value_counts().index[0]  # the exported commodity
        rows = inp[inp["commodity"] == main].drop_duplicates(["node_loc", "year_vtg", "year_act", "mode", "time"])
        scen.add_par("input", rows.assign(commodity=sector, level="useful", node_origin=rows["node_loc"],
                                          value=value, unit=unit))
        linked[sector] += value * activity_2020(base, tec)
        print(f"cargo: {tec} ({main}) -> {sector} {value:.5f} {unit} per unit")

    # 3. no fixed demand on the cargo sectors
    old = scen.par("demand", filters={"commodity": CARGO})
    if len(old):
        scen.remove_par("demand", old)

    # 4. exogenous share of each ship type = what the links do not cover in 2020
    factor = {t: 1.0 for t in EXO_TYPES + ["oil"]}
    factor["bulk"] = 1 - linked["shp_solid"] / target["bulk"]
    if coef:  # gas carriers: only LPG, ethane and petrochemical gases stay exogenous (A and A2)
        factor["LNG"] = 1 - GAS_CARRIER_SHARES["LNG"] - GAS_CARRIER_SHARES["NH3"]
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
def need_2020(scen, base, coef):
    """Shipping each region must deliver in 2020 (GWa): its exogenous demand +
    the linked part (coefficient x the base's 2020 exports of that region)."""
    d = scen.par("demand", filters={"commodity": EXO, "year": [FMY], "node": REGIONS})
    need = d.groupby("node")["value"].sum()
    for tec, (_, value, _) in coef.items():
        a = base.var("ACT", filters={"technology": [tec], "year_act": [FMY]}).groupby("node_loc")["lvl"].sum()
        need = need.add(value * a, fill_value=0)
    return need.reindex(REGIONS).fillna(0)


def split_history(scen, base, coef, fuel_mix=None):
    """2015 bunker history per region (version 3).

    Each region gets the world 2015 history x its share of the 2020 need, so the
    history fits the shipping the region must deliver in 2020. The world total is
    set to HISTORIC_FACTORS[2015] x the world 2020 need (the same 2015/2020 factor
    the exogenous demand uses), instead of the base's lower 240.6 GWa. Without
    this, 2020 bunkering (= 2015 history + 5 x start-up, the base has no 2020
    growth rate) is too small and the model is infeasible.

    Fuel mix: the base's world mix (fuel oil 87.7%, light oil 12.3%) in every
    region, unless fuel_mix is given: a table with columns node, technology
    (a *_bunker tech) and share (of that region's bunker fuel, summing to 1).

    Returns each region's share; it also scales the absolute start-up limits."""
    need = need_2020(scen, base, coef)
    weight = (need / need.sum()).to_dict()

    techs = bunker_techs(scen) + [tec for tec, _ in FUELS.values()]
    h = scen.par("historical_activity", filters={"technology": techs, "node_loc": [GLB]}).dropna()
    world_2015 = h[(h.technology.isin(["foil_bunker", "loil_bunker"])) & (h.year_act == 2015)]["value"].sum()
    scale = HISTORIC_FACTORS[2015] * need.sum() / world_2015  # 2015 world total -> 0.936 x 2020 need
    scen.remove_par("historical_activity", h)
    new = pd.concat([h.assign(node_loc=n, value=h["value"] * scale * weight[n]) for n in REGIONS])

    if fuel_mix is not None:  # optional regional fuel mix (e.g. from IEA marine bunker statistics)
        total = {n: HISTORIC_FACTORS[2015] * need[n] for n in REGIONS}  # each region's 2015 bunker fuel
        rows = []
        for r in fuel_mix.itertuples():
            v = total[r.node] * r.share
            for tec in [r.technology, r.technology.replace("_bunker", "_tobunker")]:  # bunker and its supply
                rows.append({"node_loc": r.node, "technology": tec, "year_act": 2015, "mode": "M1",
                             "time": "year", "value": v, "unit": "GWa"})
        mix = pd.DataFrame(rows)
        new = new[~((new.year_act == 2015) & new.technology.isin(mix.technology))]
        new = pd.concat([new, mix])

    scen.add_par("historical_activity", new)
    print(f"2015 bunker history: world {HISTORIC_FACTORS[2015] * need.sum():.1f} GWa "
          f"(base {world_2015:.1f}), split by the 2020 need")
    print("region shares:", {k: round(v, 3) for k, v in weight.items()})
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
            alls = df[df["mode"] == "all"]
            new = pd.concat([alls.assign(node_loc=n, value=alls["value"] * weight[n]) for n in REGIONS])
            # Fix (v2): the capture techs (in `keep`) already have regional rows from
            # 2030 on; their R12_GLB zero bounds for 2020-2030 must be copied too,
            # else capture can run in 2020. Only rows that do not exist yet are added.
            have = scen.par(par, filters={"technology": list(keep), "node_loc": REGIONS}) if keep else alls.iloc[:0]
            key = ["node_loc", "technology", "year_act", "mode", "time"]
            if len(new) and len(have):
                new = new.merge(have[key], on=key, how="left", indicator=True)
                new = new[new["_merge"] == "left_only"].drop(columns="_merge")
            if len(new):
                scen.add_par(par, new)
                print(f"{par}: {len(new)} mode-'all' rows copied to the regions "
                      f"({sorted(new['technology'].unique())})")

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
def move_shares_to_world(scen, h2_limit_2110=True):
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
    if h2_limit_2110:
        # The hydrogen limit in the base stops at 2100, but the model runs to 2110.
        # Without a 2110 limit the model builds too many hydrogen ships in 2100.
        limit = scen.par("share_commodity_up", filters={"shares": ["share_LH2"], "node_share": ["World"],
                                                        "year_act": [2100]})
        assert len(limit) == 1, "expected one hydrogen limit in 2100"
        scen.add_par("share_commodity_up", limit.assign(year_act=2110))
        print(f"hydrogen limit of 2100 ({limit['value'].iloc[0]:.0%}) also used in 2110")
    be = scen.par("bound_emission", filters={"node": [GLB], "type_tec": ["bunkers"]})
    if len(be):
        scen.remove_par("bound_emission", be)
        scen.add_par("bound_emission", be.assign(node="World"))


# 10 ---------------------------------------------------------------------------
def add_electric_ships(scen, growth=ELECTRIC_GROWTH):
    """Battery-electric ships for short-haul new ships (bulk, container,
    general, ro-ro) from 2025, in every region:
      elec_tobunker: 1 final electricity -> 0.9 at "bunker" (charging), 10 USD/MWh
      elec_bunker:   0.5 bunker electricity -> 1 unit shipping
    Investment = battery (15 kWh/kW x 400/250/125/100 USD/kWh in 2025/30/50/60)
    + 400 USD/kW drivetrain; fixed cost 2%/yr; life 15 yr; capacity factor 0.6.
    Start-up 0.2 GWa per region, then at most +2.5%/yr (growth). No CO2."""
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
                                                   year_act=years, time="year", value=growth, unit="%"))
    # counted with the other ship fuels in the share constraints and in "bunkers"
    cat = scen.set("cat_tec")
    types = cat.loc[cat["type_tec"].str.startswith("maritime_fuel_total") | (cat["type_tec"] == "bunkers"),
                    "type_tec"].unique()
    scen.add_set("cat_tec", pd.DataFrame({"type_tec": types, "technology": "elec_bunker"}))


# 11 ---------------------------------------------------------------------------
def add_capture_to_shares(scen):
    """Onboard capture ships (*_occ_bunker) deliver shipping too, so they count
    in the total of every fuel-share constraint, and fuel-oil / LNG capture
    ships count as fossil fuel oil / LNG in the share of that fuel."""
    cat = scen.set("cat_tec")
    totals = [t for t in cat["type_tec"].unique() if t.startswith("maritime_fuel_total")]
    rows = [(t, occ) for t in totals for occ in OCC]
    rows += [("fossil_foil_bunker", "foil_occ_bunker"), ("fossil_LNG_bunker", "LNG_occ_bunker")]
    scen.add_set("cat_tec", pd.DataFrame(rows, columns=["type_tec", "technology"]))
    print("capture techs added to:", totals + ["fossil_foil_bunker", "fossil_LNG_bunker"])


# 12 ---------------------------------------------------------------------------
def clean_up(scen, imo_cap):
    """Remove leftovers on R12_GLB, and the IMO cap unless it is wanted."""
    # emission relations of foil/loil_bunker on mode M1 at R12_GLB (no longer a shipping mode)
    rel = scen.par("relation_activity", filters={"technology": ["foil_bunker", "loil_bunker"],
                                                 "node_loc": [GLB], "mode": ["M1"]})
    if len(rel):
        scen.remove_par("relation_activity", rel)
    print(f"removed {len(rel)} leftover R12_GLB relation_activity rows (foil/loil_bunker, M1)")
    # IMO cap = bound_emission on type_tec "bunkers" (any node)
    if not imo_cap:
        cap = scen.par("bound_emission", filters={"type_tec": ["bunkers"]})
        if len(cap):
            scen.remove_par("bound_emission", cap)
        print(f"IMO cap off: removed {len(cap)} bound_emission rows")


# 12a --------------------------------------------------------------------------
def count_ship_co2_once(scen):
    """Count the CO2 of ship fuel once, as in the base.

    The model books carbon when oil, gas and coal are extracted. In the base, ship fuel is taken from exports, which take
    this carbon off again, and then the ship books it. Our regional *_tobunker had no such line, so the carbon of fuel
    oil, light oil and LNG was counted twice, and methanol from biomass paid although it nets to zero in the base.

    1. The regional *_tobunker get the same CO2 lines as the exports of that fuel.
    2. Capture ships book their own exhaust minus what they capture (it was only minus the captured part, times 1.2).
       The captured CO2 still goes to the region that stores it (relation mar_co2_balance)."""
    counted = ["CO2_Emission", "CO2_Emission_Global_Total"]
    for supply, export in SAME_CARBON_AS.items():
        lines = scen.par("relation_activity", filters={"technology": [export], "relation": counted})
        assert lines["value"].nunique() == 1, f"{export}: expected one carbon value"
        lines = lines.drop_duplicates(["relation", "year_act"])       # one line per year; every region has the same
        out = scen.par("output", filters={"technology": [supply], "level": ["bunker"]})
        rows = []
        for n, mode in out[["node_loc", "mode"]].drop_duplicates().itertuples(index=False):
            r = lines.assign(technology=supply, node_loc=n, mode=mode)
            r["node_rel"] = r["node_rel"].where(r["relation"] == "CO2_Emission_Global_Total", n)
            rows.append(r)
        scen.add_par("relation_activity", pd.concat(rows))
        print(f"{supply}: {lines['value'].iloc[0]} tC/kWa taken off, as in {export} ({len(pd.concat(rows))} lines)")

    for capture in OCC:
        ship = scen.par("relation_activity", filters={"technology": [capture.replace("_occ", "")], "relation": ["CO2_shipping"]})
        assert ship["value"].nunique() == 1, f"{capture}: expected one CO2 value for the ship without capture"
        exhaust = ship["value"].iloc[0]
        lines = scen.par("relation_activity", filters={"technology": [capture], "relation": [
            "CO2_shipping", "CO2_Emission_Global_Total", "mar_co2_balance"]})
        to_storage = lines["relation"] == "mar_co2_balance"
        lines["value"] = exhaust * (1 - CAPTURE_RATE)
        lines.loc[to_storage, "value"] = -exhaust * CAPTURE_RATE
        scen.add_par("relation_activity", lines)
        print(f"{capture}: ship {exhaust * (1 - CAPTURE_RATE):.4f}, to storage {exhaust * CAPTURE_RATE:.4f} tC/kWa")


# 12b --------------------------------------------------------------------------
def check_2020_room(scen, base, coef):
    """Check only (nothing is changed): can every region deliver its 2020
    shipping? In 2020 a bunker tech may run at most 2015 history + 5 years x
    initial_activity_up (no 2020 growth rate in the base), and only fuel oil,
    light oil and LNG are open in 2020."""
    techs = ["foil_bunker", "loil_bunker", "LNG_bunker"]
    hist = scen.par("historical_activity", filters={"technology": techs, "year_act": [2015], "node_loc": REGIONS})
    init = scen.par("initial_activity_up", filters={"technology": techs, "year_act": [2020], "node_loc": REGIONS})
    most = hist.groupby("node_loc")["value"].sum() + 5 * init.groupby("node_loc")["value"].sum()
    t = pd.DataFrame({"need_2020": need_2020(scen, base, coef), "max_2020": most.reindex(REGIONS).fillna(0)})
    t["room"] = t["max_2020"] - t["need_2020"]
    print("\n2020 bunker fuel per region: need vs most allowed (GWa):")
    print(t.round(3).to_string())
    assert (t["room"] > -1e-6).all(), "a region cannot deliver its 2020 shipping: see the table above"
    print("check: every region can deliver its 2020 shipping (no loosening needed)")

# 13 ---------------------------------------------------------------------------
def check_capture_blocked(scen):
    """Every region must have zero upper bounds on mode "all" for the capture
    techs in 2020, 2025 and 2030 (as R12_GLB had in the base)."""
    b = scen.par("bound_activity_up", filters={"technology": OCC, "node_loc": REGIONS, "mode": ["all"],
                                               "year_act": [2020, 2025, 2030]})
    b = b[b["value"] == 0]
    missing = [(t, n, y) for t in OCC for n in REGIONS for y in [2020, 2025, 2030]
               if not ((b.technology == t) & (b.node_loc == n) & (b.year_act == y)).any()]
    assert not missing, f"capture not blocked: {missing[:10]}"
    print("check: onboard capture blocked in 2020-2030 in all 12 regions")


def print_2020_limits(scen):
    """Growth and start-up limits of fuel-oil, light-oil and LNG bunkering
    around 2020, per region (print only, nothing is changed)."""
    techs = ["foil_bunker", "loil_bunker", "LNG_bunker"]
    for par in ["growth_activity_up", "growth_activity_lo", "initial_activity_up"]:
        d = scen.par(par, filters={"technology": techs, "node_loc": REGIONS, "year_act": [2020, 2025]})
        print(f"\n{par} (2020, 2025):")
        print(d.pivot_table(index=["technology", "year_act"], columns="node_loc", values="value").round(4)
              .to_string() if len(d) else "  none")


def calibration_table(scen, base, coef, target):
    """2020 shipping energy per ship type: linked (coefficient x base 2020
    exports) + exogenous demand, against the MariTEAM 2020 target (GWa)."""
    to_type = {"shp_oil": "oil", "shp_solid": "bulk", "shp_chemical": "chemical", "shp_LNG": "LNG"}
    linked = pd.Series(0.0, index=target.index)
    for tec, (sector, value, _) in coef.items():
        linked[to_type[sector]] += value * activity_2020(base, tec)
    d = scen.par("demand", filters={"commodity": EXO, "year": [FMY]})
    exo = d.groupby(d["commodity"].str.split("_").str[1])["value"].sum().reindex(target.index).fillna(0)
    t = pd.DataFrame({"MariTEAM": target, "linked": linked, "exogenous": exo})
    t.loc["ALL"] = t.sum()
    t["total"] = t["linked"] + t["exogenous"]
    t["total/MariTEAM"] = t["total"] / t["MariTEAM"]
    t["linked share"] = t["linked"] / t["MariTEAM"]
    print("\n2020 calibration (GWa):")
    print(t.round(3).to_string())
    return t


# ------------------------------------------------------------------------------
def build(scen, base, shares, mariteam, links="A", imo_cap=False, fuel_mix=None, h2_limit_2110=True,
          electric_growth=ELECTRIC_GROWTH, ship_co2_once=True):
    """Apply all steps. scen: checked-out clone of the base; base: the solved
    base (for 2020 trade); shares: gravity shares rows for one SSP;
    mariteam: mariteam_compiled.csv rows for that SSP, indexed by year;
    links: "A" (cargo linked to MESSAGE trade), "A2" (as A, physical LNG and
           ammonia coefficients) or "C" (all exogenous);
    imo_cap: keep the IMO ship-emission cap (default: removed);
    fuel_mix: optional regional 2015 bunker fuel mix (see split_history);
    h2_limit_2110: use the 2100 limit on hydrogen ships in 2110 too (False = as in v3);
    electric_growth: growth limit of electric ships per year (0.025; use 0.075 to repeat the older runs);
    ship_co2_once: count the CO2 of ship fuel once (False = twice, as in all older runs)."""
    assert links in ("A", "A2", "C"), "links must be A, A2 or C"
    set_sectors(links)
    if links == "C":  # oil tankers become exogenous: they need regional shares and MariTEAM levels
        assert {"oil_short", "oil_long"} <= set(shares["segment"] + "_" + shares["haul"]), \
            "no gravity shares for segment 'oil'"
        assert all(f"shp_oil_{h}_{c}" in mariteam.columns for h in ["short", "long"]
                   for c in ["current", "future"]), "no shp_oil_* columns in MariTEAM"
    shares = shares.assign(segment=shares["segment"] + "_" + shares["haul"]) \
        .set_index(["segment", "year", "node"])["share"]
    target = mariteam.loc[FMY].groupby(lambda c: c.split("_")[1]).sum()  # 2020 energy per ship type

    scen.add_set("level", "bunker")
    add_new_sectors(scen)
    factor, coef = link_cargo(scen, base, target, links)
    set_demand(scen, mariteam, factor)
    split_demand(scen, shares)
    weight = split_history(scen, base, coef, fuel_mix)
    move_bunker_modes(scen, shares, weight)
    copy_bunker_limits(scen, weight)
    add_regional_tobunker(scen)
    move_shares_to_world(scen, h2_limit_2110)
    add_electric_ships(scen, electric_growth)
    add_capture_to_shares(scen)
    clean_up(scen, imo_cap)
    if ship_co2_once:
        count_ship_co2_once(scen)

    check_capture_blocked(scen)
    check_2020_room(scen, base, coef)
    print_2020_limits(scen)
    return calibration_table(scen, base, coef, target)
