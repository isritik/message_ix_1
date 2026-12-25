"""Read-only check (nothing is changed or solved).

A. 2020 MESSAGE trade activities used to calibrate the gas-carrier links, and their units.
B. shp_LNG / shp_chemical input coefficients on those techs, and the exogenous ship demand.
C. Does the LH2 bunker share constraint (share_LH2) bind in the capped runs?

    python check_links_lh2.py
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
pd.set_option("display.max_rows", 400)

MODEL = "MESSAGEix Materials R12"
BASE = ("SSP2 v6.6 IIASA", None)
TRANS = [("SSP2 v6.6 shipping transition SSP2-Baseline", 4),
         ("SSP2 v6.6 shipping transition SSP2-Baseline noIMO", 1)]
SHARE_RUNS = TRANS + [("SSP2 v6.6 shipping bilateral SSP2-Baseline", 5),
                      ("SSP2 v6.6 shipping bilateral SSP2-Baseline noIMO", 1)]
TECS = ["LNG_exp", "LNG_trd", "export_NH3", "trade_NH3", "gas_processing_petro", "export_petro", "eth_exp"]
B_TECS = ["LNG_exp", "export_NH3", "gas_processing_petro", "eth_exp", "export_petro"]

mp = ixmp.Platform("local", jvmargs=["-Xmx24G"])


def open_scen(name, version):
    s = message_ix.Scenario(mp, MODEL, name, version=version)
    print(f"\n{'=' * 100}\n{name}  v{s.version}  solved={s.has_solution()}")
    return s


def act_by_year(s, years):
    act = s.var("ACT", filters={"technology": TECS, "year_act": years})
    if act.empty:
        return pd.DataFrame()
    return act.pivot_table(index="technology", columns="year_act", values="lvl", aggfunc="sum").reindex(TECS)


# ---------------- A ----------------
print("\n######## A. calibration activities ########")
s = open_scen(*BASE)
print("ACT 2020, summed over nodes (all modes, vintages):")
print(act_by_year(s, [2020]).round(3).to_string())
reg = "R12_NAM"
for p in ["input", "output"]:
    d = s.par(p, filters={"technology": TECS, "year_act": [2020]})
    d = d[d["year_vtg"] == d["year_act"]] if "year_vtg" in d else d
    g = (d.groupby(["technology", "mode", "commodity", "level", "unit"])["value"]
         .agg(["count", "min", "max"]).reset_index())
    print(f"\n{p} coefficients 2020 (year_vtg=2020), over all nodes:")
    print(g.to_string(index=False))
for tec in TECS:
    out = s.par("output", filters={"technology": [tec], "year_act": [2020]})
    if not out.empty:
        print(f"{tec}: output unit(s) {sorted(out['unit'].unique())}")
for name, v in TRANS:
    s = open_scen(name, v)
    print("ACT 2030/2050/2100, summed over nodes:")
    print(act_by_year(s, [2030, 2050, 2100]).round(3).to_string())

# ---------------- B ----------------
print("\n######## B. ship-fuel coefficients and exogenous demand ########")
for name, v in TRANS:
    s = open_scen(name, v)
    inp = s.par("input", filters={"technology": B_TECS, "year_act": [2020]})
    inp = inp[inp["commodity"].str.startswith(("shp_LNG", "shp_chemical"))]
    inp = inp[inp["year_vtg"] == inp["year_act"]]
    print("input of shp_LNG*/shp_chemical* on link techs, 2020, year_vtg=2020 (all nodes):")
    print(inp[["node_loc", "technology", "mode", "node_origin", "commodity", "level", "value", "unit"]]
          .sort_values(["technology", "node_loc", "commodity"]).to_string(index=False) if not inp.empty else "  none")
    dem = s.par("demand", filters={"year": [2020, 2050, 2100]})
    dem = dem[dem["commodity"].str.startswith(("shp_LNG", "shp_chemical"))]
    print("exogenous demand, summed over nodes:")
    print(dem.pivot_table(index=["commodity", "level", "unit"], columns="year", values="value",
                          aggfunc="sum").round(4).to_string() if not dem.empty else "  none")

# ---------------- C ----------------
print("\n######## C. LH2 bunker share constraint ########")
YEARS = list(range(2020, 2111, 10))
for name, v in SHARE_RUNS:
    s = open_scen(name, v)
    up = s.par("share_commodity_up", filters={"shares": ["share_LH2"]})
    print("share_commodity_up share_LH2:")
    print(up.pivot_table(index="node_share", columns="year_act", values="value").to_string() if not up.empty else "  none")
    mt = s.set("map_shares_commodity_total", filters={"shares": ["share_LH2"]})
    ms = s.set("map_shares_commodity_share", filters={"shares": ["share_LH2"]})
    for lab, m in [("total", mt), ("share", ms)]:
        print(f"map_shares_commodity_{lab}: {len(m)} rows; type_tec {sorted(m['type_tec'].unique())}; "
              f"modes {sorted(m['mode'].unique())}; commodity {sorted(m['commodity'].unique())}; "
              f"level {sorted(m['level'].unique())}; node_share {sorted(m['node_share'].unique())}")
    if mt.empty or not s.has_solution():
        continue
    cat = s.set("cat_tec")

    def side(m):
        # model formula: sum ACT * output over techs in cat_tec(type_tec), modes, commodity/level of the map
        tecs = cat[cat["type_tec"].isin(m["type_tec"].unique())]["technology"].unique().tolist()
        out = s.par("output", filters={"technology": tecs})
        mm = m[["node_share", "node", "type_tec", "mode", "commodity", "level"]].rename(columns={"node": "node_dest"})
        out = out.merge(mm, on=["node_dest", "mode", "commodity", "level"])
        out = out.merge(cat, on=["type_tec", "technology"])
        act = s.var("ACT", filters={"technology": tecs})
        x = out.merge(act, on=["node_loc", "technology", "year_vtg", "year_act", "mode", "time"])
        x["v"] = x["value"] * x["lvl"]
        return x.groupby("year_act")["v"].sum(), tecs

    tot, ttecs = side(mt)
    sh, stecs = side(ms)
    print(f"total-side techs: {ttecs}\nshare-side techs: {stecs}")
    r = pd.DataFrame({"LH2_share_side": sh, "total_side": tot}).reindex(YEARS).fillna(0)
    r["ratio"] = r["LH2_share_side"] / r["total_side"]
    lim = up.groupby("year_act")["value"].first() if not up.empty else pd.Series(dtype=float)
    r["limit"] = lim.reindex(YEARS)
    try:
        e = s.equ("SHARE_CONSTRAINT_COMMODITY_UP", filters={"shares": ["share_LH2"]})
        ycol = "year_act" if "year_act" in e else "year"
        r = r.join(e.groupby(ycol)[["lvl", "mrg"]].sum().rename(columns={"lvl": "equ_lvl", "mrg": "equ_mrg"}))
    except Exception as ex:
        print("equ not available:", ex)
    mrg = r["equ_mrg"].fillna(0) if "equ_mrg" in r else pd.Series(0.0, index=r.index)
    r["binds"] = ((r["limit"] - r["ratio"]).abs() < 1e-4) | (mrg.abs() > 1e-9)
    print(r.to_string(float_format=lambda x: f"{x:.6g}"))

mp.close_db()
