"""Interruttore `cervello_unico`: decide il modello; casa, conferme e chat senza IA restano come prima."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'dev'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import eval_ia as ev  # noqa: E402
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


if __name__ == '__main__':
    unittest.main()
