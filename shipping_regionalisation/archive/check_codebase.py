"""Read-only audit of what regionalise_shipping.py / bilateral_trade.py put into
the database (nothing is changed or solved).

    python check_codebase.py
"""

import os

ENV = r"C:\Users\ritika\AppData\Local\anaconda3\envs\message"
os.environ["JAVA_HOME"] = ENV + r"\Library\lib\jvm"
os.environ["PATH"] = ";".join(
    [r"C:\GAMS\48", ENV, ENV + r"\Scripts", ENV + r"\Library\bin",
     os.environ["JAVA_HOME"] + r"\bin", os.environ["PATH"]]
)

import ixmp  # noqa: E402
import message_ix  # noqa: E402
import pandas as pd  # noqa: E402

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 20)
pd.set_option("display.max_rows", 300)
pd.set_option("display.max_colwidth", 120)

MODEL = "MESSAGEix Materials R12"
GLB = "R12_GLB"
SHP = ["shp_oil", "shp_solid", "shp_chemical", "shp_LNG"]

mp = ixmp.Platform("local", jvmargs=["-Xmx24G"])
base = message_ix.Scenario(mp, MODEL, "SSP2 v6.6 IIASA")
v4 = message_ix.Scenario(mp, MODEL, "SSP2 v6.6 shipping transition SSP2-Baseline noIMO", version=1)  # NEW
try:
    bil = message_ix.Scenario(mp, MODEL, "SSP2 v6.6 shipping bilateral SSP2-Baseline", version=5)
except Exception as e:
    print("bilateral v5 not opened:", e)
    bil = None


def h(t):
    print(f"\n{'#' * 8} {t}")


def is_shp(c):
    return c.str.startswith("shp_")


techs_all = list(base.set("technology"))
bunk = [t for t in techs_all if t.endswith("bunker") and not t.endswith("tobunker")]
tob = [t for t in techs_all if t.endswith("tobunker")]

# 1. every tech that takes a cargo shipping commodity, in the base and in v4
h("1. techs with input shp_oil/solid/chemical/LNG (2020, vtg=act)")
for lab, s in [("base", base), ("v4", v4)] + ([("bil v5", bil)] if bil else []):
    d = s.par("input", filters={"commodity": SHP, "year_act": [2020]})
    d = d[d.year_vtg == d.year_act]
    print(f"-- {lab}")
    print(d.groupby(["technology", "commodity", "level"]).agg(
        n=("value", "size"), nodes=("node_loc", lambda x: ",".join(sorted({v[4:] for v in x}))),
        origin=("node_origin", lambda x: ",".join(sorted({v[4:] for v in x}))),
        vmin=("value", "min"), vmax=("value", "max")).to_string())

# 2. which input commodity link_cargo treated as "the exported commodity"
h("2. all inputs of the link techs in v4 (2020): commodity chosen as 'main' = most rows")
link = ["oil_exp", "loil_exp", "coal_exp", "export_steel", "biomass_exp", "eth_exp", "export_petro",
        "LNG_exp", "export_NH3", "gas_processing_petro"]
d = v4.par("input", filters={"technology": link, "year_act": [2020]})
d = d[(d.year_vtg == d.year_act) & (d.node_loc != GLB)]
print(d.groupby(["technology", "commodity", "level", "unit"])["value"].agg(["size", "min", "max"]).to_string())

# 3. parameters of bunker / tobunker techs on R12_GLB in the base, and what v4 has on GLB vs regions
h("3. parameters of bunker and tobunker techs: rows on R12_GLB (base) / GLB (v4) / regions (v4)")
pars = [p for p in base.par_list() if "technology" in base.idx_names(p)]
rows = []
for p in pars:
    idx = base.idx_names(p)
    node = "node_loc" if "node_loc" in idx else ("node" if "node" in idx else None)
    if node is None:
        continue
    for grp, tl in [("bunker", bunk), ("tobunker", tob)]:
        b = base.par(p, filters={"technology": tl})
        if b.empty:
            continue
        v = v4.par(p, filters={"technology": tl})
        rows.append((p, grp, (b[node] == GLB).sum(), (b[node] != GLB).sum(),
                     (v[node] == GLB).sum() if len(v) else 0, (v[node] != GLB).sum() if len(v) else 0))
print(pd.DataFrame(rows, columns=["par", "group", "base_GLB", "base_reg", "v4_GLB", "v4_reg"]).to_string(index=False))

# 4. relations / emission factors on tobunker techs (not copied to the regions by the code)
h("4. relation_activity and emission_factor of *_tobunker in base (GLB)")
for p in ["relation_activity", "emission_factor"]:
    b = base.par(p, filters={"technology": tob})
    if len(b):
        key = "relation" if p == "relation_activity" else "emission"
        print(p, b.groupby(["technology", key])["value"].agg(["size", "min", "max"]).to_string())
    else:
        print(p, ": none")

# 5. solution: activity still on R12_GLB in v4 (bunker, tobunker, pools)
h("5. v4 activity on R12_GLB by tech (sum over modes), selected years")
a = v4.var("ACT", filters={"node_loc": [GLB], "year_act": [2020, 2050, 2100]})
a = a[a.lvl.abs() > 1e-6]
print(a.pivot_table(index="technology", columns="year_act", values="lvl", aggfunc="sum").round(3).to_string())

h("5b. v4 regional *_tobunker activity vs regional bunker fuel input (2050) -- surplus check")
a = v4.var("ACT", filters={"technology": tob, "year_act": [2020, 2050, 2100]})
print(a[a.node_loc != GLB].pivot_table(index="technology", columns="year_act", values="lvl",
                                        aggfunc="sum").round(3).to_string())

# 6. leftover share constraints / bounds on GLB that mention bunker techs
h("6. share maps / share bounds still on R12_GLB in v4")
for name in ["map_shares_commodity_share", "map_shares_commodity_total"]:
    m = v4.set(name)
    print(name, "rows with node_share GLB:", (m.node_share == GLB).sum(), "| node GLB:", (m.node == GLB).sum(),
          "| shares:", sorted(m.shares.unique()))
for p in ["share_commodity_up", "share_commodity_lo"]:
    s = v4.par(p)
    print(p, s.groupby(["shares", "node_share"])["value"].agg(["size", "min", "max"]).to_string())
cat = v4.set("cat_tec")
for tt in sorted(cat.type_tec.unique()):
    if "maritime" in tt or "bunker" in tt:
        print(f"cat_tec {tt}: {sorted(cat[cat.type_tec == tt].technology)}")

h("6b. bound_activity_* on bunker techs at R12_GLB in v4 (non-zero)")
for p in ["bound_activity_up", "bound_activity_lo"]:
    b = v4.par(p, filters={"technology": bunk + tob, "node_loc": [GLB]})
    print(p, "rows", len(b), "non-zero", (b.value.abs() > 0).sum())
    if (b.value.abs() > 0).any():
        print(b[b.value.abs() > 0].groupby(["technology", "mode"])["value"].agg(["size", "min", "max"]).to_string())

# 7. sector modes covered by the share constraints vs all sectors
h("7. bunker modes in v4 vs modes in share maps")
modes = sorted(v4.par("output", filters={"technology": bunk, "level": ["useful"]})["mode"].unique())
mm = set(v4.set("map_shares_commodity_total")["mode"])
print("bunker output modes:", len(modes), "| not in any share map:", [m for m in modes if m not in mm])

# 8. 2020 shipping energy balance per ship type in v4 (linked = input * ACT, exogenous = demand)
h("8. v4 shipping service by sector commodity: exogenous demand vs total bunker output (GWa)")
out = v4.par("output", filters={"technology": bunk, "level": ["useful"], "year_act": [2020, 2050, 2100]})
act = v4.var("ACT", filters={"technology": bunk, "year_act": [2020, 2050, 2100]})
x = out.merge(act, on=["node_loc", "technology", "year_vtg", "year_act", "mode", "time"])
x["v"] = x.value * x.lvl
sup = x.groupby(["commodity", "year_act"])["v"].sum().unstack()
dem = v4.par("demand", filters={"year": [2020, 2050, 2100]})
dem = dem[is_shp(dem.commodity)].groupby(["commodity", "year"])["value"].sum().unstack()
t = pd.concat({"supply": sup, "exo_demand": dem}, axis=1).fillna(0)
t["type"] = [c.split("_")[1] for c in t.index]
print(t.groupby("type").sum().round(2).to_string())

# 9. historical activity of bunker techs: base GLB 2015 vs v4 regional sum
h("9. historical_activity 2015, bunker + tobunker: base GLB vs v4 (GLB / regions)")
hb = base.par("historical_activity", filters={"technology": bunk + tob, "year_act": [2015]})
hv = v4.par("historical_activity", filters={"technology": bunk + tob, "year_act": [2015]})
c = pd.DataFrame({"base_GLB": hb[hb.node_loc == GLB].groupby("technology").value.sum(),
                  "v4_GLB": hv[hv.node_loc == GLB].groupby("technology").value.sum(),
                  "v4_regions": hv[hv.node_loc != GLB].groupby("technology").value.sum()}).fillna(0)
print(c.round(3).to_string())

# 10. demand before 2020 and continuity
h("10. exogenous shp demand world total by year (v4)")
d = v4.par("demand")
d = d[is_shp(d.commodity)]
print(d.groupby("year").value.sum().round(2).to_string())

# 11. hierarchy
h("11. map_spatial_hierarchy World children")
msh = v4.set("map_spatial_hierarchy")
print(sorted(msh[msh.node_parent == "World"].node.unique()))

# 12. LNG/foil trade still through the R12_GLB pool in v4, and pool->GLB tobunker
h("12. v4 2020/2050 exports, pool trade and GLB tobunker")
a = v4.var("ACT", filters={"technology": ["LNG_exp", "LNG_trd", "LNG_imp", "foil_exp", "foil_trd", "foil_imp",
                                          "loil_exp", "loil_trd", "loil_imp", "oil_exp", "oil_trd", "oil_imp"],
                           "year_act": [2020, 2050, 2100]})
print(a.pivot_table(index="technology", columns="year_act", values="lvl", aggfunc="sum").round(2).to_string())

mp.close_db()
