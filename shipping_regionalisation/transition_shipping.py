"""Stage 3 "shipping transition": one rule for every ship type (REBUILD.md section 4),
with gravity-based regional demand and electric ships (section 3).

Per ship type and region, shipping energy = a part linked to MESSAGE trade or
production (physical coefficient on the regional exporter, never tuned) + an
exogenous rest (the 2020 remainder of MariTEAM's total, grown and split over
regions with the gravity model). Linked + exogenous = MariTEAM total in 2020.

Ship type        linked to (sector)                                   exogenous rest
oil tankers      oil_exp 84%, loil_exp 16% of 2020 energy (shp_oil)   none
bulk carriers    coal_exp, export_steel, biomass_exp (shp_solid)      65% (shp_bulk_*)
chemical tankers eth_exp, export_petro (shp_chemical)                 rest (shp_chemical_*)
gas carriers     LNG_exp, export_NH3, gas_processing_petro (shp_LNG)  rest (shp_LNG_*)
container, general cargo, ro-ro                                        all

Built on the stage 1 machinery in regionalize_shipping.py: every bunker mode is
moved to the regions, fuel comes from regional *_tobunker, shares and the IMO
bound move to World.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from message_ix import make_df

from regionalize_shipping import GLB, REGIONS, Regionalizer

DATA_DIR = Path(r"C:\Users\ritika\OneDrive - NTNU\Documents\Message model")
FMY = 2020
HAULS, COHORTS = ("short", "long"), ("current", "future")
EXO_TYPES = ["bulk", "container", "general", "roro", "chemical", "LNG"]
EXO = [f"shp_{t}_{h}_{c}" for t in EXO_TYPES for h in HAULS for c in COHORTS]
NEW_EXO = [s for s in EXO if s.split("_")[1] in ("chemical", "LNG")]
CARGO = ["shp_oil", "shp_solid", "shp_chemical", "shp_LNG"]
TRADE_TECHS = ["oil_trd", "loil_trd", "coal_trd", "trade_steel", "biomass_trd", "eth_trd", "trade_NH3", "trade_petro"]
HISTORIC_FACTORS = {1990: 0.547, 1995: 0.648, 2000: 0.773, 2005: 0.946, 2010: 0.909, 2015: 0.936}

GJ_PER_GWA = 3.1536e7
LHV_LIGHTOIL = 43.0   # GJ/t
LHV_ETHANOL = 26.8    # GJ/t
OIL_SPLIT = {"oil_exp": 0.84, "loil_exp": 0.16}         # crude / product tankers
GAS_CARRIER_SHARES = {"LNG": 0.652, "LPG and ethane": 0.258, "ammonia": 0.059, "petrochemical gases": 0.031}
NH3_GJ_PER_TONNE = 1.94
LNG_TRADE_2020_GWA = 559.0
LPG_PROXY = "gas_processing_petro"
SOLID = {"coal_exp": 0.0177, "export_steel": 0.0539 / 1.01, "biomass_exp": 0.0177 * 24.0 / 16.0}
BULK_EXOGENOUS = 0.65

ELECTRIC = {
    "efficiency_tobunker": 0.9, "input_per_service": 0.5, "var_cost_tobunker": 87.6,
    "battery_usd_kwh": {2025: 400, 2030: 250, 2050: 125, 2060: 100}, "kwh_per_kw": 15.0,
    "drivetrain_usd_kw": 400.0, "fix_cost_share": 0.02, "lifetime": 15, "capacity_factor": 0.6,
    "startup_gwa": 0.2, "growth": 0.075, "first_year": 2025,
    "sectors": [f"shp_{t}_short_future" for t in ("bulk", "container", "general", "roro")],
}


class Transition(Regionalizer):
    def __init__(self, scen, gravity_shares: pd.DataFrame, base, ssp="SSP2"):
        sh = gravity_shares[gravity_shares["ssp"] == ssp].copy()
        sh["segment"] = sh["segment"] + "_" + sh["haul"]
        super().__init__(scen, sh, ssp, base)
        self.ssp = ssp
        self.sectors = EXO + CARGO
        self.demand_sectors = EXO
        self.act = base.var("ACT", filters={"year_act": [FMY]})
        mt = pd.read_csv(DATA_DIR / "mariteam_compiled.csv", index_col=0)
        self.mariteam = mt[mt["scenario"] == ssp].drop(columns="scenario").set_index("year")
        self.target = self.mariteam.loc[FMY].T.groupby(lambda c: c.split("_")[1]).sum()
        self.linked = {}

    # shares are per ship type and haul; cargo modes use the region weight
    def sector_share(self, sector, year, node):
        if sector in CARGO:
            return self.region_weight(year, node)
        t, h = sector.split("_")[1:3]
        y = min(max(year, self.years[0]), self.years[-1])
        if y not in self.years:
            y = max(v for v in self.years if v <= y)
        return self.share.get((f"{t}_{h}", y, node), 0.0)

    def a(self, tec):
        return self.act.loc[self.act["technology"] == tec, "lvl"].sum()

    # 1 ------------------------------------------------------------------------
    def add_sectors(self):
        """New exogenous sectors (chemical and gas carriers by haul and cohort) and
        the gas-carrier cargo sector shp_LNG, with bunker modes copied from templates."""
        new = {s: s.replace("chemical", "container").replace("LNG", "container") for s in NEW_EXO}
        new["shp_LNG"] = "shp_chemical"
        self.scen.add_set("commodity", list(new))
        self.scen.add_set("mode", list(new))
        for par in ["input", "output", "emission_factor", "relation_activity", "addon_conversion", "addon_up",
                    "bound_activity_up", "bound_activity_lo"]:
            nc = "node" if par.startswith("addon") else "node_loc"
            df = self.scen.par(par, filters={"technology": self.bunker_techs, nc: [GLB], "mode": list(new.values())})
            if df.empty:
                continue
            rows = []
            for sec, tpl in new.items():
                r = df[df["mode"] == tpl].assign(mode=sec)
                if par == "output":
                    r = r.assign(commodity=sec)
                rows.append(r)
            self.scen.add_par(par, pd.concat(rows, ignore_index=True))
        for st in ("map_shares_commodity_share", "map_shares_commodity_total"):
            df = self.scen.set(st)
            rows = [df[df["mode"] == tpl].assign(mode=sec, commodity=sec) for sec, tpl in new.items()]
            self.scen.add_set(st, pd.concat(rows, ignore_index=True))
        self.log(f"sectors added: {list(new)}")

    # 2 ------------------------------------------------------------------------
    def link_cargo(self):
        """Move cargo shipping from the global trade technologies to the regional
        exporters, with physical coefficients."""
        t = self.target
        coef = {}
        for tec, share in OIL_SPLIT.items():
            coef[tec] = ("shp_oil", share * t["oil"] / self.a(tec))
        for tec, c in SOLID.items():
            coef[tec] = ("shp_solid", c)
        product = coef["loil_exp"][1]
        coef["eth_exp"] = ("shp_chemical", product * LHV_LIGHTOIL / LHV_ETHANOL)
        per_mt = product * LHV_LIGHTOIL * 1e6 / GJ_PER_GWA
        coef["export_petro"] = ("shp_chemical", per_mt)
        coef["LNG_exp"] = ("shp_LNG", GAS_CARRIER_SHARES["LNG"] * t["LNG"] / LNG_TRADE_2020_GWA)
        coef["export_NH3"] = ("shp_LNG", NH3_GJ_PER_TONNE * 1e6 / GJ_PER_GWA)
        coef[LPG_PROXY] = ("shp_LNG", GAS_CARRIER_SHARES["LPG and ethane"] * t["LNG"] / self.a(LPG_PROXY))

        old = self.scen.par("input", filters={"technology": TRADE_TECHS, "commodity": CARGO})
        self.scen.remove_par("input", old)
        energy = {}
        for tec, (sector, c) in coef.items():
            inp = self.scen.par("input", filters={"technology": tec})
            inp = inp[inp["node_loc"] != GLB]
            first = inp["commodity"].value_counts().index[0]
            rows = inp[inp["commodity"] == first].drop_duplicates(
                ["node_loc", "year_vtg", "year_act", "mode", "time"])
            rows = rows.assign(commodity=sector, level="useful", node_origin=rows["node_loc"], value=c, unit="GWa")
            self.scen.add_par("input", rows)
            energy[tec] = c * self.a(tec)
            self.log(f"cargo: {tec} -> {sector} {c:.4f} per unit ({energy[tec]:.2f} GWa in {FMY})")
        self.coef = coef
        linked = lambda s: sum(e for k, e in energy.items() if coef[k][0] == s)
        self.factor = {
            "bulk": BULK_EXOGENOUS, "container": 1.0, "general": 1.0, "roro": 1.0,
            "chemical": 1 - linked("shp_chemical") / t["chemical"],
            "LNG": 1 - linked("shp_LNG") / t["LNG"],
        }
        self.linked = {s: linked(s) for s in CARGO}
        self.log(f"linked energy {FMY} (GWa): { {k: round(v, 2) for k, v in self.linked.items()} }; "
                 f"exogenous factors { {k: round(v, 3) for k, v in self.factor.items()} }")
        # cargo demand no longer exists anywhere (it is linked to exports)
        d = self.scen.par("demand", filters={"commodity": CARGO})
        if len(d):
            self.scen.remove_par("demand", d)

    # 3 ------------------------------------------------------------------------
    def exogenous_demand(self):
        """MariTEAM levels x exogenous factor on R12_GLB, for all 24 sectors (then split)."""
        old = self.scen.par("demand", filters={"node": GLB, "commodity": EXO})
        tpl = self.scen.par("demand", filters={"node": GLB, "commodity": ["shp_container_long_current"]})
        years = sorted(tpl["year"].unique())
        mt = self.mariteam.reindex(sorted(set(self.mariteam.index) | {y for y in years if y >= FMY})).interpolate()
        rows = []
        for sec in EXO:
            typ, _, cohort = sec.split("_")[1:]
            for y in years:
                if y >= FMY:
                    v = mt.loc[y, sec] * self.factor[typ]
                else:
                    v = mt.loc[FMY, sec] * self.factor[typ] * HISTORIC_FACTORS.get(y, 1.0) if cohort == "current" else 0.0
                rows.append((sec, y, v))
        df = pd.DataFrame(rows, columns=["commodity", "year", "value"])
        new = tpl.drop(columns=["commodity", "year", "value"]).iloc[[0]].merge(df, how="cross")
        if len(old):
            self.scen.remove_par("demand", old)
        self.scen.add_par("demand", new[tpl.columns])
        tot = df[df.year == FMY]["value"].sum()
        self.log(f"exogenous demand {FMY}: {tot:.1f} GWa; linked {sum(self.linked.values()):.1f}; "
                 f"total {tot + sum(self.linked.values()):.1f} (MariTEAM {self.target.sum():.1f})")

    # history weights (D6): region's share of all shipping energy
    def _split_historical_activity(self):
        hist = self.scen.par("historical_activity", filters={"technology": list(self.coef), "year_act": [2015]})
        w = {}
        for node in REGIONS:
            linked = sum(self.coef[t][1] * hist.loc[(hist.technology == t) & (hist.node_loc == node), "value"].sum()
                         for t in self.coef)
            exo = self.scen.par("demand", filters={"node": [node], "commodity": EXO, "year": [FMY]})["value"].sum()
            w[node] = linked + exo
        tot = sum(w.values())
        self.hist_weight = {n: v / tot for n, v in w.items()}
        techs = self.bunker_techs + self.tobunker_techs
        h = self.scen.par("historical_activity", filters={"technology": techs, "node_loc": [GLB]}).dropna()
        self.scen.remove_par("historical_activity", h)
        rows = [h.assign(node_loc=n, value=h["value"] * self.hist_weight[n]) for n in REGIONS]
        self.scen.add_par("historical_activity", pd.concat(rows, ignore_index=True))
        self.log(f"historical_activity to regions by share of all shipping energy: "
                 f"{ {k: round(v, 3) for k, v in self.hist_weight.items()} }")

    def region_weight(self, year, node):
        if hasattr(self, "hist_weight"):
            return self.hist_weight[node]
        return super().region_weight(year, node)

    # 4 ------------------------------------------------------------------------
    def add_electric(self):
        e = ELECTRIC
        s = self.scen
        s.add_set("technology", ["elec_tobunker", "elec_bunker"])
        s.add_set("balance_equality", pd.DataFrame({"commodity": ["electr"], "level": ["bunker"]}))
        yv = s.vintage_and_active_years()
        yv = yv[yv["year_vtg"] >= e["first_year"]]
        yv = yv[yv["year_act"] - yv["year_vtg"] < e["lifetime"]]
        ya = sorted(y for y in s.set("year") if y >= e["first_year"])
        for node in REGIONS:
            common = dict(node_loc=node, time="year", unit="-")
            act_years = pd.DataFrame({"year_vtg": ya, "year_act": ya})
            s.add_par("input", make_df("input", **common, technology="elec_tobunker", mode="M1", node_origin=node,
                                       commodity="electr", level="final", time_origin="year", value=1.0,
                                       **act_years))
            s.add_par("output", make_df("output", **common, technology="elec_tobunker", mode="M1", node_dest=node,
                                        commodity="electr", level="bunker", time_dest="year",
                                        value=e["efficiency_tobunker"], **act_years))
            s.add_par("var_cost", make_df("var_cost", node_loc=node, technology="elec_tobunker", mode="M1",
                                          time="year", unit="USD/kWa", value=e["var_cost_tobunker"], **act_years))
            for sec in e["sectors"]:
                s.add_par("input", make_df("input", **common, technology="elec_bunker", mode=sec, node_origin=node,
                                           commodity="electr", level="bunker", time_origin="year",
                                           value=e["input_per_service"], year_vtg=yv["year_vtg"], year_act=yv["year_act"]))
                s.add_par("output", make_df("output", **common, technology="elec_bunker", mode=sec, node_dest=node,
                                            commodity=sec, level="useful", time_dest="year", value=1.0,
                                            year_vtg=yv["year_vtg"], year_act=yv["year_act"]))
            inv = self.electric_inv_cost(ya)
            s.add_par("inv_cost", make_df("inv_cost", node_loc=node, technology="elec_bunker", unit="USD/kW",
                                          year_vtg=ya, value=inv))
            s.add_par("fix_cost", make_df("fix_cost", node_loc=node, technology="elec_bunker", unit="USD/kWa",
                                          year_vtg=yv["year_vtg"], year_act=yv["year_act"],
                                          value=[e["fix_cost_share"] * inv[ya.index(v)] for v in yv["year_vtg"]]))
            s.add_par("technical_lifetime", make_df("technical_lifetime", node_loc=node, technology="elec_bunker",
                                                    unit="y", year_vtg=ya, value=e["lifetime"]))
            s.add_par("capacity_factor", make_df("capacity_factor", node_loc=node, technology="elec_bunker",
                                                 time="year", unit="-", year_vtg=yv["year_vtg"],
                                                 year_act=yv["year_act"], value=e["capacity_factor"]))
            s.add_par("initial_activity_up", make_df("initial_activity_up", node_loc=node, technology="elec_bunker",
                                                     time="year", unit="GWa", year_act=ya, value=e["startup_gwa"]))
            s.add_par("growth_activity_up", make_df("growth_activity_up", node_loc=node, technology="elec_bunker",
                                                    time="year", unit="%", year_act=ya, value=e["growth"]))
        # counted with the other ship fuels: share constraints and the "bunkers" emission type
        cat = s.set("cat_tec")
        add = cat[cat["type_tec"].str.startswith("maritime_fuel_total") | (cat["type_tec"] == "bunkers")]
        add = add[["type_tec"]].drop_duplicates().assign(technology="elec_bunker")
        s.add_set("cat_tec", add)
        self.log(f"electric ships: elec_tobunker/elec_bunker in {len(REGIONS)} regions; "
                 f"investment {dict(zip(ya, np.round(inv)))} USD/kW; cat_tec {list(add.type_tec)}")

    @staticmethod
    def electric_inv_cost(years):
        e = ELECTRIC
        pts = e["battery_usd_kwh"]
        xs = sorted(pts)
        return [float(np.interp(y, xs, [pts[x] for x in xs])) * e["kwh_per_kw"] + e["drivetrain_usd_kw"]
                for y in years]

    def run(self):
        self.scen.add_set("level", "bunker")
        self.add_sectors()
        self.link_cargo()
        self.exogenous_demand()
        self._split_demand()
        self._split_historical_activity()
        self._copy_mode_pars()
        self._copy_tech_pars()
        self._add_regional_tobunker()
        self._add_balance_equality()
        self._move_shares_to_world()
        self._move_bound_emission_to_world()
        self.add_electric()


def transition_shipping(scen, gravity_shares, base, ssp="SSP2"):
    Transition(scen, gravity_shares, base, ssp).run()
