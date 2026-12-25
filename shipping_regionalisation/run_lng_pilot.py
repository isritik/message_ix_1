"""LNG pilot: clone the bilateral baseline, switch LNG to the shipped-trade layout, solve.

Run from the message_ix_1 folder with `conda activate message`.
Fill in the four settings marked TODO from the shipping-rebuild code first.
The base scenario is only read and cloned; it is never changed or deleted.
"""

import ixmp
import message_ix
import pandas as pd
from pathlib import Path

HERE = Path(__file__).resolve().parent  # paths below are relative to this script

from shipped_trade import add_shipped_trade, calibrate_fuel_intensity, shipped_report

MODEL = "MESSAGEix Materials R12"
BASE = "SSP2 v6.6 shipping bilateral SSP2-Baseline"  # TODO: exact name of bilateral baseline v5
BASE_VERSION = 5
NEW = "SSP2 v6.6 shipped LNG"

# TODO: R12 route distances used by the bilateral route techs (exporter, importer, distance_km)
DISTANCES = HERE / "data" / "route_distances.csv"
# Bilateral LNG route techs in v5: LNG_trd_<region>, one per partner region
ROUTE_PREFIX = "LNG_trd_"
YEAR = 2020  # calibration year

# 2020 LNG-carrier fuel (MariTEAM): 65.2% of 20 GWa gas-carrier energy
LNG_CARRIER_FUEL_2020 = 0.652 * 20.0
# Real 2020 LNG trade, 356 Mt x 49.5 GJ/t (IGU 2021). MESSAGE trades less, so
# route shares come from MESSAGE but the total is scaled to the real trade
# before calibrating fuel per Mt-km (same approach as the old shp_LNG link).
LNG_TRADE_2020_GWA = 559.0

mp = ixmp.Platform()
base = message_ix.Scenario(mp, MODEL, BASE, version=BASE_VERSION)
if not DISTANCES.exists():
    raise SystemExit(f"No distances file at {DISTANCES}. It needs columns exporter, importer, distance_km.")
# route_distances.csv: index = ship segment, columns o, d, km
raw = pd.read_csv(DISTANCES, index_col=0)
segments = sorted(raw.index.unique())
lng_seg = [g for g in segments if "lng" in g.lower() or "gas" in g.lower()]
seg = lng_seg[0] if lng_seg else "crude_oil_tankers"
print(f"Distance segments: {segments} -> using {seg!r} for LNG")
distances = (raw.loc[[seg]].rename(columns={"o": "exporter", "d": "importer", "km": "distance_km"})
             .reset_index(drop=True))

# Bilateral LNG flows in YEAR. Exporter and importer are read from the
# route techs' own input/output nodes, not guessed from their names.
route_techs = sorted(t for t in base.set("technology") if t.startswith(ROUTE_PREFIX))
inp = base.par("input", filters={"technology": route_techs, "commodity": ["LNG"]})
out = base.par("output", filters={"technology": route_techs, "commodity": ["LNG"]})
ends = (inp[["node_loc", "technology", "node_origin"]].drop_duplicates()
        .merge(out[["node_loc", "technology", "node_dest"]].drop_duplicates())
        .rename(columns={"node_origin": "exporter", "node_dest": "importer"}))
print("Route ends found from the model:")
print(ends.head(15).to_string(index=False))

act = base.par("historical_activity", filters={"technology": route_techs, "year_act": [YEAR]})
act = act.rename(columns={"value": "lvl"})
if act.empty:  # YEAR is a model year in this scenario
    act = base.var("ACT", filters={"technology": route_techs, "year_act": [YEAR]})
flows = act.groupby(["node_loc", "technology"]).lvl.sum().reset_index().merge(ends)
flows = flows.rename(columns={"lvl": "value"})
flows = flows[flows.exporter != flows.importer]
if flows.empty:
    raise SystemExit(f"No {YEAR} LNG route flows found. Input/output of one route tech:\n"
                     f"{inp.head(3).to_string()}\n{out.head(3).to_string()}")
print(flows.loc[flows.value > 0, ["exporter", "importer", "value"]].to_string(index=False))

missing = flows.merge(distances, how="left", on=["exporter", "importer"])
if "distance_km" not in distances or missing.distance_km.isna().any():
    raise SystemExit("Distances must have columns exporter, importer, distance_km with R12_ names "
                     "for every route above.")
real = flows.assign(value=flows.value * LNG_TRADE_2020_GWA / flows.value.sum())
intensity, mtkm = calibrate_fuel_intensity(distances, real, LNG_CARRIER_FUEL_2020)
print(f"2020 LNG trade: MESSAGE {flows.value.sum():.1f} GWa, scaled to {LNG_TRADE_2020_GWA} GWa = {mtkm:,.0f} Mt-km, "
      f"fuel intensity {intensity:.3e} GWa per Mt-km")

scen = base.clone(MODEL, NEW, "LNG shipped-trade pilot", keep_solution=False)
old = ["LNG_exp", "LNG_trd", "LNG_imp"] + route_techs
add_shipped_trade(scen, "LNG", distances, intensity, fuel="LNG", old_techs=old)
scen.solve()

print("objective:", scen.var("OBJ")["lvl"], "base:", base.var("OBJ")["lvl"])
exp, tank = shipped_report(scen)
exp.to_csv(HERE / "data" / "lng_pilot_routes.csv", index=False)
tank.to_csv(HERE / "data" / "lng_pilot_tankers.csv", index=False)
mp.close_db()
