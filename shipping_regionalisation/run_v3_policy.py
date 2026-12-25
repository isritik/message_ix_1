"""Carbon-price (decarbonisation) run on the solved shipping v3 baseline.

    python run_v3_policy.py                  (v3 A, price 1000f)
    python run_v3_policy.py --links A2 --price 600f

Same set-up as run_policy.py, which is not changed:
  1. clone the solved baseline with its solution to "<baseline> tax<price> fy2025"
  2. move the first model year to 2025, so 2020 stays the baseline's 2020
  3. add the economy-wide carbon price tax_emission_<price>.csv
     (node World, type_emission TCE, type_tec all, USD/tC)
  4. solve with the same options (lpmethod 4, scaind -1)
No IMO cap: the v3 baselines were built without it.
Everything printed also goes to logs/<name>.log.
"""

import os

# GAMS and Java on PATH, before ixmp is imported (same settings as run_v3.py)
ENV = r"C:\Users\ritika\AppData\Local\anaconda3\envs\message"
os.environ["JAVA_HOME"] = ENV + r"\Library\lib\jvm"
os.environ["PATH"] = ";".join([ENV, ENV + r"\Scripts", ENV + r"\Library\bin",
                               os.environ["JAVA_HOME"] + r"\bin", r"C:\GAMS\48", os.environ["PATH"]])

import argparse
import sys
import time
from pathlib import Path

import ixmp
import message_ix
import pandas as pd

MODEL = "MESSAGEix Materials R12"
HERE = Path(__file__).parent
DATA = Path(r"C:\Users\ritika\OneDrive - NTNU\Documents\Message model")

# 1. Arguments
parser = argparse.ArgumentParser()
parser.add_argument("--links", default="A", choices=["A", "A2", "C"])
parser.add_argument("--price", default="1000f", choices=["1000f", "600f"])
args = parser.parse_args()
baseline = f"SSP2 v6.6 shipping v3 {args.links} SSP2-Baseline"
name = f"{baseline} tax{args.price} fy2025"


# 2. Print to the screen and to logs/<name>.log
class Tee:
    def __init__(self, *streams):
        self.streams = streams

    def write(self, text):
        for s in self.streams:
            s.write(text)
            s.flush()

    def flush(self):
        for s in self.streams:
            s.flush()


(HERE / "logs").mkdir(exist_ok=True)
sys.stdout = Tee(sys.__stdout__, open(HERE / "logs" / f"{name}.log", "w", encoding="utf-8"))

# 3. Clone the solved baseline (default version) with its solution, first model year 2025
mp = ixmp.Platform("local", jvmargs=["-Xmx24G"])
base = message_ix.Scenario(mp, MODEL, baseline)
assert base.has_solution(), f"{baseline} v{base.version} is not solved"
scen = base.clone(MODEL, name, f"Carbon price {args.price} on {baseline} v{base.version}, first model year 2025",
                  keep_solution=True, shift_first_model_year=2025)
print("cloned", baseline, "v", base.version, "to", name, "version", scen.version)

# 4. The carbon price, exactly as in run_policy.py
tax = pd.read_csv(DATA / f"tax_emission_{args.price}.csv")
tax = tax.rename(columns={"type_year": "year"})[["node", "type_emission", "type_tec", "year", "lvl"]]
tax = tax.rename(columns={"year": "type_year", "lvl": "value"}).assign(unit="USD/tC")
print("carbon price (USD/tC):")
print(tax.pivot_table(index=["node", "type_emission", "type_tec"], columns="type_year", values="value").round(1).to_string())
scen.check_out()
scen.add_par("tax_emission", tax)
scen.commit(f"carbon price {args.price}")

# 5. Solve
t0 = time.time()
scen.solve(solve_options={"lpmethod": 4, "scaind": -1})
print("solved in", round((time.time() - t0) / 60, 1), "min; objective", scen.var("OBJ")["lvl"])
mp.close_db()
