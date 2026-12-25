"""Read-only check of the bilateral trade setup in the bilateral v5 scenario.

Prints, per bilateral fuel: route techs, input/output, costs, shipping input per
unit (k x distance), bounds and dynamic limits, relations, exporter/importer
limits, and route flows over time. Also lists trade techs still on the R12_GLB
pool and whether the IMO cap is present. Nothing is changed.
Output: logs/check_bilateral_trade.txt (and printed).
"""
import os
import sys

os.environ["JAVA_HOME"] = r"C:\Users\ritika\AppData\Local\anaconda3\envs\message\Library"
os.environ["PATH"] = os.environ["JAVA_HOME"] + r"\bin;" + os.environ["PATH"]

import ixmp
import message_ix
import pandas as pd

pd.set_option("display.width", 220)
pd.set_option("display.max_rows", 200)
MODEL = "MESSAGEix Materials R12"
NAME, VER = "SSP2 v6.6 shipping bilateral SSP2-Baseline noIMO", 1  # clone of v5 (v5 is locked); only the IMO cap removed
FUELS = {"crudeoil": ("oil_exp", "oil_trd", "oil_imp"), "lightoil": ("loil_exp", "loil_trd", "loil_imp"),
         "fueloil": ("foil_exp", "foil_trd", "foil_imp"), "LNG": ("LNG_exp", "LNG_trd", "LNG_imp"),
         "coal": ("coal_exp", "coal_trd", "coal_imp")}
YEARS = [2020, 2030, 2050, 2070, 2100]

os.makedirs("logs", exist_ok=True)
log = open("logs/check_bilateral_trade.txt", "w", encoding="utf-8")


def out(*a):
    s = " ".join(str(x) for x in a)
    print(s)
    log.write(s + "\n")


mp = ixmp.Platform("local", jvmargs=["-Xmx16G"])
s = message_ix.Scenario(mp, MODEL, NAME, version=VER)
out(NAME, "v", s.version, "solved:", s.has_solution())
techs = list(s.set("technology"))

for fuel, (exp, trd, imp) in FUELS.items():
    routes = sorted(t for t in techs if t.startswith(trd + "_"))
    out(f"\n================ {fuel}: {len(routes)} route techs ({routes[:3]} ...)")
    i = s.par("input", filters={"technology": routes, "year_act": [2030]})
    o = s.par("output", filters={"technology": routes, "year_act": [2030]})
    out("input commodities/levels:", i.groupby(["commodity", "level"]).size().to_dict())
    out("output commodities/levels:", o.groupby(["commodity", "level"]).size().to_dict())
    out("fuel input values:", sorted(i[i.commodity == fuel]["value"].round(4).unique())[:5],
        "| output values:", sorted(o["value"].round(4).unique())[:5])
    shp = i[i.commodity.str.startswith("shp_")]
    shp = shp.assign(dest=shp.technology.str.split("_").str[-1])
    out("shipping input per unit traded (GWa/GWa), sample routes:")
    out(shp.groupby(["node_loc", "dest"])["value"].first().sort_values().iloc[[0, len(shp.groupby(["node_loc", "dest"])) // 2, -1]].round(5).to_string()
        if len(shp) else "  none")
    for par in ["var_cost", "inv_cost", "fix_cost"]:
        df = s.par(par, filters={"technology": routes})
        out(f"{par}: rows {len(df)}", "" if df.empty else
            df[df.year_act.isin([2020, 2050, 2100]) if "year_act" in df else df.year_vtg.isin([2020, 2050, 2100])]
            .groupby("year_act" if "year_act" in df else "year_vtg")["value"].agg(["min", "max"]).round(3).to_dict())
    for par in ["bound_activity_lo", "bound_activity_up", "initial_activity_up", "growth_activity_up",
                "initial_activity_lo", "growth_activity_lo", "bound_new_capacity_up", "historical_activity"]:
        df = s.par(par, filters={"technology": routes})
        out(f"{par}: rows {len(df)}", "" if df.empty else f"years {sorted(df.year_act.unique())}, sum {df.value.sum():.2f}")
    rel = s.par("relation_activity", filters={"technology": routes})
    out("relations on routes:", sorted(rel.relation.unique()))
    for t in [exp, imp]:
        lim = {p: len(s.par(p, filters={"technology": [t]})) for p in
               ["bound_activity_up", "bound_activity_lo", "growth_activity_up", "initial_activity_up",
                "growth_activity_lo", "historical_activity"]}
        r = sorted(s.par("relation_activity", filters={"technology": [t]}).relation.unique())
        out(f"{t}: limit rows {lim}; relations {r}")
    if s.has_solution():
        a = s.var("ACT", filters={"technology": routes, "year_act": YEARS})
        a = a.assign(dest=a.technology.str.split("_").str[-1]).groupby(["year_act", "node_loc", "dest"])["lvl"].sum()
        tot = a.groupby("year_act").sum()
        n = (a > 1e-3).groupby("year_act").sum()
        out("total traded (GWa):", tot.round(1).to_dict(), "| active routes:", n.to_dict())
        for y in YEARS:
            if y in tot.index and tot[y] > 0:
                top = (a.loc[y] / tot[y]).sort_values(ascending=False).head(4).round(2)
                out(f"  {y} top routes:", {f"{o.split('_')[1]}->{d}": v for (o, d), v in top.items()})
        # per importer: number of suppliers with > 5% share
        imp_share = a.groupby(["year_act", "dest"]).apply(lambda x: ((x / x.sum()) > 0.05).sum())
        out("  suppliers >5% per importer, mean:", imp_share.groupby("year_act").mean().round(2).to_dict())

out("\n================ trade techs still on the R12_GLB pool")
pool = s.par("output", filters={"node_dest": ["R12_GLB"], "level": ["export"]})
out(sorted(pool.technology.unique()))
trd = sorted(t for t in techs if t.endswith("_trd") or t.startswith("trade_"))
out("pool/trade techs:", trd)
gas = sorted(t for t in techs if "gas_exp" in t or "gas_imp" in t or "pipe" in t.lower())
out("gas / pipeline techs:", gas)
be = s.par("bound_emission")
out("IMO cap (bound_emission type_tec bunkers):", len(be[be.type_tec == "bunkers"]), "rows",
    be[be.type_tec == "bunkers"].head(3).to_dict("records"))
mp.close_db()
log.close()
