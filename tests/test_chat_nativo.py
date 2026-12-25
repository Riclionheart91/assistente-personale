"""Chiamata nativa agli strumenti: dichiarazioni, richieste ai due tipi di provider, ripiego sul JSON nel testo."""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import chat_nativo as N  # noqa: E402
import chat_strumenti as S  # noqa: E402
import provider_ai  # noqa: E402
import sources  # noqa: E402
from test_chat_agente import app_con, chiedi  # noqa: E402

GEMINI = {'name': 'g', 'kind': 'gemini', 'model': 'm', 'api_key': 'k', 'daily_limit': 100}
GROQ = {'name': 'q', 'kind': 'openai', 'model': 'm', 'api_key': 'k', 'base_url': 'http://x', 'daily_limit': 100}


class DB:
    def llm_count(self, *a):
        return 0

    def llm_inc(self, *a):
        pass


def router(provider, risposta, inviati):
    def post(url, headers, body):
        inviati.append(body)
        return 200, risposta
    return sources.LLMRouter([provider], DB(), http_post=post, log=lambda *a: None)


class Dichiarazioni(unittest.TestCase):
    def test_nomi_unici_e_nessuno_schema_vuoto(self):
        f = N.funzioni(list(S.LETTURE))
        nomi = [x['name'] for x in f]
        self.assertEqual(len(nomi), len(set(nomi)))
        self.assertTrue(all(x['parameters']['properties'] for x in f if 'parameters' in x))

    def test_una_lettura_extra_diventa_un_comando(self):
        self.assertEqual(N.azione('wallet_cerca', {'q': 'bar'}), {'azione': 'comando', 'nome': 'wallet_cerca', 'args': {'q': 'bar'}})

    def test_gli_argomenti_non_cambiano_azione(self):
        self.assertEqual(N.azione('pratiche', {'azione': 'casa'}), {'azione': 'pratiche'})


class Richieste(unittest.TestCase):
    def test_gemini(self):
        inviati = []
        r = {'candidates': [{'content': {'parts': [{'functionCall': {'name': 'agenda', 'args': {'giorni': 7}}}]}}]}
        out = router(GEMINI, r, inviati).generate('s', 'p', True, 'chat', strumenti=N.funzioni())
        self.assertEqual(json.loads(out), {'azione': 'agenda', 'giorni': 7})
        self.assertIn('functionDeclarations', inviati[0]['tools'][0])
        self.assertNotIn('responseMimeType', inviati[0]['generationConfig'])

    def test_openai(self):
        inviati = []
        r = {'choices': [{'message': {'content': None, 'tool_calls': [
            {'function': {'name': 'decisioni', 'arguments': '{}'}}]}}]}
        out = router(GROQ, r, inviati).generate('s', 'p', True, 'chat', strumenti=N.funzioni(['decisioni']))
        self.assertEqual(json.loads(out), {'azione': 'comando', 'nome': 'decisioni', 'args': {}})
        self.assertEqual(inviati[0]['tool_choice'], 'required')
        self.assertNotIn('response_format', inviati[0])

    def test_senza_strumenti_tutto_come_prima(self):
        inviati = []
        r = {'choices': [{'message': {'content': '{"azione":"pratiche"}'}}]}
        router(GROQ, r, inviati).generate('s', 'p', True, 'chat')
        self.assertNotIn('tools', inviati[0])
        self.assertIn('response_format', inviati[0])


class NomeDelClient(unittest.TestCase):
    def test_nessuna_chiamata_ai_modelli_si_presenta_come_python_urllib(self):
        for funzione in (sources._post_default, provider_ai._http_post):
            with mock.patch('urllib.request.urlopen') as apri:
                apri.return_value.__enter__.return_value.status = 200
                apri.return_value.__enter__.return_value.read.return_value = b'{}'
                funzione('https://x.example', {'Authorization': 'k'}, {})
            self.assertIn('LioAssistant', apri.call_args[0][0].get_header('User-agent'))


class Nativo:
    """Finto modello con chiamata nativa: `None` simula un provider che rifiuta le funzioni."""
    providers = [1]
    strumenti_nativi = True

    def __init__(self, *risposte):
        self.risposte, self.strumenti = list(risposte), []

    def generate(self, system, prompt, want_json=False, purpose='analisi', strumenti=None):
        self.strumenti.append(strumenti)
        r = self.risposte.pop(0) if self.risposte else None
        return json.dumps(r) if r else None


class Ciclo(unittest.TestCase):
    def test_con_l_interruttore_spento_niente_funzioni(self):
        llm = Nativo({'azione': 'risposta', 'testo': 'Ciao.'})
        chiedi(app_con(llm, agente=False))
        self.assertEqual(llm.strumenti, [None])

    def test_ripiego_sul_json_una_volta_sola(self):
        llm = Nativo(None, {'azione': 'comando', 'nome': 'decisioni'}, {'azione': 'risposta', 'testo': 'Niente.'})
        self.assertEqual(chiedi(app_con(llm)), 'Niente.')
        self.assertEqual([bool(x) for x in llm.strumenti], [True, False, False])

    def test_la_casa_resta_protetta(self):
        llm = Nativo(N.azione('decisioni', {}), N.azione('casa', {'entita': 'luce', 'comando': 'accendi'}))
        self.assertIn('Per la casa comando solo se', chiedi(app_con(llm)))


if __name__ == '__main__':
    unittest.main()
