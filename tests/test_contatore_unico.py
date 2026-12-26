import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'appdaemon' / 'apps' / 'mail_assistant'))
import provider_ai as PA   # noqa: E402
import sources             # noqa: E402


class DB:
    def llm_count(self, *a):
        return 0

    def llm_inc(self, *a):
        pass


def risposta(*a, **k):
    return 200, {'choices': [{'message': {'content': 'ciao'}}], 'usage': {'prompt_tokens': 10, 'completion_tokens': 2}}


GROQ = {'name': 'groq', 'kind': 'openai', 'model': 'm', 'base_url': 'http://x', 'daily_limit': 10, 'api_key': None}


class Unico(unittest.TestCase):
    def test_chiave_solo_dall_app(self):
        r = sources.LLMRouter([GROQ], DB(), http_post=risposta)
        self.assertIsNone(r.generate('s', 'p', False, 'chat'))
        r.chiave_app = lambda nome: 'chiave-dall-app'
        self.assertEqual(r.generate('s', 'p', False, 'chat'), 'ciao')

    def test_chat_contata_ma_fuori_dal_tetto(self):
        kv = {}
        c = PA.Consumi(kv.get, kv.__setitem__)
        r = sources.LLMRouter([dict(GROQ, api_key='k')], DB(), http_post=risposta)
        r.conta = lambda n, i, o, ok: c.aggiungi(n, i, o, ok, chat=True)
        r.generate('s', 'p', False, 'chat')
        self.assertEqual(c.leggi()['provider']['groq']['tok'], 12)
        self.assertEqual(c.totale_token(), 0)
        c.aggiungi('groq', 5, 5)
        self.assertEqual(c.totale_token(), 10)

    def test_groq_collegabile_dall_app(self):
        self.assertIn('groq', PA.CATALOGO)


if __name__ == '__main__':
    unittest.main()
