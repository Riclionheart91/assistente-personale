"""Iniziativa e routine: frasi ricorrenti, interruttore spento di default, tetto, silenzio, doppioni, niente azioni automatiche."""
import os
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'dev'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import eval_ia as ev  # noqa: E402
import push  # noqa: E402
import routine as RT  # noqa: E402

MA = ev.carica_mail_assistant()
LUN = datetime(2026, 12, 28, 8, 0, 30)      # lunedi'


def nuova_app(attiva=True):
    a = ev.nuova_assistente(None)
    app = MA.MailAssistant()
    app.assistant, app.db, app.args = a, a.db, {}
    app.log = lambda *x, **k: None
    app.servizi = []
    app.call_service = lambda s, **k: app.servizi.append((s, k))
    if attiva:
        app._battito().imposta(attiva=True)
    return app


def chiedi(app, testo):
    return app.chat({'text': testo})['data']['testo']


def messaggi(app):
    return [m['testo'] for m in app._thread().messaggi('main')]


class Frasi(unittest.TestCase):
    def test_cadenze(self):
        casi = {
            'ogni lunedì alle 8 fammi il punto': ([0], None, '08:00', 'punto'),
            'Ricordami ogni martedì e venerdì alle 20:30 di buttare il vetro': ([1, 4], None, '20:30', 'promemoria'),
            'tutti i giorni alle 7 e mezza dimmi gli appuntamenti': (list(range(7)), None, '07:30', 'agenda'),
            'ogni sera controlla le bollette': (list(range(7)), None, '19:00', 'bollette'),
            'nei giorni feriali alle 9 riassumi le spese': ([0, 1, 2, 3, 4], None, '09:00', 'spese'),
            'il 5 di ogni mese paga l\'affitto': (None, 5, '09:00', 'proposta'),
            'ogni venerdì alle otto di sera manda la mail a Marco': ([4], None, '20:00', 'proposta'),
        }
        for frase, (giorni, mese, ora, tipo) in casi.items():
            d = RT.riconosci(frase)
            self.assertEqual((d['giorni'], d['mese_giorno'], d['ora'], d['tipo']), (giorni, mese, ora, tipo), frase)
        self.assertEqual(RT.riconosci('ogni lunedì alle 8 fammi il punto')['azione'], 'fammi il punto')
        self.assertEqual(RT.riconosci('ricordami ogni giovedì di chiamare la mamma')['azione'], 'chiamare la mamma')

    def test_non_e_una_routine(self):
        for t in ('quanto spendo ogni mese?', 'ricorda che ogni lunedì passa il camion', 'avvisami quando risponde Marco',
                  'che appuntamenti ho lunedì', 'pago 10 euro ogni mese', 'ricordami domani alle 8 di chiamare'):
            self.assertIsNone(RT.riconosci(t), t)

    def test_cadenza_non_gestita(self):
        for t in ('ogni due ore dimmi le spese', 'ricordami ogni 15 giorni il filtro', 'ogni mese fammi il punto'):
            with self.assertRaises(RT.ErroreRoutine):
                RT.riconosci(t)

    def test_quando_scatta(self):
        r = {'giorni': [0], 'mese_giorno': None, 'ora': '08:00'}
        self.assertEqual(RT.ultima_occorrenza(r, LUN), datetime(2026, 12, 28, 8, 0))
        self.assertEqual(RT.prossima_occorrenza(r, LUN), datetime(2027, 1, 4, 8, 0))
        r31 = {'giorni': None, 'mese_giorno': 31, 'ora': '10:00'}
        self.assertEqual(RT.prossima_occorrenza(r31, datetime(2027, 2, 1)), datetime(2027, 2, 28, 10, 0))


class Chat(unittest.TestCase):
    def test_spento_di_default(self):
        app = nuova_app(attiva=False)
        self.assertFalse(app.battito_attivo())
        self.assertIsNone(app._chat_routine('ogni lunedì alle 8 fammi il punto'))
        self.assertFalse(app.routine_crea({'frase': 'ogni lunedì alle 8 fammi il punto', 'conferma': True})['ok'])
        app.routine_giro(now=LUN)
        self.assertEqual(messaggi(app), [])

    def test_crea_con_conferma_elenca_pausa_elimina(self):
        app = nuova_app()
        self.assertIn('Rispondi sì', chiedi(app, 'ogni lunedì alle 8 fammi il punto'))
        self.assertEqual(app._routine().elenco(), [])
        self.assertIn('Fatto', chiedi(app, 'sì'))
        self.assertIn('fammi il punto', chiedi(app, 'le mie routine'))
        self.assertIn('In pausa', chiedi(app, 'metti in pausa la routine 1'))
        self.assertEqual(app._routine().elenco()[0]['stato'], 'pausa')
        chiedi(app, 'riprendi la routine del lunedì')
        self.assertIn('Rispondi sì', chiedi(app, 'elimina la routine 1'))
        self.assertEqual(len(app._routine().elenco()), 1)
        chiedi(app, 'sì')
        self.assertEqual(app._routine().elenco(), [])

    def test_meno_e_piu_spesso(self):
        app = nuova_app()
        chiedi(app, 'avvisami meno spesso')
        self.assertEqual(app._battito().prefs()['tetto'], 3)
        chiedi(app, 'più spesso')
        self.assertEqual(app._battito().prefs()['tetto'], 5)

    def test_comandi_chiedono_conferma(self):
        app = nuova_app(attiva=False)
        self.assertFalse(app.iniziativa_imposta({'attiva': True})['ok'])
        self.assertFalse(app.battito_attivo())
        self.assertTrue(app.iniziativa_imposta({'attiva': True, 'conferma': True})['ok'])
        self.assertFalse(app.routine_elimina({'id': 'x'})['ok'])
        self.assertTrue(app.moduli.ha('routine_crea'))


class Giro(unittest.TestCase):
    def crea(self, app, frase, prima=LUN - timedelta(days=1)):
        return app._routine().crea(RT.riconosci(frase), prima)

    def test_una_volta_sola_e_niente_arretrati(self):
        app = nuova_app()
        self.crea(app, 'ogni lunedì alle 8 fammi il punto')
        app.routine_giro(now=LUN)
        app.routine_giro(now=LUN + timedelta(minutes=1))
        self.assertEqual(len(messaggi(app)), 1)
        self.assertIn('Il punto', messaggi(app)[0])
        app.routine_giro(now=LUN + timedelta(days=7, hours=5))      # Lio era spento: troppo tardi, si salta
        self.assertEqual(len(messaggi(app)), 1)

    def test_scrittura_solo_proposta(self):
        app = nuova_app()
        app.assistant.handle_action = lambda *a, **k: self.fail('nessuna azione')
        self.crea(app, 'ogni lunedì alle 8 manda la mail a Marco')
        app.routine_giro(now=LUN)
        self.assertIn('Non faccio niente da solo', messaggi(app)[0])
        self.assertEqual(app._pending(), {})
        self.assertTrue(all(s.startswith('notify/') for s, _ in app.servizi))

    def test_il_rapporto_non_tocca_la_conversazione(self):
        app = nuova_app()
        app.db.kv_set('chat_pending', '{"tipo": "memoria", "testo": "x"}')
        self.crea(app, 'ogni lunedì alle 8 fammi il punto')
        app.routine_giro(now=LUN)
        self.assertEqual(app._pending()['tipo'], 'memoria')


class Battito(unittest.TestCase):
    def manda(self, app, n, ora=LUN, **kw):
        kw.setdefault('categoria', 'proposte')
        kw.setdefault('tag', 'osv-%d' % n)
        return app.notify('Titolo %d' % n, 'testo %d' % n, now=ora, **kw)

    def test_tetto_e_doppioni(self):
        app = nuova_app()
        app.assistant.settings = dict(app.assistant.settings)
        for k in ('briefing', 'riepilogo_sera'):
            app.db.kv_set('setting:' + k, '0')
        for i in range(9):
            self.assertTrue(self.manda(app, i))
        self.assertEqual(len(app.servizi), 5)
        self.assertEqual(len(app._battito().lista(LUN)), 4)
        self.manda(app, 0)
        self.assertEqual(len(app.servizi), 5)

    def test_posto_tenuto_per_i_riepiloghi_e_allegato_in_chat(self):
        app = nuova_app()
        for i in range(6):
            self.manda(app, i)
        self.assertEqual(len(app.servizi), 3)
        self.assertTrue(app.notify('Per domani', 'x', tag='sera', now=LUN.replace(hour=21), categoria='scadenze'))
        self.assertEqual(len(app.servizi), 4)
        self.assertIn('Titolo 5', messaggi(app)[-1])
        self.assertEqual(app._battito().lista(LUN), [])

    def test_silenzio_e_urgenti(self):
        app = nuova_app()
        notte = LUN.replace(hour=23)
        self.assertTrue(self.manda(app, 1, ora=notte))
        self.assertEqual(app.servizi, [])
        self.assertEqual(len(app._battito().lista(notte)), 1)
        app.notify('Timer', 'scaduto', tag='timer_1', now=notte, urgente=True)
        self.assertEqual(len(app.servizi), 1)

    def test_bottoni_rimandati_non_risultano_mostrati(self):
        app = nuova_app()
        r = app.notify('Bozza', 't', [{'action': 'SEND_1', 'title': 'Invia'}], tag='draft_1', now=LUN.replace(hour=23))
        self.assertFalse(r)

    def test_categoria_spenta_resta_spenta(self):
        app = nuova_app()
        push.imposta_prefs(app.db, {'categorie': {'proposte': False}})
        self.assertFalse(self.manda(app, 1))
        self.assertEqual(app.servizi, [])
        self.assertEqual(app._battito().lista(LUN), [])

    def test_giro_push_con_doppioni_e_peso(self):
        app = nuova_app()
        for i, g in enumerate((LUN.date(), LUN.date() + timedelta(days=2))):
            app.db.q("INSERT INTO bollette(fornitore,tipo,scadenza,stato) VALUES(?,?,?, 'da_pagare')", ('F%d' % i, 'luce', g.isoformat()))
        app._battito().imposta(frequenza='meno')
        app._battito().imposta(frequenza='meno')
        app.battito_push_giro(LUN)
        app.battito_push_giro(LUN + timedelta(minutes=10))
        self.assertEqual(len(app.servizi), 1)

    def test_spento_le_notifiche_restano_come_prima(self):
        app = nuova_app(attiva=False)
        for i in range(7):
            self.manda(app, i)
        self.assertEqual(len(app.servizi), 7)


if __name__ == '__main__':
    unittest.main()
