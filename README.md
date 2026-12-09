# Greek Power Live — hourly balance of the Greek power system

**Live:** https://kon-pappas.github.io/live-greekpower/  ·  **Hub:** https://kon-pappas.github.io/

Hourly analytics of the Greek electricity system from public ADMIE/IPTO and ENTSO-E data: where each hour's
energy came from and where it went, the day-ahead price, cross-border flows, a next-day cross-check of clean
generation with ADMIE's metered files, an analysis of each day, and all-time records.

*Ελληνικά, σύντομα:* ωριαία ανάλυση του ελληνικού συστήματος ηλεκτρικής ενέργειας από δημόσια δεδομένα ΑΔΜΗΕ και
ENTSO-E: από πού ήρθε η ενέργεια κάθε ώρας και πού πήγε, τιμή επόμενης ημέρας, διασυνοριακές ροές, διασταύρωση της
καθαρής παραγωγής με τα εκ των υστέρων αρχεία και ρεκόρ. Όλη η τεκμηρίωση είναι στον φάκελο `docs/`.

## What the page shows
| Tab | Content |
|---|---|
| Live (hour) | Generation ledger (lignite + gas + hydro + RES = total, with clean and fossil shares), two donuts with labelled slices (sources, uses), cross-border flows per country, system-balance ledger (generation + imports − exports + BESS discharge − BESS charge − pumping = demand, checked against ADMIE's total load), the transmission / distribution RES split with the indication of possible curtailment of transmission RES, and the hour's day-ahead price with its rank in the day |
| Daily | Where the day's energy came from and where it went, with shares; 24-hour stacked dispatch with demand and the day-ahead price |
| Clean energy | Metered clean generation (ADMIE ex-post SCADA + medium-voltage RESMV, cogeneration excluded) against ADMIE's live RES + hydro (cogeneration removed as well); the difference is the unallocated clean energy (UCE, signed): distribution-level generation ADMIE estimates but does not meter. ADMIE vs ENTSO-E for solar and wind, the day's ADMIE–ENTSO-E comparison (clean share, RES, solar revision, load) and total load |
| Analysis | The conclusion of the day (fixed sentences with the day's numbers), a chart with three views (all generation with the steady base, all clean energy, UCE only, split by the model into low-voltage solar, distribution wind and small units), what ENTSO-E does not publish, the day's layers of load and three renewables totals against ENTSO-E, and the model's coefficients over time |
| Records | The #1 hourly and daily value per category since tracking began; each opens its progression and the top five; new records are flagged |

On the Live and Daily tabs, "RES" is ADMIE's figure, which includes cogeneration (CHP).

Greek and English (the choice is shared across the hub's dashboards). Methodology and sources are in the page's
*Methodology & Sources* window.

## How it works (one paragraph)
Every hour at minute 5, `price_builder.py` fetches the day-ahead prices of today and tomorrow from ENTSO-E (until
they are complete) and `scraper.py` fetches the live hours of yesterday and today from www.admie.gr (fallback: ADMIE's
iptoanalytics portal; per-country flows from iptoanalytics). Every day at 10:15, with a 13:30 fallback,
`xray_builder.py` (ADMIE ex-post SCADA and RESMV files), `entsoe_builder.py` (ENTSO-E generation and load),
`isp_builder.py` (ADMIE ISP2 schedule) and `analysis_builder.py` (model, layers, conclusion) process the two previous
days. All write through `contract.py`, which defines the data files (one per day and per source, one writer each) and
computes demand, totals, UCE, the curtailment indication, records and the manifest; the page only draws. The
workflows are started by an external cron service (cron-job.org) through `workflow_dispatch`.

**Documentation:** [ARCHITECTURE](docs/ARCHITECTURE.md) (how it runs) · [DATA_DICTIONARY](docs/DATA_DICTIONARY.md)
(every field) · [METHODS](docs/METHODS.md) (every calculation) · [DECISIONS](docs/DECISIONS.md) (why) ·
[KNOWN_ISSUES](docs/KNOWN_ISSUES.md) · [ROADMAP](docs/ROADMAP.md).

## Repository map
```
index.html                    the page (Tailwind prebuilt CSS + Chart.js, pinned versions; accent colour set in one place at the top)
js/dashboard.js               all page logic; reads only the data files below
css/tailwind.css              prebuilt Tailwind 3.4.17 (H11): rebuild with tailwind.config.js after any class change
tailwind.config.js            Tailwind build settings; reads the accent from index.html (window.ACCENT)
scraper.py                    hourly: www.admie.gr (fallback iptoanalytics) → data/live/, records, manifest
price_builder.py              hourly: ENTSO-E A44 day-ahead prices (15-minute) → data/price/
xray_builder.py               daily: ADMIE ex-post files → data/xray/ (with UCE)
entsoe_builder.py             daily: ENTSO-E A75 generation + A65 load → data/entsoe/ (first and latest version kept)
isp_builder.py                daily: ADMIE ISP2 energy surplus per hour (Greek time) → data/isp/
analysis_builder.py           daily: 90-day calibration, UCE decomposition, layers, conclusion → data/analysis/
recompute_uce.py              recomputes UCE in stored X-Ray files (local only, no download)
bess_dist_check.py            monthly check for distribution batteries (K20, D79, D80) → data/validation/bess_dist.json
monthly_check.py              monthly check against ADMIE's official figures → data/validation/ (manual form)
probe_source.py               compares a live source with a stored day (writes nothing)
contract.py                   data contract (schema v1): file layout, derived values, records, manifest
jsonio.py                     safe JSON reading (stop on a corrupt file), atomic writing, no NaN
data/manifest.json            latest hour, next update, available days
data/live/YYYY-MM-DD.json     hourly live balance, prices, curtailment indication and day totals (scraper only)
data/price/YYYY-MM-DD.json    day-ahead prices of one market day, 15-minute (price_builder only)
data/xray/YYYY-MM-DD.json     hourly ex-post clean generation, UCE, Crete flows, SCADA net load (xray_builder only)
data/entsoe/YYYY-MM-DD.json   hourly ENTSO-E generation and load, first and latest version (entsoe_builder only)
data/isp/YYYY-MM-DD.json      ISP2 scheduled energy surplus per Greek hour (isp_builder only)
data/analysis/                one file per day + calibration.json (analysis_builder only)
data/validation/              monthly check: official inputs, order depth per hour, results (monthly_check only)
data/records.json             top-five records and their progression
data/live_raw.json            scraper's merge memory for yesterday and today (not read by the page)
.github/workflows/            scrape.yml (hourly), xray.yml (daily), and the manual ones: backfill, xray_refresh,
                              entsoe_refresh, isp_refresh, price_refresh, analysis_refresh, res_split_refresh,
                              curtail_hints_refresh, flows_refresh, monthly_check, bess_dist_check, probe (see docs/ARCHITECTURE.md)
docs/                         ARCHITECTURE, DATA_DICTIONARY, METHODS, DECISIONS, KNOWN_ISSUES, ROADMAP
```

## Conventions
- All times are Greek local time. ADMIE numbers hours 1–24 (hour 1 = 00:00–01:00); the page labels hours by their start.
- Values are MWh in one hour (equal to the average MW). `null` means "no value", `0` means "measured zero".
- Every data file has exactly one writer, so the two workflows never touch the same file.

## Data sources
ADMIE/IPTO (Independent Power Transmission Operator) market portal and operation-market files;
ENTSO-E Transparency Platform. The data belong to their publishers; this repository only processes and displays them.

---
Konstantinos Pappas · Energy Market Analyst
