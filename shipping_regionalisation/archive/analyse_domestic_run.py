"""Compare the run with domestic gravity shares against version 1 (same logic as analyse_new_run.ipynb).

    python analyse_domestic_run.py <new version>

Writes tables to analysis_domestic_run/.
"""

import os
import sys

ENV = r"C:\Users\ritika\AppData\Local\anaconda3\envs\message"
os.environ["JAVA_HOME"] = ENV + r"\Library\lib\jvm"
os.environ["PATH"] = ";".join([r"C:\GAMS\48", ENV, ENV + r"\Scripts", ENV + r"\Library\bin",
                               os.environ["JAVA_HOME"] + r"\bin", os.environ["PATH"]])

import ixmp
import message_ix
import pandas as pd

MODEL = "MESSAGEix Materials R12"
NAME = "SSP2 v6.6 shipping transition SSP2-Baseline"
NEW = (NAME, int(sys.argv[1]))
OLD = (NAME, 1)
YEARS = [2020, 2025, 2030, 2035, 2040, 2045, 2050, 2055, 2060, 2070, 2080, 2090, 2100]
REGIONS = ["R12_AFR", "R12_CHN", "R12_EEU", "R12_FSU", "R12_LAM", "R12_MEA",
           "R12_NAM", "R12_PAO", "R12_PAS", "R12_RCPA", "R12_SAS", "R12_WEU"]
GWA_TO_EJ = 0.031536
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "analysis_domestic_run")
os.makedirs(OUT, exist_ok=True)

SEGMENT = {"bulk": "Bulk", "solid": "Bulk", "container": "Container", "general": "General cargo", "roro": "Ro-ro",
           "oil": "Oil tanker", "chemical": "Chemical tanker", "LNG": "Gas carrier"}
BUNKER = {"foil_bunker": "Fuel oil", "loil_bunker": "Light oil", "LNG_bunker": "LNG", "meth_bunker": "Methanol",
          "eth_bunker": "Ethanol", "LH2_bunker": "Hydrogen", "NH3_bunker": "Ammonia", "elec_bunker": "Electricity"}
CARRIER = {"electr": "Electricity", "gas": "Gas", "lightoil": "Oil products", "fueloil": "Oil products",
           "coal": "Coal", "biomass": "Biomass", "d_heat": "Heat", "hydrogen": "Hydrogen", "lh2": "Hydrogen",
           "methanol": "Methanol & ethanol", "ethanol": "Methanol & ethanol"}


def activity(scen, technologies):
    act = scen.var("ACT", filters={"technology": list(technologies), "year_act": YEARS})
    return act.groupby(["node_loc", "technology", "year_vtg", "year_act", "mode"], as_index=False)["lvl"].sum()


def output_times_activity(scen, out):
    keys = ["node_loc", "technology", "year_vtg", "year_act", "mode"]
    out = out.groupby(keys + ["commodity"], as_index=False)["value"].sum()
    merged = activity(scen, out["technology"].unique()).merge(out, on=keys)
    merged["EJ"] = merged["lvl"] * merged["value"] * GWA_TO_EJ
    return merged


def tidy(df):
    return df.groupby(["node_loc", "year_act", "category"], as_index=False)["EJ"].sum() \
             .rename(columns={"node_loc": "node", "year_act": "year"})


def shipping_service(scen):
    commodities = [c for c in scen.set("commodity") if c.startswith("shp_")]
    out = scen.par("output", filters={"commodity": commodities, "year_act": YEARS})
    out = out.drop_duplicates(["node_loc", "technology", "year_vtg", "year_act", "mode", "commodity"])
    m = output_times_activity(scen, out)
    m["category"] = m["commodity"].str.split("_").str[1].map(SEGMENT)
    return tidy(m)


def ship_fuel(scen):
    techs = [t for t in BUNKER if t in set(scen.set("technology"))]
    a = activity(scen, techs)
    a["category"] = a["technology"].map(BUNKER)
    a["EJ"] = a["lvl"] * GWA_TO_EJ
    return tidy(a)


def final_energy(scen):
    out = scen.par("output", filters={"level": ["final"], "year_act": YEARS})
    out = out[out["unit"] == "GWa"]
    m = output_times_activity(scen, out)
    m["category"] = m["commodity"].map(CARRIER).fillna("Other")
    return tidy(m)


mp = ixmp.Platform("local", jvmargs=["-Xmx16G"])
pieces = []
for run, (name, version) in [("new", NEW), ("old", OLD)]:
    scen = message_ix.Scenario(mp, MODEL, name, version=version)
    print(run, name, "v", version, "solved:", scen.has_solution(), "objective:", scen.var("OBJ")["lvl"])
    for variable, function in [("shipping service", shipping_service), ("ship fuel", ship_fuel),
                               ("final energy", final_energy)]:
        pieces.append(function(scen).assign(run=run, variable=variable))
mp.close_db()
results = pd.concat(pieces, ignore_index=True)
results = results[results["node"].isin(REGIONS)]
results.to_csv(f"{OUT}/results.csv", index=False)


def region_table(variable, years=(2030, 2050, 2100)):
    table = results[results["variable"] == variable].pivot_table(index="node", columns=["run", "year"], values="EJ", aggfunc="sum").fillna(0)
    out = pd.DataFrame({f"{r} {y}": table.get((r, y), 0) for y in years for r in ["old", "new"]}).reindex(REGIONS).fillna(0)
    out.index = [r.replace("R12_", "") for r in out.index]
    out.loc["World"] = out.sum()
    return out.round(2)


pd.set_option("display.width", 200)
for variable, file in [("shipping service", "shipping_demand_by_region.csv"), ("ship fuel", "ship_fuel_by_region.csv"),
                       ("final energy", "final_energy_by_region.csv")]:
    t = region_table(variable)
    t.to_csv(f"{OUT}/{file}")
    print(f"\n=== {variable} (EJ), old = v1, new = v{NEW[1]}\n{t.to_string()}")
change = pd.DataFrame({f"{v}, new - old": region_table(v, (2050,)).eval("`new 2050` - `old 2050`")
                       for v in ["shipping service", "ship fuel", "final energy"]}).round(3)
change.to_csv(f"{OUT}/change_2050.csv")
print(f"\n=== change 2050\n{change.to_string()}")
