"""Stage 3 validation numbers (REBUILD.md section 4) for a solved scenario."""

import sys

import ixmp
import message_ix
import pandas as pd

MODEL = "MESSAGEix Materials R12"
Y = [2020, 2050, 2100]


def main(name="SSP2 v6.6 shipping transition SSP2-Baseline"):
    mp = ixmp.Platform("local", jvmargs=["-Xmx16G"])
    s = message_ix.Scenario(mp, MODEL, name)
    print(name, "v", s.version, "objective", round(s.var("OBJ")["lvl"]))
    bunk = [t for t in s.set("technology") if t.endswith("bunker") and not t.endswith("tobunker") and "occ" not in t]
    act = s.var("ACT", filters={"technology": bunk, "year_act": Y})
    act["kind"] = act["mode"].map(lambda m: "linked" if m in ("shp_oil", "shp_solid", "shp_chemical", "shp_LNG") else "exogenous")
    print("\nshipping energy (GWa) by fuel:\n", act.groupby(["year_act", "technology"])["lvl"].sum().unstack().round(1).to_string())
    print("\nlinked / exogenous:\n", act.groupby(["year_act", "kind"])["lvl"].sum().unstack().round(1))
    print("\nby sector 2020:\n", act[act.year_act == 2020].groupby("mode")["lvl"].sum().round(1).to_string())
    tr = s.var("ACT", filters={"technology": ["LNG_trd", "export_NH3", "eth_exp", "biomass_exp", "oil_exp", "coal_exp"],
                               "year_act": [2020, 2030, 2050, 2100]})
    print("\ntrade:\n", tr.groupby(["technology", "year_act"])["lvl"].sum().unstack().round(1))
    rel = s.par("relation_activity", filters={"relation": ["CO2_shipping"], "year_rel": Y})
    a = s.var("ACT", filters={"technology": list(rel.technology.unique()), "year_act": Y})
    m = rel.merge(a, on=["node_loc", "technology", "year_act", "mode"])
    m = m[m["technology"].str.contains("bunker")]
    print("\nship CO2 (MtCO2):", ((m["value"] * m["lvl"]).groupby(m["year_act"]).sum() * 44 / 12).round(0).to_dict())
    el = s.var("ACT", filters={"technology": ["elec_bunker"]})
    print("elec_bunker total by year:", el.groupby("year_act")["lvl"].sum().round(2).to_dict())
    mp.close_db()


if __name__ == "__main__":
    main(*sys.argv[1:])
