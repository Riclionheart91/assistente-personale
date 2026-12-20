"""Pagine condivisibili di Lio: schede HTML statiche, autocontenute, con link a scadenza e revocabile. Motore puro (solo kv + stdlib).

Regole ferme:
- Il token del link si vede UNA volta sola (alla creazione). Nel kv resta solo l'impronta sha256: chi legge il database non ricostruisce il link.
- Link sconosciuto, scaduto o revocato: la stessa identica risposta 404 (non si capisce quale dei tre).
- La pagina e' HTML senza script e senza risorse esterne; tutto il testo passa da html.escape PRIMA di qualunque formattazione.
- Le pagine private non si servono se la richiesta arriva da Funnel (pubblico). Le pagine «pubbliche» solo se l'opzione e' accesa.
- Il contenuto e' gia' stato mascherato (anonimizzazione) da chi crea la pagina: qui non entra mai nulla di non rivisto dall'utente.
"""
import hashlib
import hmac
import html
import json
import re
import secrets
from datetime import datetime, timedelta

KV_VOCI = 'pagine_voci'
KV_CONTENUTI = 'pagine_contenuti'
KV_PUBBLICHE = 'pagine_pubbliche'
MAX_PAGINE = 50
MAX_CONTENUTO = 60000
TTL_DEFAULT = 7
TTL_MAX = 30
TTL_MAX_PUBBLICA = 3
MAX_MANCATI = 10
FINESTRA_MANCATI = 600
_RX_TOKEN = re.compile(r'^[A-Za-z0-9_\-]{32,128}$')

CSP = ("default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
INTESTAZIONI = (
    ('Content-Type', 'text/html; charset=utf-8'), ('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff'),
    ('Referrer-Policy', 'no-referrer'), ('X-Robots-Tag', 'noindex, nofollow'), ('X-Frame-Options', 'DENY'),
    ('Cross-Origin-Resource-Policy', 'same-origin'), ('Content-Security-Policy', CSP))

_CSS = ('body{font:16px/1.5 -apple-system,system-ui,sans-serif;max-width:720px;margin:0 auto;padding:20px;color:#1c1c1e;background:#fff}'
        'h1{font-size:24px;margin:0 0 4px}h2{font-size:18px;margin:22px 0 6px}h3{font-size:16px;margin:16px 0 4px}'
        'p,li{overflow-wrap:anywhere}table{border-collapse:collapse;width:100%;margin:8px 0}'
        'th,td{border-bottom:1px solid #e5e5ea;padding:6px 8px;text-align:left;font-size:15px}'
        '.s{color:#6e6e73;font-size:13px}.o{background:#f2f2f7;border-radius:6px;padding:0 4px;color:#6e6e73}'
        '@media(prefers-color-scheme:dark){body{background:#000;color:#f2f2f7}th,td{border-color:#3a3a3c}.o{background:#2c2c2e}}')


def impronta_token(token):
    return hashlib.sha256(str(token).encode()).hexdigest()


def impronta_contenuto(titolo, testo):
    return hashlib.sha256((str(titolo) + '\n\x00\n' + str(testo)).encode()).hexdigest()


def _inline(riga):
    """Dopo l'escape: **grassetto** e segnaposto ‹omesso: X›. Nessun link, nessun HTML dall'esterno."""
    r = html.escape(riga, quote=True)
    r = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', r)
    r = re.sub(r'\[([A-Z]+)_\d+\]', lambda m: '<span class="o">omesso: %s</span>' % m.group(1).lower(), r)
    return r


def _tabella(righe):
    celle = [[c.strip() for c in r.strip().strip('|').split('|')] for r in righe if not re.match(r'^\s*\|?[\s:\-|]+\|?\s*$', r)]
    if not celle:
        return ''
    out = ['<table>']
    for i, r in enumerate(celle):
        tag = 'th' if i == 0 else 'td'
        out.append('<tr>%s</tr>' % ''.join('<%s>%s</%s>' % (tag, _inline(c), tag) for c in r))
    out.append('</table>')
    return ''.join(out)


def markdown_sicuro(testo):
    """Mini-markdown (titoli, elenchi, tabelle, paragrafi) applicato DOPO l'escape. Mai HTML in ingresso."""
    out, lista, tab = [], False, []

    def chiudi():
        nonlocal lista, tab
        if lista:
            out.append('</ul>')
            lista = False
        if tab:
            out.append(_tabella(tab))
            tab = []
    for riga in str(testo or '').replace('\r', '').split('\n'):
        s = riga.rstrip()
        if s.lstrip().startswith('|') and s.count('|') >= 2:
            if lista:
                chiudi()
            tab.append(s)
            continue
        if tab:
            chiudi()
        m = re.match(r'^(#{1,3})\s+(.*)$', s)
        if m:
            chiudi()
            n = min(len(m.group(1)) + 1, 3)
            out.append('<h%d>%s</h%d>' % (n, _inline(m.group(2)), n))
        elif re.match(r'^\s*[-*•]\s+', s):
            if not lista:
                out.append('<ul>')
                lista = True
            out.append('<li>%s</li>' % _inline(re.sub(r'^\s*[-*•]\s+', '', s)))
        elif not s.strip():
            chiudi()
        else:
            chiudi()
            out.append('<p>%s</p>' % _inline(s))
    chiudi()
    return ''.join(out)


def costruisci_html(titolo, testo, scade_iso='', nota=''):
    corpo = markdown_sicuro(testo)
    piede = 'Scheda creata da Lio.' + (' Valida fino al %s.' % html.escape(scade_iso[:10]) if scade_iso else '')
    if nota:
        piede += ' ' + html.escape(nota)
    return ('<!doctype html><html lang="it"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="robots" content="noindex,nofollow"><meta name="referrer" content="no-referrer"><title>%s</title><style>%s</style></head>'
            '<body><h1>%s</h1>%s<p class="s">%s</p></body></html>' % (html.escape(titolo), _CSS, html.escape(titolo), corpo, piede))


def _404():
    corpo = b'{"ok":false,"data":null,"error":"Non trovato."}'
    return 404, corpo, (('Content-Type', 'application/json; charset=utf-8'), ('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff'))


class Pagine:
    def __init__(self, kv_get, kv_set, adesso=None, orologio=None):
        self._get, self._set = kv_get, kv_set
        self._adesso = adesso or datetime.now
        self._mancati = {}            # ip -> [istanti]: solo in memoria

    # ----- indice
    def _voci(self):
        try:
            d = json.loads(self._get(KV_VOCI) or '[]')
        except (ValueError, TypeError):
            d = []
        return [v for v in d if isinstance(v, dict) and v.get('id')]

    def _salva(self, lst):
        self._set(KV_VOCI, json.dumps(lst, ensure_ascii=False))

    def _contenuti(self):
        try:
            d = json.loads(self._get(KV_CONTENUTI) or '{}')
        except (ValueError, TypeError):
            d = {}
        return d if isinstance(d, dict) else {}

    def pubbliche_attive(self):
        return str(self._get(KV_PUBBLICHE) or '') == '1'

    def imposta_pubbliche(self, si):
        self._set(KV_PUBBLICHE, '1' if si else '0')

    @staticmethod
    def _ora(s):
        try:
            return datetime.fromisoformat(s)
        except (ValueError, TypeError):
            return None

    def _stato(self, v):
        if v.get('revocata'):
            return 'revocata'
        sc = self._ora(v.get('scade'))
        if sc is None or sc <= self._adesso():
            return 'scaduta'
        return 'attiva'

    def elenco(self):
        """Mai il token (non esiste piu') ne' il contenuto."""
        out = []
        for v in reversed(self._voci()):
            out.append({k: v.get(k) for k in ('id', 'titolo', 'fonte', 'creata', 'scade', 'visite', 'ultima_visita', 'pubblica', 'dimensione')}
                       | {'stato': self._stato(v)})
        return out

    # ----- creazione / revoca
    def crea(self, titolo, testo, fonte='', giorni=TTL_DEFAULT, pubblica=False):
        """Torna (voce, token). Il token e' mostrato solo qui."""
        titolo = str(titolo or '').strip()[:120] or 'Scheda di Lio'
        testo = str(testo or '')
        if not testo.strip():
            raise ValueError('La pagina è vuota.')
        if len(testo) > MAX_CONTENUTO:
            raise ValueError('Il contenuto è troppo lungo per una pagina.')
        try:
            giorni = int(giorni)
        except (ValueError, TypeError):
            giorni = TTL_DEFAULT
        massimo = TTL_MAX_PUBBLICA if pubblica else TTL_MAX
        giorni = max(1, min(giorni, massimo))
        voci = self._voci()
        attive = [v for v in voci if self._stato(v) == 'attiva']
        if len(attive) >= MAX_PAGINE:
            raise ValueError('Ci sono già %d pagine attive: revocane qualcuna.' % MAX_PAGINE)
        ora = self._adesso()
        token = secrets.token_urlsafe(32)
        vid = secrets.token_hex(6)
        voce = {'id': vid, 'titolo': titolo, 'fonte': str(fonte)[:40], 'token_hash': impronta_token(token), 'creata': ora.isoformat(timespec='seconds'),
                'scade': (ora + timedelta(days=giorni)).isoformat(timespec='seconds'), 'revocata': False, 'visite': 0, 'ultima_visita': '',
                'pubblica': bool(pubblica), 'dimensione': len(testo)}
        cont = self._contenuti()
        cont[vid] = costruisci_html(titolo, testo, voce['scade'])
        # pulizia: via le pagine scadute/revocate vecchie (restano le ultime 20 per lo storico)
        morte = [v for v in voci if self._stato(v) != 'attiva']
        for v in morte[:-20]:
            voci.remove(v)
            cont.pop(v['id'], None)
        for v in voci:                # il contenuto di una pagina non piu' valida non serve a nessuno
            if self._stato(v) != 'attiva':
                cont.pop(v['id'], None)
        voci.append(voce)
        self._salva(voci)
        self._set(KV_CONTENUTI, json.dumps(cont, ensure_ascii=False))
        return dict(voce, stato='attiva'), token

    def revoca(self, vid):
        voci = self._voci()
        for v in voci:
            if v['id'] == vid:
                v['revocata'] = True
                self._salva(voci)
                cont = self._contenuti()
                if cont.pop(vid, None) is not None:
                    self._set(KV_CONTENUTI, json.dumps(cont, ensure_ascii=False))
                return True
        return False

    def revoca_tutte(self):
        n = 0
        for v in self._voci():
            if self._stato(v) == 'attiva' and self.revoca(v['id']):
                n += 1
        return n

    # ----- servizio
    def _troppi_mancati(self, ip):
        ora = self._adesso().timestamp()
        lst = [t for t in self._mancati.get(ip, []) if ora - t < FINESTRA_MANCATI]
        self._mancati[ip] = lst
        if len(self._mancati) > 500:
            self._mancati = {k: v for k, v in self._mancati.items() if v}
        return len(lst) >= MAX_MANCATI

    def _manca(self, ip):
        self._mancati.setdefault(ip, []).append(self._adesso().timestamp())

    def servi(self, token, intestazioni=None, ip=''):
        """-> (stato, corpo bytes, intestazioni). Token non valido/scaduto/revocato/di altro tipo: sempre lo stesso 404."""
        ip = str(ip or '')
        if self._troppi_mancati(ip):
            return 429, b'{"ok":false,"data":null,"error":"Troppi tentativi."}', (('Content-Type', 'application/json; charset=utf-8'),
                                                                                  ('Cache-Control', 'no-store'), ('Retry-After', '600'))
        token = str(token or '')
        if not _RX_TOKEN.match(token):
            self._manca(ip)
            return _404()
        h = impronta_token(token)
        voci = self._voci()
        trovata = None
        for v in voci:
            if hmac.compare_digest(str(v.get('token_hash') or ''), h):
                trovata = v
        if trovata is None or self._stato(trovata) != 'attiva':
            self._manca(ip)
            return _404()
        funnel = bool(intestazioni is not None and intestazioni.get('Tailscale-Funnel-Request'))
        if funnel and not (trovata.get('pubblica') and self.pubbliche_attive()):
            self._manca(ip)
            return _404()
        if trovata.get('pubblica') and not self.pubbliche_attive():
            self._manca(ip)
            return _404()
        corpo = self._contenuti().get(trovata['id'])
        if not corpo:
            self._manca(ip)
            return _404()
        trovata['visite'] = int(trovata.get('visite') or 0) + 1
        trovata['ultima_visita'] = self._adesso().isoformat(timespec='seconds')
        self._salva(voci)
        return 200, corpo.encode('utf-8'), INTESTAZIONI
