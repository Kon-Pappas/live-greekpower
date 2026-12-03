"""Νέα δομή δεδομένων (schema v1) — ένα αρχείο ανά ημέρα και ανά πηγή.

    data/manifest.json          ← γράφει ΜΟΝΟ το scraper
    data/records.json           ← γράφει ΜΟΝΟ το scraper (ίδια μορφή με πριν)
    data/live/YYYY-MM-DD.json   ← γράφει ΜΟΝΟ το scraper
    data/xray/YYYY-MM-DD.json   ← γράφει ΜΟΝΟ το xray_builder
    data/entsoe/YYYY-MM-DD.json ← γράφει ΜΟΝΟ το entsoe_builder

Κάθε αρχείο έχει έναν μόνο «συγγραφέα», ώστε τα δύο workflows να μην
αγγίζουν ποτέ το ίδιο αρχείο και το git rebase να περνά πάντα καθαρά (D04).

Συμβάσεις:
- hr = 1..24 όπως στον ΑΔΜΗΕ: hr 1 = 00:00–01:00 ώρα Ελλάδας
  (23 ή 25 ώρες τις ημέρες αλλαγής ώρας).
- null ≠ 0: null σημαίνει «δεν υπάρχει τιμή», 0 σημαίνει «μετρήθηκε μηδέν».
- Όλες οι ενέργειες σε MWh ανά ώρα, οι τιμές σε €/MWh.
"""
import os
from collections import defaultdict
from datetime import datetime, timedelta

import pytz

from jsonio import load_json_strict, load_json_lenient, write_json_atomic

SCHEMA = 1
ATHENS = pytz.timezone('Europe/Athens')
DATA_DIR = 'data'
LIVE_DIR = os.path.join(DATA_DIR, 'live')
XRAY_DIR = os.path.join(DATA_DIR, 'xray')
ENTSOE_DIR = os.path.join(DATA_DIR, 'entsoe')
RECORDS_PATH = os.path.join(DATA_DIR, 'records.json')
MANIFEST_PATH = os.path.join(DATA_DIR, 'manifest.json')

# Ονόματα διασυνδέσεων του ΑΔΜΗΕ → κωδικοί ISO
COUNTRY_MAP = {'ΑΛΒΑΝΙΑ': 'AL', 'ΒΟΥΛΓΑΡΙΑ': 'BG', 'ΙΤΑΛΙΑ': 'IT', 'ΤΟΥΡΚΙΑ': 'TR', 'FYROM': 'MK'}


# ---------------------------------------------------------------------
# Βοηθητικά
# ---------------------------------------------------------------------

def iso_date(date8):
    """'20261018' → '2026-10-18'"""
    return f"{date8[:4]}-{date8[4:6]}-{date8[6:8]}"


def now_athens_iso():
    return datetime.now(ATHENS).replace(microsecond=0).isoformat()


def r1(v):
    """Στρογγυλοποίηση σε 1 δεκαδικό, κρατώντας το None."""
    return None if v is None else round(float(v), 1)


def _sum(values):
    """Άθροισμα που αγνοεί τα None· None αν δεν υπάρχει καμία τιμή."""
    vals = [v for v in values if v is not None]
    return round(sum(vals), 1) if vals else None


def _valid_hr(hr):
    try:
        hr = int(hr)
    except (TypeError, ValueError):
        return None
    return hr if 1 <= hr <= 25 else None


def day_path(folder, date8):
    return os.path.join(folder, iso_date(date8) + '.json')


def list_days(folder):
    if not os.path.isdir(folder):
        return []
    return sorted(f[:-5] for f in os.listdir(folder) if f.endswith('.json') and len(f) == 15)


# ---------------------------------------------------------------------
# LIVE (ΑΔΜΗΕ portal)
# ---------------------------------------------------------------------

def flows_from_inter(inter, imports, exports):
    """Ροές ανά χώρα από τα στοιχεία διασυνδέσεων του IPTO Analytics ({ΧΩΡΑ_IMP / ΧΩΡΑ_EXP: MWh}) και έλεγχος
    ότι το άθροισμά τους ταιριάζει με τα επίσημα σύνολα (±1 MWh). Χωρίς στοιχεία: (None, None), όχι «ασυμφωνία».
    Κοινή για το ωριαίο scrape και τη συμπλήρωση του ιστορικού (D61, D64)."""
    if not inter:
        return None, None
    flows = {}
    for gr_name, code in COUNTRY_MAP.items():
        imp = inter.get(f'{gr_name}_IMP')
        exp = inter.get(f'{gr_name}_EXP')
        flows[code] = {'imp': r1(imp), 'exp': r1(abs(exp)) if exp is not None else None}
    flows_imp = sum((f['imp'] or 0) for f in flows.values())
    flows_exp = sum((f['exp'] or 0) for f in flows.values())
    return flows, (abs(flows_imp - (imports or 0)) <= 1 and abs(flows_exp - (exports or 0)) <= 1)


def normalize_live_hour(rec):
    """Μια ωριαία εγγραφή του ΑΔΜΗΕ (όπως τη φέρνει το scraper) → μορφή v1."""
    m = rec.get('production_mix') or {}
    inter = rec.get('interconnections_mwh') or {}

    total = m.get('TOTAL_PROD')
    demand = rec.get('demand_mwh')
    has_data = (total or 0) > 0 or (demand or 0) > 0

    out = {
        'hr': _valid_hr(rec.get('target_hour')),
        'has_data': has_data,
        'dam_price': r1(rec.get('dam_price_eur')),
        'fetched': rec.get('fetch_timestamp'),
        'source': rec.get('source') or 'iptoanalytics',   # D50· οι παλιές εγγραφές ήρθαν όλες από τον iptoanalytics
        # Ροή προς την Κρήτη όπως τη δίνει ο ΑΔΜΗΕ ('CRETE LOAD' = AC + DC· αρνητικό = προς την Κρήτη).
        # Το live φορτίο την περιέχει (D41)· κενό όταν ο ΑΔΜΗΕ δεν τη δίνει.
        'crete_flow': r1(m.get('CRETE LOAD')) if has_data else None,
    }
    if not has_data:
        # Ώρα που δεν έχει γίνει ακόμα (ή χωρίς δημοσίευση): μόνο η τιμή DAM.
        out.update({'gen': None, 'imports': None, 'exports': None, 'flows': None,
                    'flows_match': None, 'storage': None, 'pumping': None,
                    'demand': None, 'balance_ok': None})
        return out

    gen = {
        'lignite': r1(m.get('TOTAL LIGNITE') or 0),
        'gas': r1(m.get('TOTAL GAS') or 0),
        'hydro': r1(m.get('TOTAL HYDRO') or 0),
        'res': r1(m.get('RES_PROD') or 0),
        'total': r1(total or 0),
        # D55: ΑΠΕ μεταφοράς (RES_SYSTEM) και διανομής, μέση + χαμηλή τάση (RES_NETWORK), όπως τα δίνει ο ΑΔΜΗΕ.
        # Άθροισμα = res. null όταν η πηγή δεν τα δίνει (π.χ. παλιές εγγραφές), ποτέ 0.
        'res_system': r1(m['RES_SYSTEM']) if m.get('RES_SYSTEM') is not None else None,
        'res_network': r1(m['RES_NETWORK']) if m.get('RES_NETWORK') is not None else None,
    }

    # Ροές ανά χώρα: μόνο η παλιά πηγή τις δίνει (D50). Χωρίς αυτές: flows = None, όχι «ασυμφωνία».

    # Επίσημα σύνολα του ΑΔΜΗΕ. Με αυτά ο ισολογισμός κλείνει σε 735/735 ώρες
    # (έλεγχος 18/10/2026)· το άθροισμα ανά χώρα αποκλίνει σε 2.
    imports = r1(m.get('TOTAL IMPORTS') or 0)
    exports = r1(abs(m.get('TOTAL EXPORTS') or 0))
    flows, flows_match = flows_from_inter(inter, imports, exports)

    storage = {'dis': r1(m.get('STORAGE_INJECTION') or 0),
               'chg': r1(abs(m.get('STORAGE_ABSORPTION') or 0))}
    pumping = r1(m.get('ΣΥΝΟΛΙΚΗ ΑΝΤΛΗΣΗ') or 0)

    # Ζήτηση = ισολογισμός (παραγωγή + εισαγωγές − εξαγωγές + εκφόρτιση − φόρτιση − άντληση).
    # Αν ο ΑΔΜΗΕ δίνει TOTAL_LOAD, ελέγχουμε ότι συμφωνεί.
    balance = gen['total'] + imports - exports + storage['dis'] - storage['chg'] - pumping
    out.update({
        'gen': gen,
        'imports': imports,
        'exports': exports,
        'flows': flows,
        'flows_match': flows_match,
        # D61: από πού ήρθαν οι ροές ανά χώρα (iptoanalytics, και όταν η ώρα ήρθε από το admie.gr)
        'flows_source': ((rec.get('flows_source') or rec.get('source') or 'iptoanalytics') if flows else None),
        'storage': storage,
        'pumping': pumping,
        'demand': r1(demand) if demand else r1(balance),
        'balance_ok': (abs(demand - balance) <= 1) if demand else None,
    })
    return out


def live_day_totals(hours):
    data = [h for h in hours if h['has_data']]
    prices = [h['dam_price'] for h in hours if h['dam_price'] is not None]
    if not data:
        return {'hours_with_data': 0,
                'dam_price_avg': round(sum(prices) / len(prices), 2) if prices else None}
    return {
        'hours_with_data': len(data),
        'gen': {**{k: _sum(h['gen'][k] for h in data) for k in ['lignite', 'gas', 'hydro', 'res', 'total']},
                # D55: σύνολο ημέρας μόνο αν το έχουν ΟΛΕΣ οι ώρες με δεδομένα· αλλιώς null (όχι μερικό άθροισμα)
                **{k: (_sum(h['gen'].get(k) for h in data) if all(h['gen'].get(k) is not None for h in data) else None)
                   for k in ['res_system', 'res_network']}},
        'imports': _sum(h['imports'] for h in data),
        'exports': _sum(h['exports'] for h in data),
        'storage': {k: _sum(h['storage'][k] for h in data) for k in ['dis', 'chg']},
        'pumping': _sum(h['pumping'] for h in data),
        'demand': _sum(h['demand'] for h in data),
        'dam_price_avg': round(sum(prices) / len(prices), 2) if prices else None,
        'crete_flow': _sum(h.get('crete_flow') for h in data),
        'hours_flows_mismatch': sum(1 for h in data if h['flows_match'] is False),
        'hours_balance_off': sum(1 for h in data if h['balance_ok'] is False),
        'sources': {src: sum(1 for h in data if h.get('source') == src) for src in sorted({h.get('source') for h in data if h.get('source')})},
    }


# ---------------------------------------------------------------------
# D58: ένδειξη πιθανής περικοπής ΑΠΕ μεταφοράς (μελέτη ROADMAP, επαλήθευση με τις επίσημες εντολές
# περιορισμού του ΑΔΜΗΕ, Μάιος–Σεπτέμβριος 2026: σωστή ≈ 8 φορές στις 10 όταν σημαίνει).
# Για κάθε ώρα 11:00–15:00: λόγος ΑΠΕ μεταφοράς / διανομής, έναντι του λόγου της ίδιας μέρας στις 09:00–10:00,
# διορθωμένου με τη φυσιολογική μεσημεριανή αναλογία των τελευταίων 30 ημερών (ώρες με τιμή > 20 €).
# Πτώση > 15 % → «πιθανή περικοπή». Μόνο ένδειξη· η απουσία της ΔΕΝ σημαίνει ότι δεν έγινε περικοπή.
# ---------------------------------------------------------------------
CURTAIL_THRESHOLD = 0.15
CURTAIL_HOURS = (12, 13, 14, 15, 16)    # hr = ώρα λήξης: 11:00–12:00 … 15:00–16:00 (D72: +15:00–16:00)
# D72: η 15:00–16:00 έχει δικό της «κανονικό σχήμα» (ο λόγος αλλάζει γρήγορα όσο πέφτει ο ήλιος) και χαμηλότερο
# κατώφλι διανομής· χωρίς αρκετές ώρες αναφοράς δεν αξιολογείται (όχι προεπιλογή). Μετά τις 16:00 η ένδειξη δεν
# είναι αξιόπιστη (μελέτη Απρ–Οκτ 2026, ROADMAP): 16–17 εντολή στο 62%, 17–18 50%, 18–19 26%.
CURTAIL_LATE = {16: {'net_min': 500, 'shape_net_min': 800}}
CURTAIL_SHAPE_DEFAULT = 0.85            # διάμεσος Μαΐου–Σεπτεμβρίου 2026 (0,80–0,89), όταν λείπει ιστορικό


def _split(h):
    g = h.get('gen') or {}
    return g.get('res_system'), g.get('res_network')


def curtail_shape(date8, days=30):
    """Φυσιολογική μεσημεριανή αναλογία (λόγος 12:00–15:00 / λόγος 09:00–10:00) στις προηγούμενες ημέρες,
    σε ώρες με τιμή > 20 € και διανομή > 2.500 MWh. None αν λιγότερες από 5 ώρες."""
    d0 = datetime.strptime(date8, '%Y%m%d')
    vals = []
    for k in range(1, days + 1):
        doc = load_json_lenient(day_path(LIVE_DIR, (d0 - timedelta(days=k)).strftime('%Y%m%d')), None)
        if not doc:
            continue
        H = {h['hr']: h for h in doc.get('hours', []) if h.get('has_data')}
        b = H.get(10)
        bs, bn = _split(b) if b else (None, None)
        if bs is None or not bn or bn <= 300:
            continue
        for hr in (13, 14, 15):
            h = H.get(hr)
            if not h:
                continue
            s_, n_ = _split(h)
            if s_ is None or not n_ or n_ <= 2500 or h.get('dam_price') is None or h['dam_price'] <= 20:
                continue
            vals.append((s_ / n_) / (bs / bn))
    if len(vals) < 5:
        return None
    vals.sort()
    return vals[len(vals) // 2]


def curtail_shape_hour(date8, hr, net_min, days=30):
    """D72: κανονική αναλογία (λόγος της ώρας hr / λόγος 09:00–10:00) για μία απογευματινή ώρα, στις προηγούμενες
    ημέρες, σε ώρες με τιμή > 20 € και διανομή > net_min. None αν λιγότερες από 5 ημέρες."""
    d0 = datetime.strptime(date8, '%Y%m%d')
    vals = []
    for k in range(1, days + 1):
        doc = load_json_lenient(day_path(LIVE_DIR, (d0 - timedelta(days=k)).strftime('%Y%m%d')), None)
        if not doc:
            continue
        H = {h['hr']: h for h in doc.get('hours', []) if h.get('has_data')}
        b, h = H.get(10), H.get(hr)
        if not b or not h:
            continue
        bs, bn = _split(b)
        s_, n_ = _split(h)
        if bs is None or not bn or bn <= 300 or s_ is None or not n_ or n_ <= net_min:
            continue
        if h.get('dam_price') is None or h['dam_price'] <= 20:
            continue
        vals.append((s_ / n_) / (bs / bn))
    if len(vals) < 5:
        return None
    vals.sort()
    return vals[len(vals) // 2]


ISP_DIR = os.path.join(DATA_DIR, 'isp')
ISP_SURPLUS_MIN = 1.0                   # MWh· όπως SURPLUS_HOUR_MIN_MWH στο BESS


def load_isp_surplus(date8):
    """{ώρα Ελλάδας hr: MWh} από το data/isp/<ημέρα>.json (D59), ή None όταν δεν υπάρχει."""
    doc = load_json_lenient(day_path(ISP_DIR, date8), None)
    if not doc or not isinstance(doc.get('surplus_mwh'), dict):
        return None
    return {int(k): v for k, v in doc['surplus_mwh'].items()}


def add_curtail_hints(date8, hours):
    """Βάζει σε κάθε ώρα `curtail_hint` = {'drop', 'flag', 'case'} (ή None όταν δεν αξιολογείται) και `isp_surplus`.
    case (D59): 'A' ένδειξη ΚΑΙ πλεόνασμα στο ISP2· 'B' ένδειξη ΧΩΡΙΣ πλεόνασμα (πιθανώς άλλη αιτία· δεν λέγεται
    «περικοπή»)· None όταν δεν υπάρχει ISP2 για την ημέρα. Επιστρέφει τις ώρες με ένδειξη που ΔΕΝ είναι 'B'."""
    isp = load_isp_surplus(date8)
    for h in hours:
        h['isp_surplus'] = (isp.get(h['hr']) if isp is not None else None)
    shape = curtail_shape(date8) or CURTAIL_SHAPE_DEFAULT
    H = {h['hr']: h for h in hours}
    b = H.get(10)
    bs, bn = _split(b) if b and b.get('has_data') else (None, None)
    flagged = []
    for h in hours:
        h['curtail_hint'] = None
        if h['hr'] not in CURTAIL_HOURS or not h.get('has_data') or bs is None or not bn or bn <= 300:
            continue
        s_, n_ = _split(h)
        late = CURTAIL_LATE.get(h['hr'])
        if s_ is None or not n_ or n_ <= (late['net_min'] if late else 1500):
            continue
        sh = curtail_shape_hour(date8, h['hr'], late['shape_net_min']) if late else shape
        if sh is None:
            continue
        drop = 1 - (s_ / n_) / ((bs / bn) * sh)
        flag = drop > CURTAIL_THRESHOLD
        case = None
        if flag and h['isp_surplus'] is not None:
            case = 'A' if h['isp_surplus'] > ISP_SURPLUS_MIN else 'B'
        h['curtail_hint'] = {'drop': round(drop, 3), 'flag': flag, 'case': case}
        if flag and case != 'B':
            flagged.append(h['hr'])
    return flagged


def isp_hours(hours):
    """Ώρες με πλεόνασμα στο ISP2 (D59)."""
    return [h['hr'] for h in hours if (h.get('isp_surplus') or 0) > ISP_SURPLUS_MIN]


# ---------------------------------------------------------------------
# D68: τιμή αγοράς επόμενης ημέρας από το ENTSO-E (A44, 15λεπτα· price_builder.py)
# Ωριαία τιμή = μέσος όρος των 4 15λεπτων της ώρας (ώρα Ελλάδας, ίδια φυσική ώρα με τον ΑΔΜΗΕ).
# Μέση ημέρας = μέση της ΗΜΕΡΑΣ ΑΓΟΡΑΣ (CET, 01:00–01:00 ώρα Ελλάδας), όπως ΕΧΕ/ENTSO-E/BESS.
# Εφεδρεία: η ωριαία τιμή του admie.gr (ακέραια) για ώρα που έχει γίνει. Τα 0 του ENTSO-E τα ελέγχει το
# price_builder απέναντι στον ΑΔΜΗΕ (D68): όσα δεν επιβεβαιώνονται φτάνουν εδώ ως κενά.
# ---------------------------------------------------------------------
PRICE_DIR = os.path.join(DATA_DIR, 'price')
BRUSSELS = pytz.timezone('Europe/Brussels')
PRICE_CHECK_TOL = 0.6      # ο ΑΔΜΗΕ δίνει την ωριαία τιμή στρογγυλεμένη σε ακέραιο


def _price_file(date8, cache):
    if date8 not in cache:
        cache[date8] = load_json_strict(day_path(PRICE_DIR, date8), None)
    return cache[date8]


def entsoe_hour_prices(date8, n_hours, cache=None):
    """{hr: τιμή ή None} για τις ώρες Ελλάδας 1…n_hours της ημέρας date8."""
    cache = {} if cache is None else cache
    d0 = ATHENS.localize(datetime.strptime(date8, "%Y%m%d")).astimezone(pytz.utc)
    out = {}
    for hr in range(1, n_hours + 1):
        t = d0 + timedelta(hours=hr - 1)
        qs = []
        for k in range(4):
            tq = t + timedelta(minutes=15 * k)
            md = tq.astimezone(BRUSSELS).strftime("%Y%m%d")
            f = _price_file(md, cache)
            if not f:
                break
            s = datetime.strptime(f['start_utc'], "%Y-%m-%dT%H:%MZ").replace(tzinfo=pytz.utc)
            i = int((tq - s).total_seconds() // 900)
            v = f['quarters'][i] if 0 <= i < len(f['quarters']) else None
            if v is None:
                break
            qs.append(v)
        out[hr] = round(sum(qs) / 4, 2) if len(qs) == 4 else None
    return out


def n_hours_of(date8):
    d = datetime.strptime(date8, "%Y%m%d")
    a = ATHENS.localize(d); b = ATHENS.localize(d + timedelta(days=1))
    return int(round((b - a).total_seconds() / 3600))


def apply_prices(date8, hours, totals, cache=None):
    """Βάζει στις ώρες την τιμή του ENTSO-E (εφεδρεία: admie.gr) και γράφει totals.price + dam_price_avg."""
    cache = {} if cache is None else cache
    n = n_hours_of(date8)
    ent = entsoe_hour_prices(date8, n, cache)
    diffs = []
    for h in hours:
        if 'dam_price_admie' not in h:
            h['dam_price_admie'] = h.get('dam_price')
        a, e = h['dam_price_admie'], ent.get(h['hr'])
        if e is not None:
            h['dam_price'], h['dam_price_src'] = e, 'entsoe'
            if a is not None:
                diffs.append(abs(a - e))
        elif a is not None:
            h['dam_price'], h['dam_price_src'] = a, 'admie'
        else:
            h['dam_price'], h['dam_price_src'] = None, None
    by_hr = {h['hr']: h for h in hours}
    strip = []
    for hr in range(1, n + 1):
        p = ent.get(hr)
        if p is None and hr in by_hr:
            p = by_hr[hr]['dam_price']
        strip.append(p)
    mkt = _price_file(date8, cache)
    totals['dam_price_avg'] = mkt['avg'] if mkt and mkt.get('complete') else None
    totals['price'] = {
        'source': 'entsoe' if any(v is not None for v in ent.values()) else 'admie',
        'hours': strip,                                   # όλες οι ώρες Ελλάδας (κενό = δεν υπάρχει τιμή)
        'complete': all(v is not None for v in strip),
        'market_avg': totals['dam_price_avg'],
        'market_complete': bool(mkt and mkt.get('complete')),
        'check_admie': {'hours': len(diffs), 'max_diff': round(max(diffs), 2) if diffs else None,
                        'off': sum(1 for x in diffs if x > PRICE_CHECK_TOL)},
    }


LIVE_SOURCE_TEXT = {'admie.gr': 'www.admie.gr (production_fuel_hourly, ipto-analytics/overview)',
                    'iptoanalytics': 'ADMIE iptoanalytics market portal (prodmixandload, dayaheadmarket, scadainterflows)'}


def live_source_text(hours):
    """D71: το κείμενο `source` της ημέρας από τις πραγματικές πηγές των ωρών (πριν ήταν σταθερό κείμενο)."""
    hs = [h for h in hours if h.get('has_data')]
    if not hs:
        return 'no data yet'
    cnt = {}
    for h in hs:
        cnt[h.get('source') or 'iptoanalytics'] = cnt.get(h.get('source') or 'iptoanalytics', 0) + 1
    parts = [f"{LIVE_SOURCE_TEXT.get(k, k)}: {v} h" for k, v in sorted(cnt.items(), key=lambda kv: -kv[1])]
    fl = {h.get('flows_source') for h in hs if h.get('flows_source')}
    if fl:
        parts.append('per-country flows: ' + ', '.join(sorted(fl)))
    pr = {h.get('dam_price_src') for h in hs if h.get('dam_price_src')}
    if pr:
        parts.append('day-ahead price: ' + ', '.join('ENTSO-E A44' if x == 'entsoe' else 'ADMIE' for x in sorted(pr)))
    return '; '.join(parts)


def write_live_days(raw_records, dates8):
    """Γράφει data/live/<ημέρα>.json για κάθε ημέρα του dates8,
    από τις (ήδη συγχωνευμένες) ωριαίες εγγραφές του scraper."""
    by_date = defaultdict(dict)
    for rec in raw_records:
        hr = _valid_hr(rec.get('target_hour'))
        if rec.get('date') in dates8 and hr:
            # Αν υπάρχουν διπλές εγγραφές για μια ώρα (K17):
            # κρατάμε την πιο πρόσφατη λήψη, όπως και η σημερινή σελίδα.
            prev = by_date[rec['date']].get(hr)
            if prev is None or (rec.get('fetch_timestamp') or '') >= (prev.get('fetch_timestamp') or ''):
                by_date[rec['date']][hr] = rec
    price_cache = {}
    for date8 in sorted(dates8):
        if date8 not in by_date:
            continue
        hours = [normalize_live_hour(by_date[date8][hr]) for hr in sorted(by_date[date8])]
        flagged = add_curtail_hints(date8, hours)     # D58, D59
        totals = live_day_totals(hours)
        totals['curtail_hint_hours'] = flagged
        totals['curtail_other_hours'] = [h['hr'] for h in hours if (h.get('curtail_hint') or {}).get('case') == 'B']
        totals['isp_surplus_hours'] = isp_hours(hours)
        apply_prices(date8, hours, totals, price_cache)          # D68
        write_json_atomic(day_path(LIVE_DIR, date8), {
            'schema': SCHEMA,
            'date': iso_date(date8),
            'source': live_source_text(hours),                 # D71
            'updated': now_athens_iso(),
            'totals': totals,
            'hours': hours,
        })
    print(f"✓ Live day files: {len([d for d in dates8 if d in by_date])} ημέρες.")


# ---------------------------------------------------------------------
# X-RAY (αρχεία ΑΔΜΗΕ, D-1/D-2) + UCE
# ---------------------------------------------------------------------

XRAY_FIELDS = ['big_hydro', 'small_hydro', 'solar', 'wind', 'biomass', 'cogen', 'other_res']


# «Φυσική καθαρή» = μεγάλα + μικρά υδροηλεκτρικά + φ/β + αιολικά + βιομάζα (D30).
# Η συμπαραγωγή (ΣΗΘΥΑ) ΔΕΝ είναι καθαρή· ο ΑΔΜΗΕ όμως τη μετρά μέσα στο live «ΑΠΕ»
# (το SCADA 'TOTAL RES' περιέχει τις μονάδες CG). Γι' αυτό αφαιρείται ΚΑΙ από τις δύο
# πλευρές, ώστε να αλληλοαναιρείται και να μη φουσκώνει το UCE.
PHYS_CLEAN_FIELDS = ['big_hydro', 'small_hydro', 'solar', 'wind', 'biomass']
XRAY_SYSTEM_FIELDS = ['crete_ac', 'crete_dc', 'crete_flow', 'scada_net_load']


def _derive_xray(h, live_hour):
    """Συμπληρώνει phys_clean, live_clean, uce σε μια ώρα X-Ray (μορφή v1)."""
    h['phys_clean'] = r1(sum((h.get(k) or 0) for k in PHYS_CLEAN_FIELDS))
    if live_hour and live_hour.get('has_data'):
        h['live_clean'] = r1(live_hour['gen']['res'] + live_hour['gen']['hydro'] - (h.get('cogen') or 0))
        # UCE ΜΕ ΠΡΟΣΗΜΟ (K03): αρνητικό = τα εκ των υστέρων δείχνουν περισσότερη καθαρή από το live.
        h['uce'] = r1(h['live_clean'] - h['phys_clean'])
    else:
        h['live_clean'] = None
        h['uce'] = None
    return h


def normalize_xray_hour(rec, live_hour):
    out = {'hr': _valid_hr(rec.get('target_hour'))}
    for k in XRAY_FIELDS:
        out[k] = r1(rec.get(k))
    out['bess_dis'] = r1(rec.get('bess_disch'))
    out['bess_chg'] = r1(rec.get('bess_chg'))
    out['pumping'] = r1(rec.get('pump'))
    out['mcp'] = r1(rec.get('mcp'))
    # Γραμμές συστήματος του SCADA (D36). Πρόσημο του αρχείου: αρνητικό = προς την Κρήτη.
    for k in XRAY_SYSTEM_FIELDS:
        out[k] = r1(rec.get(k))
    return _derive_xray(out, live_hour)


def _xray_day_doc(date8, hours, source):
    uce_vals = [h['uce'] for h in hours if h['uce'] is not None]
    return {
        'schema': SCHEMA,
        'date': iso_date(date8),
        'source': source,
        'updated': now_athens_iso(),
        'totals': {
            **{k: _sum(h[k] for h in hours) for k in XRAY_FIELDS + ['bess_dis', 'bess_chg', 'pumping', 'phys_clean', 'live_clean']},
            **{k: _sum(h.get(k) for h in hours) for k in XRAY_SYSTEM_FIELDS},
            'uce': _sum(uce_vals),
            'uce_positive': _sum(v for v in uce_vals if v > 0),
            'uce_negative': _sum(v for v in uce_vals if v < 0),
        },
        'hours': hours,
    }


def _live_by_hr(date8):
    # Τα live δεδομένα της ίδιας μέρας τα ΔΙΑΒΑΖΟΥΜΕ μόνο (τα γράφει το scraper).
    live = load_json_lenient(day_path(LIVE_DIR, date8), {})
    return {h['hr']: h for h in live.get('hours', [])}


def write_xray_days(raw_records):
    by_date = defaultdict(dict)
    for rec in raw_records:
        hr = _valid_hr(rec.get('target_hour'))
        if rec.get('date') and hr:
            by_date[rec['date']][hr] = rec
    for date8, hrs in sorted(by_date.items()):
        lb = _live_by_hr(date8)
        hours = [normalize_xray_hour(hrs[hr], lb.get(hr)) for hr in sorted(hrs)]
        write_json_atomic(day_path(XRAY_DIR, date8),
                          _xray_day_doc(date8, hours, 'ADMIE/IPTO operation-market files (ex-post) + RESMV'))
    print(f"✓ X-Ray day files: {len(by_date)} ημέρες.")


def rebuild_xray_derived(start_iso=None, end_iso=None):
    """Ξαναϋπολογίζει phys_clean / live_clean / UCE στα ΗΔΗ αποθηκευμένα αρχεία X-Ray,
    χωρίς νέα λήψη από τον ΑΔΜΗΕ (π.χ. μετά από backfill των live ή αλλαγή ορισμού).
    Αλλάζει μόνο τα παράγωγα πεδία· οι μετρήσεις μένουν ως έχουν."""
    n = 0
    for d in list_days(XRAY_DIR):
        if (start_iso and d < start_iso) or (end_iso and d > end_iso):
            continue
        doc = load_json_strict(os.path.join(XRAY_DIR, d + '.json'), None)
        if not doc:
            continue
        date8 = d.replace('-', '')
        lb = _live_by_hr(date8)
        hours = [_derive_xray(dict(h), lb.get(h['hr'])) for h in doc.get('hours', [])]
        write_json_atomic(day_path(XRAY_DIR, date8), _xray_day_doc(date8, hours, doc.get('source', '')))
        n += 1
    print(f"✓ X-Ray: ξαναϋπολογίστηκαν τα παράγωγα σε {n} ημέρες.")


# ---------------------------------------------------------------------
# ENTSO-E (A75, D-1/D-2)
# ---------------------------------------------------------------------

ENTSOE_FIELDS = ['solar', 'wind', 'hydro_ror', 'hydro_res', 'hydro', 'biomass', 'gas', 'lignite', 'load']
# Η ENTSO-E αναθεωρεί περίπου 10 ημέρες μετά· από 14 ημέρες και πάνω θεωρούμε την έκδοση τελική (D33).
ENTSOE_FINAL_LAG_DAYS = 14


def _entsoe_status(date8, fetched_iso):
    d = datetime.strptime(date8, "%Y%m%d").date()
    f = datetime.fromisoformat(fetched_iso).date()
    return 'final' if (f - d).days >= ENTSOE_FINAL_LAG_DAYS else 'provisional'


def write_entsoe_days(raw_records):
    """Γράφει data/entsoe/<ημέρα>.json. Η ΠΡΩΤΗ έκδοση κάθε ημέρας (block 'first') φυλάσσεται
    για πάντα· τα 'hours'/'totals' είναι η πιο πρόσφατη. Η διαφορά τους δείχνει την αναθεώρηση
    της ENTSO-E (π.χ. αφαίρεση της εκτίμησης των φ/β χαμηλής τάσης)."""
    by_date = defaultdict(dict)
    for rec in raw_records:
        hr = _valid_hr(rec.get('target_hour'))
        if rec.get('date') and hr:
            by_date[rec['date']][hr] = rec
    now = now_athens_iso()
    for date8, hrs in sorted(by_date.items()):
        hours = [{'hr': hr, **{k: r1(hrs[hr].get('entsoe_' + k)) for k in ENTSOE_FIELDS}}
                 for hr in sorted(hrs)]
        totals = {k: _sum(h[k] for h in hours) for k in ENTSOE_FIELDS}
        old = load_json_lenient(day_path(ENTSOE_DIR, date8), None)
        if old and old.get('first'):
            first = old['first']                                   # ήδη φυλαγμένη
        elif old and old.get('hours'):
            # Αρχείο παλιάς μορφής: η τιμή του είναι η πρώτη που είχαμε κατεβάσει.
            first = {'fetched': old.get('updated'), 'totals': old.get('totals'), 'hours': old.get('hours'),
                     'status': 'unknown'}   # ο πραγματικός χρόνος του τότε κατεβάσματος δεν είναι γνωστός
        else:
            first = {'fetched': now, 'totals': totals, 'hours': hours, 'status': _entsoe_status(date8, now)}
        write_json_atomic(day_path(ENTSOE_DIR, date8), {
            'schema': SCHEMA,
            'date': iso_date(date8),
            'source': 'ENTSO-E Transparency Platform: A75 actual generation per type, A65 actual total load (GR)',
            'updated': now,
            'status': _entsoe_status(date8, now),
            'totals': totals,
            'hours': hours,
            'first': first,
        })
    print(f"✓ ENTSO-E day files: {len(by_date)} ημέρες.")


# ---------------------------------------------------------------------
# RECORDS — ξαναϋπολογισμός από ΟΛΟ το ιστορικό (K05)
# ---------------------------------------------------------------------

LIVE_CATS = {'hourly': ['bess_chg', 'bess_dis', 'exports', 'bess_chg_pump', 'network_load'],
             'daily': ['bess_chg_pump', 'bess_chg', 'bess_dis', 'exports', 'res']}
XRAY_CATS = {'hourly': ['solar', 'wind'], 'daily': ['solar', 'wind']}


RECORD_TOP_N = 5


def _top(entries, n=RECORD_TOP_N):
    return sorted(entries, key=lambda e: e['value'], reverse=True)[:n]


def _progression(entries):
    """Χρονολογική σειρά των στιγμών που σπάει το #1 (D39): κάθε στοιχείο είναι νέο ρεκόρ."""
    out, best = [], None
    for e in sorted(entries, key=lambda e: e['id']):
        if best is None or e['value'] > best:
            best = e['value']
            out.append({'id': e['id'], 'value': e['value']})
    return out


def build_records():
    """records.json (D39): για κάθε κατηγορία τα 5 κορυφαία και η εξέλιξη του #1.

    Κάθε run ξαναϋπολογίζει από όλα τα αρχεία ημέρας, οπότε μια διόρθωση του
    ΑΔΜΗΕ προς τα κάτω διορθώνει και το ρεκόρ. Εγγραφές με ημερομηνία ΠΡΙΝ
    από την πρώτη διαθέσιμη ημέρα κάθε πηγής κρατιούνται από το υπάρχον
    records.json («legacy»)."""
    old = load_json_strict(RECORDS_PATH, {})
    cand = {'hourly': defaultdict(list), 'daily': defaultdict(list)}

    live_days = list_days(LIVE_DIR)
    for d in live_days:
        day = load_json_strict(os.path.join(LIVE_DIR, d + '.json'), {})
        tot = {'exp': 0, 'chg_pump': 0, 'dis': 0, 'chg': 0, 'res': 0}
        for h in day.get('hours', []):
            if not h.get('has_data') or not h.get('hr'):
                continue
            hr_id = f"{d}, {h['hr']:02d}:00"
            dis, chg, pump, exp = h['storage']['dis'], h['storage']['chg'], h['pumping'], h['exports']
            for cat, val in [('bess_chg', chg), ('bess_dis', dis), ('exports', exp),
                             ('bess_chg_pump', chg + pump),
                             ('network_load', h['gen']['total'] + h['imports'] + dis)]:
                cand['hourly'][cat].append({'id': hr_id, 'value': round(val, 1)})
            tot['exp'] += exp; tot['chg_pump'] += chg + pump; tot['dis'] += dis
            tot['chg'] += chg; tot['res'] += h['gen']['res']
        if day.get('hours'):
            for cat, key in [('bess_chg_pump', 'chg_pump'), ('bess_chg', 'chg'), ('bess_dis', 'dis'),
                             ('exports', 'exp'), ('res', 'res')]:
                cand['daily'][cat].append({'id': d, 'value': round(tot[key], 1)})

    xray_days = list_days(XRAY_DIR)
    for d in xray_days:
        day = load_json_strict(os.path.join(XRAY_DIR, d + '.json'), {})
        tot = {'solar': 0, 'wind': 0}
        for h in day.get('hours', []):
            if not h.get('hr'):
                continue
            hr_id = f"{d}, {h['hr']:02d}:00"
            for cat in ['solar', 'wind']:
                v = h.get(cat) or 0
                cand['hourly'][cat].append({'id': hr_id, 'value': round(v, 1)})
                tot[cat] += v
        if tot['solar'] + tot['wind'] > 0:
            for cat in ['solar', 'wind']:
                cand['daily'][cat].append({'id': d, 'value': round(tot[cat], 1)})

    records = {'daily': {}, 'hourly': {}, 'progression': {'daily': {}, 'hourly': {}},
               'tracking_start': {'live': live_days[0] if live_days else None,
                                  'xray': xray_days[0] if xray_days else None}}
    order = {'daily': ['solar', 'wind', 'exports', 'bess_chg', 'bess_dis', 'bess_chg_pump', 'res'],
             'hourly': ['solar', 'wind', 'exports', 'bess_chg', 'bess_dis', 'bess_chg_pump', 'network_load']}
    for scope in ['daily', 'hourly']:
        for cat in order[scope]:
            first = (xray_days if cat in XRAY_CATS[scope] else live_days)
            first = first[0] if first else '9999-99-99'
            legacy = [e for e in old.get(scope, {}).get(cat, []) if e['id'][:10] < first]
            allc = cand[scope][cat] + legacy
            records[scope][cat] = _top(allc)
            records['progression'][scope][cat] = _progression(allc)

    write_json_atomic(RECORDS_PATH, records)
    print("✓ records.json ξαναϋπολογίστηκε από όλο το ιστορικό (top 5 + εξέλιξη).")
    return records


# ---------------------------------------------------------------------
# MANIFEST
# ---------------------------------------------------------------------

def write_manifest():
    live_days = list_days(LIVE_DIR)
    last = None
    for d in reversed(live_days):
        day = load_json_strict(os.path.join(LIVE_DIR, d + '.json'), {})
        with_data = [h for h in day.get('hours', []) if h.get('has_data')]
        if with_data:
            h = with_data[-1]
            last = {'date': d, 'hr': h['hr'], 'fetched': h.get('fetched'), 'source': h.get('source')}
            break

    # Το cron-job.org τρέχει το scrape στο :05 κάθε ώρας.
    now = datetime.now(ATHENS).replace(second=0, microsecond=0)
    nxt = now.replace(minute=5)
    if nxt <= now:
        nxt += timedelta(hours=1)

    write_json_atomic(MANIFEST_PATH, {
        'schema': SCHEMA,
        'generated': now_athens_iso(),
        'last_live': last,
        'next_update': nxt.isoformat(),
        'live_days': live_days,
        'xray_days': list_days(XRAY_DIR),
        'entsoe_days': list_days(ENTSOE_DIR),
        'analysis_days': list_days(os.path.join(DATA_DIR, 'analysis')),
    })
    print("✓ manifest.json ενημερώθηκε.")
