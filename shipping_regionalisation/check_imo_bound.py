"""Read-only check: do the shipping runs contain an IMO emission bound
(or any other ship decarbonisation constraint)? Nothing is changed."""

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
pd.set_option("display.max_rows", 200)

MODEL = "MESSAGEix Materials R12"
RUNS = [
    ("SSP2 v6.6 IIASA", None),
    ("SSP2 v6.6 shipping transition SSP2-Baseline", 4),
    ("SSP2 v6.6 shipping transition SSP2-Baseline", 1),
    ("SSP2 v6.6 shipping bilateral SSP2-Baseline", None),
]

mp = ixmp.Platform("local", jvmargs=["-Xmx16G"])
lst = mp.scenario_list(default=False, model=MODEL)
print(lst[lst["scenario"].str.contains("shipping|IIASA")][["scenario", "version", "is_default"]].to_string())

for name, version in RUNS:
    print("\n" + "=" * 100)
    try:
        s = message_ix.Scenario(mp, MODEL, name, version=version)
    except Exception as e:
        print(name, version, "-> cannot open:", e)
        continue
    print(name, "version", s.version, "| solved:", s.has_solution())

    be = s.par("bound_emission")
    print(f"\n-- bound_emission: {len(be)} rows")
    print(be.to_string())

    te = s.par("tax_emission")
    print(f"\n-- tax_emission: {len(te)} rows")
    print(te.head(10).to_string())

    cat = s.set("cat_tec")
    print("\n-- cat_tec type_tec == bunkers:", sorted(cat.loc[cat["type_tec"] == "bunkers", "technology"]))
    print("-- set type_tec:", list(s.set("type_tec")))

    ef = s.par("emission_factor", filters={"technology": ["foil_bunker"]})
    if len(ef):
        n, y = ef["node_loc"].iloc[0], ef["year_act"].iloc[0]
        print(f"\n-- emission_factor foil_bunker ({n}, {y}):")
        print(ef[(ef["node_loc"] == n) & (ef["year_act"] == y)].drop_duplicates(["emission"]).to_string())
    else:
        print("\n-- emission_factor foil_bunker: none")

    for par in ["share_commodity_up", "share_commodity_lo"]:
        df = s.par(par)
        df = df[df["shares"].str.contains("fossil|LH2|ship", case=False)]
        print(f"\n-- {par} (fossil/LH2/ship): {len(df)} rows")
        print(df[["node_share", "shares", "year_act", "value"]].head(40).to_string())

    for par in ["relation_upper", "relation_lower"]:
        df = s.par(par)
        df = df[df["relation"].str.contains("shipping|bunker|CO2|IMO", case=False)]
        print(f"\n-- {par} (shipping/bunker/CO2/IMO): {len(df)} rows")
        print(df.head(60).to_string())

    if s.has_solution():
        years = list(range(2020, 2101))
        try:
            ec = s.equ("EMISSION_CONSTRAINT")
            ec = ec[ec["type_tec"] == "bunkers"]
            print(f"\n-- EMISSION_CONSTRAINT bunkers: {len(ec)} rows")
            print(ec.to_string())
        except Exception as e:
            print("EMISSION_CONSTRAINT:", e)
        try:
            em = s.var("EMISS", filters={"node": ["World"], "type_tec": ["bunkers"]})
            em = em[em["year"].isin(years)]
            print("\n-- EMISS World bunkers:")
            print(em.to_string())
        except Exception as e:
            print("EMISS:", e)
        act = s.var("ACT", filters={"technology": ["CO2s_TCE"]})
        act = act[act["year_act"].isin(years)].groupby("year_act")["lvl"].sum()
        print("\n-- ACT CO2s_TCE by year (MtC, MtCO2):")
        print(pd.DataFrame({"MtC": act, "MtCO2": act * 44 / 12}).round(1).to_string())

mp.close_db()
