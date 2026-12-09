# Data dictionary

Every file under `data/`, field by field. Who writes each file and when is in [ARCHITECTURE.md](ARCHITECTURE.md);
how the derived values are calculated is in [METHODS.md](METHODS.md).

## Conventions (all files)

- **Units:** energy in **MWh per hour** (equal to the average MW of that hour); day totals in MWh; prices in
  **€/MWh**. GWh appear only in page text.
- **Hours:** `hr` = 1…N in **Greek local time**, numbered by the hour's end (`hr` 1 = 00:00–01:00). N is 24, or 23 /
  25 on clock-change days (last Sunday of March / October). Price files are the exception: they follow the market day
  (section 6).
- **Dates:** `YYYY-MM-DD` in file names and `date` fields.
- **`null` = no value** (not published, not yet available, or rejected as implausible). **`0` = a real zero.** A
  missing value is never written as 0, and no file contains `NaN` (D64).
- **Signs:** flows, charging and pumping are stored as **positive** amounts with the direction in the field name
  (`imports` / `exports`, `dis` / `chg`). Signed fields say so below (`uce`, `residual`, `crete_*`).
- Every file has `schema` (currently 1) and an `updated` / `generated` / `fetched` timestamp with offset.

---

## 1. `data/live/YYYY-MM-DD.json` — the live day (writer: `scraper.py` via `contract.py`)

Hourly balance of the mainland system from ADMIE's live data; rewritten every hour for yesterday and today.

**Top level**

| Field | Meaning |
|---|---|
| `date`, `updated` | day; last time the file was written |
| `source` | the day's actual sources with hour counts, e.g. `www.admie.gr (…): 24 h; per-country flows: iptoanalytics; day-ahead price: ENTSO-E A44` (D71); the source of each hour is `hours[].source` |
| `totals` | day totals (below) |
| `hours[]` | one entry per hour (below) |

**`hours[]`**

| Field | Meaning |
|---|---|
| `hr` | hour (see conventions) |
| `has_data` | `false` for hours not published yet; all other fields are then `null` |
| `source` | where the hour came from: `admie.gr` (primary) or `iptoanalytics` (fallback) (D50) |
| `fetched` | time of the fetch that produced this hour |
| `gen.lignite`, `gen.gas`, `gen.hydro` | generation by type (hydro = large hydro incl. pumped-storage generation) |
| `gen.res` | ADMIE's live RES, **including cogeneration (CHP)** and an estimate of unmetered distribution generation |
| `gen.res_system`, `gen.res_network` | the same RES split into transmission (system) and distribution (network); `null` when ADMIE gives no split (D55) |
| `gen.total` | lignite + gas + hydro + res |
| `imports`, `exports` | ADMIE's total imports and exports (positive) |
| `flows.<CC>.imp` / `.exp` | per country (AL, BG, IT, MK, TR), from iptoanalytics `scadainterflows` (D61); `null` when unavailable |
| `flows_match` | `true` when the per-country flows add up to `imports` / `exports`; `null` without flows |
| `flows_source` | where the per-country flows came from |
| `storage.dis`, `storage.chg` | battery discharge / charge (positive) |
| `pumping` | pumped-storage pumping (positive) |
| `demand` | ADMIE's total load; if missing, the balance below |
| `balance_ok` | `true` when gen.total + imports − exports + dis − chg − pumping equals `demand` within 1 MWh |
| `crete_flow` | flow to Crete when the live source gives it, else `null` (the X-Ray has it, section 2) |
| `dam_price` | day-ahead price shown on the page: ENTSO-E (mean of the hour's four quarter-hours), else ADMIE's (D68) |
| `dam_price_src` | `entsoe` or `admie` |
| `dam_price_admie` | ADMIE's own hourly price (whole euros), kept for the cross-check |
| `isp_surplus` | ISP2 scheduled energy surplus for the hour (MWh), `null` when no ISP2 file (D59) |
| `curtail_hint` | only for hours 11:00–16:00 (`hr` 12–16), else `null`: `{drop, flag, case}` (section 9) |

**`totals`**

| Field | Meaning |
|---|---|
| `hours_with_data` | hours with `has_data` |
| `gen.*`, `imports`, `exports`, `storage.*`, `pumping`, `demand` | sums over the hours with data |
| `dam_price_avg` | **official market-day average** (all quarter-hours of the CET day), `null` unless every quarter-hour is valid (D68) |
| `price.hours[]` | the price of every Greek hour of the day (known from the previous afternoon), `null` where none |
| `price.complete`, `price.market_complete` | all Greek hours have a price / the market day is complete |
| `price.check_admie` | `{hours, max_diff, off}`: hours compared with ADMIE, largest difference, hours off by more than 0.6 € |
| `sources` | count of hours per live source |
| `hours_flows_mismatch`, `hours_balance_off` | hours where `flows_match` / `balance_ok` is `false` |
| `curtail_hint_hours`, `curtail_other_hours` | hours with a curtailment indication, case A / case B |
| `isp_surplus_hours` | hours with an ISP2 surplus |

## 2. `data/xray/YYYY-MM-DD.json` — ex-post metered day (writer: `xray_builder.py`)

From ADMIE's `SystemRealizationSCADA` (transmission, per unit) and `RESMV` (medium voltage) files of the day.

| Field (`hours[]`; `totals` = sums) | Meaning |
|---|---|
| `big_hydro` | large hydro (SCADA), incl. pumped-storage generation |
| `small_hydro` | small hydro: four SCADA units (Stratos 2, Makrochori, Louros, Gkiona), SCADA small-hydro line and RESMV |
| `biomass`, `cogen` | SCADA + RESMV; `cogen` = CHP, kept apart because it is mostly gas |
| `solar` | metered solar: transmission (SCADA) + medium voltage (RESMV) |
| `wind` | metered wind: transmission (SCADA) only; RESMV has no wind, so distribution wind is inside UCE |
| `other_res` | SCADA RES total minus its known parts (normally 0) |
| `bess_dis`, `bess_chg`, `pumping` | batteries and pumping (SCADA, positive) |
| `mcp` | price column of the SCADA file (not used by the page) |
| `crete_ac`, `crete_dc`, `crete_flow` | flows on the two Crete cables and their sum; **signed**, negative = towards Crete |
| `scada_net_load` | SCADA net load of the transmission system |
| `phys_clean` | metered clean generation: big + small hydro + solar + wind + biomass |
| `live_clean` | live RES + hydro − cogen, from the live file of the same hour |
| `uce` | **signed** live_clean − phys_clean (unallocated clean energy, section 8) |
| `totals.uce_positive`, `totals.uce_negative` | sums of the positive / negative hours (`null` when there are none) |

## 3. `data/entsoe/YYYY-MM-DD.json` — ENTSO-E (writer: `entsoe_builder.py`)

| Field | Meaning |
|---|---|
| `status` | `provisional` (younger than 14 days) or `final` |
| `hours[]`: `solar`, `wind`, `hydro_ror`, `hydro_res`, `hydro`, `biomass`, `gas`, `lignite` | A75 actual generation per type (`null` where ENTSO-E publishes nothing, e.g. biomass) |
| `hours[].load` | A65 actual total load |
| `totals` | sums |
| `first` | the **first** version ever fetched (`fetched`, `status`, `totals`, `hours`), kept forever: ENTSO-E later revises solar from "incl. low-voltage estimate" to "metered only" (D33) |

## 4. `data/isp/YYYY-MM-DD.json` — ISP2 surplus (writer: `isp_builder.py`)

| Field | Meaning |
|---|---|
| `source`, `version` | ADMIE file name; `ISP2` |
| `surplus_mwh` | `{"<Greek hr>": MWh}`: the "Energy Surplus" line, mean of the four quarter-hours, moved from market time to Greek time (market hour h = Greek hour h+1, so Greek hour 1 is absent) |

## 5. `data/analysis/YYYY-MM-DD.json` — the Analysis tab (writer: `analysis_builder.py`)

| Field | Meaning |
|---|---|
| `calibration` | the model fitted for this day: `window_days` (90), `from`, `to`, `hours`, `base`, `k_wind`, `k_solar`, `ci90` (90% intervals), `diag_bess` (check that batteries are not inside UCE) |
| `uce_decomposition.hours[]` | `uce` (from the X-Ray), `pv` (low-voltage solar), `wind` (distribution wind), `base` (small units), `residual` (**signed**, uce minus the three) |
| `uce_decomposition.totals` | the same, summed |
| `layers.load` | `demand`, `net_load` (SCADA), `crete`, `transmission_no_crete`, `mv` (medium-voltage generation), `lv` (= UCE), `entsoe` (ENTSO-E load) |
| `layers.res` | three RES totals: `transmission`, `metered` (transmission + MV), `live` (ADMIE); `live_sw` (solar + wind + biomass + UCE); `entsoe`, `entsoe_status` |
| `entsoe_gap` | biomass and small hydro of the day that ENTSO-E does not publish |
| `records` | records set on this day: `{scope, cat, rank, value, id}` |
| `missing` | `[{hr, field}]`: X-Ray values missing, so day totals that need every hour are left empty (D65) |
| `conclusion.el` / `.en` | the conclusion sentences |
| `conclusion_sections.el` / `.en` | the same sentences grouped: `[{k, ps}]`, `k` = section key, `ps` = sentences (D62) |

`data/analysis/calibration.json`: `days` (`{date: calibration}` for every day, feeds the coefficients chart),
`entsoe_gap_total` (`from`, `to`, `days`, `biomass`, `small_hydro`).

## 6. `data/price/YYYY-MM-DD.json` — day-ahead prices (writer: `price_builder.py`)

**One file per market day** (CET/CEST 00:00–24:00 = 01:00–01:00 Greek time), as HEnEx and ENTSO-E publish it.

| Field | Meaning |
|---|---|
| `start_utc`, `resolution_min` | start of the market day in UTC; 15 |
| `quarters[]` | 96 prices (92 / 100 on clock-change days), €/MWh, `null` where missing or rejected |
| `n_valid`, `complete` | valid quarter-hours; all valid |
| `avg` | mean of all quarter-hours, only when `complete`, else `null` |
| `missing` | indices of `null` quarter-hours |
| `zeros` | indices of exact 0 € **rejected** (ADMIE's hourly price did not confirm them) |
| `zeros_confirmed` | indices of exact 0 € **kept** (confirmed by ADMIE) |
| `fetched` | time of the fetch; a complete day is never fetched again |

## 7. Other files

| File | Content |
|---|---|
| `data/manifest.json` | `generated`, `last_live` (`date`, `hr`, `fetched`, `source`), `next_update`, and the lists of available days: `live_days`, `xray_days`, `entsoe_days`, `analysis_days`. The page reads it first |
| `data/records.json` | `hourly` and `daily`: per category the top five `{id, value}` (`id` = `2026-10-19` or `2026-10-19, 14:00`, where `14:00` is the stored `hr` 14, i.e. 13:00–14:00); `progression` (`daily`, `hourly`): how each #1 changed over time; `tracking_start` (`live`, `xray`) |
| `data/live_raw.json` | the scraper's merge memory (raw records of yesterday and today); not read by the page |
| `data/validation/official.json` | official inputs of the monthly check (writer: `monthly_check.py`): `bulletin` (`file`, `url`, `months` → month → `res_system`, `res_network`, `chp`, GWh, from ADMIE's Monthly Energy Bulletin, tables 2.1 and 2.3; D74), `reports` (month → link of the curtailment report), `res_gwh` (Monthly Energy Mix figures typed for D73, kept for reference, unused), `updated` |
| `data/validation/orders/YYYY-MM.json` | from ADMIE's monthly curtailment report: `days` → `hr` (end hour) → `[solar, wind]` depth of the order = 1 − allowed / reference power, summed over stations; only hours that appear in the report. `report_url` (`null` for the seeded months) |
| `data/validation/monthly.json` | results per month (schema 2; writer: `monthly_check.py`): `curtail` (`flagged` = marked case-A hours 11:00–16:00, `with_order`, `with_order_or_neg`, `deep`, `deep_found`), `uce_gwh`, `xray_days`, `days_in_month`; with a Bulletin and a full live month: `live_res_system_gwh`, `live_res_network_gwh`, `live_split_filled_hours`, `off_res_system_gwh` (system RES minus CHP of dispatchable units), `off_res_network_gwh`, `off_chp_gwh`; `order_min` 0.02, `deep_min` 0.40 |
| `data/validation/bess_dist.json` | distribution-battery check per completed month (writer: `bess_dist_check.py`, D79/D80): `months[]` → `month`, `days`, `mwh_per_mw` (fleet full-power hours per day, median), `pv_dark` and `uce_dark` → `b`, `lo`, `hi` in MW (×`mwh_per_mw` = MWh/day); `overall` (same for the whole period); `period`, `synthetic_mw` |

---

## 8. Derived quantities, in one line each

- **Demand** = ADMIE total load (= generation + imports − exports + discharge − charge − pumping).
- **Clean share (live)** = (res + hydro) / gen.total; RES includes CHP on the Live and Daily tabs.
- **UCE** = live clean − metered clean, signed; mostly rooftop and other low-voltage solar and distribution wind.
- **Steady base** (Analysis, "All generation") = biomass + small hydro + CHP + small units (`base`).

## 9. `curtail_hint`

`{drop, flag, case}` for hours 11:00–16:00 (D72), `null` otherwise or when the hour cannot be judged.

| Key | Meaning |
|---|---|
| `drop` | how far the transmission / distribution RES ratio fell below the expected value from 09:00–10:00 of the same day (0.25 = 25 % below); 15:00–16:00 uses its own normal ratio |
| `flag` | `true` when `drop` > 0.15: possible curtailment of transmission RES |
| `case` | `A` = with an ISP2 surplus; `B` = without one ("probably another cause"); `null` when there is no ISP2 file |
