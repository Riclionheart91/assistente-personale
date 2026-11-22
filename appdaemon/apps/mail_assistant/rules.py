"""Regole scritte dall'utente in italiano: funzioni pure, solo libreria standard.

Una regola strutturata ha questa forma (tutto il resto viene scartato):
  {"condizioni": {"mittente_contiene", "dominio", "oggetto_contiene", "testo_contiene"},
   "azione": {"priorita": alta|media|bassa, "categoria": pratica|info|newsletter,
              "sposta_in": "Cartella/Sotto", "ignora": true, "scadenza_giorni": 1..365}}
Le condizioni sono in AND. Una regola non puo' mai inviare mail ne' cancellare: al massimo
cambia priorita'/categoria/scadenza, ignora la mail o indica una cartella dove spostarla.
"""
import re
import unicodedata
from datetime import timedelta

COND_CHIAVI = ('mittente_contiene', 'dominio', 'oggetto_contiene', 'testo_contiene')
PRIORITA = ('alta', 'media', 'bassa')
CATEGORIE = ('pratica', 'info', 'newsletter')
MAX_TESTO = 80
MAX_CARTELLA = 120
MAX_REGOLE = 50

_RE_DOMINIO = re.compile(r'^[a-z0-9][a-z0-9.-]*\.[a-z]{2,}$')


def _norm(t):
    t = unicodedata.normalize('NFD', str(t or '').lower())
    return re.sub(r'\s+', ' ', ''.join(c for c in t if unicodedata.category(c) != 'Mn')).strip()


def valida_cartella(c):
    """Nome di cartella Outlook valido (come per lo spostamento manuale) oppure None."""
    if not isinstance(c, str):
        return None
    c = c.strip().strip('/')
    parti = c.split('/')
    if (not c or len(parti) > 4 or len(c) > MAX_CARTELLA
            or any((x.strip() in ('', '.', '..')) or re.search(r'[\\:*?"<>|]', x) or re.search(r'[\x00-\x1f]', x)
                   for x in parti)):
        return None
    return '/'.join(x.strip() for x in parti)


def _testo(v):
    if not isinstance(v, str):
        return None
    v = re.sub(r'\s+', ' ', v).strip()
    return v[:MAX_TESTO] if len(v) >= 2 else None


def valida(raw):
    """Struttura grezza (anche dall'IA) -> struttura pulita {'condizioni','azione'} oppure None.
    Whitelist rigida: chiavi e valori non previsti vengono scartati. Servono almeno una condizione e un'azione."""
    if not isinstance(raw, dict):
        return None
    rc = raw.get('condizioni') if isinstance(raw.get('condizioni'), dict) else {}
    ra = raw.get('azione') if isinstance(raw.get('azione'), dict) else {}
    cond = {}
    for k in COND_CHIAVI:
        v = _testo(rc.get(k))
        if v is None:
            continue
        if k == 'dominio':
            v = v.lower().lstrip('@')
            v = re.sub(r'^www\.', '', v)
            if not _RE_DOMINIO.match(v):
                continue
        cond[k] = v
    az = {}
    p = str(ra.get('priorita') or '').strip().lower()
    if p in PRIORITA:
        az['priorita'] = p
    c = str(ra.get('categoria') or '').strip().lower()
    if c in CATEGORIE:
        az['categoria'] = c
    cart = valida_cartella(ra.get('sposta_in'))
    if cart:
        az['sposta_in'] = cart
    if ra.get('ignora') is True:
        az['ignora'] = True
    sg = ra.get('scadenza_giorni')
    if isinstance(sg, str) and sg.strip().isdigit():
        sg = int(sg.strip())
    if isinstance(sg, float) and sg == int(sg):
        sg = int(sg)
    if isinstance(sg, int) and not isinstance(sg, bool) and 1 <= sg <= 365:
        az['scadenza_giorni'] = sg
    if az.get('ignora'):  # ignorare esclude il resto, tranne la cartella
        az = {k: v for k, v in az.items() if k in ('ignora', 'sposta_in')}
    if not cond or not az:
        return None
    return {'condizioni': cond, 'azione': az}


def _campi(mail):
    m = mail or {}
    nome = m.get('mittente', m.get('from_name', ''))
    addr = m.get('mittente_addr', m.get('from_addr', ''))
    ogg = m.get('oggetto', m.get('subject', ''))
    testo = m.get('testo', m.get('corpo', m.get('body', '')))
    return str(nome or ''), str(addr or ''), str(ogg or ''), str(testo or '')


def corrisponde(regola, mail):
    """True se la mail soddisfa TUTTE le condizioni della regola (struttura o regola con 'struttura')."""
    s = regola.get('struttura') if isinstance(regola, dict) and 'struttura' in regola else regola
    s = valida(s) if isinstance(s, dict) else None
    if not s:
        return False
    nome, addr, ogg, testo = _campi(mail)
    c = s['condizioni']
    if 'mittente_contiene' in c:
        if _norm(c['mittente_contiene']) not in _norm(nome + ' ' + addr):
            return False
    if 'dominio' in c:
        d = addr.lower().rsplit('@', 1)[-1].strip('> ') if '@' in addr else ''
        if not (d == c['dominio'] or d.endswith('.' + c['dominio'])):
            return False
    if 'oggetto_contiene' in c and _norm(c['oggetto_contiene']) not in _norm(ogg):
        return False
    if 'testo_contiene' in c and _norm(c['testo_contiene']) not in _norm(testo):
        return False
    return True


def etichetta(regola):
    t = str((regola or {}).get('testo') or '').strip() or descrivi((regola or {}).get('struttura') or {})
    return 'regola: ' + re.sub(r'\s+', ' ', t)[:60]


def applica(regole, classificazione, mail=None, oggi=None):
    """Applica le regole ATTIVE che corrispondono alla classificazione di base. Non modifica l'input.
    Ritorna una copia con in piu': 'etichette' (lista 'regola: ...'), 'regole_ids', 'sposta_in',
    'sposta_auto' (True solo se la regola che sceglie la cartella ha auto=true), 'ignora'.
    Se piu' regole toccano lo stesso campo vince la prima (id piu' basso)."""
    out = dict(classificazione or {})
    out.setdefault('etichette', [])
    out.setdefault('regole_ids', [])
    out.setdefault('sposta_in', None)
    out.setdefault('sposta_auto', False)
    out.setdefault('ignora', False)
    if mail is None:
        mail = out.get('mail')
    fatti = set()
    for r in sorted((x for x in (regole or []) if x.get('attiva', True)), key=lambda x: x.get('id') or 0):
        if not corrisponde(r, mail):
            continue
        s = valida(r.get('struttura'))
        az = s['azione']
        toccato = False
        if az.get('ignora') and 'ignora' not in fatti:
            out['ignora'] = True
            out['categoria'] = 'newsletter'
            out['richiede_risposta'] = False
            out['scadenza'] = None
            out['importo'] = None
            fatti.add('ignora')
            toccato = True
        if not out['ignora']:
            if 'priorita' in az and 'priorita' not in fatti:
                out['priorita'] = az['priorita']
                fatti.add('priorita')
                toccato = True
                if out.get('categoria') in ('info', 'newsletter') and 'categoria' not in az:
                    out['categoria'] = 'pratica'  # una mail resa urgente diventa una pratica
            if 'categoria' in az and 'categoria' not in fatti:
                out['categoria'] = az['categoria']
                if az['categoria'] != 'pratica':
                    out['richiede_risposta'] = False
                    out['scadenza'] = None
                    out['importo'] = None
                fatti.add('categoria')
                toccato = True
            if 'scadenza_giorni' in az and 'scadenza' not in fatti and oggi is not None \
                    and out.get('categoria') == 'pratica':
                nuova = oggi + timedelta(days=az['scadenza_giorni'])
                att = out.get('scadenza')
                out['scadenza'] = nuova if (att is None or nuova < att) else att
                out['scadenza_regola'] = out['scadenza']
                fatti.add('scadenza')
                toccato = True
        if 'sposta_in' in az and out['sposta_in'] is None:
            out['sposta_in'] = az['sposta_in']
            out['sposta_auto'] = bool(r.get('auto'))
            toccato = True
        if toccato:
            out['etichette'].append(etichetta(r))
            out['regole_ids'].append(r.get('id'))
    return out


def descrivi(s):
    """Frase italiana che spiega la regola, per l'anteprima."""
    s = valida(s) if isinstance(s, dict) else None
    if not s:
        return 'Regola non valida.'
    c, a = s['condizioni'], s['azione']
    quando = []
    if 'mittente_contiene' in c:
        quando.append('il mittente contiene «%s»' % c['mittente_contiene'])
    if 'dominio' in c:
        quando.append('l\'indirizzo e\' del dominio %s' % c['dominio'])
    if 'oggetto_contiene' in c:
        quando.append('l\'oggetto contiene «%s»' % c['oggetto_contiene'])
    if 'testo_contiene' in c:
        quando.append('il testo contiene «%s»' % c['testo_contiene'])
    fare = []
    if a.get('ignora'):
        fare.append('la ignoro (nessuna pratica, nessuna notifica)')
    if 'priorita' in a:
        fare.append('priorita\' %s' % a['priorita'])
    if 'categoria' in a:
        fare.append('la considero «%s»' % a['categoria'])
    if 'scadenza_giorni' in a:
        fare.append('scadenza entro %d giorni' % a['scadenza_giorni'])
    if 'sposta_in' in a:
        fare.append('la sposterei in «%s»' % a['sposta_in'])
    return 'Quando %s: %s.' % (' e '.join(quando), ', '.join(fare))
