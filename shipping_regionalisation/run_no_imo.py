"""Clone a scenario to a new name, remove the IMO ship-emission cap and solve.

The source scenario is not changed: only the new clone is edited.

    python run_no_imo.py "<source name>" <source version or 'default'> "<new name>"

The IMO cap = all bound_emission rows with type_tec "bunkers"
(15 MtC of CO2_shipping_IMO from the SSP's net-zero year, 2090 for SSP2).
"""

import os

# GAMS and Java on PATH, before ixmp is imported (same settings as run_all.ps1)
ENV = r"C:\Users\ritika\AppData\Local\anaconda3\envs\message"
os.environ["JAVA_HOME"] = ENV + r"\Library\lib\jvm"
os.environ["PATH"] = ";".join([ENV, ENV + r"\Scripts", ENV + r"\Library\bin",
                               os.environ["JAVA_HOME"] + r"\bin", r"C:\GAMS\48", os.environ["PATH"]])

import sys
import time

import ixmp
import message_ix

MODEL = "MESSAGEix Materials R12"

source, version, new_name = sys.argv[1], sys.argv[2], sys.argv[3]
version = None if version == "default" else int(version)

mp = ixmp.Platform("local", jvmargs=["-Xmx24G"])

# 1. Open the source and clone it to the new name (no solution copied)
base = message_ix.Scenario(mp, MODEL, source, version=version)
print("source:", source, "version", base.version)
scen = base.clone(MODEL, new_name, f"{source} v{base.version} without the IMO ship cap", keep_solution=False)
print("cloned to:", new_name, "version", scen.version)

# 2. Remove the IMO cap from the clone
scen.check_out()
cap = scen.par("bound_emission", filters={"type_tec": ["bunkers"]})
print("removing these bound_emission rows:")
print(cap.to_string())
scen.remove_par("bound_emission", cap)
scen.commit("no IMO cap")
print("left on bunkers:", len(scen.par("bound_emission", filters={"type_tec": ["bunkers"]})))

# 3. Solve
t0 = time.time()
scen.solve(solve_options={"lpmethod": 4, "scaind": -1})
print("solved in", round((time.time() - t0) / 60, 1), "min; objective", scen.var("OBJ")["lvl"])
mp.close_db()
