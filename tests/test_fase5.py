"""Fase 5: frasi di avanzamento in chiamata, percorso nel browser che si ferma prima di accesso/pagamento, proposte MCP.
Con l'app completa (l'ordine delle classi conta), senza rete. Tutti gli interruttori partono spenti."""
import json
import os
import sys
import tempfile
import unittest

QUI = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(QUI, '..', 'dev'))
sys.path.insert(0, os.path.join(QUI, '..', 'appdaemon', 'apps', 'mail_assistant'))
sys.path.insert(0, QUI)
import eval_ia as ev  # noqa: E402
import agente as AG  # noqa: E402
import api_agente  # noqa: E402
import browser as BR  # noqa: E402
import browser_sicurezza as BS  # noqa: E402
import flusso as FL  # noqa: E402
import proposte_mcp as PM  # noqa: E402
import test_browser as TB  # noqa: E402

MA = ev.carica_mail_assistant()


class LLM:
    providers = [1]

    def __init__(self, *risposte, spia=None):
        self.risposte, self.spia = list(risposte), spia

    def generate(self, system, prompt, want_json=False, purpose='analisi'):
        if self.spia:
            self.spia()
        return json.dumps(self.risposte.pop(0)) if self.risposte else None


def app_con(llm=None):
    a = ev.nuova_assistente(llm or LLM())
    app = MA.MailAssistant()
    app.assistant, app.db = a, a.db
    app.log = lambda *x, **k: None
    app.data_dir = tempfile.mkdtemp()
    app._agente_attivo = lambda: True
    return app


DUE_PASSI = ({'azione': 'comando', 'nome': 'decisioni'}, {'azione': 'risposta', 'testo': 'Niente da decidere.'})


class Avanzamento(unittest.TestCase):
    def chiedi(self, accendi, voce=True):
        visti = []
        app = app_con()
        app.assistant.llm = LLM(*DUE_PASSI, spia=lambda: visti.append(app.flusso_leggi()['data']['frasi']))
        if accendi:
            self.assertTrue(app.flusso_imposta({'attivo': True})['data']['attivo'])
        args = {'text': 'fammi il punto su pagamenti e obiettivi'}
        if voce:
            args['voce'] = True
        self.assertEqual(app.chat(args)['data']['testo'], 'Niente da decidere.')
        self.assertEqual(app.flusso_leggi()['data']['frasi'], [], 'finito il turno non resta niente')
        return visti

    def test_spento_di_default(self):
        self.assertFalse(app_con().flusso_stato()['data']['attivo'])
        self.assertEqual(self.chiedi(False), [[], []])

    def test_frase_fissa_mentre_cerca(self):
        visti = self.chiedi(True)
        self.assertEqual(visti[0], [])
        self.assertEqual([f['testo'] for f in visti[1]], [FL.GENERICA])

    def test_chat_scritta_niente_frasi(self):
        self.assertEqual(self.chiedi(True, voce=False), [[], []])

    def test_solo_frasi_fisse_e_poche(self):
        f = FL.Flusso()
        f.passo('cerca_posta')                       # senza turno: nulla
        self.assertEqual(f.leggi(), [])
        f.apri()
        for n in ('cerca_posta', 'cerca_posta', 'agenda', 'IBAN IT00 segreto', 'bollette'):
            f.passo(n)
        testi = [x['testo'] for x in f.leggi()]
        self.assertEqual(testi, ['Sto guardando la posta.', "Guardo l'agenda.", FL.GENERICA])


class Percorso(unittest.TestCase):
    URL = 'https://shop.example.com/'

    def app(self, percorsi=True, livello='scrittura_conferma', pagine=None):
        app = app_con()
        app.args = {'browser_url': 'http://worker:5060', 'browser_token': 'x' * 32}
        app._perm().imposta('browser', livello)
        app.db.kv_set('browser_config', json.dumps({'attivo': True, 'percorsi': percorsi}))
        w, be = TB.nuovo(pagine)
        app.__dict__['_br_core'] = BR.Browser(TB.Finto(w), lambda *a: 'ok', risolvi=TB.PUB)
        return app, w, be

    def esegui(self, app, inp):
        ctx = app._ag_ctx('j1', 'naviga')
        ctx.lavori = TB.Lavoro.Lav()
        ctx.llm = lambda *a, **k: None
        return AG.MOTORI['naviga'](ctx, inp)

    def test_l_app_completa_da_il_browser_ai_lavori(self):
        self.assertIsNot(MA.MailAssistant._ag_ctx, api_agente.AgenteMixin._ag_ctx)
        app, w, be = self.app()
        r = self.esegui(app, {'url': self.URL, 'domanda': ''})
        self.assertIn('Cuffie', r['testo'])
        self.assertEqual(be.cliccati, [])

    def test_cerca_e_si_ferma(self):
        app, w, be = self.app()
        r = self.esegui(app, {'url': self.URL, 'domanda': '', 'cerca': 'cuffie', 'conferma': True})
        self.assertEqual(be.cliccati, ['Cerca'])
        self.assertIn('Mi fermo qui', r['testo'])
        self.assertIn('https://shop.example.com/r', r['testo'])
        self.assertIsNone(w._s)

    def test_su_accesso_o_cassa_non_scrive_niente(self):
        for url, campi in (('https://shop.example.com/', [{'indice': 0, 'nome': 'q', 'tipo': 'search'}, {'indice': 1, 'nome': 'password', 'tipo': 'password'}]),
                           ('https://shop.example.com/checkout', [{'indice': 0, 'nome': 'q', 'tipo': 'search'}])):
            pagine = {url: dict(TB.PAGINE['https://shop.example.com/'], campi=campi)}
            app, w, be = self.app(pagine=pagine)
            r = self.esegui(app, {'url': url, 'domanda': '', 'cerca': 'cuffie', 'conferma': True})
            self.assertEqual((be.compilati, be.cliccati), ({}, []), url)
            self.assertIn('Mi fermo qui', r['testo'])

    def test_pulsanti_che_inviano_mai(self):
        for etichetta in ('Prenota e vai', 'Go to send', 'Iscriviti e cerca', 'Vai alla cassa'):
            pagine = {self.URL: dict(TB.PAGINE[self.URL], pulsanti=[{'indice': 0, 'etichetta': etichetta, 'tipo': 'button'}])}
            app, w, be = self.app(pagine=pagine)
            self.esegui(app, {'url': self.URL, 'domanda': '', 'cerca': 'cuffie', 'conferma': True})
            self.assertEqual(be.cliccati, [], etichetta)

    def test_spento_o_senza_permesso_o_senza_conferma(self):
        for kw in ({'percorsi': False}, {'livello': 'lettura_proposta'}):
            app, w, be = self.app(**kw)
            with self.assertRaises(AG.ErroreAgente):
                self.esegui(app, {'url': self.URL, 'domanda': '', 'cerca': 'cuffie', 'conferma': True})
            self.assertEqual(be.richieste, [])
            self.assertFalse(app.naviga_cerca_avvia({'url': self.URL, 'cerca': 'cuffie', 'conferma': True})['ok'])
        app, w, be = self.app()
        self.assertFalse(app.naviga_cerca_avvia({'url': self.URL, 'cerca': 'cuffie'})['ok'])
        with self.assertRaises(AG.ErroreAgente):
            AG.valida_input('naviga', {'url': self.URL, 'cerca': 'cuffie'})
        self.assertFalse(app_con()._br_cfg()['percorsi'])

    def test_naviga_avvia_ignora_la_ricerca(self):
        app, w, be = self.app()
        visti = []
        app._ag_avvia = lambda tipo, args: visti.append(args)
        app.naviga_avvia({'url': self.URL, 'cerca': 'cuffie', 'conferma': True})
        self.assertEqual(visti, [{'url': self.URL}])

    def test_revoca_del_permesso_vale_subito(self):
        app, w, be = self.app()
        app._perm().imposta('browser', 'nessuno')
        self.assertIsNone(app._ag_ctx('j1', 'naviga').browser)

    def test_la_newsletter_non_e_un_pagamento(self):
        self.assertFalse(BS.pagina_di_accesso_o_pagamento([{'nome': 'email', 'tipo': 'email'}], self.URL))
        self.assertTrue(BS.pagina_di_accesso_o_pagamento([{'nome': 'x', 'autocomplete': 'cc-number'}], self.URL))


class Proposte(unittest.TestCase):
    def chiedi(self, app, testo):
        return app.chat({'text': testo})['data']['testo']

    def app(self, accese=True):
        app = app_con(LLM(*[{'azione': 'risposta', 'testo': 'Non ho accesso.'}] * 4))
        if accese:
            self.assertTrue(app.mcp_proposte_imposta({'attivo': True})['ok'])
        return app

    def test_spente_di_default(self):
        app = self.app(accese=False)
        self.assertFalse(app.mcp_proposte_stato()['data']['attivo'])
        self.assertEqual(self.chiedi(app, 'cosa ho scritto su Notion ieri'), 'Non ho accesso.')

    def test_propone_una_volta_e_non_collega(self):
        app = self.app()
        r = self.chiedi(app, 'cosa ho scritto su Notion ieri')
        self.assertIn('server MCP', r)
        self.assertIn('Non collego niente da solo', r)
        self.assertEqual(app._mcp_reg().elenco(), [])
        self.assertNotIn('server MCP', self.chiedi(app, 'cerca ancora su Notion per favore'))

    def test_permesso_nessuno(self):
        app = self.app()
        app._perm().imposta('mcp', 'nessuno')
        self.assertNotIn('MCP', self.chiedi(app, 'cosa ho scritto su Notion ieri'))

    def test_regole(self):
        self.assertIsNone(PM.proponi('che tempo fa domani', []))
        self.assertIn('rete privata', PM.proponi('cerca le foto del mare in Immich', [])[1])
        server = {'id': 'note', 'nome': 'Note', 'stato': 'attivo', 'strumenti': {'leggi': {'abilitato': False}}}
        self.assertIn('non ha strumenti accesi', PM.proponi('guarda nelle note', [server])[1])
        server['strumenti']['leggi']['abilitato'] = True
        self.assertIsNone(PM.proponi('guarda nelle note', [server]))

    def test_non_interrompe_una_conferma(self):
        app = self.app()
        res = {'ok': True, 'data': {'testo': 'Lo creo?'}}
        app._mcp_accoda_proposta({'text': 'su Notion'}, res)
        self.assertEqual(res['data']['testo'], 'Lo creo?')


if __name__ == '__main__':
    unittest.main()
