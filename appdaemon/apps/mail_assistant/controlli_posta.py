"""Controlli sulla posta (plugin di api_controlli, dominio 'posta'). Solo lettura: nessun invio, nessuna modifica.

1. risposte_pronte: mail che aspettano una tua risposta e non hanno ancora nessuna bozza -> proposta di prepararla.
   L'app non ha un comando del pannello che CREI una bozza (make_draft parte solo all'arrivo della mail o dalla chat):
   il rilievo non porta un'azione, dice solo cosa fare. Mai invio.
2. newsletter_ignorate: mittenti di pubblicita'/newsletter con tante mail e nessuna interazione tua -> «Non mi interessa».
   L'app non salva se una mail e' stata aperta ne' l'intestazione List-Unsubscribe (solo in memoria durante la lettura):
   'nessuna interazione' = nessuna mail tenuta ('tieni:'), rimandata ('dopo:'), collegata a una pratica, nessuna risposta
   inviata, nessuna decisione sul mittente ('mitt:').
3. scarti_ricorrenti: mittenti che hai gia' cestinato/archiviato piu' volte (senza pratica) ma non marcati «no».
L'esecuzione («Non mi interessa») resta all'utente, con conferma: qui si propone soltanto.
Nei rilievi mai il corpo delle mail: solo mittente e titolo/oggetto."""
import json
import re
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

from core_base import semaforo

DOMINIO = 'posta'
FUSO = 'Europe/Rome'
MAX_ESAMINATE = 600

CATALOGO = [
    {'id': 'posta_risposte_pronte', 'nome': 'Risposte da preparare', 'area': 'posta', 'attivo': True,
     'descrizione': 'Mail che aspettano la tua risposta e non hanno ancora una bozza: ti propone di prepararla (mai invio).',
     'soglie': [('ore', 'Ore dall\'arrivo prima di proporre', 6, 1, 72, 'h'),
                ('massimo', 'Proposte al massimo per giro', 3, 1, 10, 'n')]},
    {'id': 'posta_newsletter_ignorate', 'nome': 'Newsletter mai lette', 'area': 'posta', 'attivo': True,
     'descrizione': 'Mittenti di pubblicita\' con molte mail e nessuna tua interazione: ti propone «Non mi interessa».',
     'soglie': [('mail', 'Mail ricevute almeno', 5, 2, 50, 'n'),
                ('giorni', 'Negli ultimi', 30, 7, 180, 'giorni'),
                ('massimo', 'Proposte al massimo per giro', 3, 1, 10, 'n')]},
    {'id': 'posta_scarti_ricorrenti', 'nome': 'Mittenti che scarti sempre', 'area': 'posta', 'attivo': True,
     'descrizione': 'Mittenti di cui hai gia\' cestinato o archiviato piu\' mail: ti propone di segnarli come non di interesse.',
     'soglie': [('mail', 'Mail scartate almeno', 3, 2, 30, 'n'),
                ('giorni', 'Negli ultimi', 90, 14, 365, 'giorni'),
                ('massimo', 'Proposte al massimo per giro', 3, 1, 10, 'n')]},
]


# --- utilita' pure ------------------------------------------------------
def _locale(adesso):
    """Ora locale senza fuso (come sono salvate le date delle mail)."""
    if adesso.tzinfo is None:
        return adesso
    zona = ZoneInfo(FUSO) if ZoneInfo else timezone.utc
    return adesso.astimezone(zona).replace(tzinfo=None)


def _dt(v):
    try:
        d = datetime.fromisoformat(str(v).replace('Z', '+00:00'))
    except (ValueError, TypeError):
        return None
    return d.replace(tzinfo=None) if d.tzinfo else d


def _data(v):
    try:
        return datetime.strptime(str(v)[:10], '%Y-%m-%d').date()
    except (ValueError, TypeError):
        return None


def _nome(mittente, addr):
    n = re.sub(r'\s+', ' ', str(mittente or '')).strip()
    return (n or str(addr or '').strip())[:60]


def _azione_non_interessa(key):
    """Comando esistente del pannello (api_posta._api_mail_non_interessa). Vuole 'conferma': la aggiunge l'utente."""
    return {'comando': 'mail_non_interessa', 'args': {'key': str(key)}}


def _ass(app):
    """Le pratiche stanno sull'Assistant (app.assistant); nei test puo' essere l'app stessa."""
    return getattr(app, 'assistant', None) or app


# --- 1. risposte pronte --------------------------------------------------
def scegli_risposte(righe, adesso, ore=6, massimo=3):
    """righe: [{key, titolo, scadenza, priorita, mittente, mittente_addr, ricevuto}] di pratiche da rispondere senza bozza.
    Piu' urgenti prima (alta, scadenza vicina, piu' vecchie). Tetto 'massimo'."""
    ora = _locale(adesso)
    oggi = ora.date()
    ok = []
    for r in righe:
        ric = _dt(r.get('ricevuto'))
        if ric is None or ora - ric < timedelta(hours=ore):
            continue
        sc = _data(r.get('scadenza'))
        urgente = r.get('priorita') == 'alta' or (sc is not None and (sc - oggi).days <= 3)
        ok.append((0 if urgente else 1, sc or oggi + timedelta(days=9999), ric, r, urgente, sc))
    ok.sort(key=lambda x: x[:3])
    out = []
    for _p, _s, ric, r, urgente, sc in ok[:max(0, int(massimo))]:
        quando = ''
        if sc is not None:
            g = (sc - oggi).days
            quando = ' Scadenza: %s.' % sc.strftime('%d/%m/%Y') if g >= 0 else ' Scadenza passata il %s.' % sc.strftime('%d/%m/%Y')
        out.append({'controllo': 'posta_risposte_pronte', 'dominio': DOMINIO, 'tipo': 'bozza_da_preparare',
                    'titolo': 'Bozza da preparare: %s' % (str(r.get('titolo') or '(senza oggetto)')[:80]),
                    'dettaglio': ('%s aspetta una risposta da %d giorni e non c\'e\' ancora una bozza.%s '
                                  'Apri la pratica e chiedi la bozza: la rivedi tu, non parte nulla da sola.'
                                  % (_nome(r.get('mittente'), r.get('mittente_addr')), max(0, (ora - ric).days), quando)),
                    'gravita': 2 if urgente else 1, 'fonte': 'Posta'})
    return out


def _leggi_risposte(app):
    """Pratiche da rispondere (dal servizio app.pratiche, che e' l'unico a toccare la tabella) senza bozze e senza risposta inviata."""
    pr = [p for p in _ass(app).pratiche.aperte() if p.get('stato') == 'da_fare' and p.get('richiede_risposta')][:MAX_ESAMINATE]
    if not pr:
        return []
    con_bozza = {r['pratica_id'] for r in app.db.all('SELECT DISTINCT pratica_id FROM bozze')}
    risposti = _indirizzi_risposti(app)
    out = []
    for p in pr:
        if p['id'] in con_bozza:
            continue
        m = app.db.one('SELECT key, mittente, mittente_addr, ricevuto, categoria FROM messaggi WHERE key=?', (p['msg_key'],))
        if not m or m['categoria'] != 'pratica' or str(m['mittente_addr'] or '').lower() in risposti:
            continue
        out.append({'key': m['key'], 'titolo': p['titolo'], 'scadenza': p['scadenza'], 'priorita': p['priorita'],
                    'mittente': m['mittente'], 'mittente_addr': m['mittente_addr'], 'ricevuto': m['ricevuto']})
    return out


# --- 2. newsletter ignorate ----------------------------------------------
def _e_pubblicita(r):
    try:
        if json.loads(r.get('meta') or '{}').get('list_unsubscribe'):
            return True  # se l'app un giorno salva l'intestazione, vale piu' dell'euristica
    except (ValueError, TypeError, AttributeError):
        pass
    return semaforo({'categoria': r.get('categoria'), 'oggetto': r.get('oggetto')}, None, None)[0] == 'pub'


def newsletter_ignorate(righe, adesso, escluse, interagiti, mail=5, giorni=30, massimo=3):
    """righe: mail ricevute [{key, mittente, mittente_addr, oggetto, categoria, ricevuto, meta}] (senza corpo).
    escluse: indirizzi (minuscoli) con una decisione o una risposta tua. interagiti: key di mail tenute/rimandate/in pratica."""
    taglio = _locale(adesso) - timedelta(days=giorni)
    per = {}
    for r in righe:
        a = str(r.get('mittente_addr') or '').strip().lower()
        ric = _dt(r.get('ricevuto'))
        if '@' not in a or a in escluse or ric is None or ric < taglio:
            continue
        g = per.setdefault(a, {'n': 0, 'pub': 0, 'toccata': False, 'ultima': None, 'nome': ''})
        g['n'] += 1
        g['pub'] += 1 if _e_pubblicita(r) else 0
        g['toccata'] = g['toccata'] or r.get('key') in interagiti
        if g['ultima'] is None or ric > g['ultima'][0]:
            g['ultima'] = (ric, r.get('key'))
            g['nome'] = _nome(r.get('mittente'), a)
    cand = [(a, g) for a, g in per.items() if g['n'] >= mail and not g['toccata'] and g['pub'] * 2 >= g['n']]
    cand.sort(key=lambda x: (-x[1]['n'], x[0]))
    return [{'controllo': 'posta_newsletter_ignorate', 'dominio': DOMINIO, 'tipo': 'newsletter_ignorata',
             'titolo': 'Non mi interessa: %s' % g['nome'],
             'dettaglio': '%d mail in %d giorni e nessuna tua interazione (nessuna tenuta, rimandata o risposta). '
                          'Se non ti interessano, segnalo come «Non mi interessa»: da ora vanno tra quelle da scartare '
                          '(non tocca Outlook, lo puoi annullare).' % (g['n'], giorni),
             'gravita': 1, 'fonte': 'Posta', 'azione': _azione_non_interessa(g['ultima'][1])}
            for a, g in cand[:max(0, int(massimo))]], {a for a, _g in cand[:max(0, int(massimo))]}


def _leggi_decisioni(app):
    """(decisi, tenute_o_rimandate): indirizzi con una decisione 'mitt:' e chiavi di mail con 'tieni:'/'dopo:'."""
    decisi = {r['k'][5:]: r['v'] for r in app.db.all("SELECT k, v FROM kv WHERE k LIKE 'mitt:%'")}
    toccate = {r['k'][6:] for r in app.db.all("SELECT k FROM kv WHERE k LIKE 'tieni:%' AND v<>''")}
    toccate |= {r['k'][5:] for r in app.db.all("SELECT k FROM kv WHERE k LIKE 'dopo:%' AND v<>''")}
    return decisi, toccate


def _leggi_ricevute(app, adesso, giorni):
    da = (_locale(adesso) - timedelta(days=giorni)).isoformat(timespec='seconds')
    return app.db.all(
        "SELECT key, mittente, mittente_addr, oggetto, categoria, ricevuto, meta, pratica_id FROM messaggi "
        "WHERE categoria IN ('newsletter','info') AND mittente_addr<>'' AND ricevuto>=? "
        "ORDER BY ricevuto DESC LIMIT %d" % MAX_ESAMINATE, (da,))


def _indirizzi_risposti(app):
    return {str(r['a'] or '').lower() for r in app.db.all("SELECT DISTINCT lower(addr) a FROM inviate")}


# --- 3. scarti ricorrenti ------------------------------------------------
def scarti_ricorrenti(righe, adesso, esclusi, mail=3, giorni=90, massimo=3):
    """righe: mail cestinate/archiviate senza pratica [{key, mittente, mittente_addr, categoria, ricevuto}].
    esclusi: indirizzi con una decisione gia' presa (si/no/sempre) o a cui hai scritto."""
    taglio = _locale(adesso) - timedelta(days=giorni)
    per = {}
    for r in righe:
        a = str(r.get('mittente_addr') or '').strip().lower()
        ric = _dt(r.get('ricevuto'))
        if '@' not in a or a in esclusi or ric is None or ric < taglio:
            continue
        g = per.setdefault(a, {'n': 0, 'cest': 0, 'arch': 0, 'ultima': None, 'nome': ''})
        g['n'] += 1
        g['cest' if r.get('categoria') == 'cestinata' else 'arch'] += 1
        if g['ultima'] is None or ric > g['ultima'][0]:
            g['ultima'] = (ric, r.get('key'))
            g['nome'] = _nome(r.get('mittente'), a)
    cand = sorted(((a, g) for a, g in per.items() if g['n'] >= mail), key=lambda x: (-x[1]['n'], x[0]))
    return [{'controllo': 'posta_scarti_ricorrenti', 'dominio': DOMINIO, 'tipo': 'mittente_scartato',
             'titolo': 'Segna come non di interesse: %s' % g['nome'],
             'dettaglio': 'Negli ultimi %d giorni hai scartato %d sue mail (%d cestinate, %d archiviate) e non l\'hai mai '
                          'segnato. Se non ti interessa, segnalo «Non mi interessa»: le prossime vanno tra quelle da scartare.'
                          % (giorni, g['n'], g['cest'], g['arch']),
             'gravita': 1, 'fonte': 'Posta', 'azione': _azione_non_interessa(g['ultima'][1])}
            for a, g in cand[:max(0, int(massimo))]]


def _leggi_scartate(app, adesso, giorni):
    da = (_locale(adesso) - timedelta(days=giorni)).isoformat(timespec='seconds')
    return app.db.all(
        "SELECT key, mittente, mittente_addr, categoria, ricevuto FROM messaggi "
        "WHERE categoria IN ('cestinata','archiviata') AND pratica_id IS NULL AND mittente_addr<>'' AND ricevuto>=? "
        "ORDER BY ricevuto DESC LIMIT %d" % MAX_ESAMINATE, (da,))


# --- ingresso del plugin -------------------------------------------------
def rilievi(app, adesso, attivi):
    out, in_newsletter = [], set()
    if 'posta_risposte_pronte' in attivi:
        s = attivi['posta_risposte_pronte']
        out += scegli_risposte(_leggi_risposte(app), adesso, s['ore'], s['massimo'])
    decisi = toccate = risposti = None
    if 'posta_newsletter_ignorate' in attivi or 'posta_scarti_ricorrenti' in attivi:
        decisi, toccate = _leggi_decisioni(app)
        risposti = _indirizzi_risposti(app)
    if 'posta_newsletter_ignorate' in attivi:
        s = attivi['posta_newsletter_ignorate']
        rr = _leggi_ricevute(app, adesso, s['giorni'])
        toccate = toccate | {r['key'] for r in rr if r.get('pratica_id')}
        nuovi, in_newsletter = newsletter_ignorate(rr, adesso, set(decisi) | risposti, toccate, s['mail'], s['giorni'], s['massimo'])
        out += nuovi
    if 'posta_scarti_ricorrenti' in attivi:
        s = attivi['posta_scarti_ricorrenti']
        out += [r for r in scarti_ricorrenti(_leggi_scartate(app, adesso, s['giorni']), adesso, set(decisi) | risposti | in_newsletter,
                                             s['mail'], s['giorni'], s['massimo'])]
    return out
