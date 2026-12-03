"""Compare the bilateral-trade run with the global-pool transition run."""

import ixmp
import message_ix
import pandas as pd

MODEL = "MESSAGEix Materials R12"
POOL = "SSP2 v6.6 shipping transition SSP2-Baseline"
BIL = "SSP2 v6.6 shipping bilateral SSP2-Baseline"
EJ = 0.031536  # EJ per GWa
Y = [2020, 2030, 2050, 2100]
TRD = ["oil_trd", "loil_trd", "foil_trd", "LNG_trd", "coal_trd"]

mp = ixmp.Platform("local", jvmargs=["-Xmx16G"])
pool = message_ix.Scenario(mp, MODEL, POOL)
bil = message_ix.Scenario(mp, MODEL, BIL)
for name, s in [("pool", pool), ("bilateral", bil)]:
    print(f"\n=== {name}: objective {s.var('OBJ')['lvl']:.0f}")
    techs = [t for t in s.set("technology") if any(t == x or t.startswith(x + "_") for x in TRD)]
    a = s.var("ACT", filters={"technology": techs, "year_act": Y})
    a["fuel"] = a["technology"].str.split("_trd").str[0]
    print("trade (EJ):\n", (a.groupby(["fuel", "year_act"])["lvl"].sum().unstack() * EJ).round(1))
    bunk = [t for t in s.set("technology") if t.endswith("bunker") and not t.endswith("tobunker") and "occ" not in t]
    b = s.var("ACT", filters={"technology": bunk, "year_act": Y})
    b["kind"] = b["mode"].map(lambda m: m if m in ("shp_oil", "shp_solid", "shp_chemical", "shp_LNG") else "exogenous")
    print("shipping energy (GWa):\n", b.groupby(["kind", "year_act"])["lvl"].sum().unstack().round(1))
    print("ship fuel (GWa):\n", b.groupby(["technology", "year_act"])["lvl"].sum().unstack().round(1))
    if name == "bilateral":
        for fuel in ["oil", "LNG", "coal"]:
            r = a[(a.fuel == fuel) & (a.year_act == 2050)]
            r = r.assign(route=r["node_loc"].str[4:] + "->" + r["technology"].str.split("_").str[-1])
            print(f"largest {fuel} routes 2050 (EJ):",
                  (r.groupby("route")["lvl"].sum().nlargest(5) * EJ).round(2).to_dict())
mp.close_db()
