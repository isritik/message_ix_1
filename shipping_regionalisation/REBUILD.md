# Shipping regionalisation in MESSAGEix R12: rebuild spec

The original code was on a laptop that is no longer accessible and was never pushed.
This file rebuilds the design from the published write-ups (technical report of
2026-10-06, decks of 2026-10-28, 2026-11-09 and 2026-11-13, and the storyline doc
of 2026-11-13). It is the reference for re-implementing the code. Numbers in the
"Validation targets" sections are what the rebuilt code should reproduce.

Base scenario: `MESSAGEix Materials R12` / `SSP2 v6.6 IIASA`, first model year 2020,
local ixmp database. It already contains Diogo's MariTEAM shipping set-up
(`update_shipping_1.py`, class `MariteamShipping`). All new code **transforms** that
set-up on a clone; it never re-runs `MariteamShipping` and never modifies the base.

Original code location: `message_ix/Model Files Diogo/`.

## 0. What has to come from the base folder

These inputs were not stored in any artifact and must be supplied:

| File | Use |
|---|---|
| `update_shipping_1.py` | Original set-up (reference for names, levels, modes) |
| `maritime_setup_data_dev.yaml` | Regional bounds for onboard capture |
| `mariteam_compiled.csv` | Global demand by SSP, sector, year (levels) |
| `final_compiled.csv` | MariTEAM 2020 energy per country pair and ship type (`ship_type, iso3_o, iso3_d, energy_mj`; 26,080 rows, 194 countries) |
| `emission_factors.csv`, `parameters_SSPs.yaml` | Fuel and SSP parameters |
| `tax_emission_1000f.csv`, `tax_emission_600f.csv` | Carbon prices |
| gravity model output (per country pair, segment, year, scenario) | Needed for stage 2/3 (`gravity_regional_shipping.py`) |
| `ssp_basic_drivers_release_3.2.beta_full.xlsx` | Re-download from IIASA if not in folder (62 MB) |

The ixmp database (scenarios and versions) was local to the laptop and is lost unless
a backup exists. Every scenario must be re-solved (8–15 min each with CPLEX,
`lpmethod 4`, `scaind -1`).

## 1. Original model structure (what is being transformed)

Global fuel chain, all on `R12_GLB`:

1. Region produces fuel: `secondary` (fuel oil, light oil), `primary` (LNG, methanol, ethanol), `secondary_material` (ammonia).
2. `*_exp` moves it to the global pool on `R12_GLB`, level `export`.
3. `*_tobunker` on `R12_GLB` turns it into bunker fuel (level `final`).
4. `*_bunker` (one mode per shipping sector) turns fuel into shipping service at level `useful`.
5. Service meets `shp_*` demand on `R12_GLB`.

Demand kinds:

- 16 MariTEAM sectors `shp_{bulk,container,general,roro}_{short,long}_{current,future}`: fixed demand from `mariteam_compiled.csv` (~150 GWa in 2020). Bulk × 0.65 (coal/steel covered elsewhere).
- 3 cargo sectors `shp_oil`, `shp_solid`, `shp_chemical`: no demand from 2020; global trade technologies (`oil_trd`, `coal_trd`, `trade_steel`, …) take shipping as input (~113 GWa in 2020).

Emissions: bunker CO2 summed in relation `CO2_shipping` at `node_rel = R12_GLB`, closed by dummy `CO2s_TCE`. Other pollutants via `*_Emission_bunkers`. Onboard capture `*_occ_bunker` (add-on) books CO2 via `mar_co2_balance` and `marco2_import`. IMO goal = `bound_emission` on type `bunkers` (empty in baseline).

Known bugs inherited from `update_shipping_1.py` (not fixed in stage 1; decide whether to fix now):

- line ~996: zero fuel-introduction bounds use `technology=tec` (leftover loop var, always `LNG_occ_bunker`) instead of `fuel`. Methanol, ethanol, H2, NH3 never blocked early; foil capture not blocked in 2020.
- line ~89: `base if not None else self.scen` always returns `base`.
- Onboard capture: `add_tech()` multiplies node weights by base value (`initial_activity_up = 141` for CHN, 14.1 likely intended); regional `bound_activity_up = 300` is in Mt C/yr on an activity bound.

## 2. Stage 1 (Oct 2026): regional demand and regional bunkering

### 2.1 `regional_demand.py`: regional shares

Only **shares** leave this module; levels stay MariTEAM's global totals (so regional demand sums exactly to the scenario's global demand).

Data decisions:

- D1: shares from `final_compiled.csv`, levels from `mariteam_compiled.csv`. The country-pair file sums to 164 GWa vs 277 GWa (SSP2, 2020). Per-segment ratios: roro 0.84, LNG 0.79, general 0.76, bulk 0.72, chemical 0.57, container 0.56, oil 0.38 (likely ballast/port energy). Uniform rescaling within a segment doesn't change shares, so not done.
- D2: SSP drivers from SSP database 3.2.beta → `data/ssp_gdp_pop_country.csv` (country `GDP|PPP` bn USD2017 and population, SSP1–5). **Drop regional aggregates** ("China (R9)", "China+ (R10)", World) before country mapping, else CHN/IND triple-counted. Check: one row per country × SSP × variable.
- D3: ISO3 → R12 from `message_ix_models` `get_codes("node/R12")`. Drop BLM, GGY, IOT, JEY, MAF (<0.01% energy).

Method:

1. Base-year route matrix: map ship types to model segments (reefer → general; crude + product tankers → oil; drop fishing, cruise, offshore). Countries → R12. Sum energy per (origin R12, destination R12, segment). Keep intra-country routes (17% of energy).
2. Grow each route from 2020 with Kramel et al. (2024) segment gravity coefficients, GDP and population summed to R12 first:

   growth(o,d,t) = (GDP_o,t/GDP_o,2020)^b1 · (GDP_d,t/GDP_d,2020)^b2 · (POP_o,t/POP_o,2020)^b3 · (POP_d,t/POP_d,2020)^b4

   | Segment | b1 GDP o | b2 GDP d | b3 Pop o | b4 Pop d |
   |---|---|---|---|---|
   | bulk | 0.81 | 0.83 | −0.39 | −0.03 |
   | chemical | 1.16 | 0.99 | 0 (n.s.) | −0.14 |
   | container | 1.01 | 1.27 | −0.05 | −0.43 |
   | general (= container) | 1.01 | 1.27 | −0.05 | −0.43 |
   | LNG | 1.02 | 1.22 | −0.25 | −0.42 |
   | oil | 0.94 | 1.27 | −0.55 | 0 (n.s.) |
   | roro | 1.59 | 1.38 | −0.83 | −0.56 |

   Non-significant coefficients = 0. Eq. 4 declining elasticity and fossil adjustment are segment-uniform, so not applied.
3. Attribute route energy to bunkering region: `origin` (default), `destination`, or `split` (½ each).
4. Normalise to shares per segment and year. Years < 2020 use 2020 shares; years > 2100 hold GDP/pop flat.

Outputs: `data/regional_shipping_shares.csv` (region, segment, year, SSP incl. LED), `data/regional_shipping_demand.csv`.

Validation targets, container shares SSP2, origin (%):

| Region | 2020 | 2050 | 2100 |
|---|---|---|---|
| PAS | 21.7 | 23.1 | 14.9 |
| WEU | 15.3 | 9.7 | 4.7 |
| CHN | 13.9 | 13.8 | 4.7 |
| NAM | 11.3 | 6.6 | 2.7 |
| LAM | 10.6 | 10.4 | 9.0 |
| MEA | 10.2 | 12.7 | 14.1 |
| PAO | 7.0 | 3.7 | 1.3 |
| SAS | 4.5 | 9.9 | 14.6 |
| AFR | 3.2 | 7.0 | 32.0 |
| RCPA+FSU+EEU | 2.2 | 3.2 | 2.0 |

Also: origin vs destination shares differ ≤2–3 points per region in 2020; 34% of energy is intra-region.

### 2.2 `regionalize_shipping.py`: `regionalize_shipping(scen, shares, cargo=False)`

Runs on a checked-out clone. One helper per change:

1. `_split_demand`: each of the 16 MariTEAM sectors' demand on `R12_GLB` × region share (segment, year) → region; delete global rows. Check regional sum = base for every year 1990–2110.
2. `_copy_mode_pars`: for every bunker technology, copy all mode-indexed pars (`input`, `output`, `emission_factor`, `relation_activity`, `addon_conversion`, `addon_up`, `bound_activity_*`) from `R12_GLB` to each region for the sector modes, then delete from `R12_GLB`. Change `node_loc`, `node`, `node_origin`, `node_dest` to the region; **keep `node_rel = R12_GLB`**. Bunker input level `final` → new level `bunker`. Skip techs that already have regional rows (capture techs have regional bounds from `maritime_setup_data_dev.yaml`).
3. `_copy_tech_pars`: non-mode pars (costs, lifetimes, capacity factors, growth/initial limits) copied to all regions; keep `R12_GLB` rows for sectors still there. Absolute GWa limits (`initial_activity_*`, `bound_activity_*`) scaled by region's share of total demand; % growth rates copied as is.
4. `_split_historical_activity`: 2015 bunker `historical_activity` (e.g. 211 GWa fuel-oil bunkering) split between `R12_GLB` (keeps cargo share) and regions (MariTEAM share × weight). Without this, `growth_activity_lo` on `R12_GLB` pins global bunkering.
5. `_add_regional_tobunker`: per region `*_tobunker` with `R12_GLB` coefficients (incl. ammonia 1.68), input from the regional level holding domestic output + imports. LNG gets two modes: M1 imported LNG at `secondary` (`LNG_imp`), M2 domestic at `primary`. Skip source levels that don't exist in a region (e.g. CHN has no LNG primary).
6. Add `(commodity, "bunker")` to `balance_equality` for all seven fuels. (Without it the bunker level became a free sink for surplus refinery fuel oil: PAO `foil_tobunker` 76 GWa vs 14 used.)
7. `_move_shares_to_world`, `_move_bound_emission_to_world`: `share_fossil_foil`, `share_fossil_LNG`, `share_LH2` and IMO `bound_emission` move from `R12_GLB` to `World` (one map row per region). `R12_GLB` is a sibling, not parent, in `map_spatial_hierarchy`. Emission relations need no change (relation_activity sums over node_loc for a given node_rel).

### 2.3 Cargo variant (`cargo=True`)

Move each cargo sector input from the global trade tech to the regional exporter. Coefficient = trade tech shipping input ÷ its commodity input (per year), identical for all exporters → global total unchanged:

| Trade tech | Exporter | Sector | Coef. (stage 1) |
|---|---|---|---|
| oil_trd | oil_exp | shp_oil | 0.0382 |
| loil_trd | loil_exp | shp_oil | 0.0221 |
| coal_trd | coal_exp | shp_solid | 0.0179 |
| trade_steel | export_steel | shp_solid | 0.0539 (steel input 1.01) |
| biomass_trd | biomass_exp | shp_solid | 0.905 (input 1.0101) → **0.0265 in stage 3** |
| eth_trd | eth_exp | shp_chemical | 3.14 |
| trade_NH3 | export_NH3 | shp_chemical | 0.470 |
| trade_petro | export_petro | shp_chemical | 0.225 |
| LNG_trd | LNG_exp | shp_LNG | stage 2+ only (`link_lng`) |

Cargo sectors then become regional like the 16 others; 2015 export volumes give shares for history and limits.

D6: with `cargo=True`, history/start-up weights = region's share of **all** shipping energy in the last historical year (not just MariTEAM sectors). Otherwise FSU oil/coal exports collapse to 0 (2020 bunkering capped ~1.05 × 2015).

### 2.4 Runners

- `run_regional.py` (+ `run_regional.ipynb`): clone base → shares → variant (default/cargo) → optional solve.
- `run_policy.py`: clone each no-policy scenario, add `tax_emission` (type_emission TCE, type_tec all, node World, USD/tC, from 2025). No IMO cap.

Carbon price path: 1000f 130/346/918/3,967 and 600f 244/647/1,717/7,422 USD/tC for 2030/2050/2070/2100.

### 2.5 Validation targets (stage 1)

Scenario names: `SSP2 v6.6 regional shipping[ cargo][ tax1000f| tax600f]`.

Shipping CO2 2100 (MtCO2): base 614/165/225; regional 699/98/177; cargo 709/35/28 (no policy / 1000f / 600f).

Objective: base 4,315,788 / 5,816,367 / 6,383,527; regional 4,315,298 / 5,844,791 / 6,431,185; cargo 4,316,745 / 5,853,097 / 6,443,780.

No-policy fuel mix 2100 (GWa, foil/LNG/loil/other): base 23.7/316.0/0/0; regional 137.6/188.2/10.2/4.9; cargo 164.6/169.3/3.2/1.4. Total bunker 339–341 GWa.

Cargo 2020 checks: FSU oil exports 355 GWa, coal 172; cargo shipping energy 108 GWa (base 113); cost within 0.02% of base.

## 3. Stage 2 (late Oct 2026): gravity demand, electric ships, cargo calibration

Scenario: `SSP2 v6.6 gravity cargo electric SSP2-Baseline` (+ `tax1000f`). Runner: `run_gravity_cargo_electric.py` with steps `factors → build → solve → policy`.

### 3.1 `gravity_regional_shipping.py`

Uses gravity-model output (Kramel et al. 2024; CEPII 1995–2022 trade, 12 scenarios: SSP baselines, LED, SSP–RCP) directly instead of growing 2020 routes.

- Countries → R12; route energy booked on exporting (origin) region.
- 9 gravity segments → 7 model segments (crude + product = oil; general + reefer = general; gas tankers = LNG).
- Haul: short < 1,000 km route distance, long ≥ 1,000 km (~8% of fixed demand is short).
- Fleet: existing (`current`) vs new (`future`) ships kept apart.
- World totals per segment = gravity model.
- `link_lng`: LNG carriers linked to LNG trade → creates `shp_LNG` (LNG_trd → LNG_exp).

SSP2 fixed demand (GWa; 2020/2050/2100): container 74/116/225; bulk (65% part) 39/52/78; general 16/27/49; roro 16/23/52.

### 3.2 `electric_shipping.py` (`ELECTRIC_PARAMS`)

Per region:

- `elec_tobunker`: input `electr`/`final` 1.0 → output `electr`/`bunker` 0.9 (bunker level in `balance_equality`). Running cost 87.6 USD/kWa (≈10 USD/MWh); no capacity.
- `elec_bunker`: 0.5 bunker electricity → 1 unit shipping (engine 45%, electric 90%). Only short-haul `future` sectors of bulk, container, general, roro; from 2025.
- Net: 0.62 secondary electricity per unit demand (0.5/0.9 × 1.11 via `elec_t_d`).
- Battery: 24 h sailing, 80% DoD → ~15 kWh/kW. Pack cost 400/250/125/100 USD/kWh in 2025/2030/2050/2060, flat after. Investment = battery + 400 USD/kW drivetrain (≈6,400 in 2025, 2,275 in 2050, ≈1,900 from 2060). Fixed cost 2%/yr; life 15 yr; capacity factor 0.6.
- Diffusion: 0.2 GWa start-up per region, +7.5%/yr.
- Zero ship CO2; counted in maritime fuel totals of share constraints and in `bunkers`.
- Costs loosely from Kersey, Popovich & Phadke (2022) Nature Energy 7:664–674, marine premium.

Validation (tax1000f, GWa elec_bunker): 2050 1.0, 2060 5.3, 2070 24.6, 2080 19.4, 2090 12.8, 2100 10.1, 2110 35.9; baseline 0. 2070: WEU 13.1, PAS 3.4, AFR 2.6, LAM 2.4, MEA 1.8.

### 3.3 `cargo_calibration.py` (option A, later **removed** in stage 3)

1. Calibration run with uniform exporter coefficient. 2. Factor = gravity target ÷ model cargo energy per region/sector/year. 3. Rebuild with factors on exporter inputs. 4. Policy runs reuse factors. Safeguards: regions <1% → world factor; within 5× world; smoothed over 3 periods; rescale to world total; clip 0.5–2. Targets: oil tankers → shp_oil, chemical → shp_chemical, 35% bulk → shp_solid, gas → shp_LNG. Output `data/cargo_factors_<SSP>.csv`. Outcome: misses LNG/solids badly; only 10–30% in right region; distorted LNG trade (2100 LNG 155 vs 308 base). Dropped in stage 3.

## 4. Stage 3 (Nov 2026): "transition-fixes", one rule for every ship type

Git branch `transition-fixes`, tag `step-2026-11-12-gas-carriers-one-rule` (each step was tagged). Scenario: `SSP2 v6.6 shipping transition SSP2-Baseline` (solved 2026-11-12), plus carbon-price variant (2020 fixed to baseline, first model year 2025) and SSP1/SSP3 no-price demand.

Seven changes:

1. **2020 anchor**: totals from MariTEAM compiled (276.7 GWa; IEA-like; base model 263.6). Country-pair file (162 GWa) only for shares. Gravity shares from all pairs incl. domestic (17%).
2. **Accounting**: cargo shipping at exporter (return trip in coefficient). Regional calibration factors removed.
3. **One rule**: per ship type and region, demand = linked part (physical coefficient × MESSAGE trade or production, never tuned) + exogenous rest (2020 remainder, grown and split with gravity model). Linked + exogenous = MariTEAM total in 2020.
4. **Gas carriers** split (2020 GWa, share, GJ ship fuel/t): LNG 13.04 (65.2%, 1.15), LPG 4.90 (24.5%, 1.41), ammonia 1.17 (5.9%, 1.94), petrochemical gases 0.62 (3.1%), ethane 0.27 (1.3%); total 20.0. LNG share from ship size ≥100,000 m³ (IMO 4th GHG Study Table 35).
   Links: LNG → `LNG_trd`, 0.0233 GWa/GWa (= 13.0 / 559 real 2020 LNG trade; 8.63 GWa in 2020); ammonia → `export_NH3`, 0.0615 GWa/Mt (0.58 GWa); LPG + ethane → `gas_processing_petro`, per unit of 2020 activity (5.15 GWa); exogenous rest 5.60 GWa.
5. **Ammonia** moved from chemical tankers to gas carriers.
6. **Biomass**: 0.905 → 0.0265 GWa/GWa (coal 0.0177 × 24/16 MJ/kg).
7. **Chemical tankers**: only ethanol + petrochemical exports linked (~1.0 GWa, at ~0.75 GJ/t, oil-product rate); 95.5% of ~22 GWa exogenous.

Oil tankers: crude 84% → `oil_exp` 0.0418 GWa/GWa; product 16% → `loil_exp` 0.0175. Coefficient = 65.6 × share ÷ MESSAGE 2020 exports.

Validation (SSP2 baseline): optimal; objective 4,316,490; 2020 shipping 276.0 (target 276.9); oil tankers 64.7 (65.6); gas carriers 14.2 linked + 5.6 exo; biomass exports 2020 17.6 (base 11.3); LNG trade 2100 295 GWa; NH3 exports 2050 24.5 Mt; ethanol exports 2030 23.2; biomass exports 2050 129; linked/exogenous 98/178 (2020), 106/276 (2050), 79/513 (2100).

Carbon-price validation: world CO2 58.7 → 27.4 Gt (2050), −11.6 Gt (2100); ship fuel 2100 LNG 41, ethanol 341, LH2 127, NH3 47 (total 573); ship CO2 1.2 → 0.1 Gt in 2100; biomass trade 1,063 GWa in 2100.

## 5. Open issues at time of loss

- Biomass trade held only by 10% growth limit and 11 $/kWa cost; no freight beyond fuel, no pellet cost; no 2020 bound.
- Methanol charged as fossil (0.55 tC/kWa) even from biomass; ethanol 0 → fix methanol CO2 charge.
- 2.5%/yr growth limit decides ship-fuel mix.
- World pool ignores distance; 87% of shipping exogenous in 2100.
- LPG proxy (gas processing ×4.5 by 2050).
- Oil 84/16 crude/product split doubtful (IMO suggests 29–42% products).
- Electric ships: zero CO2 under IMO cap (needs well-to-wake), small eligible demand, no shore power, no port infra, annual time slice.
- Next: compare SSP1 vs SSP3; distance-based intensity; bilateral routes for oil/LNG; domestic/short-sea data.

## 6. Rebuild order

1. Restore base folder into `message_ix/Model Files Diogo/` (or `shipping_regionalisation/`).
2. `regional_demand.py` → check shares against §2.1 table (no solver needed).
3. `regionalize_shipping.py` (default, then cargo) → build-time checks (demand sums, balance).
4. Solve; compare §2.5.
5. `run_policy.py`.
6. Stage 2 modules (`gravity_regional_shipping.py`, `electric_shipping.py`); skip calibration.
7. Stage 3 one-rule changes; compare §4.
