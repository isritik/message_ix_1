"""Read-only check: why does FSU ship fuel fall over time?

For each run, FSU shipping service by ship type, split into
  - exogenous part (demand parameter = MariTEAM x gravity share)
  - linked part (export activity x shipping coefficient)
plus FSU export activity of the linked techs, FSU ship fuel, and FSU gravity shares.
Nothing is changed in the database. Output: logs/check_fsu_drop.csv
"""
import os

os.environ["JAVA_HOME"] = r"C:\Users\ritika\AppData\Local\anaconda3\envs\message\Library"
os.environ["PATH"] = os.environ["JAVA_HOME"] + r"\bin;" + os.environ["PATH"]

import ixmp
import message_ix
import pandas as pd

MODEL = "MESSAGEix Materials R12"
RUNS = {
    "v3 A": ("SSP2 v6.6 shipping v3 A SSP2-Baseline", None),
    "v3 C": ("SSP2 v6.6 shipping v3 C SSP2-Baseline", None),
    "v3 A tax1000f": ("SSP2 v6.6 shipping v3 A SSP2-Baseline tax1000f fy2025", None),
    "old noIMO": ("SSP2 v6.6 shipping transition SSP2-Baseline noIMO", 1),
}
FSU = "R12_FSU"
YEARS = [2020, 2030, 2050, 2070, 2100]
EJ = 0.031536
pd.set_option("display.width", 200)


def ship_type(c):
    return c.split("_")[1]  # shp_oil -> oil, shp_bulk_long_current -> bulk


mp = ixmp.Platform("local", jvmargs=["-Xmx16G"])
rows = []
for run, (name, ver) in RUNS.items():
    s = message_ix.Scenario(mp, MODEL, name, version=ver)
    print(run, "->", name, "v", s.version)
    shp = [c for c in s.set("commodity") if c.startswith("shp_")]

    # exogenous demand in FSU
    d = s.par("demand", filters={"node": [FSU], "commodity": shp, "year": YEARS})
    for (c, y), v in d.groupby([d.commodity.map(ship_type), d.year])["value"].sum().items():
        rows.append((run, "service exogenous", c, y, v))

    # linked: every non-bunker tech in FSU with a shp_* input
    inp = s.par("input", filters={"node_loc": [FSU], "commodity": shp, "year_act": YEARS})
    inp = inp[~inp.technology.str.endswith("bunker")]
    if len(inp):
        act = s.var("ACT", filters={"node_loc": [FSU], "technology": list(inp.technology.unique()), "year_act": YEARS})
        m = inp.merge(act, on=["node_loc", "technology", "year_vtg", "year_act", "mode", "time"])
        m["v"] = m.value * m.lvl
        for (t, c, y), v in m.groupby(["technology", m.commodity.map(ship_type), "year_act"])["v"].sum().items():
            rows.append((run, "service linked", f"{c} <- {t}", y, v))
        a = act.groupby(["technology", "year_act"])["lvl"].sum()
        for (t, y), v in a.items():
            rows.append((run, "export activity", t, y, v))

    # ship fuel bunkered in FSU (fuel input of bunker techs)
    bunk = [t for t in s.set("technology") if t.endswith("bunker") and not t.endswith("tobunker")]
    act = s.var("ACT", filters={"node_loc": [FSU], "technology": bunk, "year_act": YEARS})
    inp = s.par("input", filters={"node_loc": [FSU], "technology": bunk, "year_act": YEARS})
    m = inp.merge(act, on=["node_loc", "technology", "year_vtg", "year_act", "mode", "time"])
    for y, v in (m.value * m.lvl).groupby(m.year_act).sum().items():
        rows.append((run, "ship fuel EJ", "total", y, v * EJ))
mp.close_db()

df = pd.DataFrame(rows, columns=["run", "what", "item", "year", "value"])
os.makedirs("logs", exist_ok=True)
df.to_csv("logs/check_fsu_drop.csv", index=False)

for what in ["ship fuel EJ", "service exogenous", "service linked", "export activity"]:
    print(f"\n=== {what} (GWa unless EJ) ===")
    t = df[df.what == what].pivot_table(index=["run", "item"], columns="year", values="value", aggfunc="sum")
    print(t.round(3).to_string())

g = pd.read_csv("data/gravity_shares2.csv")
g = g[(g.ssp == "SSP2") & (g.node == FSU) & g.year.isin(YEARS)]
print("\n=== FSU gravity share (SSP2) ===")
print(g.pivot_table(index=["segment", "haul"], columns="year", values="share").round(4).to_string())
