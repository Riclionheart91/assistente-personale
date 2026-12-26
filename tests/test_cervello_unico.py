"""Interruttore `cervello_unico`: decide il modello; casa, conferme e chat senza IA restano come prima."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'dev'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import eval_ia as ev  # noqa: E402
import api_chat_strumenti  # noqa: E402
import api_prova_chat  # noqa: E402
import scelta_modello  # noqa: E402
import api_chat_strumenti  # noqa: E402
import api_prova_chat  # noqa: E402
import scelta_modello  # noqa: E402
import chat_nativo  # noqa: E402
import chat_strumenti  # noqa: E402

MA = ev.carica_mail_assistant()


class LLM:
    providers = [1]

    def __init__(self, muto=False):
        self.muto, self.chiamate = muto, 0

    def generate(self, system, prompt, want_json=False, purpose='analisi', **kw):
        self.chiamate += 1
        return '' if self.muto else json.dumps({'azione': 'risposta', 'testo': 'Ci penso io.'})


def app_con(llm, acceso):
    a = ev.nuova_assistente(llm)
    if acceso:
        a.db.kv_set('setting:cervello_unico', 'true')
        if not a.setting('cervello_unico'):
            a.db.kv_set('setting:cervello_unico', '1')
    app = MA.MailAssistant()
    app.assistant, app.db = a, a.db
    return app


def chiedi(app, testo):
    return app.chat({'text': testo})['data']['testo']


class Cervello(unittest.TestCase):
    def test_spento_di_default(self):
        self.assertFalse(app_con(LLM(), False).assistant.setting('cervello_unico'))

    def test_acceso_decide_il_modello(self):
        llm = LLM()
        self.assertIn('Ci penso io', chiedi(app_con(llm, True), 'bollette da pagare'))
        self.assertTrue(llm.chiamate)

    def test_spento_la_richiesta_semplice_resta_alle_regole(self):
        llm = LLM()
        chiedi(app_con(llm, False), 'bollette da pagare')
        self.assertEqual(llm.chiamate, 0)

    def test_se_il_modello_tace_valgono_le_regole(self):
        for q in ('che ore sono', 'bollette da pagare'):
            self.assertEqual(chiedi(app_con(LLM(muto=True), True), q), chiedi(app_con(LLM(muto=True), False), q))

    def test_le_letture_in_piu_sono_solo_letture_note(self):
        app = app_con(LLM(), True)
        nomi = chat_strumenti.disponibili(app.moduli, True)
        self.assertTrue(set(chat_strumenti.disponibili(app.moduli)) < set(nomi))
        self.assertTrue(set(nomi) <= app.moduli.letture())
        self.assertEqual(chat_nativo.azione('wallet_regole', {})['azione'], 'comando')
        self.assertTrue(chat_nativo.funzioni(nomi))


class StrumentiNelRegistro(unittest.TestCase):
    def test_tutti_gli_strumenti_hanno_un_comando_di_sola_lettura(self):
        app = app_con(LLM(), True)
        self.assertEqual(set(api_chat_strumenti.COMANDI), set(app._STRUMENTI))
        self.assertTrue(set(api_chat_strumenti.COMANDI.values()) <= app.moduli.letture())

    def test_passano_dai_permessi(self):
        app = app_con(LLM(), True)
        app._perm().imposta('soldi', 'nessuno')
        self.assertIn('Permessi', app._strumento('bollette', {}, ev.NOW))
        self.assertNotIn('Permessi', app._strumento_diretto('bollette', {}, ev.NOW))


class SceltaModello(unittest.TestCase):
    YAML = [{'name': 'gemini', 'kind': 'gemini', 'model': 'm', 'api_key': 'k', 'daily_limit': 9}]

    def test_spegnimenti_e_aggiunte_dall_app(self):
        chiave = {'groq': 'k2', 'anthropic': 'k3'}.get
        nomi = [p['name'] for p in scelta_modello.scegli(self.YAML, {'groq': True, 'anthropic': True}, chiave)]
        self.assertEqual(nomi, ['gemini', 'groq'])     # mai un provider a pagamento aggiunto da solo
        nomi = [p['name'] for p in scelta_modello.scegli(self.YAML, {'gemini': False, 'groq': True}, chiave)]
        self.assertEqual(nomi, ['groq'])
        self.assertEqual(scelta_modello.scegli(self.YAML, {'gemini': False}, chiave), self.YAML)


class Prova(unittest.TestCase):
    def test_conta_giusti_e_muti(self):
        app = app_con(LLM(), False)
        r = api_prova_chat.misura(app, LLM(), True, pausa=0)
        self.assertEqual((r['giusti'], r['totale']), (1, len(api_prova_chat.CASI)))   # risponde sempre «risposta»
        self.assertEqual(api_prova_chat.misura(app, LLM(muto=True), False, pausa=0)['senza_risposta'], r['totale'])


class StrumentiNelRegistro(unittest.TestCase):
    def test_tutti_gli_strumenti_hanno_un_comando_di_sola_lettura(self):
        app = app_con(LLM(), True)
        self.assertEqual(set(api_chat_strumenti.COMANDI), set(app._STRUMENTI))
        self.assertTrue(set(api_chat_strumenti.COMANDI.values()) <= app.moduli.letture())

    def test_passano_dai_permessi(self):
        app = app_con(LLM(), True)
        app._perm().imposta('soldi', 'nessuno')
        self.assertIn('Permessi', app._strumento('bollette', {}, ev.NOW))
        self.assertNotIn('Permessi', app._strumento_diretto('bollette', {}, ev.NOW))


class SceltaModello(unittest.TestCase):
    YAML = [{'name': 'gemini', 'kind': 'gemini', 'model': 'm', 'api_key': 'k', 'daily_limit': 9}]

    def test_spegnimenti_e_aggiunte_dall_app(self):
        chiave = {'groq': 'k2', 'anthropic': 'k3'}.get
        nomi = [p['name'] for p in scelta_modello.scegli(self.YAML, {'groq': True, 'anthropic': True}, chiave)]
        self.assertEqual(nomi, ['gemini', 'groq'])     # mai un provider a pagamento aggiunto da solo
        nomi = [p['name'] for p in scelta_modello.scegli(self.YAML, {'gemini': False, 'groq': True}, chiave)]
        self.assertEqual(nomi, ['groq'])
        self.assertEqual(scelta_modello.scegli(self.YAML, {'gemini': False}, chiave), self.YAML)


class Prova(unittest.TestCase):
    def test_conta_giusti_e_muti(self):
        app = app_con(LLM(), False)
        r = api_prova_chat.misura(app, LLM(), True, pausa=0)
        self.assertEqual((r['giusti'], r['totale']), (1, len(api_prova_chat.CASI)))   # risponde sempre «risposta»
        self.assertEqual(api_prova_chat.misura(app, LLM(muto=True), False, pausa=0)['senza_risposta'], r['totale'])


class DueRichieste(unittest.TestCase):
    FRASE = 'Ho gi\u00e0 ritirato da Mediaworld. \u00c8 per la bolletta non hai messo un calendar?'

    def test_si_divide_solo_quando_e_chiaro(self):
        app = app_con(LLM(), False)
        uno, due = app._due_richieste(self.FRASE)
        self.assertEqual(due, 'Per la bolletta non hai messo un calendar?')
        for f in ('Scrivi a Marco che arrivo. E tu quando vieni?', 'Che ore sono?', 'Ho ritirato tutto.'):
            self.assertIsNone(app._due_richieste(f), f)

    def test_risponde_a_tutte_e_due_e_la_conferma_resta_alla_prima(self):
        app = app_con(LLM(), False)

        def esegui(it, text, now):
            if 'ritirato' in text:
                app.db.kv_set('chat_pending', '{"tipo":"chiudi"}')
                return 'Chiudo la pratica? Rispondi s\u00ec per confermare.'
            app.db.kv_set('chat_pending', '{"tipo":"evento"}')
            return 'Sulla bolletta: nessun evento.'
        app._chat_esegui = esegui
        out = chiedi(app, self.FRASE)
        self.assertLess(out.index('Sulla bolletta'), out.index('Chiudo la pratica'))
        self.assertEqual(app.db.kv_get('chat_pending'), '{"tipo":"chiudi"}')


if __name__ == '__main__':
    unittest.main()
