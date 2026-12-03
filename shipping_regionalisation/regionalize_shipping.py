"""Stage 1: move MariTEAM shipping demand and bunkering to the R12 regions
(REBUILD.md section 2.2).

regionalize_shipping(scen, shares) works on a checked-out clone of the base.
The base itself is never modified. One helper per change:

1. _split_demand            16 MariTEAM sectors: R12_GLB demand x regional share
2. _copy_mode_pars          bunker technologies: mode pars for those sectors
                            R12_GLB -> regions; fuel input from level "bunker"
3. _copy_tech_pars          non-mode pars to the regions; absolute limits scaled
4. _split_historical_activity  2015 history split between R12_GLB (cargo) and regions
5. _add_regional_tobunker   per region *_tobunker: regional fuel -> level "bunker"
6. _add_balance_equality    (fuel, "bunker") must balance
7. _move_shares_to_world, _move_bound_emission_to_world

Cargo sectors (shp_oil, shp_solid, shp_chemical) stay on R12_GLB here; the
cargo variant is a later step.
"""

from __future__ import annotations

import logging

import pandas as pd

log = logging.getLogger(__name__)

GLB = "R12_GLB"
REGIONS = ["R12_AFR", "R12_CHN", "R12_EEU", "R12_FSU", "R12_LAM", "R12_MEA",
           "R12_NAM", "R12_PAO", "R12_PAS", "R12_RCPA", "R12_SAS", "R12_WEU"]
SHIP_TYPES = ["bulk", "container", "general", "roro"]
SECTORS = [f"shp_{t}_{h}_{c}" for t in SHIP_TYPES for h in ("short", "long") for c in ("current", "future")]
CARGO_SECTORS = ["shp_oil", "shp_solid", "shp_chemical"]
BUNKER_LEVEL = "bunker"

# fuel commodity -> (GLB *_tobunker technology, regional source level(s) by mode)
FUELS = {
    "fueloil": ("foil_tobunker", {"M1": "secondary"}),
    "lightoil": ("loil_tobunker", {"M1": "secondary"}),
    "LNG": ("LNG_tobunker", {"M1": "secondary", "M2": "primary"}),  # M1 imported, M2 domestic
    "methanol": ("meth_tobunker", {"M1": "secondary"}),
    "ethanol": ("eth_tobunker", {"M1": "secondary"}),
    "NH3": ("NH3_tobunker", {"M1": "secondary_material"}),
    "lh2": ("LH2_tobunker", {"M1": "secondary"}),
}

MODE_PARS = ["input", "output", "emission_factor", "relation_activity", "addon_conversion",
             "addon_up", "bound_activity_up", "bound_activity_lo"]
TECH_PARS = ["capacity_factor", "var_cost", "fix_cost", "inv_cost", "technical_lifetime",
             "growth_activity_up", "growth_activity_lo", "initial_activity_up", "initial_activity_lo"]
SCALED = {"initial_activity_up", "initial_activity_lo", "bound_activity_up", "bound_activity_lo"}
SHARES = ["share_fossil_foil", "share_fossil_LNG", "share_LH2"]


def segment(sector: str) -> str:
    return sector.split("_")[1]


def _node_col(df: pd.DataFrame) -> str:
    return "node_loc" if "node_loc" in df.columns else "node"


class Regionalizer:
    def __init__(self, scen, shares: pd.DataFrame, ssp: str = "SSP2", base=None):
        self.scen = scen
        self.base = base
        sh = shares[shares["ssp"] == ssp]
        self.share = sh.set_index(["segment", "year", "node"])["share"]
        self.bunker_techs = [t for t in scen.set("technology")
                             if t.endswith("bunker") and not t.endswith("tobunker")]
        self.tobunker_techs = [v[0] for v in FUELS.values()]
        self.years = sorted(sh["year"].unique())
        self.sectors = list(SECTORS)          # bunker modes moved to the regions
        self.demand_sectors = list(SECTORS)   # sectors whose R12_GLB demand is split

    def log(self, msg):
        log.info(msg)
        print(msg)

    def sector_share(self, sector, year, node):
        y = min(max(year, self.years[0]), self.years[-1])
        if y not in self.years:
            y = max(v for v in self.years if v <= y)
        return self.share.loc[(segment(sector), y, node)]

    # 1 ------------------------------------------------------------------------
    def _split_demand(self):
        d = self.scen.par("demand", filters={"node": GLB, "commodity": self.demand_sectors})
        rows = []
        for node in REGIONS:
            f = [self.sector_share(c, y, node) for c, y in zip(d["commodity"], d["year"])]
            rows.append(d.assign(node=node, value=d["value"] * f))
        new = pd.concat(rows, ignore_index=True)
        check = new.groupby(["commodity", "year"])["value"].sum() - d.set_index(["commodity", "year"])["value"]
        assert check.abs().max() < 1e-6, check.abs().max()
        self.scen.remove_par("demand", d)
        self.scen.add_par("demand", new)
        # weight of each region in all MariTEAM demand, per year (for limits and history)
        tot = new.groupby(["year", "node"])["value"].sum()
        self.weight = (tot / tot.groupby(level="year").transform("sum")).fillna(0)
        self.log(f"demand: {len(self.demand_sectors)} sectors split over {len(REGIONS)} regions; "
                 f"2020 weights {self.weight.xs(2020, level='year').round(3).to_dict()}")

    def region_weight(self, year, node):
        ys = self.weight.index.get_level_values("year").unique()
        y = min(max(year, 2020), ys.max())
        if y not in ys:
            y = max(v for v in ys if v <= y)
        return self.weight.loc[(y, node)]

    # 2 ------------------------------------------------------------------------
    def _copy_mode_pars(self):
        for par in MODE_PARS:
            nc = "node" if par in ("addon_conversion", "addon_up") else "node_loc"
            df = self.scen.par(par, filters={"technology": self.bunker_techs, nc: [GLB]})
            existing = self.scen.par(par, filters={"technology": self.bunker_techs, nc: REGIONS})
            skip = set(existing["technology"]) if par.startswith("bound_") else set()
            if par.startswith("bound_"):
                # bounds on all modes (fuel introduction): to every region as well,
                # scaled by the region's weight; R12_GLB keeps them for cargo
                alls = df[(df["mode"] == "all") & ~df["technology"].isin(skip)]
                if len(alls):
                    self.scen.add_par(par, pd.concat(
                        [alls.assign(node_loc=n, value=alls["value"] * [self.region_weight(y, n) for y in alls["year_act"]])
                         for n in REGIONS], ignore_index=True))
            df = df[df["mode"].isin(self.sectors)]
            if df.empty:
                continue
            src = df[~df["technology"].isin(skip)]
            rows = []
            for node in REGIONS:
                r = src.copy()
                r[nc] = node
                for col in ("node_origin", "node_dest"):
                    if col in r:
                        r[col] = node
                if par == "input":
                    r["level"] = BUNKER_LEVEL
                if par.startswith("bound_"):
                    yc = "year_act"
                    r["value"] = r["value"] * [self.sector_share(m, y, node) for m, y in zip(r["mode"], r[yc])]
                rows.append(r)
            self.scen.remove_par(par, df)
            if rows:
                self.scen.add_par(par, pd.concat(rows, ignore_index=True))
            self.log(f"{par}: {len(df)} R12_GLB rows -> {len(src) * len(REGIONS)} regional rows"
                     + (f" (skipped {sorted(skip)})" if skip else ""))

    # 3 ------------------------------------------------------------------------
    def _copy_tech_pars(self):
        for par in TECH_PARS:
            df = self.scen.par(par, filters={"technology": self.bunker_techs, "node_loc": [GLB]})
            if df.empty:
                continue
            existing = self.scen.par(par, filters={"technology": self.bunker_techs, "node_loc": REGIONS})
            src = df[~df["technology"].isin(set(existing["technology"]))]
            yc = "year_act" if "year_act" in df else ("year_vtg" if "year_vtg" in df else None)
            rows = []
            for node in REGIONS:
                r = src.assign(node_loc=node)
                if par in SCALED:
                    r["value"] = r["value"] * [self.region_weight(y, node) for y in r[yc]]
                rows.append(r)
            self.scen.add_par(par, pd.concat(rows, ignore_index=True))
            self.log(f"{par}: copied {len(src)} rows to {len(REGIONS)} regions (R12_GLB kept for cargo)")

    # 4 ------------------------------------------------------------------------
    def _split_historical_activity(self):
        techs = self.bunker_techs + self.tobunker_techs
        h = self.scen.par("historical_activity", filters={"technology": techs, "node_loc": [GLB]}).dropna()
        cargo = self.cargo_share()
        glb = h.assign(value=h["value"] * cargo)
        rows = [glb]
        for node in REGIONS:
            rows.append(h.assign(node_loc=node, value=h["value"] * (1 - cargo) * self.region_weight(2020, node)))
        self.scen.add_par("historical_activity", pd.concat(rows, ignore_index=True))
        self.log(f"historical_activity: R12_GLB keeps the cargo share {cargo:.3f}, regions get the rest")

    def cargo_share(self):
        """Cargo sectors' share of 2020 bunker activity in the solved base."""
        if self.base is None or not self.base.has_solution():
            return 113.0 / 263.6
        act = self.base.var("ACT", filters={"technology": self.bunker_techs, "year_act": [2020]})
        return act.loc[act["mode"].isin(CARGO_SECTORS), "lvl"].sum() / act["lvl"].sum()

    # 5 ------------------------------------------------------------------------
    def _add_regional_tobunker(self):
        self.scen.add_set("level", BUNKER_LEVEL)
        self.scen.add_set("mode", ["M2"])
        for fuel, (tec, levels) in FUELS.items():
            inp = self.scen.par("input", filters={"technology": tec, "node_loc": [GLB]})
            out = self.scen.par("output", filters={"technology": tec, "node_loc": [GLB]})
            if inp.empty:
                continue
            ins, outs = [], []
            for node in REGIONS:
                for mode, level in levels.items():
                    if not self.has_level(node, fuel, level):
                        self.log(f"  {tec}: no {fuel}/{level} in {node}, mode {mode} skipped")
                        continue
                    ins.append(inp.assign(node_loc=node, node_origin=node, level=level, mode=mode))
                    outs.append(out.assign(node_loc=node, node_dest=node, level=BUNKER_LEVEL, mode=mode))
            self.scen.add_par("input", pd.concat(ins, ignore_index=True))
            self.scen.add_par("output", pd.concat(outs, ignore_index=True))
            for par in ("capacity_factor", "var_cost"):
                df = self.scen.par(par, filters={"technology": tec, "node_loc": [GLB]})
                if len(df):
                    self.scen.add_par(par, pd.concat([df.assign(node_loc=n) for n in REGIONS], ignore_index=True))
            self.log(f"{tec}: regional copies, input {inp['value'].iloc[0]:.3g} from {levels}")

    def has_level(self, node, commodity, level):
        o = self.scen.par("output", filters={"node_dest": [node], "commodity": [commodity], "level": [level]})
        return not o.empty

    # 6 ------------------------------------------------------------------------
    def _add_balance_equality(self):
        self.scen.add_set("balance_equality", pd.DataFrame({"commodity": list(FUELS), "level": BUNKER_LEVEL}))

    # 7 ------------------------------------------------------------------------
    def _move_shares_to_world(self):
        for st in ("map_shares_commodity_share", "map_shares_commodity_total"):
            df = self.scen.set(st)
            df = df[df["shares"].isin(SHARES)]
            new = [df[~df["mode"].isin(self.sectors)].assign(node_share="World")]
            reg = df[df["mode"].isin(self.sectors)]
            for node in REGIONS:
                new.append(reg.assign(node_share="World", node=node))
            self.scen.remove_set(st, df)
            self.scen.add_set(st, pd.concat(new, ignore_index=True))
        for par in ("share_commodity_up", "share_commodity_lo"):
            df = self.scen.par(par)
            df = df[df["shares"].isin(SHARES) & (df["node_share"] == GLB)]
            if len(df):
                self.scen.remove_par(par, df)
                self.scen.add_par(par, df.assign(node_share="World"))
        self.log(f"shares {SHARES} moved to World")

    def _move_bound_emission_to_world(self):
        be = self.scen.par("bound_emission", filters={"node": [GLB], "type_tec": ["bunkers"]})
        if len(be):
            self.scen.remove_par("bound_emission", be)
            self.scen.add_par("bound_emission", be.assign(node="World"))
        self.log(f"bound_emission: {len(be)} rows R12_GLB -> World")

    def run(self):
        self.scen.add_set("level", BUNKER_LEVEL)
        self._split_demand()
        self._copy_mode_pars()
        self._copy_tech_pars()
        self._split_historical_activity()
        self._add_regional_tobunker()
        self._add_balance_equality()
        self._move_shares_to_world()
        self._move_bound_emission_to_world()


def regionalize_shipping(scen, shares: pd.DataFrame, ssp: str = "SSP2", base=None):
    Regionalizer(scen, shares, ssp, base).run()

