"""2050 results: bilateral (BACI-calibrated) vs global-pool shipping transition, SSP2 baseline."""

import ixmp
import message_ix
import pandas as pd

pd.set_option("display.width", 220)
MODEL = "MESSAGEix Materials R12"
RUNS = {"pool": "SSP2 v6.6 shipping transition SSP2-Baseline", "bilateral": "SSP2 v6.6 shipping bilateral SSP2-Baseline"}
Y = 2050
EJ = 0.031536
CARGO = ("shp_oil", "shp_solid", "shp_chemical", "shp_LNG")
TRD = ["oil_trd", "loil_trd", "foil_trd", "LNG_trd", "coal_trd"]

mp = ixmp.Platform("local", jvmargs=["-Xmx16G"])
out = {}
for key, name in RUNS.items():
    s = message_ix.Scenario(mp, MODEL, name)
    bunk = [t for t in s.set("technology") if t.endswith("bunker") and not t.endswith("tobunker") and "occ" not in t]
    b = s.var("ACT", filters={"technology": bunk, "year_act": [Y]})
    b["ship"] = b["mode"].map(lambda m: m.split("_")[1])
    b["kind"] = b["mode"].map(lambda m: "linked" if m in CARGO else "exogenous")
    b["node"] = b["node_loc"].str[4:]
    out[key] = dict(
        by_region=b.groupby("node")["lvl"].sum(),
        by_ship=b.groupby(["ship", "kind"])["lvl"].sum(),
        by_fuel=b.groupby("technology")["lvl"].sum(),
        fuel_region=b.pivot_table(index="node", columns="technology", values="lvl", aggfunc="sum").fillna(0),
    )
    rel = s.par("relation_activity", filters={"relation": ["CO2_shipping"], "year_rel": [Y]})
    a = s.var("ACT", filters={"technology": list(rel.technology.unique()), "year_act": [Y]})
    m = rel.merge(a, on=["node_loc", "technology", "year_act", "mode"])
    m = m[m["technology"].str.contains("bunker")]
    out[key]["co2_region"] = (m["value"] * m["lvl"]).groupby(m["node_loc"].str[4:]).sum() * 44 / 12
    techs = [t for t in s.set("technology") if any(t == x or t.startswith(x + "_") for x in TRD)]
    t = s.var("ACT", filters={"technology": techs, "year_act": [Y]})
    t["fuel"] = t["technology"].str.split("_trd").str[0]
    out[key]["trade"] = t.groupby("fuel")["lvl"].sum() * EJ
    if key == "bilateral":
        t["dest"] = t["technology"].str.split("_").str[-1]
        t["orig"] = t["node_loc"].str[4:]
        out[key]["routes"] = t
    obj = s.var("OBJ")["lvl"]
    out[key]["obj"] = obj

p, b = out["pool"], out["bilateral"]
print(f"objective: pool {p['obj']:.0f}, bilateral {b['obj']:.0f}, diff {b['obj'] - p['obj']:+.0f}")
print("\ntrade 2050 (EJ):\n", pd.DataFrame({"pool": p["trade"], "bilateral": b["trade"]}).round(1))
print("\nshipping energy by ship type 2050 (GWa):\n", pd.DataFrame({"pool": p["by_ship"], "bilateral": b["by_ship"]}).round(1))
print("\nship fuel 2050 (GWa):\n", pd.DataFrame({"pool": p["by_fuel"], "bilateral": b["by_fuel"]}).round(1))
r = pd.DataFrame({"pool GWa": p["by_region"], "bilateral GWa": b["by_region"],
                  "pool MtCO2": p["co2_region"], "bilateral MtCO2": b["co2_region"]}).fillna(0)
r.loc["total"] = r.sum()
print("\nbunkering by region 2050:\n", r.round(1))
print("\nbilateral fuel mix by region 2050 (GWa):\n", b["fuel_region"].round(1))
t = b["routes"]
for fuel in ["oil", "loil", "foil", "LNG", "coal"]:
    x = t[t.fuel == fuel]
    exp = (x.groupby("orig")["lvl"].sum() * EJ).round(2)
    imp = (x.groupby("dest")["lvl"].sum() * EJ).round(2)
    print(f"\n{fuel}: exporters {exp[exp > 0.05].to_dict()}\n      importers {imp[imp > 0.05].to_dict()}")
    top = x.assign(route=x.orig + "->" + x.dest).groupby("route")["lvl"].sum() * EJ
    print("      top routes", top.nlargest(6).round(2).to_dict())
mp.close_db()
