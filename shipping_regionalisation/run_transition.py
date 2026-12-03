"""Clone the base, apply the stage 3 shipping transition and solve the SSP2 baseline.

    python run_transition.py [--no-solve]
"""

import sys
import time
from pathlib import Path

import ixmp
import message_ix
import pandas as pd

from transition_shipping import transition_shipping

MODEL = "MESSAGEix Materials R12"
BASE = "SSP2 v6.6 IIASA"
NAME = "SSP2 v6.6 shipping transition SSP2-Baseline"
SOLVE_OPTIONS = {"lpmethod": 4, "scaind": -1}
SHARES = Path(__file__).parent / "data" / "gravity_shares.csv"


def main(solve=True):
    mp = ixmp.Platform("local", jvmargs=["-Xmx24G"])
    base = message_ix.Scenario(mp, MODEL, BASE)
    scen = base.clone(MODEL, NAME, f"Shipping transition (stage 3) on {BASE} v{base.version}", keep_solution=False)
    print("cloned to", NAME, "version", scen.version)
    scen.check_out()
    try:
        transition_shipping(scen, pd.read_csv(SHARES), base)
    except Exception:
        scen.discard_changes()
        mp.close_db()
        raise
    scen.commit("shipping transition")
    scen.set_as_default()
    if solve:
        t0 = time.time()
        scen.solve(solve_options=SOLVE_OPTIONS)
        print("solved in", round((time.time() - t0) / 60, 1), "min; objective", scen.var("OBJ")["lvl"])
    mp.close_db()


if __name__ == "__main__":
    main("--no-solve" not in sys.argv)
