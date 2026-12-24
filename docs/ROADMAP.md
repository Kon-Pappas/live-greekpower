# Roadmap

Order of work: safety first, then the data contract, then the new interface on top of stable, ready-made data.

## Phase 1: Safety fixes (done, 18 Oct 2026)
Future hours removed from the Live selector, freshness-aware status pill, strict JSON loading with atomic writes, external-only scheduling, per-workflow concurrency and push retries. See D02–D08.

## Phase 1b: Daylight saving (after 25 Oct 2026)
Check what ADMIE returned for 25 Oct, handle a 25-hour (and 23-hour) day in the scraper, the records and the page, then re-run 25 Oct (K01).

## Phase 2: Data contract (done 18 Oct 2026, D15–D20)
- The builders compute what the page now computes in the browser: demand, UCE (signed, K03), daily totals. The records then use exactly the numbers the visitor sees.
- `xray_data.json` and `entsoe_ref.json` split into monthly files (K04).
- A small `manifest.json`: last update, next update, available dates. It drives the Last/Next Update row.
- Cache-busting only on the live file and the manifest.
- Timeouts on every request; drop or use the `co2` endpoint (K10).
- Today's future hours handled in the daily view (K07).
- Small tests for the demand formula and the records.

## Phase 3: Interface port (done 18 Oct 2026, D21–D25)
- Tailwind + Chart.js, with pinned library versions (D01).
- House shell: breadcrumb to the hub, title in the amber accent (D09), Last/Next Update row, date picker, Methodology button, GR | EN switch with `kp_lang` (D10).
- Start-up loading overlay paced step by step; methodology modal with fixed header (title and boxed ×), scrolling body and fixed footer (boxed Close), on desktop and mobile.
- Tabs as a 2×2 grid on mobile.
- The Live "ledger" (sources = SUM, balance = NET) is kept.
- One place for colour tokens instead of values repeated in JS and CSS.
- Hour labels made unambiguous (K09).

## Phase 3b: Clean-up (done 18 Oct 2026, D29)
- Stop writing the old files (`live_data.json`, `xray_data.json`, `entsoe_ref.json`) and delete them, together with `css/styles.css` and `migrate_v2.py` / its workflow (D20).

## Phase 3c: Full history (code done 18 Oct 2026, D30–D32)
- Run *Backfill live history* once (1 Apr–17 Sep), then let the hourly scrape rebuild records and manifest.
- Re-check the UCE findings of K18 on 6.5 months.

## Phase 3d: ADMIE and ENTSO-E (code done 18 Oct 2026, D33–D35)
- Run *ENTSO-E history refresh* once (1 Apr – 15 days ago): load and final values for the whole history.
- Then check K19: is ENTSO-E load lower than ADMIE load by about the low-voltage estimate?

## Phase 3e: The load gap (code done 18 Oct 2026, D36–D37)
- Run *X-Ray history refresh* once (1 Apr – 3 days ago); then test K19: does the Crete flow explain the night/evening part of the ADMIE–ENTSO-E load gap?

## Phase 3f: UI/UX round (done 18 Oct 2026, D38–D40)
Live layout, donut callouts, clean/fossil shares, MCP card, daily ribbon, short intros with methodology links, record cards with progression modal, footer rule.

## Phase 3g: Crete and the layers of load (done 19 Oct 2026, D41–D42; K19 confirmed on 1 Apr–3 Oct)
- Live backfill (1 Apr–17 Oct) and X-Ray refresh (1 Apr–17 Jun) run on 19 Oct 2026; K19 re-tested and closed.

## Phase 4: Analysis tab (code done 19 Oct 2026, D46)
- Run *Analysis history refresh* once (1 Apr – 3 days ago), not near 10:15 / 13:30.
- From then on the X-Ray workflow adds the day before yesterday and yesterday every morning.

## Phase 4c: Live source change (1 Nov 2026, D50, K21)
1. Upload batch23. 2. Run *Probe live source* (date 20261028) → all ✓. 3. Next hourly scrape resumes from admie.gr. 4. *Backfill live history* 29 Oct → yesterday. 5. *Analysis history refresh* for the same days.
- Later: use `RES_SYSTEM` / `RES_NETWORK` (transmission / distribution RES, live, hourly) in the analysis.

## Phase 4b: Further content
- Leaderboard split done early (D24).
- Decomposition of UCE on the page (unmetered solar ≈ k × MV solar, distribution wind, rest), once K18 is confirmed on the full history.
- Further ideas for the page, to be discussed.

## Shelved: today's UCE (Step Δ, discussed 2 Dec 2026)
- *Idea:* an estimate of today's UCE on the page, before the next morning's X-Ray.
- *Test (May – 1 Dec 2026, model per part of the day from live `res_network` + `res_system`, trained on the previous 30 days):* against the real UCE, hourly error ≈ 75 MW, daily error ≤ 8 % on half the days and ≤ 25 % on 9 days in 10 (bad days: 25 Nov +58 %, 1 Dec −39 %); against the explained part only (solar, wind, small units, without the model difference) ≈ 34 MW, 4 % and 10 %.
- *Decision (owner):* too much risk for too little; set aside. Revisit only with a better live input.

## Phase 5: Documentation (done 3 Dec 2026, batch50)
`ARCHITECTURE.md`, `DATA_DICTIONARY.md`, `METHODS.md`. `METHODS` is the technical reference; the methodology window stays in `js/dashboard.js` (D71, superseding that part of D11).

## Monthly check against ADMIE's figures (done 4 Dec 2026, batch54, D73; Bulletin 8 Dec 2026, D74)
Each month: Actions → **Monthly ADMIE check**. Both fields optional: the link of a new curtailment report (xlsx or html), and the link of the Monthly Energy Bulletin (empty = the newest is found automatically). Running it with both empty picks up a new Bulletin. Pending: November curtailment report; November Bulletin.
- *Automatic (D76):* every 5 days from cron-job.org; finds new reports and Bulletins on its own.
- *May 2027 (D75):* with 12 months of Bulletins (Apr 2026–Mar 2027), decide on the revision share; if anything, split it into self-consumption (K25, real output) and a remainder, and correct only the remainder.
- *June 2027 (K24):* look again at metered solar held flat at night, when it was largest last year.
- *Lead closed (20 Dec 2026):* ADMIE file category `RESMVLVPROD` ("certified MV, LV RES injections", monthly). Probe (batch67–68, deleted after): ADMIE's file API answers one-day queries only (RESMV control: 1 file for 1 day, 0 for 3–31 days); `RESMVLVPROD` returned no file on any day from 1 Aug to 19 Dec 2026, and the guessed addresses for Jun–Nov 2026 did not exist. Either retired or published long after the month; in neither case does it cover the live period (from Apr 2026).

## Distribution batteries (K20)
- **Monthly, automatic (D80):** cron-job.org runs the BESS distribution check on the 2nd of each month; the chart in the model card updates itself. **January 2027:** look closely (batteries behind the meter of RES parks are expected to start discharging to the grid); then decide whether the page should state the link with the Bulletin's exclusion of RES stations with integrated storage.

## Family-wide (separate thread)
Pin CDN versions in every dashboard. Replace the Tailwind play CDN with a prebuilt CSS file (H11): live done as pilot (8 Dec 2026, D77); Flows, BESS, Gas-Power, BigHydro, DAM vs ISP1 in their own threads.

## Ideas to study (not on the page)
- **Curtailment of transmission solar, seen live in the RES split (study, 2 Nov 2026; not on the page yet).**
  - *Idea (owner):* transmission-connected RES is curtailed in midday surplus hours; ADMIE's RES line shows a dip.
  - *Method:* transmission solar ≈ `res_system` − transmission wind (SCADA, X-Ray); distribution ≈ `res_network` (mostly solar at midday). Without curtailment their ratio is nearly stable within a day (same sun); a curtailment of transmission solar lowers it.
  - *Against prices (Jun–Oct, 1 Apr–2 Nov data):* at midday the ratio is 12–25 % lower in hours with a day-ahead price ≤ 0 € than in hours > 20 € **of the same month**; on sunny days it falls by an extra 18 % at midday when the whole midday is ≤ 0 € (0.78 vs 0.95, the latter being the normal midday dip of tracker parks). Rough lower bound of missing transmission solar Jun–Oct ≈ 200 GWh.
  - *Against ADMIE's official curtailment orders* (monthly reports "περιορισμοί έγχυσης σταθμών ΑΠΕ ΕΣΜΗΕ ανά 15λεπτο", admie.gr → Σύστημα → Λειτουργία → Περιορισμοί ΑΠΕ; Aug and Sep 2026 as xlsx, earlier months as html; transmission stations only): clear dose–response between the depth of the order for PV (1 − Σ max allowed / Σ reference power) and the drop of our live ratio, 425 midday hours: no order −2 %, depth 20–40 % +3 %, **40–60 % +17 %**, **60–100 % +21 %**; correlation +0.42. Shallow orders barely bind (PV at noon already runs at ≈70–80 % of its rating). When our drop exceeds 15 %, ≈77 % of those hours had an order; it catches ≈30 % of all order hours, i.e. the deep ones. Only half of the order hours had a price ≤ 0 €, so price is a poor guide.
  - *Caveats:* under RAAEY decision E-52/2025 orders also go to distribution stations > 400 kW (through HEDNO's virtual station), so the ratio measures how much **more** transmission is cut than distribution, not total curtailment (market estimates from ISP, e.g. Green Tank: Jun 298 GWh, Jan–Aug 1,905 GWh, are 3–4 × our lower bound). Part of a dip may be economic self-curtailment at negative prices. Clouds over large parks can also cause a dip.
  - *Extended to Jul–Sep 2026 (642 midday hours):* no order −3 %, shallow (< 40 %) +3 %, **deep 40–60 % +18 %**, **60–100 % +27 %**; correlation **+0.52** (Jul +0.71, Aug +0.63, Sep +0.41). When our drop exceeds 15 %, **81 %** of those hours had an order; it catches **62 %** of the deep ones (Jul 82 %, Aug 86 %, Sep 31 %). September is weaker because orders came on 28 of 30 days, so the "normal" reference hours (price > 20 €) were often curtailed themselves (hours without orders show −7 % instead of ≈0): an on-page reference should be built from hours **without** curtailment signs, not merely positive prices.
  - *Data note:* the July report is an html page whose table holds the whole month as embedded JSON (136,456 rows); its times carry a "Z" but are Greek local time (checked against August).
  - *Extended to May–Sep 2026 (1,063 midday hours; May and June html reports, also local time despite "Z"):* no order −2 %, shallow (< 40 %) +2 %, **deep 40–60 % +14 %**, **60–100 % +38 %**; correlation **+0.50** (May +0.55, Jun +0.60, Jul +0.71, Aug +0.63, Sep +0.41). When the drop exceeds 15 %, **82–84 %** of those hours had an order, in every month; it catches **51–53 %** of the deep ones (Jul–Aug 82–87 %, May and Sep 31–40 %). A "clean" reference (hours without orders) improves this only slightly over the simple one (price > 20 €), so the gap in May (orders on 30 of 31 days) and September (28 of 30) is structural: with near-daily curtailment, distribution stations > 400 kW are cut too, transmission and distribution fall together and their ratio changes less. The indicator measures how much **more** transmission is cut.
  - *Implication for the page:* the simple reference (rolling median of the midday ratio in hours > 20 €) can be computed live from our own data. An indication can say "possible curtailment of transmission solar" with ≈ 8 in 10 reliability when it fires, but must not say "no curtailment" when it does not.
  - *Live variant (used on the page):* comparing each midday hour with **09:00–10:00 of the same day** instead of a monthly reference needs no next-day wind data and works in the hour itself: May–Sep, when it fires 84–85 % had an order, and it finds 78–80 % of deep curtailments (correlation +0.56).
  - **Done: D58** (on-page indication, 2 Nov 2026).
  - **Done: D59** (cross-check with ISP2 surplus: A = indication with surplus, B = indication without surplus shown in grey as "probably another cause"; surplus hours shaded). After upload: run *ISP2 history refresh*, then *Curtailment hints refresh*, then *Analysis history refresh*.
  - *October 2026 report (xlsx, 129,518 rows, PV and wind, Greek local time; checked 3 Dec 2026, 113 midday hours):* indication with surplus (A) had a PV order in **74 %** of hours (32/43; Jun–Sep 83 %); **all 11 without an order had a price ≤ 0 €** and a large ISP2 surplus (3, 4, 7, 14 Oct), i.e. probably commercial self-curtailment, so "order or price ≤ 0" gives 43/43. Case B: 7 hours, 3 with an order; the other 4 on 28 Oct (holiday, 133–168 €, no surplus), shown correctly as "probably another cause". Deep orders (≥ 40 %) found: **64 %** (16/25; May–Sep ≈ 79 %); the 9 missed hours (9–10, 24, 29 Oct) show no fall of the ratio at all: with PV orders at midday on 19 days, distribution or the 09:00–10:00 reference was cut as well (the known structural limit, as in May and September). Mean drop: no order +3 %, shallow +14 %, deep 40–60 % +22 %; correlation +0.34 (May–Sep +0.56). Surplus without indication: deep in 15 % (Jun–Sep 13 %). Rule unchanged; methodology updated with the October figures (D70).
  - **Afternoon study (3 Dec 2026, done → D72).** ADMIE reports April–October 2026 (seven months, 1.22 million quarter-hours; April html added 3 Dec), compared hour by hour with the same rule, each afternoon hour with its own normal ratio (previous 30 days, price > 20 €, distribution > 800 MWh) and distribution > 500 MWh. When it fires, a PV order was there in: 11–12 77 %, 12–13 86 %, 13–14 83 %, 14–15 87 % (with "or price ≤ 0 €": 94–96 %); **15–16 74 % (91 %)**, 16–17 62 % (77 %), 17–18 50 % (56 %), 18–19 26 %, 19–20 15 %. Deep orders found: midday 72–89 %, **15–16 60 %**, 16–17 60 %, 17–18 41 %, 18–19 41 %. Correlation of drop with order depth: midday +0.49 to +0.63, **15–16 +0.50**, 16–17 +0.39, 17–18 +0.22, 18–19 +0.12. Deep PV orders per hour, Apr–Oct: 14–15 78 h, 15–16 77 h, 16–17 56 h, 17–18 41 h, 18–19 20 h, 19–20 1 h. Seasonal: at 15–16 the order share is 85–100 % in Apr–Jul and 50–70 % in Sep–Oct; at 16–17 it drops below 50 % in Sep (44 %) and Oct (40 %). **Why it stops at 16:00:** after 16:00 distribution RES shrink and the ratio follows wind more than curtailment, so an indication would be wrong about as often as right; the hours that matter most (deep orders) are mostly before 17:00 anyway. With the rule as implemented (D72), 15–16 over Apr–Oct: 68 indications, order in 75 % (91 % with price ≤ 0), case A 77 % (94 %), deep orders found 63 %.
