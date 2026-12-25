"""Read-only: compare the baseline runs with and without the IMO cap against
Diogo Kramel's thesis BAU (Chapter 6, Fig. 6.2b; demand from Fig. D.4).

For each run: ship CO2 (CO2s_TCE x 44/12, MtCO2), ship fuel energy (EJ),
and the fuel mix in 2050 and 2100. Writes logs/compare_thesis_noIMO.csv."""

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
YEARS = [2020, 2030, 2050, 2070, 2090, 2100]
RUNS = [
    ("SSP2 v6.6 IIASA", 1),
    ("SSP2 v6.6 IIASA noIMO", None),
    ("SSP2 v6.6 shipping transition SSP2-Baseline", 4),
    ("SSP2 v6.6 shipping transition SSP2-Baseline noIMO", None),
    ("SSP2 v6.6 shipping bilateral SSP2-Baseline", 5),
    ("SSP2 v6.6 shipping bilateral SSP2-Baseline noIMO", None),
]

# Thesis BAU, read off the figures (about +-5%); demand is before efficiency gains
thesis = pd.DataFrame({"CO2 MtCO2": [650, 670, 650, 660, 690, 700],
                       "fuel EJ": [9.0, 11.2, 13.8, 16.7, None, 18.7]}, index=YEARS)

mp = ixmp.Platform("local", jvmargs=["-Xmx16G"])
cols = {("thesis BAU", c): thesis[c] for c in thesis}
mixes = []
for name, version in RUNS:
    s = message_ix.Scenario(mp, MODEL, name, version=version)
    tag = f"{name.replace('SSP2 v6.6 ', '').replace('shipping ', '')} v{s.version}"
    # fuel used by ships = activity of each bunker technology x its fuel input
    techs = [t for t in s.set("technology") if t.endswith("bunker") and not t.endswith("tobunker")]
    keys = ["node_loc", "technology", "year_vtg", "year_act", "mode", "time"]
    act = s.var("ACT", filters={"technology": techs})
    inp = s.par("input", filters={"technology": techs})[keys + ["value"]]
    f = act.merge(inp, on=keys)
    f["EJ"] = f["lvl"] * f["value"] * GWA_TO_EJ
    f["fuel"] = f["technology"].str.split("_").str[0]
    cols[(tag, "fuel EJ")] = f.groupby("year_act")["EJ"].sum()
    # ship CO2 from the model's main accounting
    co2 = s.var("ACT", filters={"technology": ["CO2s_TCE"]}).groupby("year_act")["lvl"].sum()
    cols[(tag, "CO2 MtCO2")] = co2 * 44 / 12
    mix = f[f["year_act"].isin([2050, 2100])].pivot_table(index="fuel", columns="year_act",
                                                          values="EJ", aggfunc="sum")
    mixes.append(mix.add_prefix(f"{tag} ").round(2))

table = pd.DataFrame(cols).reindex(YEARS).round(1)
print(table.T.to_string())
print("\nFuel mix (EJ):")
print(pd.concat(mixes, axis=1).fillna(0).to_string())
table.to_csv(os.path.join(os.path.dirname(__file__), "logs", "compare_thesis_noIMO.csv"))
mp.close_db()
