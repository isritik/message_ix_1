"""Read-only checks of the code-review items (nothing is changed or solved).

BASE = "SSP2 v6.6 IIASA" (default), NEW = "SSP2 v6.6 shipping transition SSP2-Baseline noIMO" v1.

    python check_review.py
"""

import os

ENV = r"C:\Users\ritika\AppData\Local\anaconda3\envs\message"
os.environ["JAVA_HOME"] = ENV + r"\Library\lib\jvm"
os.environ["PATH"] = ";".join(
    [r"C:\GAMS\48", ENV, ENV + r"\Scripts", ENV + r"\Library\bin",
     os.environ["JAVA_HOME"] + r"\bin", os.environ["PATH"]]
)

from pathlib import Path  # noqa: E402

import ixmp  # noqa: E402
import message_ix  # noqa: E402
import pandas as pd  # noqa: E402

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
pd.set_option("display.max_rows", 500)
pd.set_option("display.max_colwidth", 100)

MODEL = "MESSAGEix Materials R12"
GLB = "R12_GLB"
DATA = Path(r"C:\Users\ritika\OneDrive - NTNU\Documents\Message model")
LINK = ["oil_exp", "loil_exp", "coal_exp", "export_steel", "biomass_exp", "eth_exp", "export_petro",
        "LNG_exp", "export_NH3", "gas_processing_petro"]
SECTOR_TYPE = {"shp_oil": "oil", "shp_solid": "bulk", "shp_chemical": "chemical", "shp_LNG": "LNG"}
TOB = {"foil_bunker": "foil_tobunker", "loil_bunker": "loil_tobunker", "LNG_bunker": "LNG_tobunker",
       "meth_bunker": "meth_tobunker", "eth_bunker": "eth_tobunker", "NH3_bunker": "NH3_tobunker",
       "LH2_bunker": "LH2_tobunker", "elec_bunker": "elec_tobunker"}

mp = ixmp.Platform("local", jvmargs=["-Xmx24G"])
base = message_ix.Scenario(mp, MODEL, "SSP2 v6.6 IIASA")
new = message_ix.Scenario(mp, MODEL, "SSP2 v6.6 shipping transition SSP2-Baseline noIMO", version=1)
print("BASE v", base.version, "solved", base.has_solution(), "| NEW v", new.version, "solved", new.has_solution())

tecs = list(new.set("technology"))
BUNK = [t for t in tecs if t.endswith("bunker") and not t.endswith("tobunker")]
TOBK = [t for t in tecs if t.endswith("tobunker")]
REG = lambda s: s.map(lambda n: "GLB" if n == GLB else "regions")  # noqa: E731


def h(t):
    print(f"\n{'#' * 10} {t}")


def short(nodes):
    return ",".join(sorted({n.replace("R12_", "") for n in nodes}))


# ---------------------------------------------------------------- item 10
h("1 (item 10). bound_activity_* on bunker techs: chemical / LNG modes vs container template")
for p in ["bound_activity_up", "bound_activity_lo"]:
    b = new.par(p, filters={"technology": BUNK})
    b = b[b["mode"].str.startswith(("shp_chemical", "shp_LNG", "shp_container"))]
    if b.empty:
        print(p, ": no rows on these modes")
        continue
    g = b.groupby(["technology", "mode"]).agg(n=("value", "size"), nodes=("node_loc", short),
                                              years=("year_act", lambda x: f"{x.min()}-{x.max()}"),
                                              vmin=("value", "min"), vmax=("value", "max"),
                                              world_sum=("value", "sum"))
    print(p)
    print(g.to_string())
    # world sum per (tech, year) of chemical/LNG mode vs the container template of the same haul/cohort
    b["template"] = b["mode"].str.replace("chemical", "container").str.replace("LNG", "container")
    b.loc[b["mode"] == "shp_LNG", "template"] = "shp_chemical"
    ws = b.groupby(["technology", "mode", "year_act"])["value"].sum()
    cmp = []
    for (t, m, y), v in ws.items():
        tm = b.loc[(b["mode"] == m), "template"].iloc[0]
        if tm == m:
            continue
        ref = ws.get((t, tm, y))
        cmp.append((t, m, tm, y, v, ref))
    c = pd.DataFrame(cmp, columns=["tech", "mode", "template", "year", "world_value", "template_world_value"])
    if len(c):
        print(f"{p}: world sum of chemical/LNG-mode bound vs template mode bound (selected years)")
        print(c[c.year.isin([2020, 2030, 2050, 2100])].round(4).to_string(index=False))

# ---------------------------------------------------------------- item 11
h("2 (item 11). capacity parameters of bunker / tobunker techs, rows by node group")
rows = []
for p in ["historical_new_capacity", "bound_new_capacity_up", "bound_new_capacity_lo",
          "bound_total_capacity_up", "bound_total_capacity_lo", "inv_cost", "technical_lifetime",
          "capacity_factor", "growth_new_capacity_up", "initial_new_capacity_up"]:
    for lab, s in [("base", base), ("NEW", new)]:
        d = s.par(p, filters={"technology": BUNK + TOBK})
        if d.empty:
            rows.append((p, lab, "-", 0, 0, ""))
            continue
        for grp, dd in d.groupby(REG(d["node_loc"])):
            rows.append((p, lab, grp, len(dd), dd["technology"].nunique(), ",".join(sorted(dd.technology.unique()))))
print(pd.DataFrame(rows, columns=["par", "scen", "nodes", "rows", "n_tech", "techs"]).to_string(index=False))
hnc = base.par("historical_new_capacity", filters={"technology": BUNK + TOBK})
if len(hnc):
    print("base historical_new_capacity (sum by tech, node, year):")
    print(hnc.pivot_table(index=["technology", "node_loc"], columns="year_vtg", values="value",
                          aggfunc="sum").round(3).to_string())
hnc = new.par("historical_new_capacity", filters={"technology": BUNK + TOBK})
if len(hnc):
    print("NEW historical_new_capacity (sum by tech, node group, year):")
    print(hnc.assign(g=REG(hnc.node_loc)).pivot_table(index=["technology", "g"], columns="year_vtg",
                                                      values="value", aggfunc="sum").round(3).to_string())
cn = new.var("CAP_NEW", filters={"technology": BUNK + TOBK, "year_vtg": [2020, 2025]})
cn = cn[cn.lvl > 1e-6]
print("NEW CAP_NEW 2020 / 2025 (GW) by tech x region:")
print(cn.pivot_table(index=["technology", "year_vtg"], columns="node_loc", values="lvl",
                     aggfunc="sum").round(2).to_string() if len(cn) else "  none")
cb = base.var("CAP_NEW", filters={"technology": BUNK + TOBK, "year_vtg": [2020, 2025]})
cb = cb[cb.lvl > 1e-6]
print("BASE CAP_NEW 2020 / 2025 (GW):")
print(cb.pivot_table(index=["technology", "year_vtg"], columns="node_loc", values="lvl",
                     aggfunc="sum").round(2).to_string() if len(cb) else "  none")

# ---------------------------------------------------------------- item 5
h("3 (item 5). 2020 linked + exogenous shipping vs MariTEAM target, per ship type (GWa)")
mt = pd.read_csv(DATA / "mariteam_compiled.csv", index_col=0)
mt = mt[(mt.scenario == "SSP2") & (mt.year == 2020)].drop(columns=["scenario", "year"]).iloc[0]
target = mt.groupby(lambda c: c.split("_")[1]).sum()
inp = new.par("input", filters={"technology": LINK, "commodity": list(SECTOR_TYPE), "year_act": [2020]})
inp = inp[inp.year_vtg == inp.year_act]
coef = inp.groupby(["node_loc", "technology", "commodity"])["value"].first().reset_index()
link_rows = []
for lab, s in [("base_ACT", base), ("NEW_ACT", new)]:
    a = s.var("ACT", filters={"technology": LINK, "year_act": [2020]}).groupby(["node_loc", "technology"])["lvl"].sum()
    x = coef.merge(a.rename("act").reset_index(), on=["node_loc", "technology"], how="left").fillna({"act": 0})
    x["e"] = x.value * x.act
    link_rows.append(x.groupby(["commodity", "technology"])["e"].sum().rename(lab))
lk = pd.concat(link_rows, axis=1)
print("linked energy by tech (coef x 2020 ACT, all regions):")
print(lk.round(3).to_string())
lt = lk.groupby(level=0).sum()
lt.index = [SECTOR_TYPE[i] for i in lt.index]
dem = new.par("demand", filters={"year": [2020]})
dem = dem[dem.commodity.str.startswith("shp_")]
exo = dem.groupby(dem.commodity.str.split("_").str[1])["value"].sum()
t = pd.DataFrame({"target_MariTEAM": target, "linked_baseACT": lt["base_ACT"], "linked_NEWACT": lt["NEW_ACT"],
                  "exogenous": exo}).fillna(0)
t["linked_share"] = t.linked_baseACT / t.target_MariTEAM
t["total_baseACT"] = t.linked_baseACT + t.exogenous
t["total/target"] = t.total_baseACT / t.target_MariTEAM
t["total_NEWACT/target"] = (t.linked_NEWACT + t.exogenous) / t.target_MariTEAM
t.loc["ALL"] = t.sum(numeric_only=True)
t.loc["ALL", ["linked_share", "total/target", "total_NEWACT/target"]] = [
    t.loc["ALL", "linked_baseACT"] / t.loc["ALL", "target_MariTEAM"],
    t.loc["ALL", "total_baseACT"] / t.loc["ALL", "target_MariTEAM"],
    (t.loc["ALL", "linked_NEWACT"] + t.loc["ALL", "exogenous"]) / t.loc["ALL", "target_MariTEAM"]]
print(t.round(3).to_string())
print("bulk detail: shp_bulk_* demand 2020 =", round(exo.get("bulk", 0), 3), "| MariTEAM bulk =",
      round(target["bulk"], 3), "| exogenous/target =", round(exo.get("bulk", 0) / target["bulk"], 3))

# ---------------------------------------------------------------- item 9
h("4 (item 9). historical_activity 2015 by region (bunker / tobunker), and tobunker source modes")
ha = new.par("historical_activity", filters={"technology": BUNK + TOBK, "year_act": [2015]})
print(ha.pivot_table(index="technology", columns="node_loc", values="value", aggfunc="sum").round(3).to_string())
ti = new.par("input", filters={"technology": TOBK, "year_act": [2020]})
ti = ti[ti.node_loc != GLB]
modes = ti.groupby(["technology", "node_loc"]).apply(
    lambda d: ",".join(sorted({f"{m}:{l}" for m, l in zip(d["mode"], d["level"])}))).unstack()
print("tobunker input modes (mode:level) in 2020 by region:")
print(modes.to_string())
hb = ha.groupby(["technology", "node_loc"])["value"].sum()
flags = []
for bt, tt in TOB.items():
    for n in sorted({r for (t_, r) in hb.index if t_ == bt}):
        if hb.get((bt, n), 0) > 1e-6 and not ((ti.technology == tt) & (ti.node_loc == n)).any():
            flags.append((bt, n, hb[(bt, n)], f"no {tt} input in {n}"))
print("FLAGS (bunker history but no tobunker source):", flags if flags else "none")
lt_ = ha[ha.technology == "LNG_tobunker"].groupby(["node_loc", "mode"])["value"].sum()
print("LNG_tobunker 2015 history by region and mode:")
print(lt_.round(3).to_string() if len(lt_) else "  none")

act = new.var("ACT", filters={"technology": BUNK + TOBK, "year_act": [2020]})
a20 = act.groupby(["technology", "node_loc"])["lvl"].sum()
gu = new.par("growth_activity_up", filters={"technology": BUNK + TOBK, "year_act": [2020]})
gl = new.par("growth_activity_lo", filters={"technology": BUNK + TOBK, "year_act": [2020]})
iu = new.par("initial_activity_up", filters={"technology": BUNK + TOBK, "year_act": [2020]})
il = new.par("initial_activity_lo", filters={"technology": BUNK + TOBK, "year_act": [2020]})
cmp = pd.DataFrame({"hist2015": hb, "ACT2020": a20}).fillna(0)
cmp = cmp[(cmp.hist2015 > 1e-6) | (cmp.ACT2020 > 1e-6)]
for nm, d in [("g_up", gu), ("g_lo", gl), ("init_up", iu), ("init_lo", il)]:
    cmp[nm] = d.groupby(["technology", "node_loc"])["value"].first()
cmp["ratio"] = cmp.ACT2020 / cmp.hist2015
cmp["max_2020"] = cmp.hist2015 * (1 + cmp.g_up) ** 5 + cmp.init_up.fillna(0) * (((1 + cmp.g_up) ** 5 - 1) / cmp.g_up)
cmp["min_2020"] = cmp.hist2015 * (1 + cmp.g_lo) ** 5
cmp["at_up"] = (cmp.ACT2020 >= cmp.max_2020 * 0.999) & cmp.g_up.notna()
cmp["at_lo"] = (cmp.ACT2020 <= cmp.min_2020 * 1.001) & cmp.g_lo.notna() & (cmp.hist2015 > 0)
print("2015 history vs 2020 ACT, with growth/initial limits (bounds computed as hist*(1+g)^5 [+ initial term]):")
print(cmp.round(4).to_string())

# ---------------------------------------------------------------- item 13
h("5 (item 13). share_fossil_LNG")


def share_ratio(s, shares):
    cat = s.set("cat_tec")
    res = {}
    for lab in ["total", "share"]:
        m = s.set(f"map_shares_commodity_{lab}", filters={"shares": [shares]})
        tl = cat[cat.type_tec.isin(m.type_tec.unique())].technology.unique().tolist()
        out = s.par("output", filters={"technology": tl})
        mm = m[["node", "type_tec", "mode", "commodity", "level"]].rename(columns={"node": "node_dest"})
        out = out.merge(mm, on=["node_dest", "mode", "commodity", "level"]).merge(cat, on=["type_tec", "technology"])
        a = s.var("ACT", filters={"technology": tl})
        x = out.merge(a, on=["node_loc", "technology", "year_vtg", "year_act", "mode", "time"])
        res[lab] = (x.value * x.lvl).groupby(x.year_act).sum()
        print(f"map_shares_commodity_{lab} {shares}: {len(m)} rows, type_tec {sorted(m.type_tec.unique())} -> techs {tl}")
        print(f"   modes: {sorted(m['mode'].unique())}")
        print(f"   node_share {sorted(m.node_share.unique())}; nodes {short(m.node.unique())}")
    return res


for p in ["share_commodity_up", "share_commodity_lo"]:
    d = new.par(p, filters={"shares": ["share_fossil_LNG"]})
    print(p, ":", d.pivot_table(index="node_share", columns="year_act", values="value").to_string() if len(d) else "none")
r = share_ratio(new, "share_fossil_LNG")
up = new.par("share_commodity_up", filters={"shares": ["share_fossil_LNG"]}).groupby("year_act")["value"].first()
lo = new.par("share_commodity_lo", filters={"shares": ["share_fossil_LNG"]}).groupby("year_act")["value"].first()
rr = pd.DataFrame({"share_side": r["share"], "total_side": r["total"]}).fillna(0)
rr["ratio"] = rr.share_side / rr.total_side
rr["up"], rr["lo"] = up, lo
rr["binds"] = ((rr.up - rr.ratio).abs() < 1e-4) | ((rr.lo - rr.ratio).abs() < 1e-4)
print(rr[rr.index >= 2020].round(5).to_string())
sec = new.set("map_shares_commodity_total", filters={"shares": ["share_fossil_LNG"]})
print("gas-carrier modes inside share_fossil_LNG total:", sorted(m for m in sec["mode"].unique() if m.startswith("shp_LNG")))
bb = new.var("ACT", filters={"technology": ["LNG_bunker"], "year_act": [2035]})
tot = new.var("ACT", filters={"technology": BUNK, "year_act": [2035]})
print("simple check 2035: LNG_bunker ACT / all bunker ACT =", round(bb.lvl.sum() / tot.lvl.sum(), 5))

# ---------------------------------------------------------------- item 6 (systematic pass)
h("6. input/output combinations (tech, mode, commodity, level, unit) in NEW, new vs base")
DESC = {
    "oil_exp": "crude oil export from a region (to the R12_GLB pool)",
    "loil_exp": "light oil product export (to the pool)",
    "coal_exp": "coal export (to the pool)",
    "export_steel": "steel export (materials module, Mt)",
    "biomass_exp": "solid biomass export (to the pool)",
    "eth_exp": "ETHANOL (biofuel) export, GWa -- not ethane",
    "export_petro": "HVC (high-value chemicals: ethylene/propylene/BTX) export, Mt",
    "LNG_exp": "LNG export (to the pool)",
    "export_NH3": "ammonia export, Mt",
    "gas_processing_petro": "DOMESTIC gas processing: gas -> ethane + propane feedstock (not trade)",
}
for p in ["input", "output"]:
    cols = ["technology", "mode", "commodity", "level", "unit"]
    sel = LINK + BUNK + TOBK
    n = new.par(p, filters={"technology": sel, "year_act": [2020, 2050]})
    b = base.par(p, filters={"technology": sel, "year_act": [2020, 2050]})
    n["nodes"] = REG(n.node_loc)
    b["nodes"] = REG(b.node_loc)
    gn = n.groupby(cols + ["nodes"]).agg(rows=("value", "size"), vmin=("value", "min"), vmax=("value", "max"))
    keyb = set(map(tuple, b[cols + ["nodes"]].drop_duplicates().values))
    gn["in_base"] = [k in keyb for k in gn.index]
    # collapse bunker sector modes: show one line per (tech, commodity, level, unit, nodes, in_base)
    g = gn.reset_index()
    g["mode"] = g["mode"].where(~g["mode"].str.startswith("shp_"), "shp_*")
    if p == "output":
        g["commodity"] = g["commodity"].where(~g["commodity"].str.startswith("shp_"), "shp_*")
    g = g.groupby(["technology", "mode", "commodity", "level", "unit", "nodes", "in_base"]).agg(
        rows=("rows", "sum"), vmin=("vmin", "min"), vmax=("vmax", "max")).reset_index()
    print(f"-- {p} (2020+2050 rows; sector modes collapsed to shp_*)")
    print(g.to_string(index=False))
    gb = b.groupby(cols + ["nodes"]).size()
    gone = [k for k in gb.index if k not in set(gn.index)]
    gone = sorted({(k[0], "shp_*" if k[1].startswith("shp_") else k[1], k[2] if not k[2].startswith("shp_") or p == "input" else "shp_*", k[3], k[4], k[5]) for k in gone})
    print(f"-- {p}: combinations in BASE that are gone in NEW: {len(gone)}")
    for k in gone:
        print("   ", k)
print("\nplain description of the cargo-linked techs:")
for k, v in DESC.items():
    print(f"  {k:22s} {v}")
# unit check of linked inputs vs main input
inp = new.par("input", filters={"technology": LINK, "year_act": [2020]})
inp = inp[(inp.year_vtg == inp.year_act) & (inp.node_loc != GLB)]
print("\nlinked tech inputs (2020): commodity, level, unit, value range")
print(inp.groupby(["technology", "commodity", "level", "unit"])["value"].agg(["size", "min", "max"]).to_string())
out = new.par("output", filters={"technology": LINK, "year_act": [2020]})
out = out[(out.year_vtg == out.year_act)]
print("linked tech outputs (2020): commodity, level, unit, node_dest")
print(out.groupby(["technology", "commodity", "level", "unit"]).agg(
    n=("value", "size"), dest=("node_dest", short), vmin=("value", "min"), vmax=("value", "max")).to_string())

# ---------------------------------------------------------------- item 7
h("7 (item 7). oil tanker split")
cs = pd.read_csv(DATA / "compiled_shiptype_21032025.csv", index_col=0)
print(cs.to_string())
oil = cs[cs.ship_type.isin(["crude_oil_tankers", "oil_product_tankers"])].set_index("ship_type")["energy_mj"]
print("crude / product share:", (oil / oil.sum()).round(4).to_dict())
a = base.var("ACT", filters={"technology": ["oil_exp", "loil_exp", "foil_exp"], "year_act": [2020]})
print("base 2020 ACT (GWa):", a.groupby("technology")["lvl"].sum().round(2).to_dict())
c = new.par("input", filters={"technology": ["oil_exp", "loil_exp"], "commodity": ["shp_oil"], "year_act": [2020]})
print("NEW shp_oil coefficient:", c.groupby("technology")["value"].first().round(5).to_dict())

mp.close_db()
