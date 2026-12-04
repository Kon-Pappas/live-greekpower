"""D73: μηνιαίος έλεγχος της σελίδας με τα επίσημα στοιχεία του ΑΔΜΗΕ.

Τρέχει από τη φόρμα «Monthly ADMIE check» (workflow_dispatch). Δύο ανεξάρτητοι έλεγχοι:

  1. Πιθανή περικοπή ΑΠΕ μεταφοράς ↔ εντολές περιορισμού. Η μηνιαία αναφορά του ΑΔΜΗΕ («Μηνιαία στοιχεία
     περιορισμών έγχυσης σταθμών ΑΠΕ του ΕΣΜΗΕ ανά 15λεπτο», html ή xlsx) κατεβαίνει από το link της φόρμας,
     διαβάζεται και ΔΕΝ αποθηκεύεται. Κρατάμε μόνο το βάθος ανά ώρα (data/validation/orders/YYYY-MM.json).
  2. UCE ↔ επίσημο μηνιαίο κενό. Οι επίσημες ΑΠΕ του μήνα (GWh, «Renewable Sources» του Monthly Energy Mix)
     πληκτρολογούνται στη φόρμα· κενό = επίσημες − μετρημένες ωριαία (φ/β + αιολικά + μικρά υδροηλεκτρικά +
     βιομάζα, X-Ray), δίπλα στο UCE του μήνα (X-Ray).

Είσοδοι (env): CHECK_MONTH (YYYY-MM, υποχρεωτικό), RES_GWH (προαιρετικό), REPORT_URL (προαιρετικό).
Χωρίς RES_GWH και REPORT_URL: απλός επανυπολογισμός όλων των μηνών από τα αποθηκευμένα (π.χ. μετά από αλλαγή
κανόνα). Γράφει data/validation/official.json (οι είσοδοι), orders/YYYY-MM.json και monthly.json (αποτελέσματα).
"""
import calendar
import collections
import datetime as dt
import glob
import io
import json
import os
import re
import sys

from jsonio import load_json_strict, load_json_lenient, write_json_atomic

VDIR = 'data/validation'
OFFICIAL = f'{VDIR}/official.json'
MONTHLY = f'{VDIR}/monthly.json'
HOURS = range(12, 17)          # ώρα λήξης: 11:00–12:00 … 15:00–16:00, όπως η ένδειξη (CURTAIL_HOURS)
ORDER_MIN = 0.02               # εντολή = επιτρεπόμενη παραγωγή κάτω από 98% της ισχύος αναφοράς (φ/β)
DEEP_MIN = 0.40                # βαθιά = κάτω από 60%
COLS = {'q': '15λεπτο αναφοράς', 'max': 'Μέση τιμή Μέγιστης Επιτρεπόμενης Παραγωγής (MW)',
        'ref': 'Ισχύς Αναφοράς (MW)', 'tech': 'Τεχνολογία ΑΠΕ'}


def fail(msg):
    print(f'✗ {msg}')
    sys.exit(1)


# ── 1. Αναφορά περικοπών → βάθος ανά ώρα ──────────────────────────────────────────────────────────────
def _rows_html(raw):
    t = raw.decode('utf-8', errors='ignore')
    m = re.search(r'<script type="application/json" data-for="htmlwidget-[^"]+">', t)
    if not m:
        fail('Το html δεν έχει τον πίνακα της αναφοράς (htmlwidget).')
    x = json.loads(t[m.end():t.find('</script>', m.end())])['x']
    heads = [h.strip() for h in re.findall(r'<th>([^<]*)</th>', x.get('container', ''))]
    idx = {k: heads.index(v) for k, v in COLS.items() if v in heads}
    if len(idx) < len(COLS):
        fail(f'Λείπουν στήλες από το html: {[v for k, v in COLS.items() if k not in idx]}')
    D = x['data']
    for i in range(len(D[0])):
        # Η ώρα γράφεται «…Z», αλλά είναι ώρα Ελλάδας (επιβεβαιωμένο με τα xlsx, D70)
        q = dt.datetime.strptime(str(D[idx['q']][i])[:16], '%Y-%m-%dT%H:%M')
        yield q, D[idx['max']][i], D[idx['ref']][i], D[idx['tech']][i]


def _rows_xlsx(raw):
    import openpyxl
    ws = openpyxl.load_workbook(io.BytesIO(raw), read_only=True).worksheets[0]
    idx = None
    for r in ws.iter_rows(values_only=True):
        if idx is None:
            heads = [str(c).strip() if c is not None else '' for c in r]
            if COLS['q'] in heads:
                idx = {k: heads.index(v) for k, v in COLS.items() if v in heads}
                if len(idx) < len(COLS):
                    fail(f'Λείπουν στήλες από το xlsx: {[v for k, v in COLS.items() if k not in idx]}')
            continue
        q = r[idx['q']]
        if not isinstance(q, dt.datetime):
            continue
        yield q, r[idx['max']], r[idx['ref']], r[idx['tech']]


def orders_from_report(raw, month):
    rows = _rows_xlsx(raw) if raw[:2] == b'PK' else _rows_html(raw)
    agg = collections.defaultdict(lambda: {'PV': [0.0, 0.0], 'WIND': [0.0, 0.0]})
    n = other = 0
    for q, mx, ref, tech in rows:
        if q.strftime('%Y-%m') != month:
            other += 1
            continue
        if not ref or tech not in ('PV', 'WIND'):
            continue
        a = agg[(q.strftime('%Y-%m-%d'), q.hour + 1)][tech]
        a[0] += ref
        a[1] += min(mx if mx is not None else ref, ref)
        n += 1
    if not n:
        fail(f'Η αναφορά δεν έχει γραμμές για τον μήνα {month} ({other} γραμμές άλλου μήνα). Λάθος link ή λάθος μήνας;')
    days = collections.defaultdict(dict)
    for (d, hr), v in sorted(agg.items()):
        dep = [round(1 - al / r, 4) if r else None for r, al in (v['PV'], v['WIND'])]
        days[d][str(hr)] = dep
    print(f'  αναφορά: {n} 15λεπτα φ/β και αιολικών, {len(agg)} ώρες, {len(days)} ημέρες')
    return dict(days)


def fetch(url):
    import requests
    import urllib3
    urllib3.disable_warnings()
    H = {'User-Agent': 'Mozilla/5.0 (live-greekpower monthly check)'}
    for i in range(3):
        try:
            r = requests.get(url, headers=H, timeout=120, verify=False)
            if r.status_code == 200 and len(r.content) > 1000:
                print(f'  λήψη: {len(r.content):,} bytes')
                return r.content
            print(f'  λήψη: HTTP {r.status_code}, {len(r.content)} bytes')
        except Exception as e:
            print(f'  λήψη: {type(e).__name__}')
    fail('Η αναφορά δεν κατέβηκε. Έλεγξε το link (πρέπει να ανοίγει το αρχείο, όχι τη σελίδα με τη λίστα).')


# ── 2. Υπολογισμοί ανά μήνα ──────────────────────────────────────────────────────────────────────────
def curtail_stats(month, orders):
    flagged = with_order = with_order_or_neg = deep = deep_found = 0
    for f in sorted(glob.glob(f'data/live/{month}-*.json')):
        d = os.path.basename(f)[:10]
        L = load_json_lenient(f, {})
        O = orders.get(d, {})
        for h in L.get('hours', []):
            if not h.get('has_data') or h.get('hr') not in HOURS:
                continue
            c = h.get('curtail_hint') or {}
            pv = (O.get(str(h['hr'])) or [0, 0])[0] or 0
            price = h.get('dam_price')
            if c.get('flag') and c.get('case') == 'A':
                flagged += 1
                with_order += pv > ORDER_MIN
                with_order_or_neg += pv > ORDER_MIN or (price is not None and price <= 0)
            if pv >= DEEP_MIN and c:
                deep += 1
                deep_found += bool(c.get('flag'))
    return {'flagged': flagged, 'with_order': with_order, 'with_order_or_neg': with_order_or_neg,
            'deep': deep, 'deep_found': deep_found}


def uce_stats(month):
    y, m = map(int, month.split('-'))
    n_days = calendar.monthrange(y, m)[1]
    metered = uce = 0.0
    days = 0
    for f in sorted(glob.glob(f'data/xray/{month}-*.json')):
        t = (load_json_lenient(f, {}) or {}).get('totals') or {}
        if t.get('uce') is None:
            continue
        metered += sum(t.get(k) or 0 for k in ('solar', 'wind', 'small_hydro', 'biomass'))
        uce += t['uce']
        days += 1
    return {'metered_gwh': round(metered / 1000, 1), 'uce_gwh': round(uce / 1000, 1),
            'xray_days': days, 'days_in_month': n_days}


def parse_gwh(s):
    s = (s or '').strip()
    if not s:
        return None
    v = re.sub(r'[\s.,]', '', s)   # «2.711», «2,711», «2711» → 2711 (οι αναφορές δίνουν ακέραια GWh)
    if not v.isdigit() or not 500 <= int(v) <= 8000:
        fail(f'Οι ΑΠΕ του μήνα πρέπει να είναι ακέραιος αριθμός GWh (π.χ. 2711)· δόθηκε «{s}».')
    return int(v)


def main():
    month = (os.environ.get('CHECK_MONTH') or '').strip()
    if month and not re.fullmatch(r'20\d\d-(0[1-9]|1[0-2])', month):
        fail(f'Ο μήνας πρέπει να είναι της μορφής YYYY-MM (π.χ. 2026-10)· δόθηκε «{month}».')
    res = parse_gwh(os.environ.get('RES_GWH'))
    url = (os.environ.get('REPORT_URL') or '').strip()
    if (res or url) and not month:
        fail('Λείπει ο μήνας.')
    if month and month >= dt.date.today().strftime('%Y-%m'):
        fail(f'Ο μήνας {month} δεν έχει τελειώσει ακόμα.')

    off = load_json_strict(OFFICIAL, {'schema': 1, 'res_gwh': {}, 'reports': {}})
    if res:
        print(f'{month}: επίσημες ΑΠΕ {res} GWh')
        off['res_gwh'][month] = res
    if url:
        print(f'{month}: αναφορά περικοπών')
        days = orders_from_report(fetch(url), month)
        write_json_atomic(f'{VDIR}/orders/{month}.json', {
            'schema': 1, 'month': month, 'report_url': url,
            'source': 'ADMIE monthly report of RES injection limitations (per 15 min), aggregated per hour; '
                      'per hour [solar, wind] = 1 − allowed / reference power',
            'days': days})
        off['reports'][month] = url
    if res or url:
        off['updated'] = dt.datetime.now().astimezone().isoformat(timespec='seconds')
        write_json_atomic(OFFICIAL, off)

    months = sorted(set(off['res_gwh']) | {os.path.basename(f)[:7] for f in glob.glob(f'{VDIR}/orders/*.json')})
    out = []
    for m in months:
        row = {'month': m}
        O = load_json_lenient(f'{VDIR}/orders/{m}.json', None)
        if O:
            row['curtail'] = curtail_stats(m, O['days'])
            row['report_url'] = O.get('report_url')
        u = uce_stats(m)
        row.update(u)
        if m in off['res_gwh']:
            row['res_official_gwh'] = off['res_gwh'][m]
            if u['xray_days'] == u['days_in_month']:
                row['gap_gwh'] = round(off['res_gwh'][m] - u['metered_gwh'], 1)
        out.append(row)
        c = row.get('curtail')
        print(f"{m}: UCE {u['uce_gwh']} GWh ({u['xray_days']}/{u['days_in_month']} ημέρες)"
              + (f" · κενό {row['gap_gwh']} GWh" if 'gap_gwh' in row else '')
              + (f" · ένδειξη με εντολή {c['with_order']}/{c['flagged']}, βαθιές {c['deep_found']}/{c['deep']}" if c else ''))
    write_json_atomic(MONTHLY, {'schema': 1, 'updated': dt.datetime.now().astimezone().isoformat(timespec='seconds'),
                                'order_min': ORDER_MIN, 'deep_min': DEEP_MIN, 'months': out})
    print('✓ έτοιμο')


if __name__ == '__main__':
    main()
