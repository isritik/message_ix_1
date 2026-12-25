# LNG shipped-trade pilot

Plan: https://claude.ai/artifact/RvnhY55BsHaQCDYUnW81zP (tanker capacity at each exporter, one mode, as Ritik chose on 2026-12-17).

## Files
- `shipped_trade.py`: one reusable function, `add_shipped_trade(scen, commodity, distances, fuel_intensity, ...)`, plus `calibrate_fuel_intensity` and `shipped_report`. It adds `LNG_shipped_exp_<j>`, `LNG_shipped_imp`, `LNG_bal` and `LNG_tanker_LNG`. CO2 sits only on the tanker. The old `LNG_exp/trd/imp` and the bilateral LNG route techs are switched off with a zero activity bound, and nothing is deleted.
- `run_lng_pilot.py`: clones bilateral baseline v5 to `SSP2 v6.6 shipped LNG`, calibrates tanker fuel to 13 GWa in 2020, applies the layout, solves, and writes two CSVs. It does not change which version is the default.

## Before running (copy both files into message_ix_1 on shipping-rebuild)
1. In `run_lng_pilot.py`, fill in the four TODOs: the v5 scenario name, the distances CSV, the route tech prefix, and how a route name splits into exporter and importer.
2. Source and destination levels are read from the old `LNG_exp` input and `LNG_imp` output, so the new techs connect at the same points.

## Not yet done (phase 2)
- `bunker_global_LNG` and `LNG_tobunker`: the current bunker workflow keeps working as it is for the pilot.
- Removing the LNG share from the exogenous `shp_LNG` demand. With `LNG_trd` switched off, its `shp_LNG` link goes away, so check the gas-carrier total.
- Share constraints (`lim_exp_*`) that name `LNG_exp`: they may need the new exporter techs added.
- Historical activity for the new techs in 2020 isn't set yet. The model chooses the 2020 routes freely in model years.

Untested: message_ix isn't available where this was written, so the first run may need small fixes.
