"""Test dello strato ha_adapter (Lio come add-on): Home Assistant finto con REST e WebSocket veri."""
import ast
import glob
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from contextlib import redirect_stdout
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, 'appdaemon', 'apps', 'mail_assistant')
sys.path.insert(0, APP)
sys.path.insert(0, os.path.join(ROOT, 'tests'))

import ha_adapter as ha  # noqa: E402
import ws_mini  # noqa: E402
from fake_ha import TOKEN, FakeHA  # noqa: E402


def attendi(cond, secondi=5.0):
    fine = time.time() + secondi
    while time.time() < fine:
        if cond():
            return True
        time.sleep(0.02)
    return False


def stato(eid, valore, **att):
    return {'entity_id': eid, 'state': valore, 'attributes': att, 'last_changed': 'a', 'last_updated': 'b'}


class Base(unittest.TestCase):
    def setUp(self):
        self.fh = FakeHA([stato('light.sala', 'on', friendly_name='Sala'), stato('sensor.t', '21.5', unit='C'),
                          stato('light.cucina', 'off')])
        self.addCleanup(self.fh.ferma)
        self.log = []
        self.cl = ha.HAClient(TOKEN, self.fh.url_rest, self.fh.url_ws, log=self.log.append)
        self.cl.backoff_ini, self.cl.backoff_max = 0.05, 0.2
        self.addCleanup(self.cl.ferma)


class TestMiniWS(unittest.TestCase):
    def test_handshake_rifiutato(self):
        fh = FakeHA()
        self.addCleanup(fh.ferma)
        fh.rifiuta_ws = True
        with self.assertRaises(ws_mini.WSErrore):
            ws_mini.MiniWS(fh.url_ws).connetti()

    def test_messaggio_grande_e_frammentato(self):
        fh = FakeHA()
        self.addCleanup(fh.ferma)
        ws = ws_mini.MiniWS(fh.url_ws).connetti()
        self.addCleanup(ws.chiudi)
        self.assertEqual(json.loads(ws.ricevi())['type'], 'auth_required')
        ws.invia(json.dumps({'type': 'auth', 'access_token': TOKEN}))
        self.assertEqual(json.loads(ws.ricevi())['type'], 'auth_ok')
        fh.frammenta = True
        fh.emetti('prova', {'k': 'v' * 500})
        m = json.loads(ws.ricevi())
        self.assertEqual(m['event']['data']['k'], 'v' * 500)

    def test_invio_grande_mascherato(self):
        """Un messaggio di 200 KB (oltre il formato a 16 bit) arriva intero al server."""
        fh = FakeHA()
        self.addCleanup(fh.ferma)
        ws = ws_mini.MiniWS(fh.url_ws).connetti()
        self.addCleanup(ws.chiudi)
        ws.ricevi()
        ws.invia(json.dumps({'type': 'auth', 'access_token': TOKEN}))
        ws.ricevi()
        grande = 'x' * 200000
        ws.invia(json.dumps({'id': 7, 'type': 'ping', 'extra': grande}))
        self.assertEqual(json.loads(ws.ricevi())['type'], 'pong')


class TestClient(Base):
    def test_connessione_stati_e_eventi(self):
        visti = []
        self.cl.su_evento = lambda t, d: visti.append((t, d))
        self.cl.sottoscrivi('assistente_cmd')
        self.cl.avvia()
        self.assertTrue(attendi(lambda: self.cl.connesso))
        self.assertEqual(len(self.cl.stati), 3)
        self.assertIn('state_changed', self.fh.sottoscrizioni)
        self.assertIn('assistente_cmd', self.fh.sottoscrizioni)
        self.fh.cambia_stato('light.sala', 'off')
        self.assertTrue(attendi(lambda: self.cl.stati['light.sala']['state'] == 'off'))
        self.fh.emetti('assistente_cmd', {'cmd': 'x'})
        self.assertTrue(attendi(lambda: visti))
        self.assertEqual(visti[0], ('assistente_cmd', {'cmd': 'x'}))

    def test_sottoscrizione_dopo_la_connessione(self):
        self.cl.avvia()
        self.assertTrue(attendi(lambda: self.cl.connesso))
        self.cl.sottoscrivi('altro_evento')
        self.assertTrue(attendi(lambda: 'altro_evento' in self.fh.sottoscrizioni))

    def test_stato_rimosso(self):
        self.cl.avvia()
        self.assertTrue(attendi(lambda: self.cl.connesso))
        self.fh.stati.pop('light.cucina')
        self.fh.emetti('state_changed', {'entity_id': 'light.cucina', 'old_state': {}, 'new_state': None})
        self.assertTrue(attendi(lambda: 'light.cucina' not in self.cl.stati))

    def test_riconnessione_dopo_chiusura(self):
        self.cl.avvia()
        self.assertTrue(attendi(lambda: self.cl.connesso))
        prima = self.cl.ultima_connessione
        self.fh.chiudi_connessioni()
        self.assertTrue(attendi(lambda: self.cl.riconnessioni >= 1))
        self.assertTrue(attendi(lambda: self.cl.connesso and self.cl.ultima_connessione > prima))

    def test_token_sbagliato_non_connette_e_non_finisce_nei_log(self):
        cl = ha.HAClient('token-sbagliato-xxxxxxxx', self.fh.url_rest, self.fh.url_ws, log=self.log.append)
        cl.backoff_ini, cl.backoff_max = 0.05, 0.1
        self.addCleanup(cl.ferma)
        cl.avvia()
        self.assertTrue(attendi(lambda: any('persa' in x for x in self.log)))
        self.assertFalse(cl.connesso)
        self.assertFalse(any('token-sbagliato' in x for x in self.log))

    def test_rest_errore_senza_corpo(self):
        with self.assertRaises(ha.HAErrore) as c:
            self.cl.rest('GET', '/states/inesistente.x')
        self.assertEqual(c.exception.stato, 404)

    def test_rest_non_raggiungibile(self):
        cl = ha.HAClient(TOKEN, 'http://127.0.0.1:1/api', 'ws://127.0.0.1:1/x', log=print)
        with self.assertRaises(ha.HAErrore) as c:
            cl.rest('GET', '/states', timeout=2)
        self.assertEqual(c.exception.stato, 0)


class TestHost(Base):
    def setUp(self):
        super().setUp()
        self.h = ha.LioHost({'x': 1}, name='prova', client=self.cl)
        self.h._sched = ha.Pianificatore(self.h.log)
        self.h._pool_cb = ha.ThreadPoolExecutor(max_workers=4)
        self.cl.su_evento = self.h._su_evento
        self.cl.su_stato = self.h._su_stato
        self.addCleanup(self.h._sched.ferma)
        self.addCleanup(lambda: self.h._pool_cb.shutdown(wait=False))
        self.cl.avvia()
        self.assertTrue(attendi(lambda: self.cl.connesso))

    def test_get_state_come_appdaemon(self):
        h = self.h
        self.assertEqual(h.get_state('light.sala'), 'on')
        self.assertIsNone(h.get_state('light.non_esiste'))
        self.assertEqual(h.get_state('light.non_esiste', default='?'), '?')
        self.assertEqual(h.get_state('light.sala', attribute='friendly_name'), 'Sala')
        tutto = h.get_state('light.sala', attribute='all')
        self.assertEqual((tutto['state'], tutto['attributes']['friendly_name']), ('on', 'Sala'))
        self.assertEqual(h.get_state('light.sala', attribute='last_changed'), 'a')
        elenco = h.get_state()
        self.assertEqual(set(elenco), {'light.sala', 'sensor.t', 'light.cucina'})
        self.assertEqual(elenco['sensor.t']['state'], '21.5')
        self.assertEqual(set(h.get_state('light')), {'light.sala', 'light.cucina'})

    def test_get_state_con_ws_giu_legge_da_rest(self):
        cl = ha.HAClient(TOKEN, self.fh.url_rest, self.fh.url_ws, log=print)   # mai avviato
        h = ha.LioHost({}, client=cl)
        self.assertEqual(h.get_state('light.sala'), 'on')
        self.assertEqual(len(h.get_state()), 3)

    def test_call_service(self):
        h = self.h
        h.call_service('light/turn_on', entity_id='light.sala', brightness=100)
        h.call_service('light.turn_off', entity_id='light.sala')       # anche con il punto
        self.assertEqual(self.fh.chiamate[-2], ('/api/services/light/turn_on', {'entity_id': 'light.sala', 'brightness': 100}))
        self.assertEqual(self.fh.chiamate[-1][0], '/api/services/light/turn_off')
        h.turn_on('switch.pompa')
        self.assertEqual(self.fh.chiamate[-1], ('/api/services/switch/turn_on', {'entity_id': 'switch.pompa'}))
        h.turn_off('light.sala')
        self.assertEqual(self.fh.chiamate[-1][0], '/api/services/light/turn_off')
        with self.assertRaises(ValueError):
            h.call_service('senza_servizio')

    def test_call_service_con_risposta(self):
        self.fh.risposte_servizi['calendar/get_events'] = {'calendar.home': {'events': [{'summary': 'Cena'}]}}
        r = self.h.call_service('calendar/get_events', entity_id=['calendar.home'], start_date_time='2026-12-20T00:00:00',
                                end_date_time='2026-12-21T00:00:00')
        self.assertEqual(r['service_response']['calendar.home']['events'][0]['summary'], 'Cena')
        self.assertTrue(self.fh.chiamate[-1][0].endswith('?return_response'))

    def test_servizio_senza_risposta_non_chiede_return_response(self):
        self.h.call_service('todo/add_item', entity_id='todo.promemoria', item='x')
        self.assertFalse(self.fh.chiamate[-1][0].endswith('?return_response'))

    def test_fire_event_e_template_e_storia(self):
        self.h.fire_event('assistente_reply', req_id='1', ok=True)
        self.assertEqual(self.fh.eventi_ricevuti[-1], ('assistente_reply', {'req_id': '1', 'ok': True}))
        self.assertEqual(self.h.render_template('{{ x }}'), '{"x": 1}')
        s = self.h.get_history(entity_id='light.sala', days=2)
        self.assertEqual(s[0][0]['state'], 'on')
        self.assertIn('filter_entity_id=light.sala', self.fh.chiamate[-1][0])

    def test_set_state_unisce_gli_attributi(self):
        self.h.set_state('light.sala', state='off', attributes={'luce': 5})
        c = self.fh.stati['light.sala']
        self.assertEqual((c['state'], c['attributes']['friendly_name'], c['attributes']['luce']), ('off', 'Sala', 5))
        self.h.set_state('sensor.lio_attivo', state='on', attributes={'host': 'addon'})
        self.assertEqual(self.fh.stati['sensor.lio_attivo']['attributes'], {'host': 'addon'})

    def test_listen_event_firma_come_appdaemon(self):
        visti = []
        self.h.listen_event(lambda ev, dati, kw: visti.append((ev, dati, kw)), 'assistente_cmd')
        self.assertTrue(attendi(lambda: 'assistente_cmd' in self.fh.sottoscrizioni))
        self.fh.emetti('assistente_cmd', {'cmd': 'ping'})
        self.assertTrue(attendi(lambda: visti))
        self.assertEqual(visti[0], ('assistente_cmd', {'cmd': 'ping'}, {}))
        self.fh.emetti('altro', {})
        time.sleep(0.2)
        self.assertEqual(len(visti), 1)

    def test_listen_state(self):
        visti = []
        h = self.h.listen_state(lambda e, a, v, n, kw: visti.append((e, a, v, n)), 'light.sala')
        self.fh.cambia_stato('light.sala', 'off')
        self.assertTrue(attendi(lambda: visti))
        self.assertEqual(visti[0], ('light.sala', 'state', 'on', 'off'))
        self.h.cancel_listen_state(h)
        self.fh.cambia_stato('light.sala', 'on')
        time.sleep(0.2)
        self.assertEqual(len(visti), 1)

    def test_errore_nel_callback_non_ferma_nulla(self):
        def rotto(ev, d, kw):
            raise RuntimeError('boom segreto')
        buoni = []
        self.h.listen_event(rotto, 'assistente_cmd')
        self.h.listen_event(lambda ev, d, kw: buoni.append(1), 'assistente_cmd')
        self.assertTrue(attendi(lambda: 'assistente_cmd' in self.fh.sottoscrizioni))
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.fh.emetti('assistente_cmd', {})
            self.assertTrue(attendi(lambda: buoni))
            time.sleep(0.1)
        self.assertIn('RuntimeError', buf.getvalue())
        self.assertNotIn('boom segreto', buf.getvalue())

    def test_run_in_run_every_cancel(self):
        n = {'in': 0, 'ogni': 0}
        self.h.run_in(lambda kw: n.__setitem__('in', n['in'] + 1), 0.05)
        t = self.h.run_every(lambda kw: n.__setitem__('ogni', n['ogni'] + 1), 'now+0', 0.05)
        self.assertTrue(attendi(lambda: n['ogni'] >= 3))
        self.assertEqual(n['in'], 1)
        self.assertTrue(self.h.cancel_timer(t))
        fermo = n['ogni']
        time.sleep(0.3)
        self.assertLessEqual(n['ogni'], fermo + 1)

    def test_run_every_non_si_sovrappone(self):
        n = {'avviati': 0}
        blocco = threading.Event()

        def lento(kw):
            n['avviati'] += 1
            blocco.wait(1)
        self.h.run_every(lento, 'now', 0.05)
        time.sleep(0.4)
        self.assertEqual(n['avviati'], 1)
        blocco.set()

    def test_callback_ricevono_dict(self):
        visti = []
        self.h.run_in(lambda kw: visti.append(kw), 0.01, chiave='v')
        self.assertTrue(attendi(lambda: visti))
        self.assertEqual(visti[0], {'chiave': 'v'})

    def test_log_oscura_i_segreti(self):
        ha.registra_segreto('chiave-molto-segreta-123')
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.h.log('uso la chiave-molto-segreta-123 e il token %s' % TOKEN)
        self.assertNotIn('chiave-molto-segreta-123', buf.getvalue())
        self.assertNotIn(TOKEN, buf.getvalue())
        self.assertIn('***', buf.getvalue())

    def test_log_livello(self):
        h = ha.LioHost({}, livello='ERROR', client=self.cl)
        buf = io.StringIO()
        with redirect_stdout(buf):
            h.log('info')
            h.log('errore', level='ERROR')
        self.assertNotIn('info', buf.getvalue())
        self.assertIn('errore', buf.getvalue())


class TestEndpoint(Base):
    def setUp(self):
        super().setUp()
        self.porta = self._porta_libera()
        self.h = ha.LioHost({'endpoint_porta': self.porta, 'endpoint_bind': '127.0.0.1',
                             'persone_origini': ['https://ok.example']}, client=self.cl)
        self.h._sched = ha.Pianificatore(self.h.log)
        self.h._pool_cb = ha.ThreadPoolExecutor(max_workers=2)
        self.h._avviato = time.time()
        self.addCleanup(self.h._sched.ferma)
        self.h._avvia_http(self.porta, '127.0.0.1')
        self.addCleanup(lambda: (self.h._http.shutdown(), self.h._http.server_close()))
        self.visti = []
        self.h.register_endpoint(self._ep, 'assistente')
        self.cl.avvia()
        self.assertTrue(attendi(lambda: self.cl.connesso))

    @staticmethod
    def _porta_libera():
        import socket
        s = socket.socket()
        s.bind(('127.0.0.1', 0))
        p = s.getsockname()[1]
        s.close()
        return p

    def _ep(self, dati):
        self.visti.append(dati)
        if dati.get('boom'):
            raise ValueError('x')
        return {'ok': True, 'eco': dati}, 201 if dati.get('crea') else 200

    def _post(self, percorso, corpo, origine=None, raw=None):
        req = urllib.request.Request('http://127.0.0.1:%d%s' % (self.porta, percorso),
                                     data=raw if raw is not None else json.dumps(corpo).encode(), method='POST',
                                     headers={'Content-Type': 'application/json', **({'Origin': origine} if origine else {})})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read()), r.headers
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b'{}'), e.headers

    def test_endpoint_compatibile_con_appdaemon(self):
        st, body, _ = self._post('/api/appdaemon/assistente', {'cmd': 'x', 'key': 'k'})
        self.assertEqual((st, body['eco']['cmd']), (200, 'x'))
        st, _, _ = self._post('/api/appdaemon/assistente', {'crea': 1})
        self.assertEqual(st, 201)

    def test_percorsi_e_errori(self):
        self.assertEqual(self._post('/api/appdaemon/altro', {})[0], 404)
        self.assertEqual(self._post('/qualsiasi', {})[0], 404)
        self.assertEqual(self._post('/api/appdaemon/assistente', None, raw=b'{non json')[0], 400)
        self.assertEqual(self._post('/api/appdaemon/assistente', {'boom': 1})[0], 500)
        self.assertEqual(self._post('/api/appdaemon/assistente', None, raw=b'{"a":"' + b'x' * (2 * 1024 * 1024 + 10) + b'"}')[0], 413)

    def test_cors_solo_origini_ammesse(self):
        _, _, h = self._post('/api/appdaemon/assistente', {}, origine='https://ok.example')
        self.assertEqual(h.get('Access-Control-Allow-Origin'), 'https://ok.example')
        _, _, h = self._post('/api/appdaemon/assistente', {}, origine='https://evil.example')
        self.assertIsNone(h.get('Access-Control-Allow-Origin'))

    def test_salute(self):
        with urllib.request.urlopen('http://127.0.0.1:%d/health' % self.porta, timeout=5) as r:
            d = json.loads(r.read())
        self.assertTrue(d['ok'])
        self.assertTrue(d['ws'])
        self.assertEqual(d['host'], 'addon')
        self.cl.ferma()
        self.h._avviato = time.time() - 1000
        self.cl.ultima_connessione = time.time() - 1000
        self.cl.connesso = False
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen('http://127.0.0.1:%d/health' % self.porta, timeout=5)
        self.assertEqual(e.exception.code, 503)


class TestPianificazione(unittest.TestCase):
    def test_parse_inizio(self):
        adesso = datetime(2026, 12, 20, 10, 0, 0)
        self.assertEqual(ha._parse_inizio('now', adesso), adesso)
        self.assertEqual(ha._parse_inizio('now+5', adesso), adesso + timedelta(seconds=5))
        self.assertEqual(ha._parse_inizio('now+21720', adesso), adesso + timedelta(seconds=21720))
        self.assertEqual(ha._parse_inizio('03:30:00', adesso), datetime(2026, 12, 21, 3, 30))
        self.assertEqual(ha._parse_inizio('11:00', adesso), datetime(2026, 12, 20, 11, 0))
        with self.assertRaises(ValueError):
            ha._parse_inizio('boh', adesso)

    def test_run_daily_si_riprogramma(self):
        p = ha.Pianificatore(print)
        self.addCleanup(p.ferma)
        n = []
        adesso = datetime.now()
        p.aggiungi(lambda kw: n.append(1), adesso + timedelta(seconds=0.05),
                   giornaliero=(adesso + timedelta(minutes=5)).strftime('%H:%M:%S'))
        self.assertTrue(attendi(lambda: n))
        # la prossima e' tra ~un giorno: non parte ancora
        time.sleep(0.2)
        self.assertEqual(len(n), 1)
        self.assertEqual(len([v for v in p._voci.values() if v['gg']]), 1)


class TestLucchetto(unittest.TestCase):
    def test_una_sola_copia(self):
        with tempfile.TemporaryDirectory() as d:
            a, chi = ha.acquisisci_lock(d, 'appdaemon')
            self.assertTrue(a)
            b, chi = ha.acquisisci_lock(d, 'addon')
            self.assertIsNone(b)
            self.assertIn('appdaemon', chi)
            ha.rilascia_lock(a)
            c, _ = ha.acquisisci_lock(d, 'addon')
            self.assertTrue(c)
            ha.rilascia_lock(c)

    def test_cartelle_diverse_non_si_bloccano(self):
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            a, _ = ha.acquisisci_lock(d1, 'x')
            b, _ = ha.acquisisci_lock(d2, 'y')
            self.assertTrue(a and b)
            ha.rilascia_lock(a)
            ha.rilascia_lock(b)


class TestSceltaHost(unittest.TestCase):
    def test_forzato_addon(self):
        os.environ['LIO_HOST'] = 'addon'
        try:
            self.assertIs(ha.hassapi().Hass, ha.LioHost)
            self.assertTrue(ha.in_addon())
        finally:
            del os.environ['LIO_HOST']

    def test_senza_appdaemon_ripiega_su_lioHost(self):
        salvati = {k: sys.modules.pop(k) for k in list(sys.modules) if k == 'appdaemon' or k.startswith('appdaemon.')}
        sys.modules['appdaemon'] = None      # import impossibile
        try:
            self.assertIs(ha.hassapi().Hass, ha.LioHost)
        finally:
            del sys.modules['appdaemon']
            sys.modules.update(salvati)


class TestInterfaccia(unittest.TestCase):
    """Ogni chiamata di Lio a funzioni di AppDaemon deve esistere anche in LioHost (altrimenti in add-on si rompe)."""
    # metodi chiamati su self/app che non sono di AppDaemon: ganci dei test, gestori HTTP, funzioni locali
    NON_APPDAEMON = {'_dormi', '_get_json', '_get_pagina', '_notifica', 'clock', 'ora', 'send_response', 'send_header',
                     'end_headers', 'split',
                     # attributi di classi di Lio che non sono l'app (Luoghi, Memoria, Browser): falsi positivi del controllo
                     's', 'g', '_g', '_gate', '_fabbrica'}

    def test_api_usate_da_lio_presenti_nel_host(self):
        definiti, chiamati = set(), {}
        for f in glob.glob(os.path.join(APP, '*.py')):
            alb = ast.parse(open(f, encoding='utf-8').read())
            for n in ast.walk(alb):
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    definiti.add(n.name)
                if isinstance(n, ast.ClassDef):
                    for b in n.body:
                        if isinstance(b, ast.Assign):
                            definiti.update(t.id for t in b.targets if isinstance(t, ast.Name))
                if isinstance(n, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
                    for t in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                        if isinstance(t, ast.Attribute):
                            definiti.add(t.attr)
        for f in glob.glob(os.path.join(APP, '*.py')):
            alb = ast.parse(open(f, encoding='utf-8').read())
            for n in ast.walk(alb):
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
                    v = n.func.value
                    su_app = (isinstance(v, ast.Name) and v.id in ('self', 'app')) or (
                        isinstance(v, ast.Attribute) and v.attr == 'app' and isinstance(v.value, ast.Name) and v.value.id == 'self')
                    if su_app:
                        chiamati.setdefault(n.func.attr, set()).add(os.path.basename(f))
        host = set(dir(ha.LioHost))
        mancanti = {k: sorted(v) for k, v in chiamati.items()
                    if k not in definiti and k not in host and k not in self.NON_APPDAEMON}
        self.assertEqual(mancanti, {}, 'Funzioni di AppDaemon usate da Lio ma assenti in LioHost')
        for nome in ('get_state', 'call_service', 'listen_event', 'run_every', 'run_in', 'run_daily', 'set_state', 'fire_event',
                     'register_endpoint', 'get_history', 'render_template', 'log', 'turn_on', 'turn_off'):
            self.assertIn(nome, host)


if __name__ == '__main__':
    unittest.main()
