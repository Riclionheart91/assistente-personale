"""La chiave incollata dall'app vale anche per la chat, al posto di quella dei file."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import sources  # noqa: E402


class DB:
    def llm_count(self, *a):
        return 0

    def llm_inc(self, *a):
        pass


class ChiaveDallApp(unittest.TestCase):
    def test_vale_al_posto_di_quella_dei_file_e_toglie_la_pausa(self):
        usate, stato, app = [], [403, 429, 200], {}

        def post(url, headers, body):
            usate.append(headers['x-goog-api-key'])
            return stato.pop(0), {'candidates': [{'content': {'parts': [{'text': 'ok'}]}}]}

        r = sources.LLMRouter([{'name': 'gemini', 'kind': 'gemini', 'model': 'm', 'api_key': 'dei-file', 'daily_limit': 9}],
                              DB(), http_post=post, log=lambda *a: None)
        r.chiave_app = app.get
        self.assertIsNone(r.generate('s', 'p'))
        self.assertIsNone(r.generate('s', 'p'))        # 429: esaurito fino a domani
        app['gemini'] = 'dall-app'
        self.assertEqual(r.generate('s', 'p'), 'ok')
        self.assertEqual(usate, ['dei-file', 'dei-file', 'dall-app'])


if __name__ == '__main__':
    unittest.main()
