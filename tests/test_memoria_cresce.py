"""«Memoria che cresce» (interruttore `memoria_cresce`): proposte solo dalle tue frasi, salvate solo col tocco, fonte, idee e obiettivi."""
import json
import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'dev'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import eval_ia as ev  # noqa: E402
import memoria_cresce as MC  # noqa: E402

MA = ev.carica_mail_assistant()


class LLM:
    providers = [1]

    def __init__(self):
        self.sistemi = []

    def generate(self, system, prompt, want_json=False, purpose='analisi', **kw):
        self.sistemi.append(system)
        return json.dumps({'azione': 'risposta', 'testo': 'Per Roma prendi il treno.'}) if want_json else 'Per Roma prendi il treno.'


def app_con(llm=None, accesa=True):
    a = ev.nuova_assistente(llm or LLM())
    if accesa:
        a.db.kv_set('setting:memoria_cresce', 'true')
        if not a.setting('memoria_cresce'):
            a.db.kv_set('setting:memoria_cresce', '1')
    app = MA.MailAssistant()
    app.assistant, app.db = a, a.db
    return app


def chiedi(app, testo):
    return app.chat({'text': testo})['data']


class Estrazione(unittest.TestCase):
    def test_preferenze_abitudini_persone(self):
        for frase, cat in (('Preferisco il treno all\'aereo', 'abitudini'), ('Il sabato faccio la spesa', 'abitudini'),
                           ('Mio fratello si chiama Luca', 'persone'), ('Ah, d\'ora in poi parlami in modo breve.', 'regole')):
            self.assertEqual((MC.estrai(frase) or (None, None))[1], cat, frase)

    def test_cose_da_non_proporre(self):
        for frase in ('Preferisco il treno?', 'Che tempo fa domani', 'Oggi preferisco restare a casa', 'Mi piace questa idea',
                      'Sono allergico alle noci', 'Non mi piace la mia terapia', 'Di solito voto quel partito',
                      'Preferisco tenere la password abc123 nel cassetto e il codice fiscale', 'Il mio stipendio arriva ogni mese',
                      'Ricordami di chiamare Marco'):
            self.assertIsNone(MC.estrai(frase), frase)


class Chat(unittest.TestCase):
    def test_spento_di_default_non_cambia_niente(self):
        app = app_con(accesa=False)
        self.assertFalse(app.assistant.setting('memoria_cresce'))
        d = chiedi(app, 'Preferisco il treno all\'aereo')
        self.assertNotIn('memoria_proposta', d)
        self.assertEqual(app._m().proposte(), [])
        self.assertNotIn('Nel rispondere', chiedi(app, 'perché me lo dici?')['testo'])

    def test_propone_ma_salva_solo_col_tocco_e_domani_vale(self):
        llm = LLM()
        app = app_con(llm)
        d = chiedi(app, 'Preferisco il treno all\'aereo')
        p = d['memoria_proposta']
        self.assertEqual(app._m().voci(), [])                      # niente salvato senza tocco
        self.assertFalse(app.memoria_proposta_accetta({'id': p['id']})['ok'])
        self.assertTrue(app.memoria_proposta_accetta({'id': p['id'], 'conferma': True})['ok'])
        app.db.kv_set('chat_hist', '[]')                           # domani: la conversazione di ieri non c'e' piu'
        llm.sistemi = []
        d = chiedi(app, 'secondo te come mi conviene andare a Roma in treno o altro')
        self.assertTrue(any('Preferisco il treno' in s for s in llm.sistemi), d)
        self.assertTrue(d.get('perche'))
        self.assertIn('Preferisco il treno', chiedi(app, 'Perché me lo dici?')['testo'])
        self.assertTrue(app.memoria_dimentica({'id': app._m().voci()[0]['id'], 'conferma': True})['ok'])
        self.assertNotIn('Preferisco il treno', chiedi(app, 'Perché me lo dici?')['testo'])

    def test_il_no_vale_anche_dopo(self):
        app = app_con()
        p = chiedi(app, 'Preferisco i treni al mattino')['memoria_proposta']
        app.memoria_proposta_ignora({'id': p['id']})
        self.assertNotIn('memoria_proposta', chiedi(app, 'preferisco i treni al mattino.'))
        self.assertNotIn('treni', app.db.kv_get('mem_rifiutate'))

    def test_contatti_e_divieti_non_si_propongono(self):
        app = app_con()
        self.assertNotIn('memoria_proposta', chiedi(app, 'Mio fratello si chiama Luca e ha il numero 333 1234567'))
        app._m().escludi('Luca')
        self.assertNotIn('memoria_proposta', chiedi(app, 'Mio fratello si chiama Luca'))


class IdeeEObiettivi(unittest.TestCase):
    IDEE = [{'id': 'risparmio:gas', 'tipo': 'risparmio', 'titolo': 'Costa meno la gas?', 'motivo': 'Non confronto da un po\'.', 'utilita': 65},
            {'id': 'bolletta:1', 'tipo': 'bolletta', 'titolo': 'Bolletta gas', 'motivo': 'Scade tra 2 giorni.', 'utilita': 83}]

    def test_preferenza_toglie_idea_ma_mai_una_scadenza(self):
        voci = [{'id': 'a', 'testo': 'Non mi interessa risparmiare sul gas', 'creato': '2026-12-26', 'fonte': 'proposta'},
                {'id': 'b', 'testo': 'Non propormi idee sul gas', 'creato': '2026-12-26', 'fonte': 'tu'}]
        ids = [i['id'] for i in MC.guida_idee(self.IDEE, voci[1:], date(2026, 12, 26))]
        self.assertEqual(ids, ['bolletta:1'])
        self.assertTrue(all(i['perche'] for i in MC.guida_idee(self.IDEE, voci, date(2026, 12, 26))))

    def test_abitudine_diventa_idea_con_fonte_e_sparisce_se_dimenticata(self):
        app = app_con()
        app._idee_oggi = lambda: date(2026, 12, 25)                 # venerdi': domani e' sabato
        voce, _ = app._m().aggiungi('Il sabato faccio la spesa', 'abitudini')
        idee = app.idee_elenco({})['data']['idee']
        idea = next(i for i in idee if i['tipo'] == 'memoria')
        self.assertIn('Il sabato faccio la spesa', idea['perche'][0])
        dopo = app.idee_scarta({'id': idea['id'], 'tipo': 'memoria'})['data']['idee']
        self.assertFalse([i for i in dopo if i['tipo'] == 'memoria'])
        app.db.kv_set('idee_scartate', '{}')
        app._m().dimentica(voce['id'])
        self.assertFalse([i for i in app.idee_elenco({})['data']['idee'] if i['tipo'] == 'memoria'])

    def test_anteprima_obiettivo_cita_la_fonte(self):
        app = app_con()
        app._m().aggiungi('Per il bagno preferisco la doccia', 'abitudini')
        r = app.obiettivo_anteprima({'testo': 'seguiamo la ristrutturazione del bagno'})['data']['anteprima']
        self.assertIn('preferisco la doccia', r['testo'])


class FrasiLibere(unittest.TestCase):
    FRASE = "L'aereo mi mette agitazione, meglio il treno quando si può"

    def test_quando_chiedere_all_ia(self):
        self.assertTrue(MC.da_chiedere(self.FRASE))
        for f in ('Che ore sono?', 'Accendi la luce del mio studio', 'Sono allergico alle noci da sempre', 'Oggi mi sento stanco morto'):
            self.assertEqual(MC.da_chiedere(f), '', f)

    def test_la_risposta_passa_i_filtri(self):
        ok = json.dumps({'ricorda': 'preferisco il treno all\'aereo', 'categoria': 'abitudini'})
        self.assertEqual(MC.dalla_ia(ok, self.FRASE)[1], 'abitudini')
        for t, c in (('mi piacciono i gatti', 'abitudini'), ('preferisco il treno', 'altro'), ('', 'abitudini')):
            self.assertIsNone(MC.dalla_ia(json.dumps({'ricorda': t, 'categoria': c}), self.FRASE), t)
        self.assertIsNone(MC.dalla_ia('non è json', self.FRASE))

    def test_in_chat_propone_senza_salvare(self):
        class Capisce(LLM):
            def generate(self, system, prompt, want_json=False, purpose='analisi', **kw):
                if system.startswith('Leggi UNA frase'):
                    return json.dumps({'ricorda': 'Preferisco il treno all\'aereo', 'categoria': 'abitudini'})
                return super().generate(system, prompt, want_json, purpose, **kw)
        app = app_con(Capisce())
        d = chiedi(app, self.FRASE)
        self.assertEqual(d['memoria_proposta']['testo'], 'Preferisco il treno all\'aereo')
        self.assertEqual(app.assistant._mem().voci(), [])


if __name__ == '__main__':
    unittest.main()
