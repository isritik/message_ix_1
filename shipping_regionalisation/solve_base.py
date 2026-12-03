"""Solve the base SSP2 v6.6 scenario loaded from the Excel dump."""

import time

import ixmp
import message_ix

MODEL = "MESSAGEix Materials R12"
SCENARIO = "SSP2 v6.6 IIASA"
SOLVE_OPTIONS = {"lpmethod": 4, "scaind": -1}


def main():
    mp = ixmp.Platform("local", jvmargs=["-Xmx24G"])
    scen = message_ix.Scenario(mp, MODEL, SCENARIO)
    print("version", scen.version, "first model year", scen.firstmodelyear,
          "has solution", scen.has_solution())
    if scen.has_solution():
        print("objective", scen.var("OBJ")["lvl"])
        return
    t0 = time.time()
    scen.solve(solve_options=SOLVE_OPTIONS)
    print("solved in", round((time.time() - t0) / 60, 1), "min; objective", scen.var("OBJ")["lvl"])
    mp.close_db()


if __name__ == "__main__":
    main()
