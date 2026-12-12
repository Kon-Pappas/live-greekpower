"""D79, D80 / K20: έλεγχος για μπαταρίες της διανομής (ΔΕΔΔΗΕ) που δεν βλέπει ο ΑΔΜΗΕ.

Γράφει μόνο data/validation/bess_dist.json (ένα αποτέλεσμα ανά ολοκληρωμένο μήνα, για το γράφημα της Ανάλυσης, D80)
και τυπώνει πίνακα στη σύνοψη του run (workflow «BESS distribution check», cron-job.org στις 2 κάθε μήνα).
Διαβάζει μόνο αποθηκευμένα αρχεία: data/xray/ (φ/β = SCADA + RESMV, UCE, αιολικά) και data/live/ (στόλος BESS ΑΔΜΗΕ).

Υπόθεση: μια μπαταρία που ψάχνουμε δουλεύει με το ωριαίο μοτίβο του στόλου του ΑΔΜΗΕ (ίδια σήματα αγοράς).
Μοτίβο s = καθαρή λειτουργία του στόλου (εκφόρτιση − φόρτιση) / μέγεθος του στόλου (p99 της εκφόρτισης των
προηγούμενων 14 ημερών). Ο συντελεστής β βγαίνει σε MW: «πόσα MW μπαταρίας με αυτό το μοτίβο φαίνονται».

  Έλεγχος 1: «φ/β» στο σκοτάδι (ήλιος < −6° όλη την ώρα). Μόνο η εκφόρτιση (s > 0): οι υβριδικοί φορτίζουν από
             το δικό τους φ/β, άρα η φόρτιση δεν φαίνεται. Σταθερά ανά ημέρα (αφαιρεί «κολλημένες» νυχτερινές τιμές).
  Έλεγχος 2: UCE στο σκοτάδι = σταθερά ανά ώρα + k·αιολικά + β·s (η σταθερά ανά ώρα αφαιρεί το σχήμα της νύχτας
             του UCE, που αλλιώς μοιάζει με το μοτίβο του στόλου).
Συνθετική μπαταρία: προσθέτουμε τεχνητά 25 / 50 / 100 MW με το ίδιο μοτίβο και βλέπουμε αν ο έλεγχος την ξαναβρίσκει·
έτσι φαίνεται το μικρότερο μέγεθος που «βλέπει» κάθε έλεγχος. Εύρος 90%: bootstrap ανά ημέρα.
Αυτό που ΔΕΝ ελέγχεται: ό,τι καταλήγει μόνο στο φορτίο. Μπαταρίες πίσω από τον μετρητή (αυτοκατανάλωση), και επίσης
arbitrage στη διανομή που η live εκτίμηση του ΑΔΜΗΕ δεν μετρά· ένα σταθερό νυχτερινό επίπεδο χάνεται και στη σταθερά ανά ώρα.
Μπορούν να ισχύουν και τα δύο μαζί (π.χ. λίγο arbitrage + κρυφή αυτοκατανάλωση).
"""
import collections
import datetime as dt
import glob
import math
import os
import random

from analysis_builder import huber_fit
from jsonio import load_json_lenient

START = '2026-06-18'          # ξεκίνημα του στόλου BESS του ΑΔΜΗΕ
SYNTH = (25, 50, 100)
LAT, LON = 37.98, 23.73       # Αθήνα


def n0(v):
    """Whole number without a '-0'."""
    return str(int(round(v)) or 0)


def sun_elevation(day, hr_end, minute):
    """Ύψος ηλίου (μοίρες) στην αρχή της ώρας λήξης hr_end + minute, ώρα Ελλάδας (EEST έως την αλλαγή του Οκτωβρίου)."""
    d = dt.date.fromisoformat(day)
    last_sun_oct = max(dt.date(d.year, 10, x) for x in range(25, 32) if dt.date(d.year, 10, x).weekday() == 6)
    last_sun_mar = max(dt.date(d.year, 3, x) for x in range(25, 32) if dt.date(d.year, 3, x).weekday() == 6)
    off = 3 if last_sun_mar <= d < last_sun_oct else 2
    t = dt.datetime(d.year, d.month, d.day) + dt.timedelta(hours=hr_end - 1 - off, minutes=minute)
    n, h = t.timetuple().tm_yday, t.hour + t.minute / 60
    g = 2 * math.pi / 365 * (n - 1 + (h - 12) / 24)
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    eq = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g)
                   - 0.040849 * math.sin(2 * g))
    ha = math.radians((h * 60 + eq + 4 * LON) / 4 - 180)
    lat = math.radians(LAT)
    return math.degrees(math.asin(math.sin(lat) * math.sin(decl) + math.cos(lat) * math.cos(decl) * math.cos(ha)))


def load_rows():
    days = sorted(os.path.basename(f)[:10] for f in glob.glob('data/xray/20*.json'))
    days = [d for d in days if d >= START]
    fleet_hist, rows = [], []
    for d in days:
        L = load_json_lenient(f'data/live/{d}.json', {}) or {}
        st = {h['hr']: (h['storage'].get('dis') or 0) - (h['storage'].get('chg') or 0)
              for h in L.get('hours', []) if h.get('has_data') and h.get('storage')}
        recent = sorted(fleet_hist[-14 * 24:])
        size = recent[int(0.99 * (len(recent) - 1))] if len(recent) >= 72 else None
        fleet_hist += [v for v in st.values() if v > 0]
        if not size or size < 50:
            continue
        for h in (load_json_lenient(f'data/xray/{d}.json', {}) or {}).get('hours', []):
            if h.get('uce') is None or h.get('solar') is None or h['hr'] not in st:
                continue
            dark = sun_elevation(d, h['hr'], 0) < -6 and sun_elevation(d, h['hr'], 59) < -6
            rows.append({'d': d, 'hr': h['hr'], 'uce': h['uce'], 'wind': h.get('wind') or 0.0,
                         'solar': h['solar'], 's': st[h['hr']] / size, 'dark': dark})
    return rows


def test_solar(rs, P=0):
    by = collections.defaultdict(list)
    for r in rs:
        if r['dark']:
            e = max(r['s'], 0)
            by[r['d']].append((r['solar'] + P * e, e))
    xs, ys = [], []
    for g in by.values():
        if len(g) < 4:
            continue
        my, mx = sum(a for a, _ in g) / len(g), sum(b for _, b in g) / len(g)
        xs += [b - mx for _, b in g]
        ys += [a - my for a, _ in g]
    sxx = sum(x * x for x in xs)
    return sum(x * y for x, y in zip(xs, ys)) / sxx if sxx else None


def test_uce(rs, P=0):
    rs = [r for r in rs if r['dark']]
    hrs = sorted({r['hr'] for r in rs})
    if len(rs) < 100:
        return None
    X = [[1.0 if r['hr'] == h else 0.0 for h in hrs] + [r['wind'], r['s']] for r in rs]
    b = huber_fit(X, [r['uce'] + P * r['s'] for r in rs], iters=8)
    return b[-1] if b else None


def ci90(rs, fn, B=150, seed=1):
    G = collections.defaultdict(list)
    for r in rs:
        G[r['d']].append(r)
    keys, rnd, est = list(G), random.Random(seed), []
    for _ in range(B):
        v = fn([r for k in (rnd.choice(keys) for _ in keys) for r in G[k]])
        if v is not None:
            est.append(v)
    est.sort()
    return (est[int(0.05 * len(est))], est[int(0.95 * len(est))]) if est else (None, None)


OUT = 'data/validation/bess_dist.json'
MIN_DAYS = 10


def month_result(rs, fn):
    est = fn(rs)
    if est is None:
        return None
    lo, hi = ci90(rs, fn)
    return {'b': round(est, 1), 'lo': round(lo, 1), 'hi': round(hi, 1)}


def energy_hours(rs):
    """Ώρες πλήρους ισχύος του στόλου ανά ημέρα (διάμεσος): 1 MW με αυτό το μοτίβο ≈ τόσες MWh/ημέρα."""
    eh = collections.defaultdict(float)
    for r in rs:
        eh[r['d']] += max(r['s'], 0)
    v = sorted(eh.values())
    return round(v[len(v) // 2], 2) if v else None


def main():
    rows = load_rows()
    if not rows:
        print('Δεν υπάρχουν δεδομένα.')
        return
    today = dt.date.today().strftime('%Y-%m')
    old = load_json_lenient(OUT, {}) or {}
    have = {m['month']: m for m in old.get('months', []) if not os.environ.get('RECOMPUTE')}
    out = []
    # μόνο ολοκληρωμένοι μήνες· όσοι υπάρχουν ήδη μένουν όπως είναι (με RECOMPUTE=1 ξαναϋπολογίζονται όλοι)
    for m in sorted({r['d'][:7] for r in rows}):
        if m >= today:
            continue
        if m in have:
            out.append(have[m])
            continue
        rs = [r for r in rows if r['d'][:7] == m]
        if len({r['d'] for r in rs}) < MIN_DAYS:      # π.χ. Ιούνιος 2026: μόνο 3 ημέρες με αρκετό στόλο
            continue
        print(f'{m}: {len({r["d"] for r in rs})} ημέρες …')
        out.append({'month': m, 'days': len({r['d'] for r in rs}), 'mwh_per_mw': energy_hours(rs),
                    'pv_dark': month_result(rs, test_solar), 'uce_dark': month_result(rs, test_uce)})
    full = [r for r in rows if r['d'][:7] < today]
    res = {'schema': 1, 'updated': dt.datetime.now().astimezone().isoformat(timespec='seconds'),
           'period': [full[0]['d'], full[-1]['d']] if full else None, 'mwh_per_mw': energy_hours(full),
           'synthetic_mw': list(SYNTH), 'months': out,
           'overall': {'days': len({r['d'] for r in full}), 'pv_dark': month_result(full, test_solar),
                       'uce_dark': month_result(full, test_uce)} if full else None}
    old_cmp = {k: v for k, v in old.items() if k != 'updated'}
    new_cmp = {k: v for k, v in res.items() if k != 'updated'}
    if old_cmp != new_cmp:
        from jsonio import write_json_atomic
        write_json_atomic(OUT, res)
    # σύνοψη
    k = res['mwh_per_mw'] or 0
    lines = ['### Έλεγχος για μπαταρίες της διανομής (D79, D80, K20)\n',
             f'Μήνες: {len(out)} ({out[0]["month"]} – {out[-1]["month"]}). Με το μοτίβο του στόλου, 1 MW ≈ {k:.1f} MWh/ημέρα.\n',
             '| Μήνας | φ/β στο σκοτάδι (MWh/ημ.) | εύρος 90% | UCE στο σκοτάδι (MWh/ημ.) | εύρος 90% |', '|---|---|---|---|---|']
    alerts = []
    for m in out:
        f = m['mwh_per_mw'] or k
        cell = lambda x: (n0(x['b'] * f), f"{n0(x['lo'] * f)} … {n0(x['hi'] * f)}") if x else ('–', '–')
        a1, a2 = cell(m['pv_dark']), cell(m['uce_dark'])
        lines.append(f"| {m['month']} | {a1[0]} | {a1[1]} | {a2[0]} | {a2[1]} |")
        for key, name in (('pv_dark', 'φ/β στο σκοτάδι'), ('uce_dark', 'UCE στο σκοτάδι')):
            x = m[key]
            if x and x['lo'] > 0:
                alerts.append(f"{m['month']}: {name} πάνω από το μηδέν ({n0(x['lo'] * f)} … {n0(x['hi'] * f)} MWh/ημ.)")
    o = res['overall']
    if o:
        c = lambda x: f"{n0(x['b'] * k)} ({n0(x['lo'] * k)} … {n0(x['hi'] * k)})" if x else '–'
        lines.append(f"| **σύνολο** ({o['days']} ημ.) | {c(o['pv_dark'])} | | {c(o['uce_dark'])} | |")
    last = out[-1]['month'] if out else None
    news = [a for a in alerts if last and a.startswith(last)]
    lines.append('\n' + ('⚠️ ' + '; '.join(news) if news else f'Τίποτα νέο για τον {last}: κανένας έλεγχος δεν βγήκε πάνω από το μηδέν.'))
    text = '\n'.join(lines)
    print(text)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
            f.write(text + '\n')


if __name__ == '__main__':
    main()
