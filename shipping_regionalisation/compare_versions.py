"""Compare two versions of a scenario: objective, total CO2, ship CO2, trade-proxy CO2.

    python compare_versions.py "<scenario>" <old version> <new version>
"""

import sys

import ixmp
import message_ix
import pandas as pd

MODEL = "MESSAGEix Materials R12"
Y = [2020, 2030, 2050, 2100]
C_TO_CO2 = 44 / 12


def co2(s):
    """MtCO2 per year: total (EMISS TCE_CO2 on World), ship fuel (CO2s_TCE) and trade proxy (CO2t_TCE)."""
    e = s.var("EMISS", filters={"node": ["World"], "emission": ["TCE_CO2"], "year": Y})
    total = e.groupby("year")["lvl"].sum() * C_TO_CO2
    act = s.var("ACT", filters={"technology": ["CO2s_TCE", "CO2t_TCE"], "year_act": Y})
    a = act.groupby(["technology", "year_act"])["lvl"].sum().unstack(0).fillna(0) * C_TO_CO2
    return pd.DataFrame({"total": total, "ships": a.get("CO2s_TCE"), "trade proxy": a.get("CO2t_TCE")}).fillna(0)


name, old, new = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
mp = ixmp.Platform("local", jvmargs=["-Xmx16G"])
res = {}
for v in (old, new):
    s = message_ix.Scenario(mp, MODEL, name, version=v)
    res[v] = (s.var("OBJ")["lvl"], co2(s))
mp.close_db()
o, n = res[old], res[new]
print(f"objective: v{old} {o[0]:,.0f}  v{new} {n[0]:,.0f}  diff {n[0] - o[0]:+,.0f}")
t = pd.concat({f"v{old}": o[1], f"v{new}": n[1], "diff": n[1] - o[1]}, axis=1).round(0)
print("\nCO2 (MtCO2):\n", t.to_string())
