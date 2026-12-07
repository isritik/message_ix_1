"""Key results of the nine runs (SSP1/2/3 x no policy, 1000f, 600f) -> data/results_9.csv and a printout."""

from pathlib import Path

import ixmp
import message_ix
import pandas as pd

pd.set_option("display.width", 250)
MODEL = "MESSAGEix Materials R12"
Y = [2020, 2030, 2050, 2070, 2100]
EJ = 0.031536
C_TO_CO2 = 44 / 12
FUEL = {"foil_bunker": "fuel oil", "loil_bunker": "light oil", "LNG_bunker": "LNG", "meth_bunker": "methanol",
        "eth_bunker": "ethanol", "LH2_bunker": "hydrogen", "NH3_bunker": "ammonia", "elec_bunker": "electricity"}
TRADE = {"oil_trd": "crude", "loil_trd": "light oil", "foil_trd": "fuel oil", "LNG_trd": "LNG", "coal_trd": "coal"}


def runs():
    for ssp in ["SSP1", "SSP2", "SSP3"]:
        base = f"SSP2 v6.6 shipping bilateral {ssp}-Baseline"
        yield ssp, "no policy", base
        for p in ["1000f", "600f"]:
            yield ssp, p, f"{base} tax{p} fy2025"


def results(s):
    rows = []
    add = lambda var, y, v: rows.append((var, y, float(v)))
    for y in Y:
        pass
    e = s.var("EMISS", filters={"node": ["World"], "emission": ["TCE_CO2"], "year": Y})
    for y, v in e.groupby("year")["lvl"].sum().items():
        add("total CO2 (GtCO2)", y, v * C_TO_CO2 / 1000)
    act = s.var("ACT", filters={"technology": list(FUEL) + ["CO2s_TCE"], "year_act": Y})
    for y, v in act[act.technology == "CO2s_TCE"].groupby("year_act")["lvl"].sum().items():
        add("ship CO2 (MtCO2)", y, v * C_TO_CO2)
    f = act[act.technology.isin(FUEL)]
    for (t, y), v in f.groupby(["technology", "year_act"])["lvl"].sum().items():
        add(f"ship fuel {FUEL[t]} (GWa)", y, v)
    for y, v in f.groupby("year_act")["lvl"].sum().items():
        add("ship fuel total (GWa)", y, v)
    techs = [t for t in s.set("technology") if any(t.startswith(k + "_") and t.split("_")[-1].isupper() for k in TRADE)]
    tr = s.var("ACT", filters={"technology": techs, "year_act": Y})
    tr["fuel"] = tr["technology"].str.rsplit("_", n=1).str[0].map(TRADE)
    for (fu, y), v in tr.groupby(["fuel", "year_act"])["lvl"].sum().items():
        add(f"trade {fu} (EJ)", y, v * EJ)
    return rows


mp = ixmp.Platform("local", jvmargs=["-Xmx16G"])
out, obj = [], {}
for ssp, policy, name in runs():
    s = message_ix.Scenario(mp, MODEL, name)
    if not s.has_solution():
        print("not solved:", name)
        continue
    obj[(ssp, policy)] = s.var("OBJ")["lvl"]
    out += [(ssp, policy, *r) for r in results(s)]
mp.close_db()

df = pd.DataFrame(out, columns=["ssp", "policy", "variable", "year", "value"])
df.to_csv(Path(__file__).parent / "data" / "results_9.csv", index=False)
print("objective:\n", pd.Series(obj).unstack().round(0))
for var in ["total CO2 (GtCO2)", "ship CO2 (MtCO2)", "ship fuel total (GWa)"]:
    print(f"\n{var}:\n", df[df.variable == var].pivot_table(index=["ssp", "policy"], columns="year", values="value").round(1))
for y in [2050, 2100]:
    m = df[df.variable.str.startswith("ship fuel ") & (df.variable != "ship fuel total (GWa)") & (df.year == y)]
    print(f"\nship fuel mix {y} (GWa):\n", m.pivot_table(index=["ssp", "policy"], columns="variable", values="value").round(1))
    t = df[df.variable.str.startswith("trade ") & (df.year == y)]
    print(f"\ntrade {y} (EJ):\n", t.pivot_table(index=["ssp", "policy"], columns="variable", values="value").round(1))
