# Architecture

How the repository turns public ADMIE/IPTO and ENTSO-E data into the page. What each field means is in
[DATA_DICTIONARY.md](DATA_DICTIONARY.md); how the numbers are calculated is in [METHODS.md](METHODS.md); why things
are as they are is in [DECISIONS.md](DECISIONS.md) (D-numbers below point there).

## 1. The picture in one diagram

```
cron-job.org ──(workflow_dispatch)──► GitHub Actions workflows ──► Python scripts ──► data/*.json ──► git commit
                                                                                             │
                                          GitHub Pages ◄─────────────────────────────────────┘
                                               │
                                   index.html + js/dashboard.js  (reads the JSON files, only draws)
```

- **No server and no database.** The data are plain JSON files in the repository; every update is a git commit by
  "GitHub Action Bot". GitHub Pages serves the page and the files together.
- **The page computes nothing that matters.** Demand, totals, UCE, records, the curtailment indication, the
  conclusion of the day: all are computed in Python and stored. The page reads, formats and draws (D15).
- **Times:** everything is stored in Greek local time, hours numbered 1–24 by their end (hour 1 = 00:00–01:00;
  23 or 25 hours on clock-change days). Sources that run on market time (CET) are shifted on the way in.

## 2. Scheduling

All schedules live in **cron-job.org**, which starts the workflows through `workflow_dispatch`. The workflows have
no `schedule:` block (D02): GitHub's own cron is often late by up to an hour.

| When (Greek time) | Workflow | What it does |
|---|---|---|
| every hour at :05 | `scrape.yml` | day-ahead prices for today and tomorrow (`price_builder.py`, only while incomplete), then the live hours of yesterday and today (`scraper.py`) |
| 10:15, fallback 13:30 | `xray.yml` | yesterday and the day before: ex-post SCADA + RESMV (`xray_builder.py`), ENTSO-E (`entsoe_builder.py`), ISP2 surplus (`isp_builder.py`), Analysis (`analysis_builder.py`) |
| 2nd of each month, 04:47 | `bess_dist_check.yml` | distribution-battery check for the month that ended; commits `data/validation/bess_dist.json` only if it changed (D80) |
| every 5 days (1, 6, 11, 16, 21, 26, 31), 09:47 | `monthly_check.yml` | looks for a new curtailment report and a new Monthly Energy Bulletin on admie.gr; downloads only what is missing; commits only if something changed (D76) |
| by hand | the `*_refresh.yml`, `backfill.yml`, `probe.yml` | history runs over a date range (section 4) |

10:15 is when ADMIE has usually published the medium-voltage file (RESMV) of the previous day; 13:30 catches the
days it is late. Both runs fetch the same days, so the second one simply rewrites them.

## 3. Scripts and the files they write

**One writer per file** (D04): every data file is written by exactly one script, so two workflows never change the
same file and `git pull --rebase` before the push always succeeds.

| Script | Reads from | Writes (only it) |
|---|---|---|
| `scraper.py` | www.admie.gr (`production_fuel_hourly`, `ipto-analytics/overview`); fallback: iptoanalytics market portal (`prodmixandload`, `dayaheadmarket`, `scadainterflows`); per-country flows always from iptoanalytics `scadainterflows` | `data/live/`, `data/records.json`, `data/manifest.json`, `data/live_raw.json` |
| `price_builder.py` | ENTSO-E A44 (day-ahead prices, 15-minute); ADMIE hourly price only to confirm exact zeros | `data/price/` (one file per **market** day) |
| `xray_builder.py` | ADMIE file API: `SystemRealizationSCADA` (transmission, per unit) and `RESMV` (medium voltage) | `data/xray/` |
| `entsoe_builder.py` | ENTSO-E A75 (generation per type) and A65 (total load) | `data/entsoe/` |
| `isp_builder.py` | ADMIE `ISP2ISPResults` ("Energy Surplus" line) | `data/isp/` |
| `analysis_builder.py` | reads live, X-Ray, ENTSO-E, ISP and records; downloads nothing | `data/analysis/` (one file per day + `calibration.json`) |
| `monthly_check.py` | ADMIE's monthly curtailment report and Monthly Energy Bulletin (links in the form, or the newest Bulletin found on its page; read and discarded); stored live and X-Ray files | `data/validation/` (D73, D74) |
| `recompute_uce.py` | stored X-Ray and live files | recomputes UCE inside `data/xray/` (used after a backfill) |
| `probe_source.py` | one day from each live source | nothing: compares a source with the stored day (D50) |
| `contract.py` | — | the shared code: file layout, derived values (demand, totals, UCE, curtailment indication, prices into live hours), records, manifest |
| `jsonio.py` | — | strict reading (a corrupt file stops the run before anything is overwritten), atomic writing (temporary file + rename), no `NaN` in JSON (D64) |

The page (`js/dashboard.js`) reads `data/manifest.json` first and then only the day files it needs, with
`cache: 'no-cache'` so a new commit shows without waiting for the browser cache (D54).

## 4. Manual workflows (history)

All take a start and end date (`YYYYMMDD`). Run them away from :05–:10 (hourly) and 10:10–10:25 / 13:25–13:40
(X-Ray).

| Workflow | Use it when | Writes |
|---|---|---|
| Backfill live history (`backfill.yml`) | live days are missing or wrong | `data/live/`, then UCE recomputed |
| X-Ray history refresh (`xray_refresh.yml`) | ADMIE corrected a SCADA/RESMV file (e.g. a day in K23) | `data/xray/` |
| ENTSO-E history refresh (`entsoe_refresh.yml`) | ENTSO-E revised its data | `data/entsoe/` |
| ISP2 history refresh (`isp_refresh.yml`) | ISP2 surplus is missing | `data/isp/` |
| Day-ahead prices history refresh (`price_refresh.yml`) | prices are missing | `data/price/`, then the price fields of `data/live/` |
| RES split / Curtailment hints / Flows per country refresh | a rule of the live day changed (D56, D58, D61) | only those fields of `data/live/`, no download for hints |
| Analysis history refresh (`analysis_refresh.yml`) | any input or wording of the analysis changed | `data/analysis/` |
| Monthly ADMIE check (`monthly_check.yml`) | ADMIE published a curtailment report or a Monthly Energy Bulletin (two optional link fields; no dates) | `data/validation/` |
| BESS distribution check (`bess_dist_check.yml`) | also by hand, e.g. after a rule change (`RECOMPUTE` not exposed; edit the env if needed) | `data/validation/bess_dist.json` |
| Probe live source (`probe.yml`) | checking a live source before trusting it | nothing |

Workflows that change `data/live/` share the concurrency group `scrape-live` with the hourly scrape, so they wait
for each other instead of running together; none is cancelled.

## 5. When a source fails

- **Empty instead of wrong.** A missing value is stored as `null` and drawn as a gap; it never becomes 0 (D64).
- **Live:** if www.admie.gr fails or returns an incomplete day, the same hours come from the iptoanalytics portal
  (D50). Every run re-fetches the whole of yesterday and today, so a missed hour is filled by the next run.
- **Prices:** if ENTSO-E has no price for an hour, ADMIE's hourly price is used for hours that have passed (D68).
- **X-Ray:** if a file is missing or has empty cells, the affected layers stay empty and the page says so (D65).
  Each day is fetched four times (two mornings × 10:15 and 13:30); after that, only by hand.
- **Push:** three attempts of `git pull --rebase` + `git push`, ten seconds apart.

## 6. If something looks wrong

| Symptom | Look at |
|---|---|
| No update for more than an hour | Actions tab: was a run started (cron-job.org), is it queued (GitHub incident), did it fail (log) |
| An hour missing or odd on the Live tab | `data/live/<day>.json` of that day; the next hourly run re-fetches it |
| Empty layers or chart in Analysis | `data/xray/<day>.json` for `null` cells; KNOWN_ISSUES K23 |
| Day average price shows "–" | `data/price/<market day>.json`: `complete`, `missing`, `zeros` |
| The page fails to load a file | the file is not valid JSON (search for `NaN`); jsonio prevents this since D64 |

## 7. Front end

- `index.html`: layout, Tailwind as a prebuilt file `css/tailwind.css` (H11, D77) and Chart.js (pinned version); the
  accent colour is set in one place at the top (`window.ACCENT`). GoatCounter counts visits (no cookies).
- `css/tailwind.css`: built from `tailwind.config.js` + `css/tailwind.in.css`
  (`npx tailwindcss@3.4.17 -c tailwind.config.js -i css/tailwind.in.css -o css/tailwind.css --minify`); rebuilt in
  every batch that adds or changes a class in `index.html` or `js/`.
- `js/dashboard.js`: all page logic, both languages (GR/EN), the methodology window (short and detailed, same
  pattern as the BESS dashboard, D53) and the charts.
- The page follows the hub's shared rules (H/C items in KNOWN_ISSUES): Greek/English switch shared across the hub,
  loading overlay, mobile layout (H06).
