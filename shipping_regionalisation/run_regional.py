"""Clone the base, regionalise shipping (stage 1) and solve.

    python run_regional.py [default|cargo] [--no-solve]
"""

import sys
import time
from pathlib import Path

import ixmp
import message_ix
import pandas as pd

from regionalize_shipping import regionalize_shipping

MODEL = "MESSAGEix Materials R12"
BASE = "SSP2 v6.6 IIASA"
VARIANTS = {"default": "SSP2 v6.6 regional shipping"}
SOLVE_OPTIONS = {"lpmethod": 4, "scaind": -1}
SHARES = Path(__file__).parent / "data" / "regional_shipping_shares.csv"


def main(variant="default", solve=True):
    mp = ixmp.Platform("local", jvmargs=["-Xmx24G"])
    base = message_ix.Scenario(mp, MODEL, BASE)
    name = VARIANTS[variant]
    scen = base.clone(MODEL, name, f"Stage 1 regional shipping ({variant}) on {BASE} v{base.version}",
                      keep_solution=False)
    print("cloned to", name, "version", scen.version)
    scen.check_out()
    try:
        regionalize_shipping(scen, pd.read_csv(SHARES), "SSP2", base=base)
    except Exception:
        scen.discard_changes()
        mp.close_db()
        raise
    scen.commit(f"regionalize_shipping ({variant})")
    if solve:
        t0 = time.time()
        scen.solve(solve_options=SOLVE_OPTIONS)
        print("solved in", round((time.time() - t0) / 60, 1), "min; objective", scen.var("OBJ")["lvl"])
    mp.close_db()


if __name__ == "__main__":
    main(next((a for a in sys.argv[1:] if not a.startswith("-")), "default"), "--no-solve" not in sys.argv)
