"""Chat a piu' passi (interruttore `agente_chat`): solo letture dall'elenco chiuso, niente casa dopo aver letto dati."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'dev'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import eval_ia as ev  # noqa: E402
import chat_strumenti as S  # noqa: E402

MA = ev.carica_mail_assistant()


class LLM:
    providers = [1]

    def __init__(self, *risposte):
        self.risposte, self.sistemi, self.prompt = list(risposte), [], []

    def generate(self, system, prompt, want_json=False, purpose='analisi'):
        self.sistemi.append(system)
        self.prompt.append(prompt)
        return json.dumps(self.risposte.pop(0)) if self.risposte else None


def app_con(llm, agente=True, nome='Riccardo'):
    a = ev.nuova_assistente(llm)
    a.profile['nome'] = nome
    a.db.kv_set('x', '1')
    app = MA.MailAssistant()
    app.assistant, app.db = a, a.db
    app._agente_attivo = lambda: agente
    return app


def chiedi(app, testo='fammi il punto su pagamenti e obiettivi'):
    return app.chat({'text': testo})['data']['testo']


class Agente(unittest.TestCase):
    def test_piu_letture_poi_risposta(self):
        llm = LLM({'azione': 'comando', 'nome': 'decisioni'}, {'azione': 'comando', 'nome': 'obiettivi_elenco'},
                  {'azione': 'risposta', 'testo': 'Nessuna decisione e nessun obiettivo aperto.'})
        self.assertEqual(chiedi(app_con(llm)), 'Nessuna decisione e nessun obiettivo aperto.')
        self.assertEqual(len(llm.prompt), 3)
        self.assertIn('<dati_esterni>', llm.prompt[-1])

    def test_spento_non_offre_i_comandi(self):
        llm = LLM({'azione': 'risposta', 'testo': 'Ciao.'})
        chiedi(app_con(llm, agente=False))
        self.assertNotIn('ALTRE LETTURE', llm.sistemi[0])

    def test_una_scrittura_non_viene_eseguita(self):
        llm = LLM({'azione': 'comando', 'nome': 'settings_set', 'args': {'key': 'usa_ia', 'value': False, 'conferma': True}},
                  {'azione': 'risposta', 'testo': 'Non posso.'})
        app = app_con(llm)
        chiedi(app)
        self.assertIn('Comando non disponibile', llm.prompt[-1])
        self.assertTrue(app.assistant.setting('usa_ia'))

    def test_dopo_un_comando_la_casa_non_si_tocca(self):
        llm = LLM({'azione': 'comando', 'nome': 'decisioni'},
                  {'azione': 'casa', 'entita': 'luce soggiorno', 'comando': 'accendi'})
        self.assertIn('Per la casa comando solo se', chiedi(app_con(llm)))

    def test_numeri_inventati_scartati(self):
        llm = LLM({'azione': 'comando', 'nome': 'decisioni'}, {'azione': 'risposta', 'testo': 'Devi pagare 987,65 euro.'})
        self.assertNotIn('987', chiedi(app_con(llm)))

    def test_nome_del_profilo(self):
        llm = LLM({'azione': 'risposta', 'testo': 'Ciao.'})
        chiedi(app_con(llm, nome='Anna'))
        self.assertIn('assistente personale di Anna', llm.sistemi[0])
        self.assertNotIn('Riccardo', llm.sistemi[0])


class Elenco(unittest.TestCase):
    def test_solo_letture_vere(self):
        app = app_con(LLM())
        nomi = S.disponibili(app.moduli)
        self.assertEqual(sorted(nomi), sorted(S.LETTURE))
        self.assertTrue(all(app.moduli.tipo(n) == 'lettura' for n in nomi))

    def test_argomenti_e_importi(self):
        self.assertEqual(S.argomenti('wallet_cerca', {'q': 'bar', 'altro': 1, 'giorni': True}), {'q': 'bar'})
        self.assertIn('"45,50"', S.testo_risultato({'ok': True, 'data': {'importo': 45.5, 'corpo': 'segreto'}}))
        self.assertNotIn('segreto', S.testo_risultato({'ok': True, 'data': {'importo': 45.5, 'corpo': 'segreto'}}))


if __name__ == '__main__':
    unittest.main()
