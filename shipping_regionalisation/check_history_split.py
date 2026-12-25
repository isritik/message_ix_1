"""No-solve check of the 2015 bunker history split (nothing is changed or solved).

1. How regionalise_shipping_v2.split_history split the R12_GLB 2015 history (weights per region).
2. The base: rows of historical_activity per year, and its first model year.
3. A proposed split: 2015 history per region and fuel = world 2015 total by fuel x the region's
   share of its own 2020 shipping need. Two variants for the world total:
     keep    = the base's 2015 history (foil 211.1 + loil 29.5 GWa)
     scaled  = 0.936 x the 2020 need (the same 2015/2020 factor the exogenous demand uses)
   For v2 A, A2 and C: is the 2020 (and 2025) need within what the model then allows,
   WITHOUT the start-up loosening?
     2020 max = history 2015 + 5 x initial_activity_up   (no 2020 growth rate in the base)
     2025 max = ACT 2020 x 1.025^5 + initial_activity_up x (1.025^5 - 1) / 0.025
   for foil, loil and LNG bunkers (other fuels and capture are blocked until 2025-2030).

    python check_history_split.py
Writes logs/check_history_split.csv.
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

MODEL = "MESSAGEix Materials R12"
HERE = Path(__file__).parent
GLB = "R12_GLB"
OPEN = ["foil_bunker", "loil_bunker", "LNG_bunker"]  # fuels open in 2020
HIST_2015_FACTOR = 0.936  # 2015 / 2020, as HISTORIC_FACTORS in regionalise_shipping_v2.py
G = 0.025  # growth_activity_up of foil/loil/LNG bunkers from 2025

mp = ixmp.Platform("local", jvmargs=["-Xmx16G"])
base = message_ix.Scenario(mp, MODEL, "SSP2 v6.6 IIASA")
runs = {r: message_ix.Scenario(mp, MODEL, f"SSP2 v6.6 shipping v2 {r} SSP2-Baseline") for r in ["A", "A2", "C"]}
tecs = list(base.set("technology"))
BUNK = [t for t in tecs if t.endswith("bunker") and not t.endswith("tobunker")]
TOBK = [t for t in tecs if t.endswith("tobunker")]

# 2. the base ---------------------------------------------------------------------------
print("2. base 'SSP2 v6.6 IIASA' v", base.version)
cy = base.set("cat_year")
print("   first model year:", cy[cy.type_year == "firstmodelyear"]["year"].tolist())
ha = base.par("historical_activity", filters={"year_act": [2010, 2015, 2020]})
print("   historical_activity rows per year (all techs):", ha.groupby("year_act").size().to_dict())
hb = base.par("historical_activity", filters={"technology": BUNK + TOBK, "year_act": [2015, 2020]})
print("   bunker / tobunker history (node, tech, year):")
print(hb.groupby(["node_loc", "technology", "year_act"])["value"].sum().round(3).to_string())
hnc = base.par("historical_new_capacity", filters={"technology": BUNK + TOBK})
print("   historical_new_capacity rows for bunker techs:", len(hnc))

# 1. current split ------------------------------------------------------------------------
print("\n1. current split in v2 (weight = region's 2015 history / world 2015 history, same for every tech):")
glb = hb[(hb.node_loc == GLB) & (hb.year_act == 2015)].groupby("technology")["value"].sum()
cur = {}
for r, s in runs.items():
    h = s.par("historical_activity", filters={"technology": ["foil_bunker"], "year_act": [2015]})
    cur[r] = h.groupby("node_loc")["value"].sum() / glb["foil_bunker"]
cur = pd.DataFrame(cur)
print(cur.round(4).to_string())
print("   source: split_history(): w[n] = linked energy of the region's 2015 exports (coefficient x 2015")
print("   historical_activity of the linked exporters) + the region's 2020 exogenous demand, normalised.")

# 3. proposed split ---------------------------------------------------------------------------
rows = []
for r, s in runs.items():
    regions = sorted(cur.index)
    # 2020 and 2025 need per region: exogenous demand + linked (coefficient x base exports of that year)
    need = {}
    for y in [2020, 2025]:
        d = s.par("demand", filters={"year": [y], "node": regions})
        n = d[d.commodity.str.startswith("shp_")].groupby("node")["value"].sum()
        inp = s.par("input", filters={"year_act": [y]})
        inp = inp[inp.commodity.isin(["shp_oil", "shp_solid", "shp_LNG", "shp_chemical"]) & (inp.year_vtg == y)]
        coef = inp.groupby(["node_loc", "technology"])["value"].first()
        if len(coef):
            a = base.var("ACT", filters={"technology": list(coef.index.get_level_values(1).unique()),
                                         "year_act": [y]}).groupby(["node_loc", "technology"])["lvl"].sum()
            n = n.add((coef * a).dropna().groupby(level=0).sum(), fill_value=0)
        need[y] = n.reindex(regions).fillna(0)
    share = need[2020] / need[2020].sum()
    init_world = 2.0  # initial_activity_up of each bunker tech on R12_GLB in the base (GWa)
    init = init_world * share  # copy_bunker_limits scales it with the region weight
    for variant, world_hist in [("keep", glb[["foil_bunker", "loil_bunker"]].sum()),
                                ("scaled", HIST_2015_FACTOR * need[2020].sum())]:
        hist = world_hist * share
        max20 = hist + len(OPEN) * 5 * init
        max25 = need[2020] * (1 + G) ** 5 + len(OPEN) * init * ((1 + G) ** 5 - 1) / G  # ACT 2020 = need 2020
        for n in regions:
            rows.append((r, variant, n, round(share[n], 4), hist[n], need[2020][n], max20[n],
                         max(0, need[2020][n] - max20[n]), need[2025][n], max25[n], max(0, need[2025][n] - max25[n])))
t = pd.DataFrame(rows, columns=["run", "variant", "node", "share", "hist2015", "need2020", "max2020", "gap2020",
                                "need2025", "max2025", "gap2025"])
print("\n3. proposed split: 2015 history = world 2015 total x share of the 2020 need (fuel mix 87.7% foil / "
      "12.3% loil in every region, no regional fuel data)")
for (r, v), g in t.groupby(["run", "variant"]):
    print(f"\n-- {r}, {v}: world 2015 history {g.hist2015.sum():.1f} GWa, world need 2020 {g.need2020.sum():.1f}, "
          f"total gap 2020 {g.gap2020.sum():.2f}, 2025 {g.gap2025.sum():.2f}")
    print(g.drop(columns=["run", "variant"]).set_index("node").round(2).to_string())
(HERE / "logs").mkdir(exist_ok=True)
t.to_csv(HERE / "logs" / "check_history_split.csv", index=False)
print("\nwritten logs/check_history_split.csv")
mp.close_db()
