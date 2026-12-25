"""No-solve diagnostic: why can "SSP2 v6.6 shipping v2 A SSP2-Baseline" not be solved?
Nothing is changed or solved.

1. Per region and bunker / tobunker tech: the 2020 limits the model has
   (history 2015, growth and start-up limits, activity bounds, capacity) and the
   2020 shipping need (exogenous demand + linked trade x base 2020 exports).
2. Relations that the capture techs (*_occ_bunker) sit in, with their 2020-2030
   lower / upper / equality bounds (capture is now blocked until 2030).
3. Share constraints in 2020-2030.
4. bound_activity rows on bunker techs 2020-2030 (incl. the copied mode-"all" rows).

    python check_v2_2020.py
Writes logs/check_v2_2020.csv.
"""

import os

ENV = r"C:\Users\ritika\AppData\Local\anaconda3\envs\message"
os.environ["JAVA_HOME"] = ENV + r"\Library\lib\jvm"
os.environ["PATH"] = ";".join([ENV, ENV + r"\Scripts", ENV + r"\Library\bin",
                               os.environ["JAVA_HOME"] + r"\bin", r"C:\GAMS\48", os.environ["PATH"]])

from pathlib import Path  # noqa: E402

import ixmp  # noqa: E402
import message_ix  # noqa: E402
import pandas as pd  # noqa: E402

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
pd.set_option("display.max_rows", 400)

MODEL = "MESSAGEix Materials R12"
NAME = "SSP2 v6.6 shipping v2 A SSP2-Baseline"
HERE = Path(__file__).parent
YEARS = [2020, 2025, 2030]

mp = ixmp.Platform("local", jvmargs=["-Xmx16G"])
base = message_ix.Scenario(mp, MODEL, "SSP2 v6.6 IIASA")
s = message_ix.Scenario(mp, MODEL, NAME)
print(NAME, "v", s.version)
REGIONS = sorted(n for n in s.set("node") if n.startswith("R12_") and n != "R12_GLB")
tecs = list(s.set("technology"))
BUNK = [t for t in tecs if t.endswith("bunker") and not t.endswith("tobunker")]
TOBK = [t for t in tecs if t.endswith("tobunker")]
OCC = [t for t in BUNK if "occ" in t]

# 1. limits per region and tech in 2020 ------------------------------------------------
rows = []
for p in ["historical_activity", "growth_activity_up", "growth_activity_lo", "initial_activity_up",
          "initial_activity_lo", "bound_activity_up", "bound_activity_lo", "bound_total_capacity_up",
          "historical_new_capacity"]:
    yr = "year_vtg" if p == "historical_new_capacity" else "year_act"
    d = s.par(p, filters={"technology": BUNK + TOBK})
    d = d[d[yr].isin([2015, 2020]) if p.startswith("historical") else d[yr] == 2020]
    if "mode" in d:  # one value per tech and region: sum of bounds over modes, else first
        d = d.groupby(["node_loc", "technology", "mode"] if p.startswith("bound_activity") else
                      ["node_loc", "technology"])["value"].sum().reset_index()
        if p.startswith("bound_activity"):
            d = d.groupby(["node_loc", "technology"]).agg(value=("value", "sum"), modes=("mode", "nunique")).reset_index()
            d["value"] = d["value"].astype(str) + f" ({p[-2:]}, " + d["modes"].astype(str) + " modes)"
    for r in d.itertuples():
        rows.append((r.node_loc, r.technology, p, r.value))
lim = pd.DataFrame(rows, columns=["node", "technology", "par", "value"])
lim = lim.pivot_table(index=["node", "technology"], columns="par", values="value", aggfunc="first")
print("\n1. 2020 limits per region and tech (rows with any limit):")
print(lim.to_string())

# 2020 need per region: exogenous shipping demand + linked part (coef x base 2020 exports)
dem = s.par("demand", filters={"year": [2020]})
dem = dem[dem.commodity.str.startswith("shp_")].groupby("node")["value"].sum()
inp = s.par("input", filters={"year_act": [2020]})
inp = inp[inp.commodity.isin(["shp_oil", "shp_solid", "shp_LNG", "shp_chemical"]) & (inp.year_vtg == 2020)]
coef = inp.groupby(["node_loc", "technology"])["value"].first()
act = base.var("ACT", filters={"technology": list(coef.index.get_level_values(1).unique()), "year_act": [2020]})
act = act.groupby(["node_loc", "technology"])["lvl"].sum()
linked = (coef * act).dropna().groupby(level=0).sum()
need = pd.DataFrame({"exogenous_2020": dem, "linked_2020_baseACT": linked}).fillna(0)
need["need_2020"] = need.sum(axis=1)
# most the open fuels can deliver in 2020: there is no 2020 growth rate, so
# ACT(2020) <= history(2015) + 5 years x initial_activity_up, for foil, loil and LNG bunkers
# (methanol, ethanol, LH2, NH3 and capture have zero bounds in 2020)
h = s.par("historical_activity", filters={"technology": ["foil_bunker", "loil_bunker", "LNG_bunker"], "year_act": [2015]})
i = s.par("initial_activity_up", filters={"technology": ["foil_bunker", "loil_bunker", "LNG_bunker"], "year_act": [2020]})
need["max_2020"] = (h.groupby("node_loc")["value"].sum() + 5 * i.groupby("node_loc")["value"].sum()).reindex(need.index)
need["gap"] = (need["need_2020"] - need["max_2020"]).clip(lower=0)
need["BINDING"] = need["gap"] > 0
print("\n2020 shipping need per region vs the most the open bunker fuels may deliver (GWa):")
print(need.round(2).to_string())
print("total gap:", round(need["gap"].sum(), 2), "GWa")

# 2. relations of the capture techs ------------------------------------------------------
print("\n2. relations with capture techs and their bounds 2020-2030:")
ra = s.par("relation_activity", filters={"technology": OCC, "year_act": YEARS})
for rel in sorted(ra.relation.unique()):
    members = s.par("relation_activity", filters={"relation": [rel], "year_act": [2020]})
    print(f"\n  {rel}: techs in 2020 = {sorted(members.technology.unique())[:25]}")
    for p in ["relation_upper", "relation_lower"]:
        b = s.par(p, filters={"relation": [rel], "year_rel": YEARS})
        if len(b):
            print(f"   {p}:"); print(b.pivot_table(index="node_rel", columns="year_rel", values="value").to_string())
    for p in ["relation_upper", "relation_lower"]:
        b = base.par(p, filters={"relation": [rel], "year_rel": YEARS})
        print(f"   base {p}: {len(b)} rows")
mco = s.par("relation_activity", filters={"relation": ["mar_co2_balance"], "year_act": [2020]})
if len(mco):
    print("\n  mar_co2_balance coefficients 2020 (by tech, node_loc group):")
    print(mco.assign(g=mco.node_loc.where(mco.node_loc == "R12_GLB", "regions"))
          .groupby(["technology", "g", "node_rel"])["value"].agg(["size", "min", "max"]).to_string())
for t in ["marco2_import", "mar_co2_import", "marco2_export"]:
    if t in tecs:
        for p in ["bound_activity_lo", "bound_activity_up", "historical_activity"]:
            b = s.par(p, filters={"technology": [t], "year_act": [2015, 2020, 2025, 2030]})
            if len(b):
                print(f"  {t} {p}:"); print(b[["node_loc", "year_act", "mode", "value"]].to_string(index=False))

# 3. share constraints 2020-2030 --------------------------------------------------------
print("\n3. share constraints 2020-2030 that involve ship modes:")
for p in ["share_commodity_up", "share_commodity_lo"]:
    d = s.par(p, filters={"year_act": YEARS})
    d = d[d.shares.str.contains("share_LH2|share_fossil")]
    print(p); print(d.to_string(index=False) if len(d) else "  none")

# 4. activity bounds on bunker techs 2020-2030 ------------------------------------------
print("\n4. bound_activity on bunker/tobunker techs 2020-2030:")
for p in ["bound_activity_up", "bound_activity_lo"]:
    d = s.par(p, filters={"technology": BUNK + TOBK, "year_act": YEARS})
    print(p); print(d.groupby(["technology", "mode", "year_act"]).agg(
        n=("value", "size"), vmin=("value", "min"), vmax=("value", "max")).to_string() if len(d) else "  none")

# 5. lower bounds anywhere on shipping-related techs in 2020 that cannot be met -----------
print("\n5. bound_activity_lo / growth_activity_lo on trade and export techs 2020 (cargo links):")
for p in ["bound_activity_lo"]:
    d = s.par(p, filters={"year_act": [2020]})
    d = d[d.technology.str.contains("_exp|_trd|export_|trade_|bunker")]
    print(d.groupby(["technology"]).agg(n=("value", "size"), total=("value", "sum")).to_string() if len(d) else "  none")

(HERE / "logs").mkdir(exist_ok=True)
out = lim.reset_index().merge(need.reset_index().rename(columns={"index": "node"}), on="node", how="left")
out.to_csv(HERE / "logs" / "check_v2_2020.csv", index=False)
print("\nwritten logs/check_v2_2020.csv")
mp.close_db()
