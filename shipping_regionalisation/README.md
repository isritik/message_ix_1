# Regional shipping in MESSAGEix

Shipping demand comes from the gravity model, is split over the 12 regions, and is put into the
MESSAGEix Materials R12 model. Four notebooks, run in this order:

| Step | Notebook | Where | Conda environment | What it does |
|---|---|---|---|---|
| 1 | `1_regional_demand.ipynb` | `gravity_model-main/notebooks` | `gravitymodel` | gravity model to shipping energy per region |
| 2 | `2_demand_to_message.ipynb` | `gravity_model-main/notebooks` | `gravitymodel` | regional shares and world levels, written to `data/` here |
| 3 | `3_build_and_solve.ipynb` | here | `message` | copies the base, adds regional shipping, solves, adds a line to `runs.csv` |
| 4 | `4_compare_runs.ipynb` | here | `message` | tables and figures for a list of runs, in `analysis_<label>/` |

Each notebook has its settings in the first code cell. For a new MESSAGE run with the same demand, start at step 3.

**The energy system is SSP2 in every run.** The SSP in notebook 3 only changes the shipping demand.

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

The default world levels are the old MariTEAM ones, `Message model/mariteam_compiled.csv`.

## Run register

`runs.csv` has one line per scenario version: scenario, version, date, inputs, options, objective, status.

| Status | Meaning |
|---|---|
| `base` | the scenario every baseline starts from |
| `current` | use these results: the four v3 runs |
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
