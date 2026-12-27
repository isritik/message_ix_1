# Regional shipping in MESSAGEix

Shipping demand comes from the gravity model, is split over the 12 regions, and is put into the
MESSAGEix Materials R12 model. Run steps 1 to 4 in this order; 5 to 10 are extra:

| Step | Notebook | Where | Conda environment | What it does |
|---|---|---|---|---|
| 1 | `1_regional_demand.ipynb` | `gravity_model-main/notebooks` | `gravitymodel` | gravity model to shipping energy per region |
| 2 | `2_demand_to_message.ipynb` | `gravity_model-main/notebooks` | `gravitymodel` | regional shares and world levels, written to `data/` here |
| 3 | `3_build_and_solve.ipynb` | here | `message` | copies the base, adds regional shipping, solves, adds a line to `runs.csv` |
| 4 | `4_compare_runs.ipynb` | here | `message` | tables and figures for a list of runs, in `analysis_<label>/` |
| 5 | `5_fuel_parameters.ipynb` | here | `message` | all costs, emission factors and limits that decide the ship fuel |
| 6 | `6_methanol_test.ipynb` | here | `message` | test: methanol ships pay no onboard CO2 |
| 7 | `7_alcohol_emission_factors.ipynb` | here | `message` | test: the same CO2 rule for ethanol and methanol ships, with references |
| 8 | `8_electric_growth_test.ipynb` | here | `message` | test: electric ships with the same 2.5% growth limit as the other fuels |
| 9 | `9_count_ship_co2_once.ipynb` | here | `message` | proof, fix and test: the CO2 of ship fuel is counted once |
| 10 | `10_extraction_limit_test.ipynb` | here | `message` | test: the decline limit on oil and gas extraction keeps oil and LNG in ships |

Each notebook has its settings in the first code cell. For a new MESSAGE run with the same demand, start at step 3.

**The energy system is SSP2 in every run.** The SSP in notebook 3 only changes the shipping demand.

## Main case and sensitivity case

| Case | World shipping demand | `LEVELS` in notebook 3 | Runs (baseline and 1000f) |
|---|---|---|---|
| **Main** | growth from our gravity model, starting at the MariTEAM 2025 level (298 GWa) | `"gravity_anchored"` (default) | `SSP2 v6.6 shipping v4 anchored LH2 fix A ...` |
| Sensitivity | MariTEAM levels, from Diogo | `"old"` | `SSP2 v6.6 shipping v3 LH2 fix A ...` |

* **Solve to 2110, report to 2100.** 2110 is a buffer year that keeps end-of-horizon effects away from the results. Never show it.
* **Hydrogen limit:** in both cases the 10% limit on hydrogen ships also holds in 2110. Runs without "LH2 fix" in the name do not have this.
* **Electric ships:** new builds use a growth limit of 2.5% per year, like the other fuels (`ELECTRIC_GROWTH` in `regionalise_shipping.py`).
  The runs in the table above still have 7.5%.
* **All regional carbon-price runs without `ship_co2_once=True` in `runs.csv` count ship CO2 twice** (v1, bilateral, v2, v3, v4 and the tests of notebooks 6, 7 and 8).
  Do not use their ship fuel mix. In those runs fuel oil, light oil and LNG ships pay the carbon price twice, and ships on methanol from
  biomass pay although they should pay nothing. Baselines without a carbon price keep the same fuel mix; only their world CO2 is too high,
  by the CO2 of the ships.
* **Fixed** in `regionalise_shipping.py` (`count_ship_co2_once`, setting `SHIP_CO2_ONCE` in notebook 3). Test runs: `SSP2 v6.6 shipping v4 CO2 once A ...`,
  see notebook 9. With the fix, methanol from biomass is chosen instead of ethanol. The main runs have not been replaced yet.
* **About 60% of the oil and LNG in ships in 2100 is a model artefact** in the fixed 1000f run: the base lets extraction fall by only about 5% per year, and its
  option for a faster decline (`soft_activity_lo = -0.05`) works the wrong way round. See notebook 10. The base has not been changed.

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
| `current` | use these results: the two v4 runs with the hydrogen fix. v3 A2 and v3 C (other link options, baseline only) also keep this status, but were made before the fix |
| `sensitivity` | the two v3 runs with the hydrogen fix |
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
