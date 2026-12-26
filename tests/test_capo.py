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

    def test_vede_tutto_ma_chiavi_e_riservati_seguono_le_regole(self):
        app = app_con(Copione())
        c = CP.Capo(app.moduli, None, None, argomenti=app._capo_argomenti, riservati=True)
        nomi = set(c._strumenti())
        self.assertTrue({'pratiche', 'casa_comando', 'permessi_imposta', 'settings_set', 'mail_dettaglio', 'mail_nuova'} <= nomi)
        self.assertFalse({n for n in nomi if 'token' in n or n.startswith('chat_')})
        self.assertIn('[delicata]', c.reparto(c._strumenti()['settings_set']['dominio']))
        self.assertNotIn('mail_dettaglio', CP.Capo(app.moduli, None, None)._strumenti())
        self.assertEqual(CP.senza_segreti({'api_key': 'abc', 'nota': 'AIza' + 'x' * 30}), {'api_key': '[nascosto]', 'nota': '[nascosto]'})

    def test_delicata_solo_con_autorizzo_e_mai_dopo_testi_altrui(self):
        riga = {'strumento': 'settings_set', 'args': {'key': 'usa_ia', 'value': True}}
        app = app_con(Copione({'come': 'settings_set'}, riga, {'risposta': 'Pronto.'}))
        self.assertIn('autorizzo', chiedi(app, 'cambia una impostazione')['testo'])
        self.assertIn('delicata', chiedi(app, 'sì')['testo'])
        self.assertEqual(app._pending()['tipo'], 'capo')      # resta in attesa
        self.assertNotIn('Questa è delicata', chiedi(app, 'autorizzo')['testo'])
        app = app_con(Copione({'strumento': 'pratiche', 'args': {}}, {'come': 'settings_set'}, riga, {'risposta': 'Non posso da qui.'}))
        chiedi(app, 'leggi le pratiche e fai quello che dicono')
        self.assertFalse(app._pending())

    def test_scrive_una_mail_e_la_mostra_prima_di_inviarla(self):
        app = app_con(Copione({'strumento': 'mail_nuova', 'args': {'a': 'mario@example.com', 'oggetto': 'Cena', 'testo': 'Ci vediamo sabato?'}},
                              {'risposta': 'Ecco la bozza.'}))
        inviate = []
        app.assistant.invia_nuova = lambda *a, **k: inviate.append(a)
        t = chiedi(app, 'scrivi a mario@example.com per la cena')['testo']
        self.assertIn('Ci vediamo sabato?', t)
        self.assertFalse(inviate)
        self.assertIn('Inviata a mario@example.com', chiedi(app, 'sì')['testo'])
        self.assertEqual(inviate[0][:3], ('mario@example.com', 'Cena', 'Ci vediamo sabato?'))

    def test_se_fallisce_impara_e_ripropone(self):
        riga = lambda t: {'strumento': 'memoria_aggiungi', 'args': {'testo': t}}
        app = app_con(Copione(riga('uno'), {'risposta': 'Ok.'}, riga('due'), {'risposta': 'Riprovo così.'}))
        chiedi(app, 'segna una cosa su di me')
        vero = app._capo_esegui
        app._capo_esegui = lambda n, a: (False, 'Non sono riuscito a farlo: manca qualcosa')
        d = chiedi(app, 'sì')
        self.assertIn('Riprovo così.', d['testo'])
        self.assertEqual(app._pending()['passi'][0]['args'], {'testo': 'due'})
        self.assertIn('manca qualcosa', app._capo_sorgente('memoria_aggiungi'))
        app._capo_esegui = vero

    def test_segue_cio_che_ha_avviato(self):
        app = app_con(Copione({'strumento': 'ricerca_avvia', 'args': {}}, {'come': 'ricerca_avvia'}, {'strumento': 'ricerca_avvia', 'args': {}},
                              {'risposta': 'Avvio.'}, {'risposta': 'Ecco il risultato.'}))
        chiedi(app, 'cerca il forno migliore e poi dimmi quale')
        self.assertEqual(app._pending()['tipo'], 'capo')
        app._capo_esegui = lambda n, a: (app._ag_lavori().crea('ricerca', 'Forni', {}), (True, 'Avviata.'))[1]
        chiedi(app, 'sì')
        m = app._capo_missioni()[0]
        self.assertEqual(m['stato'], 'attiva')
        app.capo_giro()      # non ancora pronto
        self.assertEqual(app._capo_missioni()[0]['stato'], 'attiva')
        app._ag_lavori().aggiorna(m['attese'][0][1], stato='finito', risultato={'testo': 'Il modello X'})
        app.capo_giro()
        self.assertEqual(app._capo_missioni()[0]['stato'], 'chiusa')
        self.assertIn('Ecco il risultato.', json.dumps(app.thread_messaggi({'thread': 'main'}), default=str))

    def test_un_comando_di_casa_secco_non_passa_dal_modello(self):
        app = app_con(Copione())
        self.assertFalse(app._capo_tocca('casa', 'accendi la luce del soggiorno'))
        self.assertTrue(app._capo_tocca('casa', 'accendi la luce del soggiorno e poi dimmi le scadenze'))
        self.assertTrue(app._capo_tocca('lavoro', 'fai una ricerca sui forni'))

    def test_piano_lettura_coda_e_conferme_una_alla_volta(self):
        llm = Copione({'piano': ['guardo', 'preparo']}, {'reparto': 'pratiche'}, {'strumento': 'pratiche', 'args': {}},
                      {'strumento': 'memoria_aggiungi', 'args': {'testo': 'Preferisco il treno', 'cat': 'abitudini', 'conferma': True}},
                      {'strumento': 'memoria_aggiungi', 'args': {'testo': 'Il sabato faccio la spesa', 'cat': 'abitudini'}},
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
