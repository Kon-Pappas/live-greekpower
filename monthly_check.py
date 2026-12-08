"""D73/D74: μηνιαίος έλεγχος της σελίδας με τα επίσημα στοιχεία του ΑΔΜΗΕ.

Τρέχει από τη φόρμα «Monthly ADMIE check» (workflow_dispatch). Δύο ανεξάρτητοι έλεγχοι:

  1. Πιθανή περικοπή ΑΠΕ μεταφοράς ↔ εντολές περιορισμού. Η μηνιαία αναφορά του ΑΔΜΗΕ («Μηνιαία στοιχεία
     περιορισμών έγχυσης σταθμών ΑΠΕ του ΕΣΜΗΕ ανά 15λεπτο», html ή xlsx) κατεβαίνει από το link της φόρμας,
     διαβάζεται και ΔΕΝ αποθηκεύεται. Κρατάμε μόνο το βάθος ανά ώρα (data/validation/orders/YYYY-MM.json).
     Ο μήνας βγαίνει από την ίδια την αναφορά.
  2. ΑΠΕ live ↔ επίσημες μηνιαίες (D74). Το «Μηνιαίο Δελτίο Ενέργειας» του ΑΔΜΗΕ (pdf με κείμενο) έχει στον
     πίνακα 2.1 όλους τους μήνες του έτους: ΑΠΕ Συστήματος (μεταφορά) και ΑΠΕ Δικτύου (διανομή)· ο 2.3 δίνει
     τη ΣΗΘΥΑ των κατανεμόμενων μονάδων, που οι ΑΠΕ Συστήματος περιέχουν αλλά τα live στοιχεία όχι. Χωρίς link,
     το νεότερο Δελτίο βρίσκεται μόνο του από τη σελίδα των Δελτίων. Το pdf διαβάζεται και δεν αποθηκεύεται.

Είσοδοι (env, όλες προαιρετικές): REPORT_URL, BULLETIN_URL. Χωρίς αυτές (και στην αυτόματη εκτέλεση ανά 5 ημέρες,
D76) ψάχνει μόνο του: νέες αναφορές στη σελίδα «Περιορισμοί ΑΠΕ» και νέο Δελτίο στη σελίδα των Δελτίων· κατεβάζει
μόνο ό,τι δεν έχει ήδη. Κάθε εκτέλεση ξαναϋπολογίζει όλους τους μήνες.
Γράφει data/validation/official.json (επίσημα νούμερα), orders/YYYY-MM.json και monthly.json (αποτελέσματα).
"""
import calendar
import collections
import datetime as dt
import glob
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from urllib.parse import urljoin

from jsonio import load_json_strict, load_json_lenient, write_json_atomic

VDIR = 'data/validation'
OFFICIAL = f'{VDIR}/official.json'
MONTHLY = f'{VDIR}/monthly.json'
BULLETIN_PAGE = 'https://www.admie.gr/agora/enimerotika-deltia/miniaia-deltia-energeias'
REPORTS_PAGE = 'https://www.admie.gr/systima/leitourgia/periorismoi-ape'
MAX_NEW_REPORTS = 3            # αυτόματη λήψη: έως 3 νέες αναφορές ανά εκτέλεση (~25 MB η καθεμία)
FIRST_MONTH = '2026-04'        # πρώτος μήνας με πλήρη live στοιχεία
HOURS = range(12, 17)          # ώρα λήξης: 11:00–12:00 … 15:00–16:00, όπως η ένδειξη (CURTAIL_HOURS)
ORDER_MIN = 0.02               # εντολή = επιτρεπόμενη παραγωγή κάτω από 98% της ισχύος αναφοράς (φ/β)
DEEP_MIN = 0.40                # βαθιά = κάτω από 60%
COLS = {'q': '15λεπτο αναφοράς', 'max': 'Μέση τιμή Μέγιστης Επιτρεπόμενης Παραγωγής (MW)',
        'ref': 'Ισχύς Αναφοράς (MW)', 'tech': 'Τεχνολογία ΑΠΕ'}
MON = ['ΙΑΝ', 'ΦΕΒ', 'ΜΑΡ', 'ΑΠΡ', 'ΜΑΪ', 'ΙΟΥΝ', 'ΙΟΥΛ', 'ΑΥΓ', 'ΣΕΠ', 'ΟΚΤ', 'ΝΟΕ', 'ΔΕΚ']
NUM = r'-?\d{1,3}(?:\.\d{3})*,\d+'
UA = {'User-Agent': 'Mozilla/5.0 (live-greekpower monthly check)'}


def fail(msg):
    print(f'✗ {msg}')
    sys.exit(1)


def fetch(url, what, min_bytes=1000):
    import requests
    import urllib3
    urllib3.disable_warnings()
    for _ in range(3):
        try:
            r = requests.get(url, headers=UA, timeout=120, verify=False)
            if r.status_code == 200 and len(r.content) >= min_bytes:
                print(f'  λήψη {what}: {len(r.content):,} bytes')
                return r.content
            print(f'  λήψη {what}: HTTP {r.status_code}, {len(r.content)} bytes')
        except Exception as e:
            print(f'  λήψη {what}: {type(e).__name__}')
    return None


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


def orders_from_report(raw):
    """→ (μήνας, {ημέρα: {ώρα: [φ/β, αιολικά]}}). Ο μήνας είναι αυτός με τα περισσότερα 15λεπτα."""
    rows = list(_rows_xlsx(raw) if raw[:2] == b'PK' else _rows_html(raw))
    if not rows:
        fail('Η αναφορά δεν έχει γραμμές.')
    month = collections.Counter(q.strftime('%Y-%m') for q, *_ in rows).most_common(1)[0][0]
    agg = collections.defaultdict(lambda: {'PV': [0.0, 0.0], 'WIND': [0.0, 0.0]})
    n = 0
    for q, mx, ref, tech in rows:
        if q.strftime('%Y-%m') != month or not ref or tech not in ('PV', 'WIND'):
            continue
        a = agg[(q.strftime('%Y-%m-%d'), q.hour + 1)][tech]
        a[0] += ref
        a[1] += min(mx if mx is not None else ref, ref)
        n += 1
    days = collections.defaultdict(dict)
    for (d, hr), v in sorted(agg.items()):
        days[d][str(hr)] = [round(1 - al / r, 4) if r else None for r, al in (v['PV'], v['WIND'])]
    print(f'  αναφορά {month}: {n} 15λεπτα φ/β και αιολικών, {len(agg)} ώρες, {len(days)} ημέρες')
    return month, dict(days)


MONTHS_EN = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october',
             'november', 'december']
MONTHS_GR = ['ιανουαρ', 'φεβρουαρ', 'μαρτ', 'απριλ', 'μαι', 'ιουν', 'ιουλ', 'αυγουστ', 'σεπτεμβρ', 'οκτωβρ', 'νοεμβρ',
             'δεκεμβρ']


def _strip_accents(t):
    import unicodedata
    return ''.join(ch for ch in unicodedata.normalize('NFD', t) if unicodedata.category(ch) != 'Mn')


def report_month(href):
    """Μήνας μιας αναφοράς από το όνομα του αρχείου (π.χ. curtailment_report_october_2026.xlsx ή «… - Απρίλιος.html»).
    Χωρίς έτος στο όνομα: από τον φάκελο δημοσίευσης /YYYY-MM/ (η αναφορά αφορά προηγούμενο μήνα)."""
    from urllib.parse import unquote
    name = _strip_accents(unquote(href.rsplit('/', 1)[-1]).lower())
    mo = next((i + 1 for i, m in enumerate(MONTHS_EN) if re.search(r'(^|[^a-z])' + m + r'([^a-z]|$)', name)), None)
    if mo is None:
        mo = next((i + 1 for i, m in enumerate(MONTHS_GR) if m in name), None)
    if mo is None:
        return None
    y = re.search(r'(20\d\d)', name)
    if y:
        return f'{y.group(1)}-{mo:02d}'
    pub = re.search(r'/(20\d\d)-(\d\d)/', href)
    if not pub:
        return None
    py, pm = int(pub.group(1)), int(pub.group(2))
    return f'{py - 1 if mo >= pm else py}-{mo:02d}'


def find_reports():
    """Οι αναφορές περικοπών στη σελίδα «Περιορισμοί ΑΠΕ»: {μήνας: url}, με προτίμηση στο xlsx."""
    page = fetch(REPORTS_PAGE, 'σελίδας Περιορισμών ΑΠΕ', 500)
    if not page:
        return {}
    out = {}
    for href, ext in re.findall(r'href="([^"]+\.(xlsx|html))"', page.decode('utf-8', 'ignore')):
        if '/sites/default/files/' not in href:
            continue
        m = report_month(href)
        if m and (m not in out or ext == 'xlsx'):
            out[m] = urljoin(REPORTS_PAGE, href)
    print(f'  αναφορές στη σελίδα: {len(out)}' + (f' ({min(out)} – {max(out)})' if out else ''))
    return out


def store_report(url, off):
    raw = fetch(url, 'αναφοράς')
    if not raw:
        return None
    month, days = orders_from_report(raw)
    write_json_atomic(f'{VDIR}/orders/{month}.json', {
        'schema': 1, 'month': month, 'report_url': url,
        'source': 'ADMIE monthly report of RES injection limitations (per 15 min), aggregated per hour; '
                  'per hour [solar, wind] = 1 − allowed / reference power',
        'days': days})
    off['reports'][month] = url
    return month


# ── 2. Μηνιαίο Δελτίο Ενέργειας → ΑΠΕ Συστήματος / Δικτύου ανά μήνα ─────────────────────────────────────
def find_bulletin():
    page = fetch(BULLETIN_PAGE, 'σελίδας Δελτίων', 500)
    if not page:
        return None
    found = re.findall(r'href="([^"]*Energy_Report_(\d{6})_v([\d.]+)_gr\.pdf)"', page.decode('utf-8', 'ignore'))
    if not found:
        print('  η σελίδα δεν έχει link Δελτίου (Energy_Report_YYYYMM_v…_gr.pdf)')
        return None
    href, ym, ver = max(found, key=lambda f: (f[1], [int(x) for x in f[2].split('.') if x.isdigit()]))
    url = urljoin(BULLETIN_PAGE, href)
    print(f'  νεότερο Δελτίο: {ym} v{ver}')
    return url


def pdf_text(raw):
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, 'b.pdf')
        open(p, 'wb').write(raw)
        r = subprocess.run(['pdftotext', '-layout', p, '-'], capture_output=True)
        if r.returncode:
            fail(f'pdftotext: {r.stderr.decode(errors="ignore")[:200]}')
        return r.stdout.decode('utf-8', errors='ignore')


def _section(text, title):
    i = text.find(title)
    if i < 0:
        return ''
    j = text.find('www.admie.gr', i)
    return text[i: j if j > 0 else None]


def parse_bulletin(text):
    """Πίνακας 2.1 (ΑΠΕ Συστήματος, ΑΠΕ Δικτύου) και 2.3 (ΣΗΘΥΑ, δεξιά στη σελίδα του 2.2) → {YYYY-MM: {...}}."""
    fnum = lambda s: float(s.replace('.', '').replace(',', '.'))
    s21 = _section(text, '2.1 Εξέλιξη Μείγματος Παραγωγής (GWh)')
    s22 = _section(text, '2.2 Εξέλιξη Μείγματος Συμβατικής Παραγωγής')
    if not s21 or not s22:
        fail('Το Δελτίο δεν έχει τους πίνακες 2.1 και 2.2/2.3 όπως τους περιμένουμε.')
    out = {}
    row21 = re.compile(r'^\s*(\d{1,2})\s+(' + '|'.join(MON) + r')\s+((?:' + NUM + r'\s+){10}' + NUM + r')\s*$')
    year = None
    for ln in s21.splitlines():
        m = re.match(r'^\s*(20\d\d)\s*$', ln)
        if m:
            year = int(m.group(1))
            continue
        m = row21.match(ln)
        if m and year and int(m.group(1)) == MON.index(m.group(2)) + 1:
            v = [fnum(x) for x in re.findall(NUM, m.group(3))]
            out[f'{year}-{int(m.group(1)):02d}'] = {'res_system': v[4], 'res_network': v[5]}
    row23 = re.compile(r'(\d{1,2})\s+(' + '|'.join(MON) + r')\s+((?:' + NUM + r'\s+){5}' + NUM + r')\s*$')
    year, bad = None, []
    for ln in s22.splitlines():
        m = re.match(r'^\s*(20\d\d)(?:\s+20\d\d)?\s*$', ln)
        if m:
            year = int(m.group(1))
            continue
        m = row23.search(ln)
        if m and year:
            v = [fnum(x) for x in re.findall(NUM, m.group(3))]
            k = f'{year}-{MON.index(m.group(2)) + 1:02d}'
            if k in out:
                out[k]['chp'] = v[3]
                if abs(v[5] - out[k]['res_system']) > 0.05:
                    bad.append(k)
    if not out:
        fail('Δεν βρέθηκε κανένας μήνας στον πίνακα 2.1 του Δελτίου.')
    if bad or any('chp' not in v for v in out.values()):
        fail(f'Οι πίνακες 2.1 και 2.3 δεν συμφωνούν ({bad or "λείπει η ΣΗΘΥΑ"}).')
    print(f'  Δελτίο: {len(out)} μήνες ({min(out)} – {max(out)})')
    return out


# ── 3. Υπολογισμοί ανά μήνα ──────────────────────────────────────────────────────────────────────────
def days_in(month):
    y, m = map(int, month.split('-'))
    return calendar.monthrange(y, m)[1]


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


def live_stats(month):
    """Άθροισμα live ΑΠΕ Συστήματος / Δικτύου του μήνα (GWh). Ώρες με σύνολο ΑΠΕ αλλά χωρίς διαχωρισμό
    (25 Οκτ 2026, K22) μοιράζονται με την αναλογία του υπόλοιπου μήνα· επιτρέπονται έως 25 τέτοιες ώρες."""
    sys_, net, unsplit, hours, filled, days = 0.0, 0.0, 0.0, 0, 0, 0
    for f in sorted(glob.glob(f'data/live/{month}-*.json')):
        days += 1
        for h in (load_json_lenient(f, {}) or {}).get('hours', []):
            g = h.get('gen') or {}
            if not h.get('has_data') or g.get('res') is None:
                continue
            hours += 1
            if g.get('res_system') is not None and g.get('res_network') is not None:
                sys_ += g['res_system']
                net += g['res_network']
            else:
                unsplit += g['res']
                filled += 1
    if sys_ + net > 0 and unsplit:
        share = sys_ / (sys_ + net)
        sys_, net = sys_ + unsplit * share, net + unsplit * (1 - share)
    expected = days_in(month) * 24
    return {'live_res_system_gwh': round(sys_ / 1000, 1), 'live_res_network_gwh': round(net / 1000, 1),
            'live_split_filled_hours': filled,
            'live_complete': days == days_in(month) and hours >= expected - 1 and filled <= 25}


def uce_stats(month):
    uce, days = 0.0, 0
    for f in sorted(glob.glob(f'data/xray/{month}-*.json')):
        t = (load_json_lenient(f, {}) or {}).get('totals') or {}
        if t.get('uce') is not None:
            uce += t['uce']
            days += 1
    return {'uce_gwh': round(uce / 1000, 1), 'xray_days': days, 'days_in_month': days_in(month)}


def main():
    report_url = (os.environ.get('REPORT_URL') or '').strip()
    bulletin_url = (os.environ.get('BULLETIN_URL') or '').strip()
    off = load_json_strict(OFFICIAL, {'schema': 1, 'reports': {}})
    off.setdefault('reports', {})
    changed = False

    news = []
    print('Αναφορά περικοπών')
    if report_url:
        if not store_report(report_url, off):
            fail('Η αναφορά δεν κατέβηκε. Έλεγξε το link (πρέπει να ανοίγει το αρχείο, όχι τη σελίδα με τη λίστα).')
        changed = True
    else:
        # αυτόματα: όσοι μήνες (από τον πρώτο με live στοιχεία) έχουν αναφορά στη σελίδα αλλά όχι στο repo
        have = {os.path.basename(f)[:7] for f in glob.glob(f'{VDIR}/orders/*.json')}
        new = [m for m in sorted(find_reports().items()) if m[0] >= FIRST_MONTH and m[0] not in have][:MAX_NEW_REPORTS]
        if not new:
            print('  καμία νέα αναφορά')
        for m, u in new:
            got = store_report(u, off)
            if got:
                news.append(f'αναφορά περικοπών {got}')
                changed = True

    print('Μηνιαίο Δελτίο Ενέργειας')
    url = bulletin_url or find_bulletin()
    if url and not bulletin_url and url.rsplit('/', 1)[-1] == (off.get('bulletin') or {}).get('file'):
        print('  ίδιο Δελτίο με το αποθηκευμένο· καμία λήψη')
        url = None
    if url:
        raw = fetch(url, 'Δελτίου', 100000)
        if not raw:
            fail('Το Δελτίο δεν κατέβηκε. Έλεγξε το link.')
        B = parse_bulletin(pdf_text(raw))
        old = off.get('bulletin') or {}
        months = {**(old.get('months') or {}), **B}     # το νεότερο Δελτίο διορθώνει τους προηγούμενους μήνες
        name = url.rsplit('/', 1)[-1]
        if months != old.get('months') or name != old.get('file'):
            off['bulletin'] = {'file': name, 'url': url, 'months': dict(sorted(months.items()))}
            news.append(f'Δελτίο {name}')
            changed = True
    if changed:
        off['updated'] = dt.datetime.now().astimezone().isoformat(timespec='seconds')
        write_json_atomic(OFFICIAL, off)

    BM = (off.get('bulletin') or {}).get('months') or {}
    have = {os.path.basename(f)[:7] for f in glob.glob(f'{VDIR}/orders/*.json')} | {m for m in BM if m >= FIRST_MONTH}
    out = []
    for m in sorted(have):
        row = {'month': m}
        O = load_json_lenient(f'{VDIR}/orders/{m}.json', None)
        if O:
            row['curtail'] = curtail_stats(m, O['days'])
            row['report_url'] = O.get('report_url')
        row.update(uce_stats(m))
        L = live_stats(m)
        if m in BM and L['live_complete']:
            b = BM[m]
            row.update({k: L[k] for k in ('live_res_system_gwh', 'live_res_network_gwh', 'live_split_filled_hours')})
            row['off_res_system_gwh'] = round(b['res_system'] - b['chp'], 1)   # χωρίς ΣΗΘΥΑ κατανεμόμενων
            row['off_res_network_gwh'] = round(b['res_network'], 1)
            row['off_chp_gwh'] = round(b['chp'], 1)
        out.append(row)
        c = row.get('curtail')
        print(f"{m}: " + (f"ένδειξη με εντολή {c['with_order']}/{c['flagged']}, βαθιές {c['deep_found']}/{c['deep']}" if c else 'χωρίς αναφορά περικοπών')
              + (f" · διανομή live {row['live_res_network_gwh']} / επίσημο {row['off_res_network_gwh']} GWh"
                 f" · μεταφορά live {row['live_res_system_gwh']} / επίσημο {row['off_res_system_gwh']} GWh"
                 if 'off_res_network_gwh' in row else ''))
    prev = load_json_lenient(MONTHLY, {}) or {}
    if prev.get('schema') != 2 or prev.get('months') != out:     # χωρίς αλλαγή, κανένα commit (μόνο για την ώρα)
        write_json_atomic(MONTHLY, {'schema': 2, 'updated': dt.datetime.now().astimezone().isoformat(timespec='seconds'),
                                    'order_min': ORDER_MIN, 'deep_min': DEEP_MIN, 'months': out})
    summary = 'Νέα: ' + ', '.join(news) if news else 'Τίποτα νέο από τον ΑΔΜΗΕ.'
    print(f'✓ έτοιμο · {summary}')
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
            f.write(f'### Μηνιαίος έλεγχος ΑΔΜΗΕ\n\n{summary}\n')


if __name__ == '__main__':
    main()
