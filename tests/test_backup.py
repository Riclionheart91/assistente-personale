import os
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import backup  # noqa: E402


class TestBackup(unittest.TestCase):
    def test_rotazione(self):
        oggi = date(2026, 11, 23)
        ds = [oggi - timedelta(days=i) for i in range(200)]
        t = backup.da_tenere(ds, oggi)
        self.assertTrue(all(oggi - timedelta(days=i) in t for i in range(7)))  # ultime 7
        self.assertLessEqual(len(t), 7 + 4 + 6)
        self.assertNotIn(oggi - timedelta(days=199), t)

    def test_crea_e_ruota(self):
        with tempfile.TemporaryDirectory() as d:
            c = sqlite3.connect(os.path.join(d, 'assistente.db'))
            c.execute('create table t(x)'); c.execute("insert into t values('ciao')"); c.commit(); c.close()
            oggi = date(2026, 11, 23)
            for i in range(30):
                p = backup.crea(d, oggi - timedelta(days=i))
            with zipfile.ZipFile(p) as z:
                self.assertEqual(z.namelist(), ['assistente.db'])
            cart = os.path.join(d, 'backup')
            self.assertEqual(len(os.listdir(cart)), 30)
            tolti = backup.ruota(cart, oggi)
            self.assertTrue(tolti)
            self.assertLessEqual(len(os.listdir(cart)), 17)
            self.assertIn('assistente_2026-11-23.zip', os.listdir(cart))
            self.assertEqual(os.listdir(d).count('token_outlook.json'), 0)
            self.assertFalse([n for n in os.listdir(d) if n.startswith('bk_')])  # nessun file temporaneo
            self.assertEqual(backup.stato(d)['ultima'], '2026-11-23')


class TestCodaErrore(unittest.TestCase):
    def test_tiene_la_fine_senza_data(self):
        s = '2026/11/23 22:07:46 ERROR : x\n2026/11/23 22:07:46 CRITICAL: Failed to create file system for "mega:A": couldn\'t login: Bad'
        c = backup._coda_errore(s)
        self.assertTrue(c.endswith("couldn't login: Bad"))
        self.assertNotIn('2026/', c)
        self.assertLessEqual(len(c), 80)

    def test_vuoto(self):
        self.assertEqual(backup._coda_errore(''), '')
        self.assertEqual(backup._coda_errore(None), '')


class TestExeRclone(unittest.TestCase):
    def test_preferisce_il_binario_locale(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, 'bin'))
            with open(os.path.join(d, 'bin', 'rclone'), 'w') as f:
                f.write('#!/bin/sh\necho x\n')
            e = backup._exe(d)
            self.assertTrue(os.access(e, os.X_OK))
            self.assertEqual(backup.rclone_pronto(d)[0], True)

    def test_senza_binario_locale_usa_il_sistema(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(backup._exe(d), backup.shutil.which('rclone'))
