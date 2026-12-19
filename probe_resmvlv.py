"""Δοκιμή της κατηγορίας αρχείων RESMVLVPROD του ΑΔΜΗΕ ("certified MV, LV RES injections", μηνιαία).
ΔΕΝ γράφει τίποτα στο repo· μόνο log. Μετά την απάντηση σβήνεται (όπως το probe του D73).

Ερωτήματα:
1. Ποια αρχεία υπάρχουν, για ποιους μήνες, πότε δημοσιεύονται (καθυστέρηση).
2. Τι έχουν μέσα: φύλλα, στήλες, ανάλυση (ώρα / ημέρα / μήνας), μονάδα, τεχνολογίες, ΜΤ / ΧΤ.
3. Το σύνολό τους ταιριάζει με τα «ΑΠΕ Δικτύου» του Δελτίου (monthly.json) ή με τα live;
"""
import io
import json
import os
import time
import zipfile
from datetime import date, timedelta

import pandas as pd
import requests
import urllib3

urllib3.disable_warnings()
CAT = os.environ.get('PROBE_CATEGORY', 'RESMVLVPROD').strip() or 'RESMVLVPROD'
START = os.environ.get('PROBE_START', '2025-01').strip() or '2025-01'
MAX_DL = int(os.environ.get('PROBE_MAX_DOWNLOADS', '3') or 3)
PAUSE = 1.5
API = 'https://www.admie.gr/getOperationMarketFile?dateStart={a}&dateEnd={b}&FileCategory={c}'


def query(a, b, cat=None):
    """Μία ερώτηση στο API, με παύση πριν (ο ΑΔΜΗΕ δίνει 403 σε γρήγορες διαδοχικές ερωτήσεις)
    και μία νέα δοκιμή μετά από 403."""
    url = API.format(a=a, b=b, c=cat or CAT)
    for wait in (PAUSE, 8):
        time.sleep(wait)
        try:
            r = requests.get(url, verify=False, timeout=30)
        except Exception as e:
            return None, str(e)[:120]
        if r.status_code == 403:
            continue
        if r.status_code != 200:
            return None, f'HTTP {r.status_code}'
        try:
            data = r.json()
        except Exception:
            return None, 'όχι JSON: ' + r.text[:80]
        return (data if isinstance(data, list) else [data] if isinstance(data, dict) else []), ''
    return None, 'HTTP 403 (και μετά από αναμονή)'


def windows(start, days):
    """Διαδοχικά διαστήματα `days` ημερών από την αρχή του μήνα start έως σήμερα."""
    a = date(*map(int, start.split('-')), 1)
    today = date.today()
    while a <= today:
        b = min(a + timedelta(days=days - 1), today)
        yield a, b
        a = b + timedelta(days=1)


# 1) Έλεγχος του API με γνωστή κατηγορία: πόσο μεγάλο διάστημα δέχεται;
print('### Έλεγχος του API με το RESMV (γνωστό ημερήσιο αρχείο)\n')
ref = date.today() - timedelta(days=20)
WIN = 1
for days in (1, 3, 7, 15, 31):
    items, err = query(ref, ref + timedelta(days=days - 1), 'RESMV')
    n = len(items) if items is not None else None
    print(f'RESMV, διάστημα {days:>2} ημερών: ' + (f'{n} εγγραφές' if n is not None else f'σφάλμα {err}'))
    if n and n >= max(1, days - 2):
        WIN = days
print(f'→ Χρησιμοποιώ διαστήματα {WIN} ημερών.\n')
if WIN == 1:                       # ημέρα-ημέρα: μόνο οι τελευταίοι ~4 μήνες (≈ 3 λεπτά)
    s4 = date.today() - timedelta(days=120)
    START = max(START, f'{s4:%Y-%m}')

print(f'### Probe {CAT}\n')
print(f'Αναζήτηση από {START} έως σήμερα, σε διαστήματα {WIN} ημερών.\n')
found, first_keys = {}, None
per = {}
for a, b in windows(START, WIN):
    items, err = query(a, b)
    key = f'{a:%Y-%m}'
    if items is None:
        per.setdefault(key, []).append('σφάλμα ' + err)
        continue
    for it in items:
        if not isinstance(it, dict):
            continue
        first_keys = first_keys or it
        p = it.get('file_path') or ''
        if p and p not in found:
            found[p] = (a, it)
    per.setdefault(key, []).append(str(len(items)))
for k, v in per.items():
    print(f'{k}: εγγραφές ανά διάστημα {", ".join(v)}')
print(f'\nΣύνολο διαφορετικών αρχείων: {len(found)}')
if first_keys:
    print('Πεδία μιας εγγραφής του API:')
    print(json.dumps(first_keys, ensure_ascii=False, indent=1)[:1500])
if not found:
    print('\n✗ Καμία εγγραφή από το API. Δοκιμή με μαντεμένες διευθύνσεις (όπως τα ημερήσια αρχεία).')
    base = 'https://www.admie.gr/sites/default/files/attached-files/type-file'
    t = date.today()
    for k in range(1, 7):                                  # οι 6 τελευταίοι μήνες
        y, m = (t.year, t.month - k) if t.month > k else (t.year - 1, t.month - k + 12)
        first = date(y, m, 1)
        last = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
        for d in (first, last):
            for f in (1, 2):                               # φάκελος = μήνας δημοσίευσης (+1, +2)
                fy, fm = (y, m + f) if m + f <= 12 else (y + 1, m + f - 12)
                for v in ('01',):
                    url = f'{base}/{fy}/{fm:02d}/{d:%Y%m%d}_{CAT}_{v}.xls'
                    time.sleep(PAUSE)
                    try:
                        code = requests.head(url, verify=False, timeout=15, allow_redirects=True).status_code
                    except Exception as e:
                        code = str(e)[:60]
                    if code == 200:
                        print(f'✓ {url}')
                        found[url] = (first, {'file_path': url})
        print(f'{y}-{m:02d}: δοκιμάστηκε')
    if not found:
        print('✗ Ούτε με μαντεμένες διευθύνσεις.')
        raise SystemExit(0)

print('\n| Μήνας αναζήτησης | Αρχείο | Πεδία ημερομηνίας |')
print('|---|---|---|')
for p, (a, it) in sorted(found.items(), key=lambda x: x[1][0]):
    dates = {k: v for k, v in it.items() if 'date' in k.lower() or 'time' in k.lower()}
    print(f'| {a:%Y-%m} | {os.path.basename(p)} | {dates} |')


def describe(raw, name):
    print(f'\n================ {name} ({len(raw):,} bytes) ================')
    if raw[:2] == b'PK' and not name.lower().endswith(('.xlsx', '.xlsm')):
        z = zipfile.ZipFile(io.BytesIO(raw))
        print('ZIP με:', z.namelist()[:20])
        for n in z.namelist()[:2]:
            describe(z.read(n), n)
        return
    if name.lower().endswith(('.csv', '.txt')):
        print(raw[:3000].decode('utf-8', 'replace'))
        return
    try:
        book = pd.read_excel(io.BytesIO(raw), sheet_name=None, header=None,
                             engine='calamine')
    except Exception as e:
        print('Δεν διαβάστηκε ως Excel:', str(e)[:200])
        print(raw[:400])
        return
    for sh, df in book.items():
        print(f'\n--- Φύλλο «{sh}»: {df.shape[0]} γραμμές × {df.shape[1]} στήλες')
        with pd.option_context('display.width', 250, 'display.max_columns', 40,
                               'display.max_colwidth', 28):
            print(df.head(25).to_string())
            if df.shape[0] > 25:
                print('...')
                print(df.tail(6).to_string())
        num = df.apply(pd.to_numeric, errors='coerce')
        tot = num.sum(numeric_only=True)
        tot = tot[tot.abs() > 0]
        print('Αθροίσματα αριθμητικών στηλών (πρώτες 30):')
        print(tot.head(30).round(1).to_string())
        print('Σύνολο όλων των αριθμών του φύλλου:', round(float(num.sum().sum()), 1))


def official():
    try:
        m = json.load(open('data/validation/monthly.json'))['months']
        return {r['month']: r for r in m}
    except Exception:
        return {}


OFF = official()
picks = sorted(found.items(), key=lambda x: x[1][0])
picks = picks[-MAX_DL:] if len(picks) > MAX_DL else picks
for p, (a, it) in picks:
    url = p if p.startswith('http') else 'https://www.admie.gr' + p
    try:
        r = requests.get(url, verify=False, timeout=60)
        print(f'\nΛήψη {url} → HTTP {r.status_code}')
        if r.status_code == 200:
            describe(r.content, os.path.basename(p))
    except Exception as e:
        print(f'\nΛήψη {url} → σφάλμα {str(e)[:150]}')

print('\n### Για σύγκριση: ΑΠΕ Δικτύου (GWh) από το Δελτίο και από τα live')
print('| Μήνας | Δελτίο | live |')
print('|---|---|---|')
for k, r in sorted(OFF.items()):
    print(f"| {k} | {r.get('off_res_network_gwh')} | {r.get('live_res_network_gwh')} |")
print('\nΤέλος. Το probe δεν άλλαξε τίποτα στο repo.')
