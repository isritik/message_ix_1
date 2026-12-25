"""Shipping transition + bilateral energy trade, no-policy baseline for one SSP.

    python run_bilateral.py [SSP1|SSP2|SSP3] [--no-solve]

The energy system is always the SSP2 v6.6 base; the SSP sets the shipping
demand (MariTEAM levels and gravity-model regional shares).
"""

import sys
import time
from pathlib import Path

import ixmp
import message_ix
import pandas as pd

from bilateral_trade import bilateralise
from regionalise_shipping_v1 import build

MODEL = "MESSAGEix Materials R12"
BASE = "SSP2 v6.6 IIASA"
SSP = next((a for a in sys.argv[1:] if a.startswith("SSP")), "SSP2")
NAME = f"SSP2 v6.6 shipping bilateral {SSP}-Baseline"
HERE = Path(__file__).parent
MARITEAM = Path(r"C:\Users\ritika\OneDrive - NTNU\Documents\Message model\mariteam_compiled.csv")

mp = ixmp.Platform("local", jvmargs=["-Xmx24G"])
base = message_ix.Scenario(mp, MODEL, BASE)
scen = base.clone(MODEL, NAME, f"Shipping transition + bilateral trade on {BASE} v{base.version}",
                  keep_solution=False)
print("cloned to", NAME, "version", scen.version)

shares = pd.read_csv(HERE / "data" / "gravity_shares.csv")
mariteam = pd.read_csv(MARITEAM, index_col=0)
mariteam = mariteam[mariteam["scenario"] == SSP].drop(columns="scenario").set_index("year")

scen.check_out()
try:
    build(scen, base, shares[shares["ssp"] == SSP], mariteam)
    flow, dist, k = bilateralise(scen, base)
except Exception:
    scen.discard_changes()
    raise
scen.commit("shipping transition + bilateral trade")

out = HERE / "data"
pd.concat({f: f_.stack() for f, f_ in flow.items()}).rename("GWa_2020").to_csv(out / "route_flows_2020.csv")
pd.concat(dist).rename("km").to_csv(out / "route_distances.csv")

if "--no-solve" not in sys.argv:
    t0 = time.time()
    scen.solve(solve_options={"lpmethod": 4, "scaind": -1})
    print("solved in", round((time.time() - t0) / 60, 1), "min; objective", scen.var("OBJ")["lvl"])
mp.close_db()
