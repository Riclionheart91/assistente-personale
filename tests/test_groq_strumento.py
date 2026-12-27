"""Groq 400 `tool_use_failed`: la chiamata che il modello ha tentato diventa il JSON che Lio aspetta."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import sources as S  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'dev'))
import eval_ia as ev  # noqa: E402

ev.carica_mail_assistant()


def errore(generato, codice='tool_use_failed'):
    return {'error': {'code': codice, 'message': 'Tool choice is none, but model called a tool', 'failed_generation': generato}}


def ricupera(generato, scopo='chat', **kw):
    t = S._ricupera_chiamata(errore(generato, **kw), scopo)
    return json.loads(t) if t else None


class Ricupero(unittest.TestCase):
    def test_uno_strumento_diventa_il_protocollo_del_capo(self):
        self.assertEqual(ricupera('{"name": "pratiche", "arguments": {"limit": 3}}'), {'strumento': 'pratiche', 'args': {'limit': 3}})
        self.assertEqual(ricupera('<|call|>{"name": "functions.reparto", "arguments": {"nome": "posta"}}'), {'reparto': 'posta'})

    def test_il_json_gia_giusto_resta_quello(self):
        self.assertEqual(ricupera('{"name": "json", "arguments": {"risposta": "Ciao"}}'), {'risposta': 'Ciao'})
        self.assertEqual(ricupera('{"risposta": "Ciao"}'), {'risposta': 'Ciao'})

    def test_quando_non_si_puo(self):
        self.assertIsNone(ricupera('testo libero'))
        self.assertIsNone(ricupera('{"name": "cerca", "arguments": {}}', scopo='analisi'))
        self.assertIsNone(ricupera('{"risposta": "x"}', codice='invalid_request_error'))

    def test_il_router_restituisce_la_risposta_invece_di_arrendersi(self):
        db = ev.nuova_assistente(None).db
        righe = []
        p = {'name': 'groq', 'kind': 'openai', 'base_url': 'https://esempio.test/v1', 'model': 'm', 'api_key': 'finta', 'daily_limit': 100}
        r = S.LLMRouter([p], db, http_post=lambda *a, **k: (400, errore('{"name": "pratiche", "arguments": {}}')), log=righe.append)
        self.assertEqual(json.loads(r.generate('s', 'p', True, 'chat')), {'strumento': 'pratiche', 'args': {}})
        self.assertIn('recuperata', righe[-1])


if __name__ == '__main__':
    unittest.main()
