"""Clone the base, regionalise shipping with version 3 and solve (SSP2 baseline).

    python run_v3.py --links A --name "SSP2 v6.6 shipping v3 A SSP2-Baseline"
    python run_v3.py --links C --name "SSP2 v6.6 shipping v3 C SSP2-Baseline"
    python run_v3.py --links A2 --name "SSP2 v6.6 shipping v3 A2 SSP2-Baseline"

Options: --fuel-mix <csv> (regional 2015 bunker fuel mix; default: world mix),
         --imo-cap (keep the IMO ship-emission cap; default: removed),
         --no-solve (build and commit only).
Everything printed also goes to logs/<name>.log. The base is not changed.
"""

import os

# GAMS and Java on PATH, before ixmp is imported (same settings as run_all.ps1)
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

from regionalise_shipping_v3 import build

MODEL = "MESSAGEix Materials R12"
BASE = "SSP2 v6.6 IIASA"
SSP = "SSP2"
HERE = Path(__file__).parent
SHARES = HERE / "data" / "gravity_shares2.csv"
MARITEAM = Path(r"C:\Users\ritika\OneDrive - NTNU\Documents\Message model\mariteam_compiled.csv")

# 1. Arguments
parser = argparse.ArgumentParser()
parser.add_argument("--links", choices=["A", "A2", "C"], required=True)
parser.add_argument("--name", required=True)
parser.add_argument("--imo-cap", action="store_true")
parser.add_argument("--no-solve", action="store_true")
parser.add_argument("--fuel-mix", help="optional CSV (node, technology, share) with the regional 2015 bunker fuel mix")
args = parser.parse_args()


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
log = open(HERE / "logs" / f"{args.name}.log", "w", encoding="utf-8")
sys.stdout = Tee(sys.__stdout__, log)
print(f"run_v3: links {args.links}, IMO cap {'on' if args.imo_cap else 'off'}, name '{args.name}'")

# 3. Clone the base (its solution is not copied)
mp = ixmp.Platform("local", jvmargs=["-Xmx24G"])
base = message_ix.Scenario(mp, MODEL, BASE)
scen = base.clone(MODEL, args.name, f"Shipping v3, links {args.links}, on {BASE} v{base.version}",
                  keep_solution=False)
print("cloned to", args.name, "version", scen.version)

# 4. Inputs: gravity shares and MariTEAM levels for the SSP
shares = pd.read_csv(SHARES)
mariteam = pd.read_csv(MARITEAM, index_col=0)
mariteam = mariteam[mariteam["scenario"] == SSP].drop(columns="scenario").set_index("year")

# 5. Build and commit (nothing is kept if the build fails)
scen.check_out()
try:
    fuel_mix = pd.read_csv(args.fuel_mix) if args.fuel_mix else None
    build(scen, base, shares[shares["ssp"] == SSP], mariteam, links=args.links, imo_cap=args.imo_cap,
          fuel_mix=fuel_mix)
except Exception:
    scen.discard_changes()
    raise
scen.commit(f"shipping v3, links {args.links}")

# 6. Solve
if not args.no_solve:
    t0 = time.time()
    scen.solve(solve_options={"lpmethod": 4, "scaind": -1})
    print("solved in", round((time.time() - t0) / 60, 1), "min; objective", scen.var("OBJ")["lvl"])
    scen.set_as_default()  # the newest solved version of this (new) scenario name is the one to analyse
    print("version", scen.version, "set as default")
mp.close_db()
