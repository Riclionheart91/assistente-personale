"""Lavori dalla chat (interruttore `lavori_chat`): avvio, schede di approvazione, risultato nella stessa conversazione."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'dev'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import eval_ia as ev  # noqa: E402
import chat_lavori as CL  # noqa: E402

MA = ev.carica_mail_assistant()


class LLM:
    providers = [1]

    def __init__(self, *risposte):
        self.risposte, self.sistemi = list(risposte), []

    def generate(self, system, prompt, want_json=False, purpose='analisi'):
        self.sistemi.append(system)
        return json.dumps(self.risposte.pop(0)) if self.risposte else None


def nuova(llm=None, acceso=True, controllore=False):
    a = ev.nuova_assistente(llm or LLM())
    if acceso:
        a.db.kv_set('setting:lavori_chat', '1')
    app = MA.MailAssistant()
    app.assistant, app.db = a, a.db
    app.avvisi = []
    app.data_dir = tempfile.mkdtemp()
    app._ctl().imposta(controllore)
    app.notify = lambda *x, **k: app.avvisi.append(x) or True
    app._ag_sveglia = lambda: None      # il lavoratore si lancia a mano
    return app


def lavora(app):
    app._ag_ciclo(True)
    app._ag_ciclo(False)


def chiedi(app, testo, **extra):
    r = app.chat(dict(extra, text=testo))
    assert r['ok'], r
    return r['data']['testo']


def stato(app, thread='main'):
    return app.lavori_chat_stato({'thread': thread})['data']


class Riconosci(unittest.TestCase):
    def test_richieste_esplicite(self):
        for frase, tipo in (('fai una ricerca sulle offerte luce', 'ricerca'), ('Cercami il miglior contratto luce', 'ricerca'),
                            ('analizza le mie spese degli ultimi 3 mesi', 'analisi'), ('compito: prepara il riepilogo del condominio', 'compito'),
                            ('tieni d\'occhio https://esempio.it/p e avvisami quando compare saldi', 'osservatore')):
            self.assertEqual((CL.riconosci(frase) or (None,))[0], tipo, frase)

    def test_frasi_normali_restano_alla_chat(self):
        for frase in ('cerca nella posta fattura', 'quanto ho speso', 'bollette da pagare', 'analizza il contratto',
                      'avvisami quando risponde Marco', 'trova le chiavi', 'non fare una ricerca su di me', 'tieni d\'occhio Marco'):
            self.assertIsNone(CL.riconosci(frase), frase)

    def test_osservatore_dalla_frase(self):
        a = CL.args_osservatore('tieni d\'occhio https://www.esempio.it/p e avvisami quando compare saldi.')
        self.assertEqual((a['tipo'], a['url'], a['parola']), ('parola', 'https://www.esempio.it/p', 'saldi'))


class Lavori(unittest.TestCase):
    def test_spento_di_default(self):
        app = nuova(acceso=False)
        chiedi(app, 'fai una ricerca sulle offerte luce')
        self.assertEqual(app._ag_lavori().elenco(), [])
        self.assertEqual(stato(app), {'attivo': False, 'schede': [], 'consegne': [], 'uscite': [], 'in_corso': 0})
        self.assertFalse(app.lavori_chat_rispondi({'id': 'x', 'risposta': 'approva', 'conferma': True})['ok'])

    def test_il_risultato_torna_nella_stessa_chat_una_volta_sola(self):
        app = nuova()
        tid = app.thread_crea({'titolo': 'Luce'})['data']['id']
        self.assertIn('Avvio la ricerca', chiedi(app, 'fai una ricerca sulle offerte luce', thread=tid))
        self.assertEqual(stato(app, tid)['in_corso'], 1)
        lavora(app)
        uscite = stato(app, tid)['uscite']      # il controllo di uscita aspetta il tuo ok: la scheda e' nella chat
        self.assertEqual(len(uscite), 1)
        app.uscita_rispondi({'id': uscite[0]['id'], 'modo': 'una_volta'})
        lavora(app)
        lavora(app)
        msg = app._thread().messaggi(tid)
        self.assertEqual([m['ruolo'] for m in msg], ['utente', 'lio', 'lio'])
        self.assertIn('Ho finito', msg[-1]['testo'])
        d = stato(app, tid)
        self.assertEqual(len(d['consegne']), 1)
        self.assertEqual(d['consegne'][0]['richiesta'], 'fai una ricerca sulle offerte luce')
        self.assertEqual(stato(app)['consegne'], [])
        self.assertEqual(len([a for a in app.avvisi if a[0] == 'Assistente']), 1)

    def test_annullato_in_coda_viene_riconciliato(self):
        app = nuova()
        chiedi(app, 'fai una ricerca sulle offerte luce')
        jid = app._ag_lavori().elenco()[0]['id']
        app._ag_annulla('ricerca')({'id': jid})
        self.assertIn('Ho fermato', stato(app)['consegne'][0]['testo'])

    def test_proposta_dal_modello_non_parte_senza_si(self):
        app = nuova(LLM({'azione': 'avvia_lavoro', 'tipo': 'ricerca', 'testo': 'testo scritto dal modello'}))
        frase = 'mi serve capire bene quale fornitore di gas conviene'
        chiedi(app, frase)
        self.assertEqual(app._ag_lavori().elenco(), [])
        s = stato(app)['schede'][0]
        self.assertEqual((s['contenuto'], s['tipo']), (frase, 'lavoro'))
        self.assertFalse(app.lavori_chat_rispondi({'id': s['id'], 'risposta': 'approva'})['ok'])
        self.assertTrue(app.lavori_chat_rispondi({'id': s['id'], 'risposta': 'modifica', 'testo': 'offerte gas', 'conferma': True})['ok'])
        self.assertEqual(app._ag_lavori().elenco(), [])
        self.assertTrue(app.lavori_chat_rispondi({'id': s['id'], 'risposta': 'approva', 'conferma': True})['ok'])
        self.assertEqual(app._ag_lavori().elenco()[0]['input']['domanda'], 'offerte gas')
        self.assertFalse(app.lavori_chat_rispondi({'id': s['id'], 'risposta': 'approva', 'conferma': True})['ok'])
        self.assertEqual(stato(app)['schede'], [])

    def test_no_non_avvia(self):
        app = nuova(LLM({'azione': 'avvia_lavoro', 'tipo': 'compito'}))
        chiedi(app, 'vorrei mettere ordine nelle carte della casa')
        s = stato(app)['schede'][0]
        app.lavori_chat_rispondi({'id': s['id'], 'risposta': 'no', 'conferma': True})
        self.assertEqual((stato(app)['schede'], app._ag_lavori().elenco()), ([], []))

    def test_se_il_controllore_chiede_conferma_serve_il_tocco(self):
        app = nuova(controllore=True)      # il secondo modello non risponde: il controllore chiede conferma
        self.assertIn('serve il tuo ok', chiedi(app, 'fai una ricerca sulle offerte luce'))
        self.assertEqual(app._ag_lavori().elenco(), [])
        s = stato(app)['schede'][0]
        self.assertTrue(app.lavori_chat_rispondi({'id': s['id'], 'risposta': 'approva', 'conferma': True})['ok'])
        self.assertEqual(len(app._ag_lavori().elenco()), 1)

    def test_il_modello_vede_lo_strumento_solo_se_acceso(self):
        for acceso in (True, False):
            llm = LLM({'azione': 'risposta', 'testo': 'Ciao.'})
            chiedi(nuova(llm, acceso), 'dimmi qualcosa di carino sulla giornata')
            self.assertEqual('AVVIA LAVORO' in llm.sistemi[0], acceso)

    def test_osservatore_solo_dopo_approvazione(self):
        app = nuova()
        chiedi(app, 'tieni d\'occhio https://esempio.it/p e avvisami quando compare saldi')
        self.assertEqual(app._osv().elenco(), [])
        s = stato(app)['schede'][0]
        self.assertEqual(s['verso'], 'esempio.it')
        self.assertIn('saldi', s['cosa'])
        # con i Permessi predefiniti («Internet» in sola lettura) non si crea, come dal pannello
        self.assertIn('Permessi', app.lavori_chat_rispondi({'id': s['id'], 'risposta': 'approva', 'conferma': True})['error'])
        self.assertEqual(app._osv().elenco(), [])
        app._perm().imposta('esterne', 'scrittura_conferma')
        self.assertTrue(app.lavori_chat_rispondi({'id': s['id'], 'risposta': 'approva', 'conferma': True})['ok'])
        self.assertEqual(len(app._osv().elenco()), 1)

    def test_proposte_del_compito_e_niente_casa_dalla_chat(self):
        app = nuova()
        chiedi(app, 'compito: chiudi le pratiche vecchie')
        jid = app._ag_lavori().elenco()[0]['id']
        P = app.proposte()
        a = P.crea('pratiche', 'chiudi', 'Chiudi la pratica X', 'compito', 'agente', 'incerto', {'comando': 'chiudi', 'args': {'id': 'p1'}})
        b = P.crea('casa', 'casa_comando', 'Apri il garage', 'compito', 'agente', 'incerto', {'comando': 'casa_comando', 'args': {'entita': 'cover.garage'}})
        app._ag_lavori().aggiorna(jid, proposte=[a, b])
        s = {x['id']: x for x in stato(app)['schede']}
        self.assertEqual((s[a]['solo_no'], s[a]['contenuto']), (False, 'id: p1'))
        self.assertTrue(s[b]['solo_no'])

    def test_un_compito_non_puo_proporre_di_approvare_schede(self):
        app = nuova()
        import api_orchestratore as AO
        self.assertFalse(AO.registro_filtrato(app.moduli).ha('lavori_chat_rispondi'))


if __name__ == '__main__':
    unittest.main()
