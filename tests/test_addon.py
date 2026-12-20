"""Test del componente Lio: configurazione, supervisore, migrazione, sincronia del codice, avvio vero con HA finto."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

import yaml

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADD = os.path.join(RADICE, 'lio_addon')
APP = os.path.join(RADICE, 'appdaemon', 'apps', 'mail_assistant')
sys.path.insert(0, ADD)
sys.path.insert(0, os.path.join(RADICE, 'tests'))
sys.path.insert(0, os.path.join(RADICE, 'tools'))
sys.path.insert(0, APP)

import migra_da_appdaemon as migra  # noqa: E402
import run  # noqa: E402
import sync_addon  # noqa: E402
from fake_ha import TOKEN, FakeHA  # noqa: E402


class TestConfigurazione(unittest.TestCase):
    def test_config_yaml(self):
        c = yaml.safe_load(open(os.path.join(ADD, 'config.yaml')))
        for k in ('name', 'version', 'slug', 'description', 'arch', 'homeassistant_api'):
            self.assertIn(k, c)
        self.assertEqual(c['slug'], 'lio')
        self.assertIs(c['init'], False)
        self.assertEqual(set(c['options']), set(c['schema']))
        tipi = {m['type'] for m in c['map']}
        self.assertTrue({'app_config', 'homeassistant_config'} <= tipi)
        ro = {m['type']: m.get('read_only') for m in c['map']}
        self.assertFalse(ro['app_config'])
        self.assertTrue(ro['homeassistant_config'])
        self.assertIn(':5057]/health', c['watchdog'])
        self.assertNotIn('ports', c)       # nessuna porta pubblicata sulla rete di casa

    def test_repository_e_traduzioni(self):
        r = yaml.safe_load(open(os.path.join(RADICE, 'repository.yaml')))
        self.assertEqual(set(r), {'name', 'url', 'maintainer'})
        c = yaml.safe_load(open(os.path.join(ADD, 'config.yaml')))
        t = yaml.safe_load(open(os.path.join(ADD, 'translations', 'it.yaml')))
        self.assertEqual(set(t['configuration']), set(c['options']))

    def test_dockerfile(self):
        d = open(os.path.join(ADD, 'Dockerfile')).read()
        for x in ('FROM python:3.12-alpine', 'tesseract-ocr-data-ita', 'poppler-utils', 'rclone', 'pdfminer.six', 'pypdf',
                  'cryptography', 'PyYAML', 'COPY app /opt/lio/app'):
            self.assertIn(x, d)
        self.assertNotIn('BUILD_FROM', d)

    def test_codice_sincronizzato(self):
        self.assertEqual(sync_addon.differenze(), [], 'esegui: python tools/sync_addon.py')

    def test_esempio_istanze_valido(self):
        with tempfile.TemporaryDirectory() as d:
            sec = {'lio_istanza_segreto': 'x' * 24, 'outlook_client_id': 'cid', 'gemini_api_key': 'k'}
            i = run.leggi_istanze(os.path.join(ADD, 'istanze.yaml.esempio'), sec)
            self.assertEqual(list(i), ['mail_assistant'])
            self.assertEqual(i['mail_assistant']['istanza_segreto'], 'x' * 24)
            self.assertNotIn('module', i['mail_assistant'])


class TestSupervisore(unittest.TestCase):
    def test_segreto_mancante(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'i.yaml')
            open(p, 'w').write('a:\n  k: !secret manca\n')
            with self.assertRaises(ValueError) as e:
                run.leggi_istanze(p, {})
            self.assertIn('manca', str(e.exception))

    def test_porte_salute(self):
        i = run.assegna_porte_salute({'a': {}, 'b': {}, 'c': {'endpoint_porta': 5057}})
        self.assertEqual({v['endpoint_porta'] for v in i.values()}, {5057, 5058, 5059})
        self.assertEqual(i['c']['endpoint_porta'], 5057)
        self.assertEqual(i['a']['endpoint_bind'], '0.0.0.0')

    def test_riavvio_con_attesa(self):
        with tempfile.TemporaryDirectory() as d:
            f = run.Figlio('x', {'a': 1}, d, [sys.executable, '-c', 'import sys; sys.exit(1)', '--'])
            self.assertEqual(oct(os.stat(f.file_args).st_mode & 0o777), '0o600')
            t = time.time()
            f.controlla(t)                       # parte
            f.proc.wait()
            f.controlla(t + 1)                   # visto caduto, riavvio fra 2 s
            self.assertIsNone(f.proc)
            self.assertAlmostEqual(f.prossimo, t + 1 + 2, delta=0.1)
            f.controlla(t + 4)                   # riparte
            self.assertIsNotNone(f.proc)
            self.assertEqual(f.attesa, 4.0)
            f.ferma()

    def test_rifiutato_riprova_dopo_30s(self):
        with tempfile.TemporaryDirectory() as d:
            f = run.Figlio('x', {}, d, [sys.executable, '-c', 'import sys; sys.exit(3)', '--'])
            t = time.time()
            f.controlla(t)
            f.proc.wait()
            f.controlla(t + 1)
            self.assertAlmostEqual(f.prossimo, t + 31, delta=0.1)
            self.assertEqual(f.attesa, 2.0)      # niente raddoppio: non e' un guasto


class TestMigrazione(unittest.TestCase):
    def _origine(self, d):
        o = os.path.join(d, 'ad')
        os.makedirs(os.path.join(o, 'mail_assistant'))
        os.makedirs(os.path.join(o, 'lio_utenti', 'partner'))
        os.makedirs(os.path.join(o, 'altro'))
        db = sqlite3.connect(os.path.join(o, 'mail_assistant', 'assistente.db'))
        db.execute('create table t(x)')
        db.execute('insert into t values (42)')
        db.commit()
        db.close()
        open(os.path.join(o, 'mail_assistant', 'token_outlook.json'), 'w').write('{"t":1}')
        open(os.path.join(o, 'mail_assistant', '.lio.lock'), 'w').write('x')
        open(os.path.join(o, 'lio_utenti', 'partner', 'kv.json'), 'w').write('{}')
        open(os.path.join(o, 'altro', 'clima.txt'), 'w').write('no')
        return o

    def test_prova_non_scrive(self):
        with tempfile.TemporaryDirectory() as d:
            o, dest = self._origine(d), os.path.join(d, 'dest')
            msgs = []
            self.assertEqual(migra.migra(o, dest, False, msgs.append), 0)
            self.assertFalse(os.path.exists(dest))
            self.assertTrue(any('Prova finita' in m for m in msgs))

    def test_copia_e_originale_intatto(self):
        with tempfile.TemporaryDirectory() as d:
            o, dest = self._origine(d), os.path.join(d, 'dest')
            self.assertEqual(migra.migra(o, dest, True, lambda m: None), 0)
            c = sqlite3.connect(os.path.join(dest, 'mail_assistant', 'assistente.db'))
            self.assertEqual(c.execute('select x from t').fetchone()[0], 42)
            c.close()
            self.assertTrue(os.path.exists(os.path.join(dest, 'lio_utenti', 'partner', 'kv.json')))
            self.assertFalse(os.path.exists(os.path.join(dest, 'mail_assistant', '.lio.lock')))
            self.assertFalse(os.path.exists(os.path.join(dest, 'altro')))
            self.assertEqual(oct(os.stat(os.path.join(dest, 'mail_assistant', 'token_outlook.json')).st_mode & 0o777), '0o600')
            self.assertTrue(os.path.exists(os.path.join(o, 'mail_assistant', 'assistente.db')))

    def test_non_sovrascrive(self):
        with tempfile.TemporaryDirectory() as d:
            o, dest = self._origine(d), os.path.join(d, 'dest')
            migra.migra(o, dest, True, lambda m: None)
            open(os.path.join(dest, 'mail_assistant', 'token_outlook.json'), 'w').write('{"nuovo":1}')
            self.assertEqual(migra.migra(o, dest, True, lambda m: None), 3)
            self.assertIn('nuovo', open(os.path.join(dest, 'mail_assistant', 'token_outlook.json')).read())

    def test_origine_assente(self):
        self.assertEqual(migra.migra('/non/esiste', '/tmp/x', True, lambda m: None), 2)


class TestAvvioVero(unittest.TestCase):
    """Avvia davvero il processo figlio (lio_host.py) contro l'HA finto: Lio parte, scrive il sensore, risponde a /health."""

    def _avvia(self, d, fh, porta, extra=None):
        args = {'data_dir': os.path.join(d, 'dati'), 'endpoint_porta': porta, 'endpoint_bind': '127.0.0.1',
                'notify_service': 'notify/mobile_app_test', 'todo_entity': 'todo.promemoria',
                'calendar_entity': 'calendar.personale', 'providers': [], **(extra or {})}
        fa = os.path.join(d, 'a.json')
        json.dump(args, open(fa, 'w'))
        env = dict(os.environ, LIO_HOST='addon', SUPERVISOR_TOKEN=TOKEN, LIO_HA_REST=fh.url_rest, LIO_HA_WS=fh.url_ws)
        return subprocess.Popen([sys.executable, os.path.join(APP, 'lio_host.py'), 'prova', fa], env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def test_parte_e_batte_il_cuore(self):
        import socket
        import urllib.request
        s = socket.socket()
        s.bind(('127.0.0.1', 0))
        porta = s.getsockname()[1]
        s.close()
        fh = FakeHA()
        self.addCleanup(fh.ferma)
        with tempfile.TemporaryDirectory() as d:
            p = self._avvia(d, fh, porta)
            try:
                ok = False
                fine = time.time() + 40
                while time.time() < fine and p.poll() is None:
                    try:
                        with urllib.request.urlopen('http://127.0.0.1:%d/health' % porta, timeout=2) as r:
                            ok = json.loads(r.read())['host'] == 'addon'
                            break
                    except Exception:  # noqa: BLE001
                        time.sleep(0.3)
                if not ok:
                    p.terminate()
                    self.fail('Lio non e\' partito:\n' + (p.communicate(timeout=10)[0] or '')[-2000:])
                # il cuore: sensor.lio_attivo con host=addon
                fine = time.time() + 20
                while time.time() < fine and 'sensor.lio_attivo' not in fh.stati:
                    time.sleep(0.2)
                self.assertEqual(fh.stati['sensor.lio_attivo']['attributes'].get('host'), 'addon')
            finally:
                p.terminate()
                try:
                    out = p.communicate(timeout=20)[0]
                except subprocess.TimeoutExpired:
                    p.kill()
                    out = ''
            self.assertNotIn(TOKEN, out)
            self.assertIn(p.returncode, (0, -15))

    def test_rifiuta_se_appdaemon_attivo(self):
        import datetime as dt
        fh = FakeHA([{'entity_id': 'sensor.lio_attivo', 'state': 'on', 'last_changed': 'a', 'last_updated': 'b',
                      'attributes': {'ultimo_ping': dt.datetime.now().astimezone().isoformat()}}])
        self.addCleanup(fh.ferma)
        with tempfile.TemporaryDirectory() as d:
            p = self._avvia(d, fh, 0)
            try:
                rc = p.wait(timeout=60)
            except subprocess.TimeoutExpired:
                p.kill()
                self.fail('non e\' uscito')
            self.assertEqual(rc, 3)


if __name__ == '__main__':
    unittest.main()
