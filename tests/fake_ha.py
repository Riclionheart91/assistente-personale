"""Home Assistant finto per i test dell'add-on: REST e WebSocket veri (solo libreria standard), su una porta locale."""
import base64
import hashlib
import json
import os
import re
import struct
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
TOKEN = 'token-di-prova-supervisor-1234567890'


class _WSConn:
    def __init__(self, rfile, wfile):
        self.r, self.w, self.lock = rfile, wfile, threading.Lock()
        self.vivo = True

    def manda(self, testo, frammenta=False):
        dati = testo.encode()
        with self.lock:
            if frammenta and len(dati) > 4:
                m = len(dati) // 2
                self.w.write(bytes([0x01, m]) if m < 126 else bytes([0x01, 126]) + struct.pack('>H', m))
                self.w.write(dati[:m])
                resto = dati[m:]
                self.w.write(bytes([0x80, len(resto)]) if len(resto) < 126 else bytes([0x80, 126]) + struct.pack('>H', len(resto)))
                self.w.write(resto)
            else:
                n = len(dati)
                if n < 126:
                    h = bytes([0x81, n])
                elif n < 65536:
                    h = bytes([0x81, 126]) + struct.pack('>H', n)
                else:
                    h = bytes([0x81, 127]) + struct.pack('>Q', n)
                self.w.write(h + dati)
            self.w.flush()

    def ricevi(self):
        b = self.r.read(2)
        if len(b) < 2:
            raise EOFError
        opcode, n = b[0] & 0x0F, b[1] & 0x7F
        if n == 126:
            n = struct.unpack('>H', self.r.read(2))[0]
        elif n == 127:
            n = struct.unpack('>Q', self.r.read(8))[0]
        mask = self.r.read(4)
        dati = bytearray(self.r.read(n))
        for i in range(n):
            dati[i] ^= mask[i % 4]
        return opcode, bytes(dati)


class FakeHA:
    def __init__(self, stati=None, token=TOKEN):
        self.token = token
        self.stati = {s['entity_id']: s for s in (stati or [])}
        self.chiamate = []            # (percorso, corpo)
        self.eventi_ricevuti = []
        self.risposte_servizi = {}    # 'calendar/get_events' -> json
        self.template = '{"x": 1}'
        self.client_ws = []
        self.sottoscrizioni = []
        self.rifiuta_ws = False
        self.frammenta = False
        ha = self

        class H(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *a):
                return

            def _auth(self):
                return self.headers.get('Authorization') == 'Bearer ' + ha.token

            def _json(self, stato, corpo, testo=False):
                raw = (corpo if testo else json.dumps(corpo)).encode()
                self.send_response(stato)
                self.send_header('Content-Type', 'text/plain' if testo else 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                if self.path == '/api/websocket' and self.headers.get('Upgrade', '').lower() == 'websocket':
                    return self._ws()
                if not self._auth():
                    return self._json(401, {'message': 'no'})
                p = self.path
                if p == '/api/states':
                    return self._json(200, list(ha.stati.values()))
                m = re.match(r'^/api/states/(.+)$', p)
                if m:
                    s = ha.stati.get(m.group(1))
                    return self._json(200, s) if s else self._json(404, {'message': 'nf'})
                if p == '/api/config':
                    return self._json(200, {'time_zone': 'Europe/Rome'})
                if p.startswith('/api/history/period/'):
                    ha.chiamate.append(('GET ' + p, None))
                    return self._json(200, [[{'state': 'on', 'last_changed': '2026-12-01T10:00:00+00:00'}]])
                self._json(404, {})

            def do_POST(self):
                n = int(self.headers.get('Content-Length') or 0)
                corpo = json.loads(self.rfile.read(n) or b'null')
                if not self._auth():
                    return self._json(401, {'message': 'no'})
                p = self.path
                ha.chiamate.append((p, corpo))
                m = re.match(r'^/api/services/([^/?]+)/([^/?]+)(\?return_response)?$', p)
                if m:
                    chiave = '%s/%s' % (m.group(1), m.group(2))
                    if chiave in ha.risposte_servizi:
                        if not m.group(3):
                            return self._json(400, {'message': 'needs return_response'})
                        return self._json(200, {'changed_states': [], 'service_response': ha.risposte_servizi[chiave]})
                    return self._json(200, [])
                m = re.match(r'^/api/events/(.+)$', p)
                if m:
                    ha.eventi_ricevuti.append((m.group(1), corpo))
                    return self._json(200, {'message': 'ok'})
                m = re.match(r'^/api/states/(.+)$', p)
                if m:
                    ha.stati[m.group(1)] = {'entity_id': m.group(1), 'state': corpo['state'], 'attributes': corpo['attributes'],
                                            'last_changed': 'x', 'last_updated': 'x'}
                    return self._json(201, ha.stati[m.group(1)])
                if p == '/api/template':
                    return self._json(200, ha.template, testo=True)
                self._json(404, {})

            def _ws(self):
                if ha.rifiuta_ws:
                    return self._json(503, {})
                chiave = self.headers['Sec-WebSocket-Key']
                acc = base64.b64encode(hashlib.sha1((chiave + GUID).encode()).digest()).decode()
                self.send_response(101, 'Switching Protocols')
                self.send_header('Upgrade', 'websocket')
                self.send_header('Connection', 'Upgrade')
                self.send_header('Sec-WebSocket-Accept', acc)
                self.end_headers()
                self.wfile.flush()
                c = _WSConn(self.rfile, self.wfile)
                try:
                    c.manda(json.dumps({'type': 'auth_required', 'ha_version': 'test'}))
                    _, d = c.ricevi()
                    msg = json.loads(d)
                    if msg.get('access_token') != ha.token:
                        c.manda(json.dumps({'type': 'auth_invalid'}))
                        return
                    c.manda(json.dumps({'type': 'auth_ok'}))
                    ha.client_ws.append(c)
                    while True:
                        op, d = c.ricevi()
                        if op == 0x8:
                            return
                        if op != 0x1:
                            continue
                        msg = json.loads(d)
                        if msg['type'] == 'subscribe_events':
                            ha.sottoscrizioni.append(msg.get('event_type'))
                            c.manda(json.dumps({'id': msg['id'], 'type': 'result', 'success': True, 'result': None}))
                        elif msg['type'] == 'ping':
                            c.manda(json.dumps({'id': msg['id'], 'type': 'pong'}))
                except (EOFError, OSError, ValueError):
                    pass
                finally:
                    if c in ha.client_ws:
                        ha.client_ws.remove(c)

        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.srv.daemon_threads = True
        self.porta = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    @property
    def url_rest(self):
        return 'http://127.0.0.1:%d/api' % self.porta

    @property
    def url_ws(self):
        return 'ws://127.0.0.1:%d/api/websocket' % self.porta

    def emetti(self, tipo, dati):
        msg = json.dumps({'id': 1, 'type': 'event', 'event': {'event_type': tipo, 'data': dati}})
        for c in list(self.client_ws):
            c.manda(msg, frammenta=self.frammenta)

    def cambia_stato(self, eid, nuovo, attributi=None):
        vecchio = self.stati.get(eid)
        n = {'entity_id': eid, 'state': nuovo, 'attributes': attributi or {}, 'last_changed': 'y', 'last_updated': 'y'}
        self.stati[eid] = n
        self.emetti('state_changed', {'entity_id': eid, 'old_state': vecchio, 'new_state': n})

    def chiudi_connessioni(self):
        for c in list(self.client_ws):
            try:
                c.w.write(bytes([0x88, 0]))
                c.w.flush()
            except OSError:
                pass

    def ferma(self):
        self.srv.shutdown()
        self.srv.server_close()
