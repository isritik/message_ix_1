"""Carbon-price runs on a solved shipping baseline.

    python run_policy.py SSP2 600f      (or 1000f)

Clones "<baseline> tax<price> fy2025" from the solved baseline with its
solution, moves the first model year to 2025 (so 2020 stays the baseline's
2020 and cannot anticipate the price), adds the economy-wide carbon price
tax_emission_<price>.csv (World, TCE, all technologies, USD/tC) and solves.
"""

import sys
import time
from pathlib import Path

import ixmp
import message_ix
import pandas as pd

MODEL = "MESSAGEix Materials R12"
DATA = Path(r"C:\Users\ritika\OneDrive - NTNU\Documents\Message model")

ssp, price = sys.argv[1], sys.argv[2]
baseline = f"SSP2 v6.6 shipping bilateral {ssp}-Baseline"
name = f"{baseline} tax{price} fy2025"

mp = ixmp.Platform("local", jvmargs=["-Xmx24G"])
base = message_ix.Scenario(mp, MODEL, baseline)
assert base.has_solution(), f"{baseline} v{base.version} is not solved"
scen = base.clone(MODEL, name, f"Carbon price {price} on {baseline} v{base.version}, first model year 2025",
                  keep_solution=True, shift_first_model_year=2025)
print("cloned to", name, "version", scen.version)

tax = pd.read_csv(DATA / f"tax_emission_{price}.csv")
tax = tax.rename(columns={"type_year": "year"})[["node", "type_emission", "type_tec", "year", "lvl"]]
scen.check_out()
scen.add_par("tax_emission", tax.rename(columns={"year": "type_year", "lvl": "value"}).assign(unit="USD/tC"))
scen.commit(f"carbon price {price}")

t0 = time.time()
scen.solve(solve_options={"lpmethod": 4, "scaind": -1})
print("solved in", round((time.time() - t0) / 60, 1), "min; objective", scen.var("OBJ")["lvl"])
mp.close_db()
