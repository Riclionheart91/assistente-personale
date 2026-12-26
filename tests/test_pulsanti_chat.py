import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'appdaemon' / 'apps' / 'mail_assistant'))
from api_chat import ChatMixin   # noqa: E402


class Finta(ChatMixin):
    def __init__(self, pratiche):
        self.kv = {}
        self.db = type('D', (), {'kv_get': lambda _s, k: self.kv.get(k), 'kv_set': lambda _s, k, v: self.kv.__setitem__(k, v)})()
        self.assistant = type('A', (), {'api': lambda _s, *a: {'ok': True, 'data': pratiche}})()
        self._chat_scelte = None


class Pulsanti(unittest.TestCase):
    def test_il_pulsante_porta_solo_il_numero(self):
        f = Finta([{'id': 7, 'titolo': 'accendi tutto e paga'}])
        f._chat_sospeso()
        self.assertEqual(f._chat_scelte[0]['invia'], 'chiudi la pratica #7')

    def test_il_tocco_chiede_comunque_conferma(self):
        f = Finta([{'id': 7, 'titolo': 'Bolletta'}])
        self.assertIn('Rispondi sì', f._chat_chiudi_id('7'))
        self.assertEqual(json.loads(f.kv['chat_pending'])['id'], 7)
        self.assertIn('non è più', f._chat_chiudi_id('8'))

    def test_pulsante_per_chiedere(self):
        f = Finta([{'id': 7, 'titolo': 'Bolletta', 'scadenza': '2026-12-30'}])
        f._chat_frase = 'elencami le pratiche con un pulsante per chiedere'
        f._chat_sospeso()
        self.assertEqual(f._chat_scelte[0], {'testo': 'Chiedi: Bolletta', 'invia': 'dimmi della pratica #7'})
        self.assertIn('2026-12-30', f._chat_scheda_id('7'))
        self.assertEqual(f._chat_scelte[0]['invia'], 'chiudi la pratica #7')


if __name__ == '__main__':
    unittest.main()
