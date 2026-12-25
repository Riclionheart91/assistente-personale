"""Strato di compatibilita' tra Lio e Home Assistant: la STESSA classe MailAssistant gira in due modi.

  * dentro AppDaemon (come oggi): `hassapi()` ritorna il vero `appdaemon.plugins.hass.hassapi` e questo file non fa nulla;
  * come add-on di Home Assistant: `hassapi()` ritorna un modulo finto con `Hass = LioHost`, una classe che offre le stesse
    funzioni di AppDaemon usate da Lio (get_state, call_service, listen_event, run_every, ...) parlando con Home Assistant
    tramite il proxy del Supervisor (REST http://supervisor/core/api e WebSocket ws://supervisor/core/websocket).

La scelta e' automatica (se `appdaemon` non e' installato) oppure forzata con la variabile LIO_HOST=addon.
Niente dipendenze esterne: solo libreria standard (il WebSocket e' in ws_mini.py).

Regole di sicurezza: il token del Supervisor e ogni segreto registrato con `registra_segreto()` non compaiono mai nei log;
gli errori di rete si registrano per tipo, mai con il corpo della risposta.
"""
import heapq
import itertools
import json
import os
import re
import sys
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib import error as urlerr
from urllib import request as urlreq
from urllib.parse import quote

try:  # solo Linux/macOS: sugli altri sistemi il lucchetto su file non c'e' e si ripiega sul sensore
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None

import ws_mini

NOME_HOST_ADDON = 'addon'
NOME_HOST_APPDAEMON = 'appdaemon'
URL_REST = 'http://supervisor/core/api'
URL_WS = 'ws://supervisor/core/websocket'
# servizi che restituiscono una risposta: per questi la REST vuole ?return_response
SERVIZI_CON_RISPOSTA = frozenset({
    'calendar/get_events', 'todo/get_items', 'conversation/process', 'weather/get_forecasts', 'weather/get_forecast'})
LIVELLI = {'DEBUG': 10, 'INFO': 20, 'WARNING': 30, 'ERROR': 40}

_segreti = set()
_segreti_lock = threading.Lock()


def registra_segreto(valore):
    """Da qui in poi `valore` viene oscurato in tutti i log."""
    v = str(valore or '')
    if len(v) >= 6:
        with _segreti_lock:
            _segreti.add(v)


def ripulisci(testo):
    t = str(testo)
    with _segreti_lock:
        for s in sorted(_segreti, key=len, reverse=True):
            if s in t:
                t = t.replace(s, '***')
    return t


class HAErrore(Exception):
    def __init__(self, stato, messaggio=''):
        super().__init__('HTTP %s %s' % (stato, messaggio))
        self.stato = stato


# =====================================================================================================
# Client di Home Assistant: REST + WebSocket con riconnessione
# =====================================================================================================
class HAClient:
    def __init__(self, token, url_rest=URL_REST, url_ws=URL_WS, log=print, opener=None, ws_factory=None):
        self.token = token
        registra_segreto(token)
        self.url_rest = url_rest.rstrip('/')
        self.url_ws = url_ws
        self.log = log
        self._opener = opener or urlreq.urlopen
        self._ws_factory = ws_factory or (lambda url: ws_mini.MiniWS(url))
        self.stati = {}                     # entity_id -> stato (come lo da' HA)
        self._stati_lock = threading.RLock()
        self.connesso = False
        self.ultimo_rx = 0.0
        self.ultima_connessione = 0.0
        self.riconnessioni = 0
        self.backoff_ini, self.backoff_max = 1.0, 30.0
        self._eventi = set()                # tipi di evento richiesti da listen_event
        self._ws = None
        self._id = 0
        self._fermo = threading.Event()
        self._thread = None
        self.su_evento = lambda tipo, dati: None   # impostato dal LioHost
        self.su_stato = lambda eid, vecchio, nuovo: None
        self.su_connesso = lambda: None

    # --- REST ---------------------------------------------------------------------------------------
    def rest(self, metodo, percorso, corpo=None, timeout=20, testo=False):
        dati = None if corpo is None else json.dumps(corpo).encode('utf-8')
        req = urlreq.Request(self.url_rest + percorso, data=dati, method=metodo,
                             headers={'Authorization': 'Bearer ' + self.token, 'Content-Type': 'application/json'})
        try:
            with self._opener(req, timeout=timeout) as r:
                raw = r.read()
        except urlerr.HTTPError as e:
            raise HAErrore(e.code, '') from None
        except (urlerr.URLError, OSError) as e:
            raise HAErrore(0, type(e).__name__) from None
        if testo:
            return raw.decode('utf-8', 'replace')
        if not raw:
            return None
        try:
            return json.loads(raw.decode('utf-8'))
        except ValueError:
            return raw.decode('utf-8', 'replace')

    def carica_stati(self):
        elenco = self.rest('GET', '/states', timeout=60)
        with self._stati_lock:
            self.stati = {s['entity_id']: s for s in (elenco or []) if isinstance(s, dict) and 'entity_id' in s}
        return len(self.stati)

    # --- WebSocket ----------------------------------------------------------------------------------
    def avvia(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._ciclo, name='ha-ws', daemon=True)
            self._thread.start()

    def ferma(self):
        self._fermo.set()
        ws = self._ws
        if ws is not None:
            try:
                ws.chiudi()
            except Exception:  # noqa: BLE001
                pass

    def sottoscrivi(self, tipo_evento):
        """Aggiunge un tipo di evento alla sottoscrizione (subito se la connessione c'e', altrimenti alla prossima)."""
        nuovo = tipo_evento not in self._eventi
        self._eventi.add(tipo_evento)
        if nuovo and self.connesso:
            try:
                self._invia_sub(tipo_evento)
            except Exception:  # noqa: BLE001
                pass

    def _invia_sub(self, tipo):
        ws = self._ws
        if ws is None:
            return
        self._id += 1
        ws.invia(json.dumps({'id': self._id, 'type': 'subscribe_events', 'event_type': tipo}))

    def _ciclo(self):
        attesa = self.backoff_ini
        while not self._fermo.is_set():
            inizio = time.time()
            try:
                self._una_connessione()
            except Exception as e:  # noqa: BLE001
                self.log('Home Assistant: connessione persa (%s)' % type(e).__name__)
            self.connesso = False
            self._ws = None
            if self._fermo.is_set():
                break
            if time.time() - inizio > 60:      # la connessione e' durata: si riparte dall'attesa minima
                attesa = self.backoff_ini
            self.riconnessioni += 1
            self._fermo.wait(attesa)
            attesa = min(attesa * 2, self.backoff_max)   # backoff: 1, 2, 4 ... max 30 s

    def _una_connessione(self):
        ws = self._ws_factory(self.url_ws)
        ws.connetti()
        self._ws = ws
        try:
            msg = json.loads(ws.ricevi())
            if msg.get('type') != 'auth_required':
                raise ws_mini.WSErrore('protocollo inatteso')
            ws.invia(json.dumps({'type': 'auth', 'access_token': self.token}))
            msg = json.loads(ws.ricevi())
            if msg.get('type') != 'auth_ok':
                raise ws_mini.WSErrore('autenticazione rifiutata')
            self._id = 0
            for tipo in sorted(set(self._eventi) | {'state_changed'}):
                self._invia_sub(tipo)
            try:
                self.carica_stati()          # dopo la sottoscrizione: nessun cambiamento perso
            except HAErrore as e:
                self.log('Home Assistant: stati non letti (%s)' % type(e).__name__)
            self.connesso = True
            self.ultimo_rx = self.ultima_connessione = time.time()
            self.log('Home Assistant: connesso (%d entita\')' % len(self.stati))
            try:
                self.su_connesso()
            except Exception as e:  # noqa: BLE001
                self.log('su_connesso: %s' % type(e).__name__)
            fermo_kal = threading.Event()
            threading.Thread(target=self._keepalive, args=(ws, fermo_kal), daemon=True).start()
            try:
                while not self._fermo.is_set():
                    m = json.loads(ws.ricevi())
                    self.ultimo_rx = time.time()
                    if m.get('type') == 'event':
                        self._dispatch(m.get('event') or {})
            finally:
                fermo_kal.set()
        finally:
            try:
                ws.chiudi()
            except Exception:  # noqa: BLE001
                pass

    def _keepalive(self, ws, fermo):
        """Ogni 30 s un ping applicativo; se per 100 s non arriva nulla la connessione e' morta: la chiudo (il ciclo riparte)."""
        while not fermo.wait(30):
            if time.time() - self.ultimo_rx > 100:
                self.log('Home Assistant: nessun segnale, riconnetto')
                ws.chiudi_socket()
                return
            try:
                self._id += 1
                ws.invia(json.dumps({'id': self._id, 'type': 'ping'}))
            except Exception:  # noqa: BLE001
                return

    def _dispatch(self, ev):
        tipo = ev.get('event_type')
        dati = ev.get('data') or {}
        if tipo == 'state_changed':
            eid = dati.get('entity_id')
            nuovo, vecchio = dati.get('new_state'), dati.get('old_state')
            with self._stati_lock:
                if nuovo is None:
                    self.stati.pop(eid, None)
                else:
                    self.stati[eid] = nuovo
            try:
                self.su_stato(eid, vecchio, nuovo)
            except Exception as e:  # noqa: BLE001
                self.log('su_stato: %s' % type(e).__name__)
        if tipo in self._eventi:
            try:
                self.su_evento(tipo, dati)
            except Exception as e:  # noqa: BLE001
                self.log('su_evento: %s' % type(e).__name__)


# =====================================================================================================
# Pianificatore: run_every / run_in / run_daily con un thread e un gruppo di esecutori
# =====================================================================================================
def _parse_inizio(inizio, adesso):
    """'now', 'now+5', datetime, o 'HH:MM[:SS]' -> datetime locale naive."""
    if isinstance(inizio, datetime):
        return inizio.replace(tzinfo=None) if inizio.tzinfo else inizio
    s = str(inizio or 'now').strip().lower()
    m = re.match(r'^now\s*([+-]\s*\d+)?$', s)
    if m:
        return adesso + timedelta(seconds=int((m.group(1) or '0').replace(' ', '')))
    m = re.match(r'^(\d{1,2}):(\d{2})(?::(\d{2}))?$', s)
    if m:
        t = adesso.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=int(m.group(3) or 0), microsecond=0)
        return t if t > adesso else t + timedelta(days=1)
    raise ValueError('orario non valido')


class Pianificatore:
    def __init__(self, log, lavoratori=10):
        self.log = log
        self._coda, self._cv, self._seq = [], threading.Condition(), itertools.count()
        self._voci = {}
        self._fermo = False
        self._pool = ThreadPoolExecutor(max_workers=lavoratori, thread_name_prefix='lio')
        self.ultimo_giro = time.time()
        self._thread = threading.Thread(target=self._ciclo, name='lio-sched', daemon=True)
        self._thread.start()

    def vivo(self):
        return self._thread.is_alive() and not self._fermo

    def aggiungi(self, cb, quando, intervallo=None, giornaliero=None, kwargs=None):
        voce = {'id': 'T%d' % next(self._seq), 'cb': cb, 'kw': dict(kwargs or {}), 'int': intervallo, 'gg': giornaliero,
                'attiva': True, 'in_corso': False}
        self._voci[voce['id']] = voce
        self._metti(voce, quando)
        return voce['id']

    def _metti(self, voce, quando):
        with self._cv:
            heapq.heappush(self._coda, (quando.timestamp(), next(self._seq), voce['id']))
            self._cv.notify()

    def cancella(self, handle):
        v = self._voci.pop(handle, None)
        if v:
            v['attiva'] = False
            return True
        return False

    def ferma(self):
        self._fermo = True
        with self._cv:
            self._cv.notify_all()
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _ciclo(self):
        while not self._fermo:
            with self._cv:
                self.ultimo_giro = time.time()
                if not self._coda:
                    self._cv.wait(5)
                    continue
                t, _, vid = self._coda[0]
                resta = t - time.time()
                if resta > 0:
                    self._cv.wait(min(resta, 5))
                    continue
                heapq.heappop(self._coda)
            voce = self._voci.get(vid)
            if not voce or not voce['attiva']:
                continue
            adesso = datetime.now()
            # prossima esecuzione, calcolata prima di eseguire (come fa AppDaemon: il ritardo non si accumula)
            if voce['int']:
                prossimo = t + voce['int']
                if prossimo <= time.time():        # in ritardo di piu' di un giro: salto quelli persi
                    prossimo = time.time() + voce['int']
                self._metti(voce, datetime.fromtimestamp(prossimo))
            elif voce['gg']:
                self._metti(voce, _parse_inizio(voce['gg'], adesso + timedelta(seconds=1)))
            else:
                self._voci.pop(vid, None)
            self._pool.submit(self._esegui, voce)

    def _esegui(self, voce):
        if voce['int'] and voce['in_corso']:
            return       # il giro precedente non e' ancora finito: non lo sovrappongo
        voce['in_corso'] = True
        try:
            voce['cb'](dict(voce['kw']))
        except Exception as e:  # noqa: BLE001
            tb = e.__traceback__
            while tb is not None and tb.tb_next is not None:
                tb = tb.tb_next
            dove = '%s:%s' % (os.path.basename(tb.tb_frame.f_code.co_filename), tb.tb_lineno) if tb else '?'
            self.log('Errore in %s: %s (%s)' % (getattr(voce['cb'], '__name__', 'callback'), type(e).__name__, dove))
        finally:
            voce['in_corso'] = False


# =====================================================================================================
# Lucchetto: una sola copia di Lio per ogni cartella dati (AppDaemon o add-on, mai tutte e due)
# =====================================================================================================
def acquisisci_lock(cartella, ruolo):
    """Ritorna (file_aperto, '') se il lucchetto e' stato preso, (None, 'chi lo tiene') se Lio gira gia'.
    Se il sistema non supporta i lucchetti ritorna (False, '') e si va avanti (resta il controllo del sensore)."""
    if fcntl is None:
        return False, ''
    try:
        os.makedirs(cartella, exist_ok=True)
        f = open(os.path.join(cartella, '.lio.lock'), 'a+')
    except OSError:
        return False, ''
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        try:
            f.seek(0)
            chi = f.read(200).strip()
        except OSError:
            chi = ''
        f.close()
        return None, chi or 'altra copia'
    except OSError:
        f.close()
        return False, ''
    try:
        f.seek(0)
        f.truncate()
        f.write(json.dumps({'ruolo': ruolo, 'pid': os.getpid(), 'dal': datetime.now().isoformat(timespec='seconds')}))
        f.flush()
    except OSError:
        pass
    return f, ''


def rilascia_lock(f):
    if f:
        try:
            fcntl.flock(f, fcntl.LOCK_UN)
            f.close()
        except Exception:  # noqa: BLE001
            pass


def nome_host(app=None):
    return getattr(app, 'LIO_HOST', NOME_HOST_APPDAEMON)


# =====================================================================================================
# LioHost: la classe base che sostituisce hass.Hass
# =====================================================================================================
class LioHost:
    """Offre l'interfaccia di AppDaemon usata da Lio. Una istanza = un'app (un processo)."""
    LIO_HOST = NOME_HOST_ADDON

    def __init__(self, args=None, name='lio', client=None, lavoratori=10, livello=None):
        self.args = dict(args or {})
        self.name = name
        self._livello = LIVELLI.get(str(livello or os.environ.get('LIO_LOG_LEVEL') or 'INFO').upper(), 20)
        self._client = client
        self._sched = None
        self._ascoltatori = []                 # (id, tipo_evento, cb, kwargs)
        self._asc_stato = []                   # (id, entita, attributo, cb, kwargs)
        self._asc_lock = threading.Lock()
        self._endpoint = {}                    # nome -> cb
        self._http = None
        self._pool_cb = None
        self._lavoratori = lavoratori
        self._avviato = 0.0
        self._fermato = False
        self._seq = itertools.count(1)

    # --- ciclo di vita ------------------------------------------------------------------------------------
    def avvia_host(self):
        """Collega Home Assistant, avvia il pianificatore e chiama initialize() (come fa AppDaemon)."""
        self._avviato = time.time()
        for k, v in self.args.items():
            if re.search(r'(token|password|secret|segreto|api_key|app_password)', str(k), re.I) and isinstance(v, str):
                registra_segreto(v)
        for p in self.args.get('providers') or []:
            if isinstance(p, dict):
                registra_segreto(p.get('api_key'))
        if self._client is None:
            tok = os.environ.get('SUPERVISOR_TOKEN', '')
            if not tok:
                raise RuntimeError('SUPERVISOR_TOKEN assente: l\'add-on non ha homeassistant_api')
            self._client = HAClient(tok, url_rest=os.environ.get('LIO_HA_REST') or URL_REST,
                                    url_ws=os.environ.get('LIO_HA_WS') or URL_WS, log=self.log)
        self._client.log = self.log
        self._client.su_evento = self._su_evento
        self._client.su_stato = self._su_stato
        self._pool_cb = ThreadPoolExecutor(max_workers=self._lavoratori, thread_name_prefix='lio-cb')
        self._sched = Pianificatore(self.log, self._lavoratori)
        porta = self.args.get('endpoint_porta')
        if porta:
            self._avvia_http(int(porta), str(self.args.get('endpoint_bind') or '0.0.0.0'))
        # imposta il fuso orario di Home Assistant, cosi' datetime.now() coincide con quello che vede l'utente
        try:
            conf = self._client.rest('GET', '/config', timeout=15) or {}
            tz = conf.get('time_zone')
            if tz and hasattr(time, 'tzset'):
                os.environ['TZ'] = str(tz)
                time.tzset()
        except Exception as e:  # noqa: BLE001
            self.log('fuso orario non letto (%s)' % type(e).__name__)
        self._client.avvia()
        # aspetto la prima lettura degli stati (max 20 s) cosi' initialize() trova la casa gia' pronta
        for _ in range(200):
            if self._client.connesso:
                break
            time.sleep(0.1)
        self.initialize()

    def ferma_host(self):
        if self._fermato:
            return
        self._fermato = True
        try:
            self.terminate()
        except Exception as e:  # noqa: BLE001
            self.log('terminate: %s' % type(e).__name__)
        if self._sched:
            self._sched.ferma()
        if self._http:
            try:
                self._http.shutdown()
                self._http.server_close()
            except Exception:  # noqa: BLE001
                pass
        if self._client:
            self._client.ferma()
        if self._pool_cb:
            self._pool_cb.shutdown(wait=False, cancel_futures=True)

    def initialize(self):  # pragma: no cover - lo definisce l'app
        pass

    def terminate(self):  # pragma: no cover
        pass

    # --- log -------------------------------------------------------------------------------------------------
    def log(self, msg, *a, level='INFO', **k):
        lv = LIVELLI.get(str(level).upper(), 20)
        if lv < self._livello:
            return
        try:
            testo = str(msg) % a if a else str(msg)
        except (TypeError, ValueError):
            testo = str(msg)
        print('%s %-7s %s: %s' % (datetime.now().strftime('%Y-%m-%d %H:%M:%S'), str(level).upper(), self.name, ripulisci(testo)),
              flush=True)

    def error(self, msg, *a, **k):
        self.log(msg, *a, level='ERROR')

    # --- stati --------------------------------------------------------------------------------------------------
    def get_state(self, entity_id=None, attribute=None, default=None, **kw):
        cl = self._client
        with cl._stati_lock:
            if entity_id is None:
                if not cl.stati and not cl.connesso:
                    try:
                        cl.carica_stati()
                    except HAErrore:
                        pass
                return {k: self._vista(v) for k, v in cl.stati.items()}
            if '.' not in str(entity_id):      # un dominio intero (es. 'light')
                return {k: self._vista(v) for k, v in cl.stati.items() if k.startswith(str(entity_id) + '.')}
            s = cl.stati.get(entity_id)
        if s is None and not cl.connesso:
            try:
                s = cl.rest('GET', '/states/' + quote(str(entity_id)), timeout=10)
            except HAErrore:
                s = None
        if s is None:
            return default
        if attribute is None:
            return s.get('state')
        if attribute == 'all':
            return self._vista(s)
        if attribute in ('last_changed', 'last_updated', 'state'):
            return s.get(attribute)
        return (s.get('attributes') or {}).get(attribute, default)

    @staticmethod
    def _vista(s):
        return {'entity_id': s.get('entity_id'), 'state': s.get('state'), 'attributes': dict(s.get('attributes') or {}),
                'last_changed': s.get('last_changed'), 'last_updated': s.get('last_updated')}

    def set_state(self, entity_id, state=None, attributes=None, replace=False, **kw):
        cl = self._client
        with cl._stati_lock:
            att = dict(cl.stati.get(entity_id, {}).get('attributes') or {}) if not replace else {}
            prima = cl.stati.get(entity_id, {}).get('state')
        att.update(attributes or {})
        corpo = {'state': str(state if state is not None else (prima if prima is not None else 'unknown')), 'attributes': att}
        return cl.rest('POST', '/states/' + quote(str(entity_id)), corpo, timeout=15)

    def call_service(self, service, **kwargs):
        s = str(service).replace('.', '/', 1) if '/' not in str(service) else str(service)
        dom, _, nome = s.partition('/')
        if not dom or not nome:
            raise ValueError('servizio non valido')
        corpo = {k: v for k, v in kwargs.items() if k not in ('namespace', 'timeout', 'return_result')}
        extra = '?return_response' if s in SERVIZI_CON_RISPOSTA else ''
        return self._client.rest('POST', '/services/%s/%s%s' % (quote(dom), quote(nome), extra), corpo,
                                 timeout=int(kwargs.get('timeout') or 60))

    def turn_on(self, entity_id, **kw):
        return self.call_service('%s/turn_on' % str(entity_id).split('.', 1)[0], entity_id=entity_id, **kw)

    def turn_off(self, entity_id, **kw):
        return self.call_service('%s/turn_off' % str(entity_id).split('.', 1)[0], entity_id=entity_id, **kw)

    def fire_event(self, event, **data):
        data.pop('namespace', None)
        return self._client.rest('POST', '/events/' + quote(str(event)), data, timeout=15)

    def render_template(self, template, **kw):
        return self._client.rest('POST', '/template', {'template': template}, timeout=30, testo=True)

    def get_history(self, entity_id=None, days=1, start_time=None, end_time=None, **kw):
        fine = end_time if isinstance(end_time, datetime) else datetime.now().astimezone()
        inizio = start_time if isinstance(start_time, datetime) else fine - timedelta(days=float(days or 1))
        if inizio.tzinfo is None:
            inizio = inizio.astimezone()
        if fine.tzinfo is None:
            fine = fine.astimezone()
        q = '?filter_entity_id=%s&end_time=%s&minimal_response&no_attributes' % (quote(str(entity_id)), quote(fine.isoformat()))
        return self._client.rest('GET', '/history/period/' + quote(inizio.isoformat()) + q, timeout=60)

    # --- ascolto ------------------------------------------------------------------------------------------------
    def listen_event(self, callback, event=None, **kwargs):
        hid = 'E%d' % next(self._seq)
        with self._asc_lock:
            self._ascoltatori.append((hid, event, callback, kwargs))
        if event:
            self._client.sottoscrivi(event)
        return hid

    def cancel_listen_event(self, handle):
        with self._asc_lock:
            self._ascoltatori = [x for x in self._ascoltatori if x[0] != handle]

    def listen_state(self, callback, entity_id=None, attribute=None, **kwargs):
        hid = 'S%d' % next(self._seq)
        with self._asc_lock:
            self._asc_stato.append((hid, entity_id, attribute or 'state', callback, kwargs))
        return hid

    def cancel_listen_state(self, handle):
        with self._asc_lock:
            self._asc_stato = [x for x in self._asc_stato if x[0] != handle]

    def _su_evento(self, tipo, dati):
        with self._asc_lock:
            dest = [x for x in self._ascoltatori if x[1] == tipo]
        for _hid, _t, cb, kw in dest:
            self._esegui_cb(cb, tipo, dati, dict(kw))

    def _su_stato(self, eid, vecchio, nuovo):
        with self._asc_lock:
            dest = [x for x in self._asc_stato if x[1] in (None, eid)]
        for _hid, _e, attr, cb, kw in dest:
            if attr == 'state':
                v = (vecchio or {}).get('state')
                n = (nuovo or {}).get('state')
            else:
                v = ((vecchio or {}).get('attributes') or {}).get(attr)
                n = ((nuovo or {}).get('attributes') or {}).get(attr)
            if v == n:
                continue
            if 'new' in kw and kw['new'] != n:
                continue
            if 'old' in kw and kw['old'] != v:
                continue
            extra = {k: x for k, x in kw.items() if k not in ('new', 'old')}
            self._esegui_cb(cb, eid, attr, v, n, extra)

    def _esegui_cb(self, cb, *a):
        def corpo():
            try:
                cb(*a)
            except Exception as e:  # noqa: BLE001
                self.log('Errore in %s: %s' % (getattr(cb, '__name__', 'callback'), type(e).__name__))
        if self._pool_cb is not None and not self._fermato:
            self._pool_cb.submit(corpo)

    # --- timer ----------------------------------------------------------------------------------------------------
    def run_in(self, callback, delay, **kwargs):
        return self._sched.aggiungi(callback, datetime.now() + timedelta(seconds=float(delay)), kwargs=kwargs)

    def run_every(self, callback, start, interval, **kwargs):
        return self._sched.aggiungi(callback, _parse_inizio(start, datetime.now()), intervallo=float(interval), kwargs=kwargs)

    def run_daily(self, callback, start, **kwargs):
        s = start.strftime('%H:%M:%S') if hasattr(start, 'strftime') and not isinstance(start, datetime) else start
        return self._sched.aggiungi(callback, _parse_inizio(s, datetime.now()), giornaliero=s, kwargs=kwargs)

    def run_at(self, callback, start, **kwargs):
        return self._sched.aggiungi(callback, _parse_inizio(start, datetime.now()), kwargs=kwargs)

    def cancel_timer(self, handle, silent=False):
        return self._sched.cancella(handle)

    # --- endpoint HTTP (al posto di /api/appdaemon/<nome>) ------------------------------------------------------
    def register_endpoint(self, callback, name=None, **kw):
        self._endpoint[str(name or getattr(callback, '__name__', 'ep'))] = callback
        return str(name)

    def salute(self):
        cl = self._client
        ora = time.time()
        sched_ok = bool(self._sched and self._sched.vivo() and ora - self._sched.ultimo_giro < 30)
        ws_ok = bool(cl and (cl.connesso or ora - max(cl.ultima_connessione, self._avviato) < 300))
        return {'ok': bool(sched_ok and ws_ok and not self._fermato), 'ws': bool(cl and cl.connesso), 'scheduler': sched_ok,
                'su_da_s': int(ora - self._avviato), 'riconnessioni': cl.riconnessioni if cl else 0,
                'host': self.LIO_HOST, 'istanza': self.name}

    def _avvia_http(self, porta, bind):
        host = self
        origini = list(self.args.get('persone_origini') or ['https://riclionheart91.github.io'])

        class H(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *a):
                return

            def _cors(self):
                o = self.headers.get('Origin', '')
                if o and o in origini:
                    self.send_header('Access-Control-Allow-Origin', o)
                    self.send_header('Vary', 'Origin')
                    self.send_header('Access-Control-Allow-Methods', 'POST, OPTIONS')
                    self.send_header('Access-Control-Allow-Headers', 'Content-Type')

            def _rispondi(self, stato, corpo):
                raw = json.dumps(corpo, default=str).encode('utf-8')
                self.send_response(stato)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Content-Length', str(len(raw)))
                self._cors()
                self.end_headers()
                self.wfile.write(raw)

            def _scarta_corpo(self):
                """Rifiuto senza usare il corpo: lo leggo comunque (con un tetto) e chiudo, altrimenti chi sta ancora
                inviando trova la connessione chiusa invece della risposta."""
                try:
                    resta = min(int(self.headers.get('Content-Length') or 0), 8 * 1024 * 1024)
                except ValueError:
                    resta = 0
                while resta > 0:
                    pezzo = self.rfile.read(min(resta, 65536))
                    if not pezzo:
                        break
                    resta -= len(pezzo)
                self.close_connection = True

            def do_OPTIONS(self):
                self.send_response(204)
                self.send_header('Content-Length', '0')
                self._cors()
                self.end_headers()

            def do_GET(self):
                if self.path.split('?')[0] == '/health':
                    s = host.salute()
                    return self._rispondi(200 if s['ok'] else 503, s)
                self._rispondi(404, {'ok': False, 'error': 'Non trovato.'})

            def do_POST(self):
                m = re.match(r'^/api/appdaemon/([A-Za-z0-9_]{1,40})$', self.path.split('?')[0])
                cb = host._endpoint.get(m.group(1)) if m else None
                if cb is None:
                    self._scarta_corpo()
                    return self._rispondi(404, {'ok': False, 'error': 'Non trovato.'})
                try:
                    n = int(self.headers.get('Content-Length') or 0)
                except ValueError:
                    n = -1
                if n < 0 or n > 2 * 1024 * 1024:
                    self._scarta_corpo()
                    return self._rispondi(413, {'ok': False, 'error': 'Richiesta troppo grande.'})
                try:
                    dati = json.loads(self.rfile.read(n).decode('utf-8') or '{}') if n else {}
                except ValueError:
                    return self._rispondi(400, {'ok': False, 'error': 'JSON non valido.'})
                try:
                    r = cb(dati)
                except Exception as e:  # noqa: BLE001
                    host.log('endpoint %s: %s' % (m.group(1), type(e).__name__))
                    return self._rispondi(500, {'ok': False, 'error': 'Errore interno.'})
                corpo, stato = r if isinstance(r, tuple) and len(r) == 2 else (r, 200)
                self._rispondi(int(stato), corpo)

        srv = ThreadingHTTPServer((bind, porta), H)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, name='lio-http', daemon=True).start()
        self._http = srv
        self.log('endpoint: in ascolto su %s:%s' % (bind, porta))


def hassapi():
    """Il «modulo» da cui mail_assistant prende la classe base `Hass`."""
    if str(os.environ.get('LIO_HOST', '')).lower() != NOME_HOST_ADDON:
        try:
            import appdaemon.plugins.hass.hassapi as m
            return m
        except ImportError:
            pass
    return types.SimpleNamespace(Hass=LioHost)


def in_addon():
    return hassapi().Hass is LioHost


def _principale():  # pragma: no cover
    sys.stderr.write('ha_adapter non si avvia da solo: usa lio_host.py\n')


if __name__ == '__main__':  # pragma: no cover
    _principale()
