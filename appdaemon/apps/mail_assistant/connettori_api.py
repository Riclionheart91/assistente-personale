"""Connettori per API pubbliche: catalogo dichiarativo + esecutore con le difese di Lio. Motore puro: rete, DNS e archivio token sono
iniettabili, cosi' tutto si prova senza Internet.

Cosa fa: chiama le API PUBBLICHE e documentate di un servizio, con le operazioni che il catalogo dichiara (di LETTURA per
predefinito; le scritture solo se dichiarate e sempre con conferma). Cosa NON fa: niente reverse engineering, niente siti senza API,
niente account creati, termini accettati o credenziali inserite al posto tuo, niente password o carte.

Difese (sempre, in quest'ordine):
  * i parametri si controllano contro lo schema dell'operazione (tipi, limiti, scelte); un riferimento `token:` non e' un parametro;
  * solo https, host del connettore, mai IP o nomi interni (browser_sicurezza), DNS controllato e connessione fissata sull'IP
    pubblico verificato; i redirect si seguono solo verso lo STESSO host (al massimo 2), mai altrove;
  * il token (archivio_token) e' legato a un host: si mette nell'intestazione solo se e' l'host del connettore, all'ultimo
    momento, mai nei log, mai nei messaggi; la risposta passa dal filtro che oscura ogni token noto;
  * timeout, dimensione massima, tetto di chiamate al minuto per connettore;
  * la risposta e' un DATO NON ATTENDIBILE: delimitata, ripulita, segnalata se sembra un'istruzione (browser_sicurezza.avvolgi_dati)."""
import http.client
import json
import re
import socket
import threading
import time
import urllib.parse
from collections import deque

import archivio_token as AT
import browser_sicurezza as BS

TIMEOUT = 12
MAX_RISPOSTA = 512 * 1024
MAX_TESTO = 6000
MAX_REDIRECT = 2
LIMITE_MINUTO = 20
LIMITE_MINUTO_MAX = 60
LIMITE_ORA = 300
MAX_CONNETTORI, MAX_OPERAZIONI, MAX_PARAMETRI = 30, 30, 12
METODI_LETTURA = ('GET',)
METODI_SCRITTURA = ('POST', 'PUT', 'PATCH', 'DELETE')
TIPI_AUTH = ('nessuna', 'bearer', 'header')
TIPI_PARAM = ('testo', 'numero', 'intero', 'scelta', 'data', 'booleano')
DOVE = ('query', 'percorso', 'corpo')
_ID = re.compile(r'^[a-z0-9][a-z0-9_-]{1,30}$')
_HDR = re.compile(r'^[A-Za-z][A-Za-z0-9-]{0,40}$')
_HDR_VIETATI = frozenset(('host', 'content-length', 'content-type', 'cookie', 'set-cookie', 'transfer-encoding', 'connection', 'user-agent',
                          'accept', 'accept-encoding', 'location', 'proxy-authorization', 'x-forwarded-for', 'x-forwarded-host'))
_PERC = re.compile(r'^/[A-Za-z0-9._~\-/{}]*$')
_PLACEH = re.compile(r'\{([a-z][a-z0-9_]{0,30})\}')
_NOME_PAR = re.compile(r'^[A-Za-z][A-Za-z0-9_.\-]{0,40}$')
_SEG = re.compile(r'^[A-Za-z0-9._~-]{1,100}$')
_CTRL = re.compile(r'[\x00-\x1f\x7f]')


class ErroreConnettore(Exception):
    """Messaggio gia' pronto per chi usa Lio (mai tracce, mai valori di token)."""


def _t(v, n):
    return re.sub(r'\s+', ' ', _CTRL.sub(' ', str(v if v is not None else ''))).strip()[:n]


# ------------------------------------------------------------------------------------------------ catalogo
def valida_connettore(d, ammetti_scritture=True):
    """Dizionario del catalogo -> forma normalizzata, oppure ErroreConnettore. Non apre la rete."""
    if not isinstance(d, dict):
        raise ErroreConnettore('Definizione non valida.')
    cid = str(d.get('id') or '').strip().lower()
    if not _ID.match(cid):
        raise ErroreConnettore('Identificativo non valido (lettere minuscole, numeri, - e _).')
    nome = _t(d.get('nome'), 60)
    if len(nome) < 2:
        raise ErroreConnettore('Il connettore ha bisogno di un nome.')
    url = str(d.get('url_base') or '').strip()
    try:
        u = urllib.parse.urlsplit(url)
        porta = u.port
    except ValueError:
        raise ErroreConnettore('Indirizzo base non valido.')
    if u.scheme != 'https' or not u.hostname:
        raise ErroreConnettore('L\'indirizzo base deve essere https.')
    if u.username or u.password or u.query or u.fragment or '@' in u.netloc:
        raise ErroreConnettore('L\'indirizzo base non deve avere credenziali, parametri o frammenti.')
    if porta not in (None, 443):
        raise ErroreConnettore('Porta non ammessa: solo la 443.')
    try:
        host = AT.valida_host(u.hostname)
    except AT.ErroreToken as e:
        raise ErroreConnettore(str(e))
    base = (u.path or '').rstrip('/')
    if base and not _PERC.match(base + '/') or '..' in base or '//' in base:
        raise ErroreConnettore('Percorso base non valido.')
    auth_in = d.get('auth') if isinstance(d.get('auth'), dict) else {'tipo': 'nessuna'}
    tipo_auth = str(auth_in.get('tipo') or 'nessuna').lower()
    if tipo_auth not in TIPI_AUTH:
        raise ErroreConnettore('Tipo di autenticazione non ammesso (nessuna, bearer, header).')
    auth = {'tipo': tipo_auth}
    if tipo_auth == 'header':
        nh = str(auth_in.get('nome') or '').strip()
        if not _HDR.match(nh) or nh.lower() in _HDR_VIETATI:
            raise ErroreConnettore('Nome dell\'intestazione di autenticazione non valido.')
        auth['nome'] = nh
    tok = str(d.get('token') or '').strip()
    if tok:
        try:
            tok = AT.rif(AT.nome_da_rif(tok))
        except AT.ErroreToken:
            raise ErroreConnettore('Riferimento al token non valido.')
        if tipo_auth == 'nessuna':
            raise ErroreConnettore('Questo connettore non usa un token.')
    ops_in = d.get('operazioni')
    if not isinstance(ops_in, list) or not ops_in:
        raise ErroreConnettore('Dichiara almeno una operazione.')
    if len(ops_in) > MAX_OPERAZIONI:
        raise ErroreConnettore('Troppe operazioni.')
    ops, visti = [], set()
    for o in ops_in:
        op = _valida_operazione(o, ammetti_scritture)
        if op['id'] in visti:
            raise ErroreConnettore('Operazione ripetuta: %s.' % op['id'])
        visti.add(op['id'])
        ops.append(op)
    lim = d.get('limite_minuto', LIMITE_MINUTO)
    try:
        lim = max(1, min(int(lim), LIMITE_MINUTO_MAX))
    except (TypeError, ValueError):
        lim = LIMITE_MINUTO
    prova = str(d.get('prova') or '').strip()
    if prova and prova not in visti:
        raise ErroreConnettore('L\'operazione di prova non esiste.')
    out = {'id': cid, 'nome': nome, 'descrizione': _t(d.get('descrizione'), 200), 'url_base': 'https://' + host + base, 'host': host,
           'base': base, 'auth': auth, 'operazioni': ops, 'limite_minuto': lim, 'prova': prova,
           'documentazione': _t(d.get('documentazione'), 200), 'token_dove': _t(d.get('token_dove'), 200)}
    if tok:
        out['token'] = tok
    if d.get('modello') is True:
        out['modello'] = True
    return out


def _valida_operazione(o, ammetti_scritture):
    if not isinstance(o, dict):
        raise ErroreConnettore('Operazione non valida.')
    oid = str(o.get('id') or '').strip().lower()
    if not _ID.match(oid):
        raise ErroreConnettore('Identificativo di operazione non valido.')
    metodo = str(o.get('metodo') or 'GET').upper()
    if metodo not in METODI_LETTURA + METODI_SCRITTURA:
        raise ErroreConnettore('Metodo non ammesso: %s.' % _t(metodo, 10))
    scrittura = metodo in METODI_SCRITTURA
    if scrittura and o.get('scrittura') is not True:
        raise ErroreConnettore('Un\'operazione che scrive va dichiarata con «scrittura: true».')
    if scrittura and not ammetti_scritture:
        raise ErroreConnettore('Qui sono ammesse solo operazioni di lettura.')
    if not scrittura and o.get('scrittura') is True:
        raise ErroreConnettore('Un\'operazione GET non puo\' essere una scrittura.')
    perc = str(o.get('percorso') or '').strip()
    if not _PERC.match(perc) or '..' in perc or '//' in perc:
        raise ErroreConnettore('Percorso non valido in %s.' % oid)
    par_in = o.get('parametri') or []
    if not isinstance(par_in, list) or len(par_in) > MAX_PARAMETRI:
        raise ErroreConnettore('Parametri non validi in %s.' % oid)
    pars, nomi = [], set()
    for p in par_in:
        pars.append(_valida_parametro(p, oid, scrittura))
        if pars[-1]['nome'] in nomi:
            raise ErroreConnettore('Parametro ripetuto in %s.' % oid)
        nomi.add(pars[-1]['nome'])
    segnaposto = set(_PLACEH.findall(perc))
    if re.sub(_PLACEH, '', perc).count('{') or re.sub(_PLACEH, '', perc).count('}'):
        raise ErroreConnettore('Percorso non valido in %s.' % oid)
    dichiarati = {p['nome'] for p in pars if p['dove'] == 'percorso'}
    if segnaposto != dichiarati:
        raise ErroreConnettore('I segnaposto del percorso non corrispondono ai parametri in %s.' % oid)
    fissi = o.get('fissi') or {}
    if not isinstance(fissi, dict) or len(fissi) > 10:
        raise ErroreConnettore('Parametri fissi non validi in %s.' % oid)
    fissi_ok = {}
    for k, v in fissi.items():
        if not _NOME_PAR.match(str(k)) or isinstance(v, (dict, list)) or AT.e_riferimento(v):
            raise ErroreConnettore('Parametro fisso non valido in %s.' % oid)
        fissi_ok[str(k)] = _t(v, 200) if isinstance(v, str) else v
    ris = o.get('risposta') if isinstance(o.get('risposta'), dict) else {}
    campi = [str(c)[:60] for c in (ris.get('campi') or []) if re.match(r'^[A-Za-z0-9_.\-\[\]]{1,60}$', str(c))][:30]
    return {'id': oid, 'descrizione': _t(o.get('descrizione'), 200), 'metodo': metodo, 'percorso': perc, 'scrittura': scrittura,
            'parametri': pars, 'fissi': fissi_ok, 'risposta': {'campi': campi}}


def _valida_parametro(p, oid, scrittura):
    if not isinstance(p, dict) or not _NOME_PAR.match(str(p.get('nome') or '')):
        raise ErroreConnettore('Parametro non valido in %s.' % oid)
    tipo = str(p.get('tipo') or 'testo')
    if tipo not in TIPI_PARAM:
        raise ErroreConnettore('Tipo di parametro non ammesso in %s.' % oid)
    dove = str(p.get('dove') or 'query')
    if dove not in DOVE or (dove == 'corpo' and not scrittura):
        raise ErroreConnettore('Posizione del parametro non ammessa in %s.' % oid)
    out = {'nome': str(p['nome']), 'tipo': tipo, 'dove': dove, 'obbligatorio': bool(p.get('obbligatorio')), 'descrizione': _t(p.get('descrizione'), 120)}
    if tipo in ('numero', 'intero'):
        for k in ('min', 'max'):
            if p.get(k) is not None:
                if isinstance(p[k], bool) or not isinstance(p[k], (int, float)):
                    raise ErroreConnettore('Limite non valido in %s.' % oid)
                out[k] = p[k]
    if tipo == 'testo':
        try:
            out['max_len'] = max(1, min(int(p.get('max_len', 200)), 500))
        except (TypeError, ValueError):
            raise ErroreConnettore('Lunghezza non valida in %s.' % oid)
        if p.get('pattern'):
            try:
                re.compile(str(p['pattern']))
            except re.error:
                raise ErroreConnettore('Schema di testo non valido in %s.' % oid)
            out['pattern'] = str(p['pattern'])[:200]
    if tipo == 'scelta':
        sc = p.get('scelte')
        if not isinstance(sc, list) or not sc or len(sc) > 40 or any(isinstance(x, (dict, list)) for x in sc):
            raise ErroreConnettore('Scelte non valide in %s.' % oid)
        out['scelte'] = [str(x)[:60] for x in sc]
    if p.get('predefinito') is not None and not isinstance(p['predefinito'], (dict, list)):
        out['predefinito'] = p['predefinito']
    return out


def carica_cartella(cartella, log=None):
    """Legge connettori/*.yaml (sola lettura, SafeLoader). Quelli non validi si saltano e si segnalano a `log` (solo il nome del file)."""
    import os
    try:
        import yaml
    except ImportError:      # pragma: no cover
        return []
    out = []
    try:
        nomi = sorted(n for n in os.listdir(cartella) if n.endswith('.yaml'))
    except OSError:
        return []
    for n in nomi:
        try:
            with open(os.path.join(cartella, n), encoding='utf-8') as f:
                d = yaml.safe_load(f)
            out.append(valida_connettore(d))
        except (OSError, ValueError, ErroreConnettore, yaml.YAMLError):
            if log:
                log('Connettore %s non valido: saltato.' % n)
    return out


def pubblico(c):
    """Cio' che si mostra a chi usa Lio (e al modello): niente valori, solo il riferimento al token."""
    return {'id': c['id'], 'nome': c['nome'], 'descrizione': c['descrizione'], 'host': c['host'], 'url_base': c['url_base'],
            'auth': c['auth']['tipo'], 'token': c.get('token') or '', 'token_dove': c.get('token_dove', ''), 'modello': bool(c.get('modello')),
            'documentazione': c.get('documentazione', ''), 'prova': c.get('prova', ''), 'limite_minuto': c['limite_minuto'],
            'operazioni': [{'id': o['id'], 'descrizione': o['descrizione'], 'metodo': o['metodo'], 'scrittura': o['scrittura'],
                            'parametri': [{k: v for k, v in p.items() if k in ('nome', 'tipo', 'obbligatorio', 'descrizione', 'scelte', 'min', 'max')}
                                          for p in o['parametri']]} for o in c['operazioni']]}


# ------------------------------------------------------------------------------------------------ parametri
def _numero(v, nome, intero):
    if isinstance(v, bool):
        raise ErroreConnettore('«%s»: serve un numero.' % nome)
    if isinstance(v, str):
        try:
            v = float(v.strip().replace(',', '.'))
        except ValueError:
            raise ErroreConnettore('«%s»: serve un numero.' % nome)
    if not isinstance(v, (int, float)) or v != v or v in (float('inf'), float('-inf')):
        raise ErroreConnettore('«%s»: serve un numero.' % nome)
    if intero:
        if v != int(v):
            raise ErroreConnettore('«%s»: serve un numero intero.' % nome)
        return int(v)
    return float(v)


def valida_parametri(op, parametri):
    """Controlla i valori contro lo schema. Ritorna {nome: valore} gia' tipizzato; alza ErroreConnettore. Nessuna rete."""
    parametri = parametri if isinstance(parametri, dict) else {}
    noti = {p['nome']: p for p in op['parametri']}
    for k in parametri:
        if k not in noti:
            raise ErroreConnettore('Parametro non previsto: «%s».' % _t(k, 40))
    out = {}
    for nome, p in noti.items():
        if nome in parametri and parametri[nome] not in (None, ''):
            v = parametri[nome]
        elif 'predefinito' in p:
            v = p['predefinito']
        elif p['obbligatorio']:
            raise ErroreConnettore('Manca «%s».' % nome)
        else:
            continue
        if isinstance(v, (dict, list)):
            raise ErroreConnettore('«%s»: valore non ammesso.' % nome)
        if AT.e_riferimento(v):
            raise ErroreConnettore('I token non si passano come parametri: li gestisce Lio.')
        t = p['tipo']
        if t in ('numero', 'intero'):
            v = _numero(v, nome, t == 'intero')
            if 'min' in p and v < p['min'] or 'max' in p and v > p['max']:
                raise ErroreConnettore('«%s»: fuori dai limiti.' % nome)
        elif t == 'booleano':
            if not isinstance(v, bool):
                raise ErroreConnettore('«%s»: serve si o no.' % nome)
        elif t == 'data':
            s = str(v).strip()
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', s):
                raise ErroreConnettore('«%s»: serve una data AAAA-MM-GG.' % nome)
            v = s
        elif t == 'scelta':
            if str(v) not in p['scelte']:
                raise ErroreConnettore('«%s»: scelta non ammessa.' % nome)
            v = str(v)
        else:
            s = str(v)
            if _CTRL.search(s) or len(s) > p['max_len']:
                raise ErroreConnettore('«%s»: testo non valido o troppo lungo.' % nome)
            if p.get('pattern') and not re.fullmatch(p['pattern'], s):
                raise ErroreConnettore('«%s»: formato non valido.' % nome)
            v = s
        if p['dove'] == 'percorso' and not _SEG.match(str(v)):
            raise ErroreConnettore('«%s»: caratteri non ammessi.' % nome)
        out[nome] = v
    return out


def _fmt(v):
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, float):
        return str(int(v)) if v == int(v) else repr(v)
    return str(v)


def costruisci_richiesta(c, op, valori):
    """(metodo, percorso_con_query, corpo_bytes|None). Solo stringhe sicure: segmenti gia' controllati e codificati."""
    perc = c['base'] + op['percorso']
    for p in op['parametri']:
        if p['dove'] == 'percorso':
            perc = perc.replace('{%s}' % p['nome'], urllib.parse.quote(_fmt(valori[p['nome']]), safe=''))
    q = {k: _fmt(v) for k, v in op['fissi'].items()}
    q.update({p['nome']: _fmt(valori[p['nome']]) for p in op['parametri'] if p['dove'] == 'query' and p['nome'] in valori})
    if q:
        perc += '?' + urllib.parse.urlencode(sorted(q.items()))
    corpo = None
    campi = {p['nome']: valori[p['nome']] for p in op['parametri'] if p['dove'] == 'corpo' and p['nome'] in valori}
    if campi:
        corpo = json.dumps(campi, ensure_ascii=False).encode('utf-8')
    return op['metodo'], perc, corpo


# ------------------------------------------------------------------------------------------------ tetti
class Limiti:
    def __init__(self, orologio=time.time):
        self.t, self._m, self._o = orologio, {}, deque()
        self._lock = threading.Lock()

    def usa(self, cid, al_minuto):
        with self._lock:
            ora = self.t()
            q = self._m.setdefault(cid, deque())
            while q and ora - q[0] > 60:
                q.popleft()
            while self._o and ora - self._o[0] > 3600:
                self._o.popleft()
            if len(q) >= al_minuto:
                raise ErroreConnettore('Troppe chiamate a questo servizio in un minuto: aspetto un attimo.')
            if len(self._o) >= LIMITE_ORA:
                raise ErroreConnettore('Troppe chiamate ai servizi API in un\'ora: aspetto.')
            q.append(ora)
            self._o.append(ora)


# ------------------------------------------------------------------------------------------------ rete
def risolvi_dns(host):
    return sorted({r[4][0] for r in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)})


def http_fissato(metodo, host, porta, percorso, intestazioni, corpo, ip, timeout, max_byte):
    """Una richiesta su una connessione GIA' fissata sull'IP controllato (nessuna nuova risoluzione DNS: niente rebinding)."""
    import provider_ai as PA
    sock = PA._connetti_pinned('https', host, porta, ip, timeout)
    c = http.client.HTTPConnection(host, porta, timeout=timeout)
    c.sock = sock
    try:
        c.request(metodo, percorso, body=corpo, headers=intestazioni)
        r = c.getresponse()
        dati = r.read(max_byte + 1)
        return r.status, {k.lower(): v for k, v in r.getheaders()}, dati[:max_byte], len(dati) > max_byte
    finally:
        c.close()


class Esecutore:
    """`http` e `risolvi` sono iniettabili (test). `http(metodo, host, porta, percorso, intestazioni, corpo, ip, timeout, max_byte)`
    ritorna (stato, intestazioni_minuscole, byte, troncato)."""

    def __init__(self, archivio, limiti=None, http=http_fissato, risolvi=risolvi_dns, timeout=TIMEOUT):
        self.archivio = archivio
        self.limiti = limiti or Limiti()
        self._rete = http
        self.risolvi = risolvi
        self.timeout = timeout

    # --- passo 1: nessuna rete
    def prepara(self, c, op_id, parametri, scrittura=False):
        op = next((o for o in c['operazioni'] if o['id'] == str(op_id or '')), None)
        if op is None:
            raise ErroreConnettore('Questo servizio non ha l\'operazione «%s».' % _t(op_id, 40))
        if op['scrittura'] != bool(scrittura):
            raise ErroreConnettore('Questa operazione scrive: si fa solo con la tua conferma.' if op['scrittura'] else 'Questa operazione e\' di sola lettura.')
        return op, valida_parametri(op, parametri)

    def _ips_pubblici(self, host):
        try:
            ips = list(self.risolvi(host) or [])
        except Exception:      # noqa: BLE001  fail-closed
            raise ErroreConnettore('Non riesco a raggiungere il servizio.')
        if not ips or any(BS.ip_interno(i) for i in ips):
            raise ErroreConnettore('Il servizio punta a un indirizzo non pubblico: non lo chiamo.')
        return ips

    def _intestazioni(self, c):
        h = {'Host': c['host'], 'Accept': 'application/json', 'Accept-Encoding': 'identity', 'Connection': 'close',
             'User-Agent': 'LioAssistant-Connettori/1.0'}
        a = c['auth']['tipo']
        if a != 'nessuna':
            rif = c.get('token')
            if not rif:
                raise ErroreConnettore('Manca il token: aggiungilo da «Servizi API».')
            try:
                valore = self.archivio.valore_per_chiamata(rif, c['host'])     # ultimo momento, host verificato
            except AT.ErroreToken as e:
                raise ErroreConnettore(str(e))
            if a == 'bearer':
                h['Authorization'] = 'Bearer ' + valore
            else:
                h[c['auth']['nome']] = valore
        return h

    # --- passo 2: la richiesta vera (parametri gia' anonimizzati e Controllo di uscita gia' passato)
    def esegui(self, c, op, valori):
        self.limiti.usa(c['id'], c['limite_minuto'])
        metodo, perc, corpo = costruisci_richiesta(c, op, valori)
        host = c['host']
        try:
            BS.valida_url('https://' + host + perc, risolvi=None)
        except BS.UrlNonAmmesso:
            raise ErroreConnettore('Indirizzo non ammesso.')
        hdr = self._intestazioni(c)
        if corpo is not None:
            hdr['Content-Type'] = 'application/json'
            hdr['Content-Length'] = str(len(corpo))
        stato, ris, dati, troncato = None, {}, b'', False
        for giro in range(MAX_REDIRECT + 1):
            ips = self._ips_pubblici(host)
            ultimo = None
            for ip in ips:
                try:
                    stato, ris, dati, troncato = self._rete(metodo, host, 443, perc, hdr, corpo, ip, self.timeout, MAX_RISPOSTA)
                    ultimo = None
                    break
                except (OSError, http.client.HTTPException) as e:
                    ultimo = e
            if ultimo is not None:
                raise ErroreConnettore('Il servizio non risponde (%s).' % type(ultimo).__name__)
            if 300 <= stato < 400:
                perc, hdr = self._segui(c, ris.get('location'), giro, hdr)
                if metodo != 'GET':      # una scrittura non si ripete altrove
                    raise ErroreConnettore('Il servizio prova a rimandarmi altrove: non lo seguo.')
                continue
            break
        else:
            raise ErroreConnettore('Troppi rimandi: mi fermo.')
        if stato in (401, 403):
            raise ErroreConnettore('Il servizio rifiuta l\'accesso (token mancante, scaduto o senza i permessi giusti).')
        if stato == 429:
            raise ErroreConnettore('Il servizio dice di rallentare (troppe richieste): riprova piu\' tardi.')
        if stato >= 400:
            raise ErroreConnettore('Il servizio risponde con errore %d.' % stato)
        return self._risposta(c, op, stato, ris, dati, troncato)

    def _segui(self, c, loc, giro, hdr):
        """Redirect: solo https, stesso host (esatto), stessa porta. Mai altrove: il token non esce dal suo host."""
        if giro >= MAX_REDIRECT or not loc:
            raise ErroreConnettore('Troppi rimandi: mi fermo.')
        try:
            u = urllib.parse.urlsplit(urllib.parse.urljoin('https://' + c['host'] + '/', str(loc)))
            porta = u.port
        except ValueError:
            raise ErroreConnettore('Il servizio prova a rimandarmi altrove: non lo seguo.')
        if u.scheme != 'https' or (u.hostname or '').lower().rstrip('.') != c['host'] or porta not in (None, 443) or u.username or u.password:
            raise ErroreConnettore('Il servizio prova a rimandarmi altrove: non lo seguo.')
        return (u.path or '/') + (('?' + u.query) if u.query else ''), hdr

    def _risposta(self, c, op, stato, ris, dati, troncato):
        ct = str(ris.get('content-type') or '').lower()
        if ct and not any(x in ct for x in ('json', 'text/')):
            raise ErroreConnettore('Il servizio ha risposto con un formato che non leggo.')
        testo = dati.decode('utf-8', 'replace')
        try:
            doc = json.loads(testo)
        except ValueError:
            doc = None
        if doc is not None:
            doc = _proietta(doc, op['risposta']['campi'])
            testo = json.dumps(doc, ensure_ascii=False, separators=(',', ':'))
        testo = self.archivio.oscura(testo)          # il filtro: se compare un token, si oscura (anche in forma codificata)
        sosp = BS.sospetta_iniezione(testo)
        return {'stato': stato, 'testo': BS.avvolgi_dati(testo, MAX_TESTO), 'sospetto_injection': sosp,
                'troncato': bool(troncato or len(testo) > MAX_TESTO), 'formato': 'json' if doc is not None else 'testo'}


def _proietta(doc, campi):
    """Schema di risposta minimo: se l'operazione dichiara `campi`, si tiene solo quello (percorsi con punti, elenchi con [])."""
    if not campi:
        return doc
    out = {}
    for c in campi:
        v = _prendi(doc, c.split('.'))
        if v is not _MANCA:
            out[c] = v
    return out


_MANCA = object()


def _prendi(v, parti):
    if not parti:
        return v
    k, resto = parti[0], parti[1:]
    if k.endswith('[]'):
        base = k[:-2]
        if base:
            v = v.get(base, _MANCA) if isinstance(v, dict) else _MANCA
        if not isinstance(v, list):
            return _MANCA
        return [x for x in (_prendi(e, resto) for e in v[:200]) if x is not _MANCA]
    if isinstance(v, dict) and k in v:
        return _prendi(v[k], resto)
    return _MANCA
