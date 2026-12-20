"""Piccolo server HTTP SOLO per le persone con codice (partner): ascolta su 127.0.0.1 e risponde a un solo percorso, POST /lio.

Perche' non basta l'endpoint di AppDaemon: se in appdaemon.yaml c'e' `api_key`, AppDaemon pretende l'intestazione `x-ad-access`
da chiunque, e quella chiave apre TUTTE le API di AppDaemon (anche i servizi di Home Assistant): non va mai data a un telefono.
Qui invece passa solo `gestisci()` di api_utenti (codice personale + elenco chiuso di comandi). Si espone con Tailscale Serve
puntando a questa sola porta (vedi docs/PERSONE.md). Si accende con `persone_porta` in apps.yaml; spento di default.
Di default ascolta solo su 127.0.0.1. Se Tailscale e' un add-on separato (altro contenitore) serve `persone_bind: 0.0.0.0`: ascolta anche sulla
rete interna dei componenti aggiuntivi (mai pubblicata fuori da Docker). Le regole non cambiano: un solo percorso, solo codice valido."""
import ipaddress
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_CORPO = 64 * 1024
PERCORSO = '/lio'


def host_valido(valore, default='127.0.0.1'):
    """`persone_bind`: solo un indirizzo IP letterale (127.0.0.1, 0.0.0.0, un IP privato). Altro -> default sicuro (solo locale)."""
    v = str(valore or '').strip()
    if not v:
        return default
    try:
        ipaddress.ip_address(v)
    except ValueError:
        return default
    return v


def _interno_privato(ip):
    """True se l'indirizzo e' di questo computer o della rete interna (loopback, privata, link-local): il solo caso in cui un proxy (Tailscale) e' affidabile."""
    try:
        a = ipaddress.ip_address(str(ip).split('%')[0])
    except ValueError:
        return False
    return a.is_loopback or a.is_private or a.is_link_local


def crea_server(porta, gestisci_fn, origini=(), log=print, host='127.0.0.1', rotte=None, rotta_get=None, rotte_esterne=None):
    """gestisci_fn(dati, ip) -> (dict, stato). `origini`: le sole origini web ammesse (CORS); vuote = nessuna origine esterna.
    `rotte`: percorsi INTERNI {'/interno': fn(dati, intestazioni, peer) -> (dict, stato)} tra le istanze di Lio: mai da browser
    (con un'intestazione Origin sono rifiutati), mai da fuori dal computer (solo peer 127.0.0.1/::1), senza CORS.
    `rotta_get`: opzionale, serve le sole pagine condivise: fn(percorso, intestazioni, ip) -> (stato, corpo bytes, [(nome, valore)]) per i percorsi /p/<token>."""
    rotte = dict(rotte or {})
    esterne = dict(rotte_esterne or {})   # percorsi con codice proprio (es. /salute dai Comandi rapidi): raggiungibili dalla rete privata, mai da browser
    ammesse = tuple(o.rstrip('/') for o in origini)

    class H(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.0'
        server_version = 'Lio'
        sys_version = ''

        def log_message(self, *a):         # niente log di richieste: contengono indirizzi, e mai il corpo
            pass

        def _cors(self):
            o = self.headers.get('Origin') or ''
            if o and o.rstrip('/') in ammesse:
                self.send_header('Access-Control-Allow-Origin', o)
                self.send_header('Vary', 'Origin')
                self.send_header('Access-Control-Allow-Methods', 'POST, OPTIONS')
                self.send_header('Access-Control-Allow-Headers', 'Content-Type')
                self.send_header('Access-Control-Max-Age', '600')

        def _rispondi(self, stato, corpo=None):
            b = json.dumps(corpo, ensure_ascii=False).encode() if corpo is not None else b''
            self.send_response(stato)
            self._cors()
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def _ip(self):
            # Solo per il limite di tentativi, MAI per autenticare. L'intestazione del proxy (Tailscale Serve) si legge solo se la richiesta
            # arriva da questo computer o dalla rete interna dei componenti aggiuntivi, e solo se contiene un vero indirizzo IP.
            peer = self.client_address[0]
            if _interno_privato(peer):
                x = (self.headers.get('X-Forwarded-For') or '').split(',')[0].strip()
                try:
                    return str(ipaddress.ip_address(x))[:45]
                except ValueError:
                    pass
            return peer

        def do_OPTIONS(self):
            self._rispondi(204)

        def do_GET(self):
            percorso = self.path.split('?')[0]
            if rotta_get is not None and percorso.startswith('/p/') and len(percorso) > 3:
                try:
                    stato, corpo, intest = rotta_get(percorso, self.headers, self._ip())
                except Exception as e:  # noqa: BLE001
                    log('pagine: errore %s' % type(e).__name__)
                    return self._rispondi(404, {'ok': False, 'data': None, 'error': 'Non trovato.'})
                self.send_response(int(stato))
                for k, v in intest:
                    self.send_header(k, v)
                self.send_header('Content-Length', str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)
                return
            self._rispondi(404, {'ok': False, 'data': None, 'error': 'Non trovato.'})

        def do_POST(self):
            percorso = self.path.split('?')[0]
            interna = rotte.get(percorso)
            esterna = esterne.get(percorso)
            if esterna is not None and self.headers.get('Origin'):
                return self._rispondi(404, {'ok': False, 'data': None, 'error': 'Non trovato.'})
            if percorso != PERCORSO and interna is None and esterna is None:
                return self._rispondi(404, {'ok': False, 'data': None, 'error': 'Non trovato.'})
            if interna is not None and (self.headers.get('Origin') or self.client_address[0] not in ('127.0.0.1', '::1')
                                        or self.headers.get('X-Forwarded-For')):
                return self._rispondi(404, {'ok': False, 'data': None, 'error': 'Non trovato.'})
            o = self.headers.get('Origin') or ''
            if o and o.rstrip('/') not in ammesse:
                return self._rispondi(403, {'ok': False, 'data': None, 'error': 'Non permesso.'})
            try:
                n = int(self.headers.get('Content-Length') or 0)
            except ValueError:
                n = -1
            if n <= 0 or n > MAX_CORPO:
                return self._rispondi(400, {'ok': False, 'data': None, 'error': 'Richiesta non valida.'})
            try:
                dati = json.loads(self.rfile.read(n).decode('utf-8'))
            except (ValueError, UnicodeDecodeError):
                return self._rispondi(400, {'ok': False, 'data': None, 'error': 'Richiesta non valida.'})
            try:
                if esterna is not None:
                    res, stato = esterna(dati, self.headers, self._ip())
                elif interna is not None:
                    res, stato = interna(dati, self.headers, self.client_address[0])
                else:
                    res, stato = gestisci_fn(dati, self._ip())
            except Exception as e:  # noqa: BLE001
                log('persone: errore %s' % type(e).__name__)
                res, stato = {'ok': False, 'data': None, 'error': 'Errore interno.'}, 500
            self._rispondi(stato, res)

    srv = ThreadingHTTPServer((host, int(porta)), H)
    srv.daemon_threads = True
    return srv


def avvia(porta, gestisci_fn, origini=(), log=print, rotte=None, host='127.0.0.1', rotta_get=None, rotte_esterne=None):
    host = host_valido(host)
    srv = crea_server(porta, gestisci_fn, origini, log, host=host, rotte=rotte, rotta_get=rotta_get, rotte_esterne=rotte_esterne)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    log('persone: in ascolto su %s:%s' % (host, porta))
    return srv
