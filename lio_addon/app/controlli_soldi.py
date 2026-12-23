"""Plugin dei controlli sui soldi (dominio 'soldi'): sottile, legge i dati come il resto dell'app e passa tutto a
motore_soldi (logica pura). Sola lettura: movimenti dalla cache di Wallet (_wallet_mese_recs: un mese per volta,
gia' in cache), bollette e pratiche dal database locale, fornitori dall'anagrafica (fornitore_di). Nessuna scrittura,
nessun pagamento, nessuna rete oltre a quella gia' fatta dalla cache dei movimenti."""
from datetime import timedelta

import motore_soldi as MS
from core_base import giorno_locale

try:
    from zoneinfo import ZoneInfo
    _ROMA = ZoneInfo('Europe/Rome')
except Exception:  # pragma: no cover
    _ROMA = None

MESI_STORIA = 7   # mese corrente + 6 mesi precedenti (servono a mediane e abbonamenti annuali non oltre il tetto)

CATALOGO = [
    {'id': 'soldi_abbonamenti', 'nome': 'Abbonamenti che aumentano', 'area': 'soldi', 'attivo': True,
     'descrizione': 'Un pagamento ricorrente (mensile o annuale, stessa controparte) costa piu\' del precedente.',
     'soglie': [('percentuale', 'Aumento minimo', 10, 3, 100, '%'),
                ('euro', 'Aumento minimo in euro', 1, 0, 100, 'euro')]},
    {'id': 'soldi_fuori_solito', 'nome': 'Spese fuori dal solito', 'area': 'soldi', 'attivo': True,
     'descrizione': 'Una categoria questo mese, o una spesa singola, e\' molto sopra la mediana dei mesi scorsi.',
     'soglie': [('percentuale', 'Sopra la mediana di almeno', 50, 20, 500, '%'),
                ('euro', 'Scarto minimo in euro', 30, 5, 2000, 'euro'),
                ('mesi', 'Mesi di storia', 6, 3, 6, 'mesi'),
                ('percentuale_singola', 'Spesa singola sopra la mediana di almeno', 200, 50, 1000, '%')]},
    {'id': 'soldi_bollette_senza_movimento', 'nome': 'Bollette pagate senza movimento', 'area': 'soldi', 'attivo': True,
     'descrizione': 'Una bolletta segnata come pagata, ma in Wallet non c\'e\' l\'uscita corrispondente.',
     'soglie': [('giorni', 'Giorni dopo la scadenza', 5, 1, 30, 'giorni')]},
    {'id': 'soldi_bollette_pagate_wallet', 'nome': 'Bollette gia\' pagate in Wallet', 'area': 'soldi', 'attivo': True,
     'descrizione': 'Una bolletta risulta da pagare, ma in Wallet c\'e\' gia\' un\'uscita dello stesso importo: ti propongo di segnarla pagata.',
     'soglie': []},
    {'id': 'soldi_scadenze', 'nome': 'Scadenze di pagamento', 'area': 'soldi', 'attivo': True,
     'descrizione': 'Bollette e pagamenti in scadenza non ancora pagati. Solo un promemoria: non paga mai.',
     'soglie': [('giorni', 'Avvisami entro', 5, 1, 30, 'giorni')]},
]


def _ass(app):
    """Wallet, bollette e anagrafica stanno sull'Assistant (app.assistant); nei test puo' essere l'app stessa."""
    return getattr(app, 'assistant', None) or app


def _oggi(adesso):
    return (adesso.astimezone(_ROMA) if _ROMA and adesso.tzinfo else adesso).date()


def _entita(app, x):
    try:
        r = _ass(app).fornitore_di(x)
        return (r or {}).get('id')
    except Exception:
        return None


def movimenti_spesa(app, oggi, mesi=MESI_STORIA):
    """Spese (importo > 0) dei conti reali degli ultimi `mesi` mesi, dalla cache di Wallet. [] se Wallet non c'e'."""
    ass = _ass(app)
    if not ass._wallet_ok():
        return []
    reali = ass._wallet_reali()
    out, visti = [], set()
    anno, mese = oggi.year, oggi.month
    for _ in range(mesi):
        for r in ass._wallet_mese_recs(anno, mese) or []:
            rid = r.get('id')
            if rid is not None:
                if rid in visti:
                    continue
                visti.add(rid)
            v = (r.get('amount') or {}).get('value') or 0
            if r.get('accountId') not in reali or r.get('transfer') or v >= 0:
                continue
            cp = r.get('counterParty') or r.get('note') or ''
            out.append({'data': giorno_locale(r.get('recordDate')), 'importo': -float(v), 'controparte': cp,
                        'categoria': (r.get('category') or {}).get('name') or '', 'entita': _entita(app, cp) if cp else None})
        mese -= 1
        if mese == 0:
            anno, mese = anno - 1, 12
    return out


def bollette_locali(app):
    ass, righe = _ass(app), []
    for r in ass._bollette_righe():
        r = dict(r)
        try:
            r['entita'] = _entita(app, ass._fonte_bolletta(r))
        except Exception:
            r['entita'] = None
        righe.append(r)
    return righe


_CACHE_PAGATE = {}


def bollette_pagate_ids(app, adesso=None, secondi=600):
    """Id delle bollette 'da_pagare' per cui Wallet ha gia' l'uscita dello stesso importo (addebito diretto o pagamento).
    Serve a non riproporle come da pagare. Cache di 10 minuti; se Wallet non c'e' o qualcosa va storto: insieme vuoto."""
    from datetime import datetime as _dt
    ora = _dt.now()
    c = _CACHE_PAGATE.get(id(app))
    if c and (ora - c[0]).total_seconds() < secondi:
        return set(c[1])
    ids = set()
    try:
        oggi = _oggi(adesso or ora)
        for r in MS.bollette_pagate_in_wallet(bollette_locali(app), movimenti_spesa(app, oggi), oggi):
            i = ((r.get('azione') or {}).get('args') or {}).get('id')
            if i is not None:
                ids.add(int(i))
    except Exception as e:
        try:
            app.log('bollette gia pagate: %s' % type(e).__name__)
        except Exception:
            pass
    _CACHE_PAGATE[id(app)] = (ora, ids)
    return set(ids)


def rilievi(app, adesso, attivi):
    oggi = _oggi(adesso)
    out = []

    def prova(cid, fn):
        if cid not in attivi:
            return
        try:
            out.extend(fn(attivi[cid]) or [])
        except Exception as e:
            app.log('controlli soldi %s non riuscito: %s' % (cid, type(e).__name__))
    cache = {}

    def movs():
        if 'm' not in cache:
            cache['m'] = movimenti_spesa(app, oggi)
        return cache['m']
    prova('soldi_abbonamenti', lambda s: MS.abbonamenti_aumentati(movs(), oggi, soglia_perc=s['percentuale'], aumento_min=s['euro']))
    prova('soldi_fuori_solito', lambda s: MS.spese_fuori_dal_solito(
        movs(), oggi, mesi=int(s['mesi']), soglia_perc=s['percentuale'], importo_min=s['euro'],
        soglia_singola_perc=s['percentuale_singola']))
    prova('soldi_bollette_senza_movimento', lambda s: MS.bollette_senza_movimento(
        bollette_locali(app), movs(), oggi, giorni_attesa=int(s['giorni'])))
    prova('soldi_bollette_pagate_wallet', lambda s: MS.bollette_pagate_in_wallet(bollette_locali(app), movs(), oggi))
    prova('soldi_scadenze', lambda s: MS.scadenze_imminenti(_ass(app)._pagamenti_prossimi(), oggi, giorni=int(s['giorni'])))
    return out
