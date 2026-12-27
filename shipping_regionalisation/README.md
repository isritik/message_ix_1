# Regional shipping in MESSAGEix

Shipping demand comes from the gravity model, is split over the 12 regions, and is put into the
MESSAGEix Materials R12 model. Run steps 1 to 4 in this order; 5 to 10 are extra:

| Step | Notebook | Where | Conda environment | What it does |
|---|---|---|---|---|
| 1 | `1_regional_demand.ipynb` | `gravity_model-main/notebooks` | `gravitymodel` | gravity model to shipping energy per region |
| 2 | `2_demand_to_message.ipynb` | `gravity_model-main/notebooks` | `gravitymodel` | regional shares and world levels, written to `data/` here |
| 3 | `3_build_and_solve.ipynb` | here | `message` | copies the base, adds regional shipping, solves, adds a line to `runs.csv` |
| 4 | `4_compare_runs.ipynb` | here | `message` | tables and figures for a list of runs, in `analysis_<label>/` |
| 5 | `5_fuel_parameters.ipynb` | here | `message` | all costs, emission factors and limits that decide the ship fuel, in `analysis_fuel_parameters_co2_once/` (older runs: `analysis_fuel_parameters/`) |
| 6 | `6_methanol_test.ipynb` | here | `message` | test: methanol ships pay no onboard CO2 |
| 7 | `7_alcohol_emission_factors.ipynb` | here | `message` | test: the same CO2 rule for ethanol and methanol ships, with references |
| 8 | `8_electric_growth_test.ipynb` | here | `message` | test: electric ships with the same 2.5% growth limit as the other fuels |
| 9 | `9_count_ship_co2_once.ipynb` | here | `message` | proof, fix and test: the CO2 of ship fuel is counted once |
| 10 | `10_extraction_limit_test.ipynb` | here | `message` | test: the decline limit on oil and gas extraction keeps oil and LNG in ships |

Each notebook has its settings in the first code cell. For a new MESSAGE run with the same demand, start at step 3.

**The energy system is SSP2 in every run.** The SSP in notebook 3 only changes the shipping demand.

## Main case and sensitivity cases

| Case | What is different | Setting in notebook 3 | Runs |
|---|---|---|---|
| **Main** | growth from our gravity model, starting at the MariTEAM 2025 level (298 GWa) | the defaults, `LEVELS = "gravity_anchored"` | `SSP2 v6.6 shipping v4 CO2 once A ...` (baseline and 1000f) |
| Sensitivity (demand) | MariTEAM levels, from Diogo | `LEVELS = "old"` | `SSP2 v6.6 shipping v3 CO2 once A ...` (baseline and 1000f) |
| Sensitivity (sign) | oil and gas extraction may fall faster, at the extra cost that is in the base | made in notebook 10 | `SSP2 v6.6 shipping v4 CO2 once soft extraction limit A ...` (1000f only) |

* **Oil and LNG in ships after 2070 are provisional** in the 1000f runs. The base lets oil and gas extraction fall by only about 5% per year, and its option
  for a faster decline (`soft_activity_lo = -0.05`) works the wrong way round. This explains about 60% of the oil and LNG in ships in 2100 in the main run.
  Until Diogo or IIASA confirms the sign, the main run keeps the base as it is and the corrected sign is a sensitivity. See notebook 10.
* **Solve to 2110, report to 2100.** 2110 is a buffer year that keeps end-of-horizon effects away from the results. Never show it.
* **Hydrogen limit:** the 10% limit on hydrogen ships also holds in 2110 (`H2_LIMIT_2110`).
* **Electric ships:** growth limit of 2.5% per year, like the other fuels (`ELECTRIC_GROWTH`). Older runs have 7.5%.
* **Ship CO2 is counted once** (`SHIP_CO2_ONCE`, `count_ship_co2_once` in `regionalise_shipping.py`, proof in notebook 9). With this,
  methanol from biomass is chosen instead of ethanol.
* **All regional carbon-price runs without `ship_co2_once=True` in `runs.csv` count ship CO2 twice.** Do not use their ship fuel mix: fuel oil, light oil and
  LNG ships pay the carbon price twice, and ships on methanol from biomass pay although they should pay nothing. Baselines without a
  carbon price keep the same fuel mix; only their world CO2 is too high, by the CO2 of the ships.

## Files

| File | What it is |
|---|---|
| `config.py` | folders, model names, regions, GAMS and Java path |
| `regionalise_shipping.py` | the steps that put shipping on the regions (used by notebook 3) |
| `data/gravity_shares_domestic.csv` | regional shares, from notebook 2 (same numbers as `gravity_shares2.csv`, used for v3) |
| `data/mariteam_levels_gravity.csv` | world levels from the gravity model, used with `LEVELS = "gravity"` |
| `data/mariteam_levels_gravity_anchored.csv` | the same growth, but starting at the MariTEAM 2025 level, used with `LEVELS = "gravity_anchored"` |
| `runs.csv` | the run register |
| `archive/` | older scripts and notebooks; see the README there |

The MariTEAM levels of the sensitivity case are in `Message model/mariteam_compiled.csv`.

## Run register

`runs.csv` has one line per scenario version: scenario, version, date, inputs, options, objective, status.

| Status | Meaning |
|---|---|
| `base` | the scenario every baseline starts from |
| `current` | the main case: use these results |
| `sensitivity (demand)` | the main case with Diogo's shipping levels |
| `sensitivity (sign)` | the main 1000f run with the corrected sign of the faster-decline option |
| `superseded: ship CO2 counted twice` | older regional carbon-price runs, also older tests: do not use their ship fuel mix |
| `superseded: fuel mix valid; world CO2 too high` | the last baselines before the CO2 fix |
| `superseded` | older runs, kept in the database |
| `test` | made to check the code, not for results |
| `not solved` | built only |

## On hold

Kept as they were, and not part of the four steps:

* bilateral trade: `bilateral_trade.py`, `run_bilateral.py` (uses the version 1 build, `regionalise_shipping_v1.py`),
  `baci_energy.py`, `gravity_shares.py`
* LNG shipped-trade pilot: `shipped_trade.py`, `run_lng_pilot.py` (see `README_lng_pilot.md`)
* `unlock_scenario.py`: unlocks a scenario after a crashed run

## Going back

The tag `v3-dec-2026` has the code as it was for the v3 runs, before the clean-up: `git checkout v3-dec-2026`,
and back with `git checkout shipping-rebuild`.
