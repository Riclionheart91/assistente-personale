"""I plugin dei controlli ricevono il controllore (MailAssistant): pratiche, contratti e cartella dati
stanno sull'Assistant, in app.assistant."""
import os
import sys
import types
import unittest
from datetime import datetime, timezone
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'appdaemon', 'apps', 'mail_assistant'))

import controlli_documenti  # noqa: E402
import controlli_posta  # noqa: E402
import controlli_sistema  # noqa: E402

ADESSO = datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)


class _Db:
    def all(self, sql, params=()):
        return []

    def one(self, sql, params=()):
        if 'FROM messaggi' in sql:
            return {'key': 'k1', 'mittente': 'Anna', 'mittente_addr': 'anna@example.com',
                    'ricevuto': '2026-12-20T10:00:00', 'categoria': 'pratica'}
        return None


def _controllore(**nucleo):
    """Come MailAssistant: ha db e assistant, non i metodi del nucleo."""
    return types.SimpleNamespace(db=_Db(), assistant=types.SimpleNamespace(**nucleo))


class TestControlliSulControllore(unittest.TestCase):
    def test_risposte_pronte_legge_le_pratiche_del_nucleo(self):
        pratica = {'id': 1, 'stato': 'da_fare', 'richiede_risposta': 1, 'msg_key': 'k1',
                   'titolo': 'Preventivo', 'scadenza': None, 'priorita': 'media'}
        app = _controllore(pratiche=types.SimpleNamespace(aperte=lambda: [pratica]))
        out = controlli_posta.rilievi(app, ADESSO, {'posta_risposte_pronte': {'ore': 6, 'massimo': 3}})
        self.assertEqual([r['titolo'] for r in out], ['Bozza da preparare: Preventivo'])

    def test_contratti_letti_dal_nucleo(self):
        app = _controllore(_contratti=lambda: {'luce': {'fine': '2027-01-20', 'preavviso': 0}})
        out = controlli_documenti.rilievi(app, ADESSO, {'documenti_contratti_utenze': {'giorni': 60}})
        self.assertEqual([r['tipo'] for r in out], ['scadenza_contratto_luce'])

    def test_copia_locale_cercata_nella_cartella_del_nucleo(self):
        finto = types.SimpleNamespace(stato=mock.Mock(return_value={'ultima': '2026-12-27'}))
        with mock.patch.dict(sys.modules, {'backup': finto}):
            out = controlli_sistema._ultimo_backup_app(_controllore(_dir_dati=lambda: '/dati'))
        finto.stato.assert_called_once_with('/dati')
        self.assertIn('copia locale', out)


if __name__ == '__main__':
    unittest.main()
