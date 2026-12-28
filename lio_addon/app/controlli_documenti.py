"""Controlli sui documenti (plugin di api_controlli, dominio 'documenti'): scadenze di contratti, garanzie e recessi.
Solo lettura: nessuna scrittura, nessun invio. Nei rilievi mai il testo dei documenti: solo titolo, date e cosa fare.

Dati gia' presenti nell'app:
- tabella documenti (titolo, categoria, data_doc, evento JSON, testo letto dalla foto): si cercano le righe che parlano di
  scadenza/garanzia/recesso/disdetta/rinnovo (le stesse parole di api_cloud._RE_CITA) con una data futura, oppure una durata
  (es. 'garanzia 24 mesi') sommata alla data del documento;
- contratti di luce e gas (app._contratti(): fine, preavviso) letti dalle bollette o salvati da te;
- app.fornitore_di (anagrafica, sola lettura) per il nome del fornitore."""
import json
import re
from datetime import date, datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

from core_base import extract_dates

DOMINIO = 'documenti'
FUSO = 'Europe/Rome'
MAX_TESTO = 20000

CATALOGO = [
    {'id': 'documenti_scadenze', 'nome': 'Scadenze di contratti e garanzie', 'area': 'documenti', 'attivo': True,
     'descrizione': 'Contratti, garanzie e termini di recesso o disdetta dei documenti archiviati che scadono a breve.',
     'soglie': [('giorni', 'Avvisami entro', 30, 3, 365, 'giorni'),
                ('massimo', 'Avvisi al massimo per giro', 5, 1, 20, 'n')]},
    {'id': 'documenti_contratti_utenze', 'nome': 'Scadenza contratto luce e gas', 'area': 'documenti', 'attivo': True,
     'descrizione': 'Il contratto di luce o gas sta per finire o il termine per la disdetta sta arrivando.',
     'soglie': [('giorni', 'Avvisami entro', 60, 7, 365, 'giorni')]},
]

_RE_TIPI = (  # dal piu' specifico: la prima che corrisponde decide il tipo
    ('recesso', re.compile(r'recess', re.I)),
    ('garanzia', re.compile(r'garanzi', re.I)),
    ('disdetta', re.compile(r'disdett|preavviso|rinnov', re.I)),
    ('scadenza', re.compile(r'scadenz|scade|validit|fino al|durata', re.I)),
)
_RE_DURATA = re.compile(r'(\d{1,2})\s*(mesi|mese|anni|anno)\b', re.I)
_RE_TITOLO_CONTRATTO = re.compile(r'contratt|garanzi|polizz|assicur|abbonament|recess|disdett|utenz|fornitur|offert', re.I)
_CATEGORIE_CONTRATTO = ('contratto',)
_ETICHETTA = {'recesso': 'recesso', 'garanzia': 'garanzia', 'disdetta': 'contratto', 'scadenza': 'contratto'}
_DATA_UTENZA = {'luce': 'luce', 'gas': 'gas'}


def _oggi(adesso):
    if adesso.tzinfo is None:
        return adesso.date()
    return adesso.astimezone(ZoneInfo(FUSO) if ZoneInfo else timezone.utc).date()


def _it(d):
    return d.strftime('%d/%m/%Y')


def _tra(g):
    return 'oggi' if g == 0 else ('domani' if g == 1 else 'tra %d giorni' % g)


def gravita_per(giorni):
    """3 solo se scade entro 3 giorni, 2 entro 14, altrimenti 1."""
    return 3 if giorni <= 3 else (2 if giorni <= 14 else 1)


def aggiungi_mesi(d, n):
    m = d.month - 1 + n
    a, me = d.year + m // 12, m % 12 + 1
    for g in (d.day, 30, 29, 28):
        try:
            return date(a, me, g)
        except ValueError:
            continue
    return d


def _durata(riga, base):
    """'garanzia 24 mesi' + data del documento -> data di fine (None se non si puo' calcolare)."""
    m = _RE_DURATA.search(riga)
    if not m or base is None:
        return None
    n = int(m.group(1))
    if not 0 < n <= 99:
        return None
    return aggiungi_mesi(base, n if m.group(2).lower().startswith('mes') else n * 12)


def _tipo_riga(riga):
    for tipo, rx in _RE_TIPI:
        if rx.search(riga):
            return tipo
    return None


def scadenze_da_testo(testo, oggi, data_doc=None, generiche=True):
    """[(tipo, data)] dalle righe del testo che parlano di scadenze e hanno una data futura (o una durata dalla data del
    documento). generiche=False: ignora le righe con la sola parola 'scadenza' (fatture, bollette: non sono contratti)."""
    out = []
    for riga in (testo or '')[:MAX_TESTO].splitlines():
        r = re.sub(r'\s+', ' ', riga).strip()
        if not 6 <= len(r) <= 400:
            continue
        tipo = _tipo_riga(r)
        if tipo is None or (tipo == 'scadenza' and not generiche):
            continue
        date_r = [d for d in extract_dates(r, oggi) if d.year >= oggi.year - 1]
        d = max(date_r) if date_r else _durata(r, data_doc)
        if d is not None and d >= oggi:
            out.append((tipo, d))
    return out


def rilievi_documento(doc, oggi, soglia, nome_fornitore=''):
    """Rilievi di un documento {id, titolo, categoria, data_doc, evento, testo}. Una scadenza per tipo, la piu' vicina."""
    titolo = re.sub(r'\s+', ' ', str(doc.get('titolo') or '')).strip()[:80] or 'documento'
    contratto = (str(doc.get('categoria') or '').lower() in _CATEGORIE_CONTRATTO
                 or bool(_RE_TITOLO_CONTRATTO.search(titolo)))
    trovate = scadenze_da_testo(doc.get('testo'), oggi, _data(doc.get('data_doc')), generiche=contratto)
    ev = doc.get('evento')
    if isinstance(ev, str):
        try:
            ev = json.loads(ev)
        except ValueError:
            ev = None
    if contratto and isinstance(ev, dict) and _data(ev.get('data')):
        trovate.append(('scadenza', _data(ev['data'])))
    per_tipo = {}
    for tipo, d in trovate:
        if d >= oggi and (tipo not in per_tipo or d < per_tipo[tipo]):
            per_tipo[tipo] = d
    out = []
    for tipo, d in per_tipo.items():
        g = (d - oggi).days
        if g > soglia:
            continue
        if tipo == 'recesso':
            cosa = 'Se vuoi recedere devi farlo entro il %s.' % _it(d)
        elif tipo == 'garanzia':
            cosa = 'Dopo questa data la garanzia non copre piu\': se qualcosa non va, fallo valere prima.'
        else:
            cosa = 'Se non vuoi rinnovarlo o proseguire, manda la disdetta o il recesso entro il %s.' % _it(d)
        out.append({'controllo': 'documenti_scadenze', 'dominio': DOMINIO, 'tipo': 'scadenza_' + tipo,
                    'titolo': 'Scade %s: %s' % (_ETICHETTA[tipo], titolo),
                    'dettaglio': 'Il %s (%s).%s %s' % (_it(d), _tra(g), (' Fornitore: %s.' % nome_fornitore) if nome_fornitore else '', cosa),
                    'gravita': gravita_per(g), 'fonte': 'Documenti', '_giorni': g})
    return out


def _data(v):
    try:
        return datetime.strptime(str(v)[:10], '%Y-%m-%d').date()
    except (ValueError, TypeError):
        return None


def rilievi_utenze(contratti, oggi, soglia, nome_di=lambda t, c: ''):
    """contratti: {'luce': {fine, preavviso (giorni), ...}, 'gas': {...}} come app._contratti()."""
    out = []
    for tipo in ('luce', 'gas'):
        c = (contratti or {}).get(tipo)
        fine = _data((c or {}).get('fine'))
        if not fine or fine < oggi:
            continue
        pre = c.get('preavviso')
        pre = int(pre) if isinstance(pre, (int, float)) and not isinstance(pre, bool) and 0 < pre <= 180 else 0
        disdetta = fine - timedelta(days=pre) if pre else None
        g_fine = (fine - oggi).days
        g_dis = (disdetta - oggi).days if disdetta else None
        if g_fine > soglia and not (g_dis is not None and 0 <= g_dis <= soglia):
            continue
        forn = nome_di(tipo, c)
        pezzi = ['Il contratto di %s finisce il %s (%s).' % (tipo, _it(fine), _tra(g_fine))]
        if disdetta and g_dis >= 0:
            pezzi.append('Per disdire o cambiare offerta c\'e\' il preavviso di %d giorni: devi muoverti entro il %s (%s).'
                         % (pre, _it(disdetta), _tra(g_dis)))
        elif disdetta:
            pezzi.append('Il preavviso di %d giorni e\' gia\' passato: controlla se si rinnova da solo.' % pre)
        else:
            pezzi.append('Decidi se rinnovare o cambiare offerta prima di quella data.')
        if forn:
            pezzi.append('Fornitore: %s.' % forn)
        scad = g_dis if (disdetta and g_dis >= 0) else g_fine
        out.append({'controllo': 'documenti_contratti_utenze', 'dominio': DOMINIO, 'tipo': 'scadenza_contratto_' + tipo,
                    'titolo': 'Scade contratto: %s' % _DATA_UTENZA[tipo], 'dettaglio': ' '.join(pezzi),
                    'gravita': gravita_per(scad), 'fonte': 'Contratti'})
    return out


# --- ingresso del plugin -------------------------------------------------
def _ass(app):
    """Contratti e anagrafica stanno sull'Assistant (app.assistant); nei test puo' essere l'app stessa."""
    return getattr(app, 'assistant', None) or app


def _fornitore(app, *fonti):
    fn = getattr(_ass(app), 'fornitore_di', None)
    if not callable(fn):
        return ''
    for f in fonti:
        if not f:
            continue
        try:
            r = fn(f)
        except Exception:
            r = None
        if r and r.get('nome'):
            return str(r['nome'])[:60]
    return ''


def rilievi(app, adesso, attivi):
    oggi = _oggi(adesso)
    out = []
    if 'documenti_scadenze' in attivi:
        s = attivi['documenti_scadenze']
        trovati = []  # (giorni alla scadenza, rilievo)
        for d in app.db.all("SELECT id, titolo, categoria, data_doc, evento, testo FROM documenti "
                            "ORDER BY id DESC LIMIT 400"):
            trovati += rilievi_documento(d, oggi, s['giorni'], _fornitore(app, d.get('titolo')))
        trovati.sort(key=lambda r: (-r['gravita'], r['_giorni']))
        out += [{k: v for k, v in r.items() if k != '_giorni'} for r in trovati[:max(0, int(s['massimo']))]]
    if 'documenti_contratti_utenze' in attivi:
        fn = getattr(_ass(app), '_contratti', None)
        contratti = fn() if callable(fn) else {}
        out += rilievi_utenze(contratti, oggi, attivi['documenti_contratti_utenze']['giorni'],
                              lambda t, c: _fornitore(app, (c or {}).get('fornitore')))
    return out
