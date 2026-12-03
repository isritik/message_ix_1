"""Compare solved shipping scenarios with REBUILD.md validation targets."""

import sys

import ixmp
import message_ix
import pandas as pd

MODEL = "MESSAGEix Materials R12"
FUEL = {"foil_bunker": "foil", "foil_occ_bunker": "foil", "LNG_bunker": "LNG", "LNG_occ_bunker": "LNG",
        "loil_bunker": "loil", "loil_occ_bunker": "loil"}


def summary(scen):
    bunk = [t for t in scen.set("technology") if t.endswith("bunker") and not t.endswith("tobunker")
            and "occ" not in t]
    act = scen.var("ACT", filters={"technology": bunk, "year_act": [2020, 2050, 2100]})
    act["fuel"] = act["technology"].map(FUEL).fillna("other")
    mix = act.groupby(["year_act", "technology"])["lvl"].sum().unstack().round(1)
    reg = act[act.year_act == 2100].groupby("node_loc")["lvl"].sum().round(1)
    out = {"objective": round(scen.var("OBJ")["lvl"])}
    rel = scen.par("relation_activity", filters={"relation": ["CO2_shipping"], "year_rel": [2020, 2050, 2100]})
    allact = scen.var("ACT", filters={"technology": list(rel.technology.unique()), "year_act": [2020, 2050, 2100]})
    m = rel.merge(allact, on=["node_loc", "technology", "year_act", "mode"])
    m = m[m["technology"].str.contains("bunker")]  # leave out the dummy that closes the relation
    co2 = (m["value"] * m["lvl"]).groupby(m["year_act"]).sum() * 44 / 12
    out["ship CO2 MtCO2 (CO2_shipping x 44/12)"] = co2.round(0).to_dict()
    return out, mix, reg


def main(names):
    mp = ixmp.Platform("local", jvmargs=["-Xmx16G"])
    for name in names:
        name, _, version = name.partition("#")
        s = message_ix.Scenario(mp, MODEL, name, version=int(version) if version else None)
        out, mix, reg = summary(s)
        print(f"\n=== {name} v{s.version}\n{out}\nbunker fuel (GWa):\n{mix}\n2100 by node:\n{reg.to_dict()}")
    mp.close_db()


if __name__ == "__main__":
    main(sys.argv[1:] or ["SSP2 v6.6 IIASA", "SSP2 v6.6 regional shipping"])
