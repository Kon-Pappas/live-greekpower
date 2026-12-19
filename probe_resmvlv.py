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
import zipfile
from datetime import date, timedelta

import pandas as pd
import requests
import urllib3

urllib3.disable_warnings()
CAT = os.environ.get('PROBE_CATEGORY', 'RESMVLVPROD').strip() or 'RESMVLVPROD'
START = os.environ.get('PROBE_START', '2025-01').strip() or '2025-01'
MAX_DL = int(os.environ.get('PROBE_MAX_DOWNLOADS', '3') or 3)
API = 'https://www.admie.gr/getOperationMarketFile?dateStart={a}&dateEnd={b}&FileCategory={c}'


def months(start):
    y, m = map(int, start.split('-'))
    today = date.today()
    while (y, m) <= (today.year, today.month):
        a = date(y, m, 1)
        b = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
        yield a, min(b, today)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def query(a, b):
    url = API.format(a=a, b=b, c=CAT)
    try:
        r = requests.get(url, verify=False, timeout=30)
        if r.status_code != 200:
            return None, f'HTTP {r.status_code}'
        data = r.json()
        return (data if isinstance(data, list) else [data] if isinstance(data, dict) else []), ''
    except Exception as e:
        return None, str(e)[:120]


print(f'### Probe {CAT}\n')
print(f'Αναζήτηση ανά μήνα από {START} έως σήμερα.\n')
found, first_keys = {}, None
for a, b in months(START):
    items, err = query(a, b)
    if items is None:
        print(f'{a:%Y-%m}: σφάλμα {err}')
        continue
    for it in items:
        if not isinstance(it, dict):
            continue
        first_keys = first_keys or it
        p = it.get('file_path') or ''
        if p and p not in found:
            found[p] = (a, it)
    print(f'{a:%Y-%m}: {len(items)} εγγραφές')

print(f'\nΣύνολο διαφορετικών αρχείων: {len(found)}')
if first_keys:
    print('Πεδία μιας εγγραφής του API:')
    print(json.dumps(first_keys, ensure_ascii=False, indent=1)[:1500])
if not found:
    print('\n✗ Καμία εγγραφή. Η κατηγορία δεν δίνει αρχεία από το API για αυτό το διάστημα.')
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
