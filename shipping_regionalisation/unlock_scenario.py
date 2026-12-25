"""Remove a stale lock from a MESSAGEix scenario version (no data is changed).

A scenario stays "locked by user ..." when a Python process that checked it out
(or crashed during solve) ended without releasing it. Run this with no other
Jupyter kernel or script holding the ixmp platform open:

    python unlock_scenario.py            # unlocks version 2 (default below)
    python unlock_scenario.py 2

Environment (same as run_all.ps1) is set at the top so it also works from a plain prompt.
"""

import os
import sys

ENV = r"C:\Users\ritika\AppData\Local\anaconda3\envs\message"
os.environ["JAVA_HOME"] = ENV + r"\Library\lib\jvm"
os.environ["PATH"] = ";".join(
    [r"C:\GAMS\48", ENV, ENV + r"\Scripts", ENV + r"\Library\bin",
     os.environ["JAVA_HOME"] + r"\bin", os.environ["PATH"]]
)

import ixmp  # noqa: E402
import message_ix  # noqa: E402

MODEL = "MESSAGEix Materials R12"
NAME = "SSP2 v6.6 shipping transition SSP2-Baseline"
VERSION = int(sys.argv[1]) if len(sys.argv) > 1 else 2

print("ixmp", ixmp.__version__, "| message_ix", message_ix.__version__)
mp = ixmp.Platform("local", jvmargs=["-Xmx24G"])

# 1. Show the versions of this scenario and which ones are locked
lst = mp.scenario_list(default=False, model=MODEL)
print(lst[lst["scenario"] == NAME][["version", "is_default", "is_locked", "lock_user"]].to_string())

# 2. Find the run id of the locked version (the Java list carries it, the pandas one does not)
run_id = None
for row in mp._backend.jobj.getScenarioList(False, MODEL, NAME):
    if str(row.get("scenario")) == NAME and int(str(row.get("version"))) == VERSION:
        run_id = int(str(row.get("run_id")))
print("version", VERSION, "-> run id", run_id)

# 3. Unlock it (only the lock flag changes)
mp._backend.jobj.unlockRunid(run_id)
mp.close_db()

# 4. Reopen and check it now loads
mp = ixmp.Platform("local", jvmargs=["-Xmx24G"])
scen = message_ix.Scenario(mp, MODEL, NAME, version=VERSION)
print("opened version", VERSION, "| solved:", scen.has_solution(),
      "| OBJ:", scen.var("OBJ")["lvl"] if scen.has_solution() else "-")
mp.close_db()
