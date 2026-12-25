"""Read-only: shipping fuel energy (EJ) and CO2 (MtCO2) per year in the baseline
runs, to compare with Diogo Kramel's thesis (Chapter 6 BAU, Fig. 6.2b and Fig. D.4).
Nothing in the database is changed."""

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

GWA_TO_EJ = 0.031536
MODEL = "MESSAGEix Materials R12"
RUNS = [("SSP2 v6.6 IIASA", None),
        ("SSP2 v6.6 shipping transition SSP2-Baseline", 4),
        ("SSP2 v6.6 shipping bilateral SSP2-Baseline", None)]
YEARS = [2020, 2025, 2030, 2040, 2050, 2060, 2070, 2080, 2090, 2100]

mp = ixmp.Platform("local", jvmargs=["-Xmx16G"])
out = {}
for name, version in RUNS:
    s = message_ix.Scenario(mp, MODEL, name, version=version)
    techs = [t for t in s.set("technology") if t.endswith("bunker") and not t.endswith("tobunker")]
    act = s.var("ACT", filters={"technology": techs})
    inp = s.par("input", filters={"technology": techs})
    keys = ["node_loc", "technology", "year_vtg", "year_act", "mode", "time"]
    fuel = act.merge(inp[keys + ["value"]], on=keys)
    fuel = (fuel["lvl"] * fuel["value"]).groupby(fuel["year_act"]).sum() * GWA_TO_EJ
    # fuel by type (first part of technology name) for 2050
    co2 = s.var("ACT", filters={"technology": ["CO2s_TCE"]}).groupby("year_act")["lvl"].sum() * 44 / 12
    imo = s.var("EMISS", filters={"node": ["World"], "type_tec": ["bunkers"],
                                  "emission": ["CO2_shipping_IMO"]}).set_index("year")["lvl"] * 44 / 12
    tag = f"{name.replace('SSP2 v6.6 ', '')} v{s.version}"
    out[(tag, "fuel EJ")] = fuel
    out[(tag, "CO2 MtCO2")] = co2
    out[(tag, "IMO-metric MtCO2")] = imo
    mix = (act.merge(inp[keys + ["value"]], on=keys)
           .assign(e=lambda d: d["lvl"] * d["value"] * GWA_TO_EJ, fuel=lambda d: d["technology"].str.split("_").str[0])
           .query("year_act in [2050, 2100]").pivot_table(index="fuel", columns="year_act", values="e", aggfunc="sum"))
    print(f"\n{tag}: fuel mix EJ\n", mix.round(2).to_string())

df = pd.DataFrame(out).reindex(YEARS).round(1)
print("\n", df.T.to_string())
df.to_csv(os.path.join(os.path.dirname(__file__), "logs", "compare_thesis.csv"))
mp.close_db()
