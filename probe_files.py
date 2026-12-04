"""Έλεγχος: έχει ο ΑΔΜΗΕ κατηγορία αρχείων για τις μηνιαίες αναφορές περικοπών ΑΠΕ; (D73)
ΔΕΝ γράφει τίποτα στο repo· μόνο log. Δοκιμάζει:
  1) τη λίστα κατηγοριών του ΑΔΜΗΕ (getFiletypeInfoEN / getFiletypeInfo), αν υπάρχει,
  2) το api αρχείων που χρησιμοποιεί ήδη το X-Ray (getOperationMarketFile) με υποψήφιες κατηγορίες,
  3) τις υποψήφιες διευθύνσεις της αναφοράς Νοεμβρίου/Οκτωβρίου (μόνο αν απαντούν, όχι λήψη)."""
import json
import requests
import urllib3

urllib3.disable_warnings()
H = {'User-Agent': 'live-greekpower-bot (Mozilla/5.0)', 'Accept': 'application/json'}
KEYS = ('curtail', 'περιορ', 'restrict', 'limit', 'res', 'απε', 'monthly', 'μηνιαί', 'mix')


def get(url, **kw):
    try:
        r = requests.get(url, headers=H, timeout=30, verify=False, **kw)
        return r.status_code, r
    except Exception as e:
        return f'{type(e).__name__}', None


print('=== 1) Λίστα κατηγοριών ===')
for url in ('https://www.admie.gr/getFiletypeInfoEN', 'https://www.admie.gr/getFiletypeInfo',
            'https://www.admie.gr/getFiletypeInfoGR'):
    code, r = get(url)
    print(url, '→', code, (len(r.content) if r is not None else ''))
    if r is not None and code == 200:
        try:
            data = r.json()
        except Exception:
            print('   όχι JSON:', r.text[:200].replace('\n', ' '))
            continue
        items = data if isinstance(data, list) else data.get('data', data) if isinstance(data, dict) else []
        print('   κατηγορίες:', len(items) if hasattr(items, '__len__') else '?')
        for it in (items if isinstance(items, list) else []):
            s = json.dumps(it, ensure_ascii=False)
            if any(k in s.lower() for k in KEYS):
                print('   ★', s[:300])
        print('   πρώτες 3:', json.dumps(items[:3] if isinstance(items, list) else items, ensure_ascii=False)[:600])

print('\n=== 2) getOperationMarketFile με υποψήφιες κατηγορίες (1/4 – 4/12/2026) ===')
CANDS = ['RESCurtailments', 'RESCurtailment', 'Curtailments', 'CurtailmentReport', 'RESInjectionLimitations',
         'RESLimitations', 'RESRestrictions', 'InjectionLimitations', 'MonthlyRESCurtailment',
         'MonthlyEnergyMix', 'EnergyMix', 'MonthlyEnergyBalance', 'RESMV', 'ISP2ISPResults']
for c in CANDS:
    code, r = get('https://www.admie.gr/getOperationMarketFile',
                  params={'dateStart': '2026-04-01', 'dateEnd': '2026-12-04', 'FileCategory': c})
    n, ex = '', ''
    if r is not None and code == 200:
        try:
            d = r.json(); d = d if isinstance(d, list) else [d]
            n = len(d); ex = (d[0].get('file_path') if d and isinstance(d[0], dict) else '') or ''
        except Exception:
            n = 'όχι JSON'
    print(f'{c:28s} → {code} · αρχεία: {n} · {ex[:120]}')

print('\n=== 3) Υποψήφιες διευθύνσεις αναφοράς (HEAD) ===')
for m, folder in (('October', '2026-11'), ('October', '2026-12'), ('November', '2026-12')):
    for suf in ('', '_0'):
        for ext in ('html', 'xlsx'):
            url = f'https://www.admie.gr/sites/default/files/{folder}/curtailment_report_{m}_2026{suf}.{ext}'
            try:
                r = requests.head(url, headers=H, timeout=20, verify=False, allow_redirects=True)
                if r.status_code == 200:
                    print('   ✓', url, r.headers.get('content-length'))
            except Exception:
                pass
print('τέλος')
