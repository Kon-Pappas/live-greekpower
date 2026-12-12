# Methods

How every number on the page is calculated, in one place. It is the technical reference behind the page's
*Methodology* window (which says the same more briefly, in Greek and English); the page does not read this file.
Field names are in [DATA_DICTIONARY.md](DATA_DICTIONARY.md); the D-numbers point to [DECISIONS.md](DECISIONS.md),
where each choice is argued and tested.

## 1. Time

- **Greek local time everywhere.** Hours are numbered by their end: `hr` 1 = 00:00–01:00. Days have 24 hours, 23 on
  the last Sunday of March (03:00–04:00 does not exist) and 25 on the last Sunday of October (03:00–04:00 twice).
- **Market time is one hour behind.** The day-ahead market and ISP2 run on Central European Time: market hour h is
  Greek hour h + 1, and the market day is 01:00–01:00 Greek time (D59, D68).
- **Clock-change days** are handled by position, not by clock label: hours run 1…N with N taken from the Athens time
  zone; SCADA is read for N of its 25 slots; RESMV's single October row for 03:00–04:00 (the sum of both hours) is
  split equally between them; ENTSO-E points are placed by their offset from the day's start in UTC (D51).
- **25 Oct 2026:** ADMIE's generation was aligned; only ADMIE's hourly price was shifted by one hour after the
  change. The page uses ENTSO-E prices, so nothing needs correcting (K22).

## 2. The live hour (Live and Daily tabs)

- **Source:** www.admie.gr hourly fuel mix and overview (primary), iptoanalytics market portal (fallback, same
  fields); per-country flows from iptoanalytics `scadainterflows` (D50, D61). Each run re-fetches the whole of
  yesterday and today, and a new value never replaces a stored one with nothing.
- **Generation** = lignite + gas + hydro + RES. **RES is ADMIE's figure**: it includes cogeneration (CHP) and ADMIE's
  estimate of unmetered distribution generation; the page labels it *RES (incl. CHP)* (D30).
- **RES split:** `res_system` (transmission, what SCADA meters) + `res_network` (distribution: medium + low voltage)
  = RES, from ADMIE's `RES_SYSTEM` / `RES_NETWORK` (D55).
- **Balance:** generation + imports − exports + battery discharge − battery charge − pumping = demand. ADMIE's total
  load is stored as demand and the balance is checked against it within 1 MWh (`balance_ok`); per-country flows are
  checked against the totals (`flows_match`).
- **Clean share** = (RES + hydro) / generation, with ADMIE's RES (so CHP included) on these tabs.

## 3. Day-ahead price (D68)

- **Source:** ENTSO-E A44, bidding zone GR, in 15-minute steps, one file per market day. The hourly scrape fetches
  today and tomorrow until each is complete (usually by ≈14:00 Greek time of the previous day), then never again.
- **Reading:** only day-ahead prices in EUR, first classification sequence; with curveType A03 a missing position
  repeats the previous value, within the same period only (as in the BESS dashboard).
- **Exact zeros:** ENTSO-E sometimes sends 0 for a missing value, but real 0 € middays occur in spring. A 0 is kept
  only when ADMIE's hourly price for the same Greek hour equals the mean of the hour's four quarter-hours, zeros
  included, within 0.6 € (ADMIE rounds to whole euros); otherwise it becomes `null`. First run (Apr–Nov 2026): every
  zero was confirmed.
- **Hourly price** = mean of the four quarter-hours of the Greek hour, only if all four are valid; otherwise ADMIE's
  hourly price for hours that have passed.
- **Day average** = mean of all quarter-hours of the **market day** (01:00–01:00 Greek time), the figure HEnEx and
  ENTSO-E publish; shown only when every quarter-hour is valid. It is not the mean of the 24 Greek hours of the
  strip, which differs by one hour.
- **Rank and strip:** the hour's rank among all hours of the Greek day (1st = most expensive); the strip shows every
  hour, known from the first hour of the day.
- **Cross-check:** every hour is compared with ADMIE's own hourly price; Apr–Nov 2026 they agree within 0.49 € on
  every day except 25 Oct (section 1). ADMIE's hourly price is therefore the mean of the four quarter-hours, rounded.

## 4. Metered clean generation and UCE (Clean energy tab; D30)

- **Metered (physical) clean** = large hydro + small hydro + solar + wind + biomass, from ADMIE's ex-post
  `SystemRealizationSCADA` (transmission, per unit) and `RESMV` (medium voltage) files. RESMV has no wind, so metered
  wind is transmission only.
- **Live clean** = live RES + hydro − cogeneration. CHP (≈1.4 GWh a day, mostly gas) is removed from both sides;
  removing it from one side only would inflate UCE by that amount.
- **UCE (unallocated clean energy)** = live clean − metered clean, **signed**. It is what ADMIE estimates but does not
  meter hourly: rooftop and other low-voltage solar, distribution wind, small low-voltage hydro and biomass. A
  negative hour means ADMIE's estimate came out below the meter (e.g. through losses), not consumption.
- **Crete** is in neither side: both see it only through its two cables (AC and DC, D41).
- **Monthly check:** ADMIE's official monthly RES for September 2026 (2,711 GWh) exceed the hourly metered RES
  (2,381 GWh) by ≈290–330 GWh; the live estimate for the same month (UCE 390 GWh) is higher, as a first estimate
  that ADMIE later revises down.

## 5. ENTSO-E comparison (D33, D63, D66)

- ENTSO-E generation (A75) and load (A65) are kept in two versions per day: the first fetch, kept forever, and the
  latest, *provisional* until 14 days after the day, then *final*. About ten days after the day ENTSO-E revises
  Greek solar from "metered + low-voltage estimate" to "metered only".
- ENTSO-E publishes no Greek biomass, run-of-river or other renewable generation (n/e on every day checked). The
  "What ENTSO-E does not publish" card adds ADMIE's biomass and small hydro and divides them by the installed
  capacity ENTSO-E states: biomass 150 MW; small hydro 312 MW **minus** Agras (50 MW) and Edessaios (19 MW), which
  ADMIE's SCADA counts as large hydro, i.e. ≈243 MW.

## 6. Layers of load and of renewables (Analysis tab; D42, D46)

Exact identities, hour by hour:

- **Load:** demand = transmission without Crete + flow to Crete + medium-voltage generation + low-voltage generation,
  with medium voltage = demand − SCADA net load − UCE and low voltage = UCE.
- **Three RES totals:** transmission only (= live RES − MV − UCE, ADMIE's daily bulletin), metered (= live RES − UCE,
  transmission + MV) and live (ADMIE's, with the low-voltage estimate). None is wrong; they measure different things.
- ENTSO-E load leaves out the flow to Crete and part of the low-voltage estimate; ENTSO-E generation leaves out the
  whole low-voltage estimate.

## 7. The model of UCE (Analysis tab; D46)

- **Model:** UCE ≈ base + k_wind × metered wind + k_solar × metered solar, fitted for each day on the 90 days up to
  that day with a robust Huber regression (plain Python); at least 14 days of hours are needed. 90 % intervals come
  from a bootstrap over days (40 resamples, seeded by the date, so the result is reproducible).
- **Decomposition of the day:** k_solar × metered solar = low-voltage solar; k_wind × metered wind = distribution
  wind; base = small units; **residual** = UCE − the three, signed (the part the model does not explain).
- **Accuracy:** on data it had not seen, the model explained ≈84 % of hourly UCE; day totals are reliable, single
  hours approximate.
- **Batteries:** a diagnostic (`diag_bess`) checks that battery charging is not hiding inside UCE.
- **Today's UCE is not estimated.** Tested on 2 Dec 2026 from the live RES split: day error ≤ 8 % on half the days
  but ≤ 25 % only on 9 days in 10; set aside (ROADMAP).

## 8. "All generation" and the steady base (Analysis tab; D69)

- Every source of the day is stacked: below zero exports, battery charging and pumping; above zero biomass, small
  hydro, CHP, small units (model `base`), lignite, gas, imports, battery discharge, metered solar, low-voltage solar,
  metered wind, distribution wind, large hydro and the model residual.
- Lignite, gas, imports, exports and demand come from the live file; the rest from the X-Ray and the decomposition.
  **What is above zero minus what is below equals ADMIE's demand exactly in every hour** (checked 1 May, 15 Aug,
  30 Nov 2026).
- **Steady base** = biomass + small hydro + CHP + small units: sources that follow neither the sun nor the market.
  The page states its average, its share of demand and its lowest hour (Apr–Dec 2026: ≈220–345 MW, 3.4–6.6 % of
  demand), not a judgement.

## 9. Possible curtailment of transmission RES (D58, D59, D69, D70)

- **Idea:** at midday, transmission-connected parks are curtailed first; ADMIE's live RES split then shows
  transmission falling relative to distribution, under the same sun.
- **Rule** (hours 11:00–16:00; midday distribution RES > 1,500 MWh): the ratio transmission / distribution RES of the hour is
  compared with the same day's ratio at 09:00–10:00, corrected by the normal midday change of the previous 30 days
  (median over hours 12:00–15:00 with price > 20 € and distribution > 2,500 MWh; 0.85 when fewer than 5 such hours).
  `drop` = how far the ratio is below that expectation; **> 15 % sets the indication**. Comparing within the same
  day largely cancels the slow changes of wind, so it works live, in the hour itself.
- **15:00–16:00 (D72)** has its own normal ratio (previous 30 days, price > 20 €, distribution > 800 MWh; not judged
  without 5 such days) and needs distribution > 500 MWh, because the ratio changes fast as the sun goes down.
- **Why it stops at 16:00:** against the orders (Apr–Oct 2026), when it fires there was an order in 74 % of hours at
  15–16, 62 % at 16–17, 50 % at 17–18 and 26 % at 18–19 (midday 77–87 %). After 16:00 distribution RES shrink and wind
  moves the ratio more than curtailment does.
- **Cross-check with ADMIE's schedule (ISP2):** case **A** = indication with a scheduled energy surplus (> 1 MWh);
  case **B** = indication without one, shown in grey as "probably another cause" and never called curtailment.
- **It cannot tell solar from wind:** the curtailment may concern either; hence "RES", not "solar" (D69).
- **Validation against ADMIE's official curtailment orders** (monthly reports, transmission stations, 15-minute):
  - May–Sep 2026: when it fires there was an order 84–85 % of the time; it finds ≈78–80 % of deep curtailments
    (allowed output ≤ 60 % of reference).
  - Jun–Sep 2026: case A 193 hours, order in 83 %; case B 4 hours, mostly no order; surplus without indication,
    deep in only 13 %.
  - Oct 2026: case A order in 74 %, and every A hour without an order had a price ≤ 0 € (probably commercial
    curtailment, which the orders do not record); deep orders found 64 %. Misses come from days of near-daily
    curtailment, when distribution or the 09:00–10:00 reference is cut as well and the ratio does not fall.
- **Reading it:** an indication is fairly reliable; **no indication does not mean no curtailment.** The conclusion
  of the day gives the depth as the largest `drop` of the marked hours ("up to ~42 % below the expected level").

## 10. Records

- For each category, the five highest hourly and daily values since tracking began (1 Apr 2026), with the
  progression of each #1 over time; the Analysis conclusion lists records set on the day.
- Live categories (exports, battery charge and discharge, charge + pumping, RES, network load) use the live files;
  solar and wind use the metered X-Ray files. Today's daily values are partial sums until the day ends.

## 11. Conclusion of the day (Analysis tab; D46, D62)

Written by fixed sentences filled with the day's numbers, in the same order every day, grouped into sections: the
day, UCE, Crete, ENTSO-E, schedule and curtailment, records. No adjectives and no interpretation beyond what
the numbers state; a sentence about something that did not happen is left out rather than written as "no …".

## 12. Checked against ADMIE's official figures (Analysis tab; D73, D74)

- **Curtailment indication ↔ orders.** ADMIE's monthly report of RES injection limitations gives, per 15 minutes and
  station, the reference power and the mean maximum allowed output. Per hour (end hour, Greek time) and technology:
  depth = 1 − Σ allowed / Σ reference. An hour has an order when solar depth > 0.02; a deep order when ≥ 0.40.
  Counted per month over 11:00–16:00: case-A marked hours with an order (and, separately, those without an order but
  with a day-ahead price ≤ 0 €); deep orders that the indication marked, over hours where it could be computed.
- **Live RES ↔ official (D74).** ADMIE's Monthly Energy Bulletin, table 2.1: system RES (transmission) and network RES
  (distribution) per month; table 2.3: CHP of dispatchable units, included in system RES but not in the live figures, so it
  is subtracted. Compared with the monthly sums of live `gen.res_system` / `gen.res_network` (only full live months; hours
  without a split, 25 Oct 2026, split with the month's ratio). Apr–Oct 2026: transmission +0.2 % to +2.3 %, distribution
  +9 % to +15 %. UCE is the unmetered part of distribution, so the distribution excess ends up in UCE.
- **Per day.** For a month with a report, the conclusion adds: marked hours with an order, of the rest those with a
  price ≤ 0 €, and deep orders at hours the indication did not mark.
- **Inputs.** Links given in the "Monthly ADMIE check" form (the Bulletin is also found on its own); reports and Bulletins are read and discarded, only numbers are stored
  (`data/validation/`). Every run recomputes all months, so a change of the indication rule shows on the card after a
  run with no new figures.
- **How much the live estimate is revised (D75).** Per month with a Bulletin: (live system + network RES − official system
  RES without dispatchable CHP − official network RES) / UCE. Shown under the Analysis chart and in the conclusion's UCE
  section; the estimated parts are labelled "ADMIE live est.".
- **Load, independent cross-check (docs only).** ADMIE (CIGRE Greece workshop, energypress 7 Dec 2026): consumer load
  Jan–Oct 2026 about 3,500 to 11,000 MW, mean hourly demand 6,150 MWh. Live `demand`, Apr–Oct 2026 (5,137 hours):
  3,499 / 10,804 / mean 6,168 MW. Rounded figures from a talk, a different period and a definition not stated, so it is
  not shown on the page; it says the live demand is the quantity ADMIE itself reports. Same talk: about 890 MW of storage
  connected to the system, in line with the Bulletin's 839/850 MW for October plus units since (K20).
