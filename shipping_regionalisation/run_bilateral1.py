"""Clone the base, regionalise shipping and solve the SSP2 baseline.

    python run_transition.py [scenario name] [--no-solve]
"""

import sys
import time
from pathlib import Path

import ixmp
import message_ix
import pandas as pd

from regionalise_shipping import build

MODEL = "MESSAGEix Materials R12"
BASE = "SSP2 v6.6 IIASA"
NAME = "SSP2 v6.6 shipping transition SSP2-Baseline"
SSP = "SSP2"
HERE = Path(__file__).parent
MARITEAM = Path(r"C:\Users\ritika\OneDrive - NTNU\Documents\Message model\mariteam_compiled.csv")

name = next((a for a in sys.argv[1:] if not a.startswith("--")), NAME)
mp = ixmp.Platform("local", jvmargs=["-Xmx24G"])
base = message_ix.Scenario(mp, MODEL, BASE)
scen = base.clone(MODEL, name, f"Shipping regionalised on {BASE} v{base.version}", keep_solution=False)
print("cloned to", name, "version", scen.version)

shares = pd.read_csv(HERE / "data" / "gravity_shares1.csv")
mariteam = pd.read_csv(MARITEAM, index_col=0)
mariteam = mariteam[mariteam["scenario"] == SSP].drop(columns="scenario").set_index("year")

scen.check_out()
try:
    build(scen, base, shares[shares["ssp"] == SSP], mariteam)
except Exception:
    scen.discard_changes()
    raise
scen.commit("regionalise shipping")

if "--no-solve" not in sys.argv:
    t0 = time.time()
    scen.solve(solve_options={"lpmethod": 4, "scaind": -1})
    print("solved in", round((time.time() - t0) / 60, 1), "min; objective", scen.var("OBJ")["lvl"])
mp.close_db()
