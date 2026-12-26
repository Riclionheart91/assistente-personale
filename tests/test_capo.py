"""Interruttore `capo_chat`: il capo vede tutte le aree, non esegue nulla da solo e conferma una modifica alla volta."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'dev'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import eval_ia as ev  # noqa: E402
import capo as CP  # noqa: E402

MA = ev.carica_mail_assistant()


class Copione:
    """Modello finto che recita le righe date."""
    providers = [1]

    def __init__(self, *righe):
        self.righe, self.sistemi = list(righe), []

    def generate(self, system, prompt, want_json=False, purpose='analisi', **kw):
        self.sistemi.append(system)
        r = self.righe.pop(0) if self.righe else ''
        return r if isinstance(r, str) else json.dumps(r)


def app_con(llm, acceso=True):
    a = ev.nuova_assistente(llm)
    if acceso:
        a.db.kv_set('setting:capo_chat', 'true')
        if not a.setting('capo_chat'):
            a.db.kv_set('setting:capo_chat', '1')
    app = MA.MailAssistant()
    app.assistant, app.db = a, a.db
    return app


def chiedi(app, testo):
    return app.chat({'text': testo})['data']


class Capo(unittest.TestCase):
    def test_spento_di_default(self):
        self.assertFalse(app_con(Copione(), False).assistant.setting('capo_chat'))

    def test_vede_le_aree_ma_non_i_suoi_limiti(self):
        app = app_con(Copione())
        c = CP.Capo(app.moduli, None, None, argomenti=app._capo_argomenti)
        nomi = set(c._strumenti())
        self.assertTrue({'pratiche', 'wallet', 'casa_comando', 'obiettivo_crea', 'routine_crea', 'memoria_aggiungi'} <= nomi)
        self.assertFalse({'permessi_imposta', 'controllore_imposta', 'token_salva', 'settings_set', 'persone_revoca',
                          'mcp_chiama', 'mail_dettaglio'} & nomi)
        self.assertIn('{', c.reparto('memoria'))

    def test_piano_lettura_coda_e_conferme_una_alla_volta(self):
        llm = Copione({'piano': ['guardo', 'preparo']}, {'reparto': 'pratiche'}, {'strumento': 'pratiche', 'args': {}},
                      {'strumento': 'memoria_aggiungi', 'args': {'testo': 'Preferisco il treno', 'categoria': 'abitudini', 'conferma': True}},
                      {'strumento': 'memoria_aggiungi', 'args': {'testo': 'Il sabato faccio la spesa', 'categoria': 'abitudini'}},
                      {'risposta': 'Ho preparato due cose.'})
        app = app_con(llm)
        d = chiedi(app, 'segna queste due mie abitudini')
        self.assertIn('1 di 2', d['testo'])
        self.assertEqual([x['testo'] for x in d['scelte']], ['Sì', 'No'])
        self.assertEqual(app.assistant._mem().voci(), [])      # niente senza conferma
        d = chiedi(app, 'sì')
        self.assertIn('2 di 2', d['testo'])
        self.assertEqual(len(app.assistant._mem().voci()), 1)
        chiedi(app, 'no')
        self.assertEqual(len(app.assistant._mem().voci()), 1)

    def test_promemoria_nuovo_solo_dopo_il_si(self):
        app = app_con(Copione({'strumento': 'promemoria_nuovo', 'args': {'titolo': 'Chiamare il dentista', 'data': '2026-11-19'}},
                              {'risposta': 'Preparo il promemoria.'}))
        app.todo_attivo = False      # niente lista di Home Assistant nella prova: va nella coda di Lio
        self.assertIn('titolo', app._capo_argomenti('promemoria_nuovo')[0])
        self.assertIn('Chiamare il dentista', chiedi(app, 'segnami di chiamare il dentista')['testo'])
        self.assertFalse(app.db.kv_get('promemoria_coda'))
        chiedi(app, 'sì')
        self.assertIn('dentista', app.db.kv_get('promemoria_coda') or '')

    def test_se_il_modello_tace_vale_la_chat_di_sempre(self):
        acceso = chiedi(app_con(Copione()), 'bollette da pagare')['testo']
        self.assertEqual(acceso, chiedi(app_con(Copione(), False), 'bollette da pagare')['testo'])


if __name__ == '__main__':
    unittest.main()
