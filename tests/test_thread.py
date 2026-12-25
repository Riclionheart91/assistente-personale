"""Chat a thread (punto 1): chat laterali, conferme separate per chat, ordine, lavori come thread, profili separati."""
import json
import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
sys.path.insert(0, os.path.dirname(__file__))
import thread as TH  # noqa: E402
import api_chat as AC  # noqa: E402
import test_uscita as TU  # noqa: E402


class _Chat(AC.ChatMixin):
    """Motore finto: «manda» lascia una conferma in sospeso, «si» la consuma. Il resto risponde con eco."""
    def __init__(self, kv=None, pausa=0.0):
        self.db = TU._DB(kv or TU.KV())
        self.pausa = pausa
        self.visti = []

    def _chat_core(self, args):
        t = args['text']
        time.sleep(self.pausa if t.startswith('lento') else 0)
        pend = json.loads(self.db.kv_get('chat_pending') or '{}') or {}
        self.visti.append(t)
        if t == 'manda':
            self.db.kv_set('chat_pending', json.dumps({'tipo': 'invia', 'bozza': 'b1'}))
            return self._ok_testo('Invio la mail? (sì/no)')
        if t == 'si':
            if pend.get('tipo') == 'invia':
                self.db.kv_set('chat_pending', '')
                return self._ok_testo('Mail inviata.')
            return self._ok_testo('Non c\'e\' niente da confermare.')
        ctx = json.loads(self.db.kv_get('chat_ctx') or '{}')
        ctx['ultimo'] = t
        self.db.kv_set('chat_ctx', json.dumps(ctx))
        return self._ok_testo('eco ' + t)


class Store(unittest.TestCase):
    def test_crea_rinomina_elimina(self):
        kv = TU.KV()
        th = TH.Thread(kv.get, kv.set)
        t = th.crea('Vacanze')
        self.assertEqual([x['titolo'] for x in th.elenco()], ['Chat principale', 'Vacanze'])
        th.rinomina(t['id'], 'Ferie')
        self.assertEqual(th.elenco()[1]['titolo'], 'Ferie')
        with self.assertRaises(ValueError):
            th.rinomina(TH.PRINCIPALE, 'x')
        with self.assertRaises(ValueError):
            th.elimina(TH.PRINCIPALE)
        th.aggiungi(t['id'], 'utente', 'ciao')
        th.elimina(t['id'])
        self.assertFalse(th.esiste(t['id']))
        self.assertEqual(th.messaggi(t['id']), [])

    def test_limite_di_chat_laterali(self):
        kv = TU.KV()
        th = TH.Thread(kv.get, kv.set)
        for _ in range(TH.MAX_THREAD):
            th.crea()
        with self.assertRaises(ValueError):
            th.crea()


class Chat(unittest.TestCase):
    def test_archivia_e_riporta_senza_perdere_messaggi(self):
        c = _Chat()
        lat = c.thread_crea({'titolo': 'Vacanze'})['data']['id']
        c._thread().aggiungi(lat, 'utente', 'ciao')
        self.assertTrue(c.thread_archivia({'id': lat})['ok'])
        voce = [t for t in c._thread().elenco() if t['id'] == lat][0]
        self.assertTrue(voce['archiviata'])
        self.assertEqual(len(c._thread().messaggi(lat)), 1)
        self.assertTrue(c.thread_archivia({'id': lat, 'archiviata': False})['ok'])
        self.assertFalse([t for t in c._thread().elenco() if t['id'] == lat][0]['archiviata'])
        self.assertFalse(c.thread_archivia({'id': 'main'})['ok'])

    def test_la_conferma_resta_nella_sua_chat(self):
        c = _Chat()
        lat = c.thread_crea({'titolo': 'Posta'})['data']['id']
        self.assertEqual(c.chat({'text': 'manda', 'thread': lat})['data']['testo'], 'Invio la mail? (sì/no)')
        # nella chat principale quel «si» non conferma niente
        self.assertIn('niente da confermare', c.chat({'text': 'si'})['data']['testo'])
        self.assertEqual(c.chat({'text': 'si', 'thread': lat})['data']['testo'], 'Mail inviata.')
        self.assertEqual(c.chat({'text': 'si', 'thread': lat})['data']['testo'], "Non c'e' niente da confermare.")

    def test_la_principale_non_si_sporca_con_il_sospeso_di_una_laterale(self):
        c = _Chat()
        lat = c.thread_crea({})['data']['id']
        c.chat({'text': 'manda', 'thread': lat})
        self.assertEqual(c.db.kv_get('chat_pending'), '')

    def test_contesto_condiviso_tra_le_chat(self):
        c = _Chat()
        lat = c.thread_crea({})['data']['id']
        c.chat({'text': 'bollette', 'thread': lat})
        self.assertEqual(json.loads(c.db.kv_get('chat_ctx'))['ultimo'], 'bollette')

    def test_messaggi_salvati_per_chat_e_risposta_con_thread_e_seq(self):
        c = _Chat()
        lat = c.thread_crea({})['data']['id']
        r = c.chat({'text': 'ciao', 'thread': lat, 'seq': 7})
        self.assertEqual((r['data']['thread'], r['data']['seq']), (lat, 7))
        c.chat({'text': 'altro'})
        m = c.thread_messaggi({'id': lat})['data']['messaggi']
        self.assertEqual([x['ruolo'] for x in m], ['utente', 'lio'])
        self.assertEqual(len(c.thread_messaggi({'id': 'main'})['data']['messaggi']), 2)

    def test_chat_inesistente(self):
        c = _Chat()
        self.assertFalse(c.chat({'text': 'ciao', 'thread': 'tboh'})['ok'])
        self.assertFalse(c.thread_messaggi({'id': 'tboh'})['ok'])

    def test_messaggi_in_fila_da_thread_diversi_restano_in_ordine_e_non_si_mescolano(self):
        c = _Chat(pausa=0.05)
        lat = c.thread_crea({})['data']['id']
        risp = {}

        def invia(nome, args):
            risp[nome] = c.chat(args)
        a = threading.Thread(target=invia, args=('a', {'text': 'lento uno', 'thread': lat}))
        a.start()
        time.sleep(0.01)
        b = threading.Thread(target=invia, args=('b', {'text': 'due'}))
        b.start()
        a.join(); b.join()
        self.assertEqual(c.visti, ['lento uno', 'due'])            # una alla volta, nell'ordine di arrivo
        self.assertEqual(risp['a']['data']['testo'], 'eco lento uno')
        self.assertEqual(risp['b']['data']['testo'], 'eco due')

    def test_elimina_chiede_conferma_e_pulisce_il_sospeso(self):
        c = _Chat()
        lat = c.thread_crea({})['data']['id']
        c.chat({'text': 'manda', 'thread': lat})
        self.assertFalse(c.thread_elimina({'id': lat})['ok'])
        self.assertTrue(c.thread_elimina({'id': lat, 'conferma': True})['ok'])
        self.assertEqual(c.db.kv_get('chat_pending@' + lat), '')
        self.assertFalse(c.thread_elimina({'id': 'main', 'conferma': True})['ok'])

    def test_profili_separati(self):
        a, b = _Chat(), _Chat()
        a.thread_crea({'titolo': 'Solo mia'})
        self.assertEqual([t['titolo'] for t in b.thread_elenco({})['data']['chat']], ['Chat principale'])


class Lavori(unittest.TestCase):
    def test_i_lavori_dell_assistente_compaiono_come_thread_con_stato(self):
        class App(AC.ChatMixin, TU._App):
            def __init__(self):
                TU._App.__init__(self)
        a = App()
        j1 = a._ag_lavori().crea('ricerca', 'Contratto luce', {})
        j2 = a._ag_lavori().crea('compito', 'Bozza lettera', {})
        a._ag_lavori().aggiorna(j1['id'], stato='in_corso', progresso=40, passo_corrente='Leggo la posta')
        a._ag_lavori().aggiorna(j2['id'], stato='serve_te')
        lav = {x['titolo']: x for x in a.thread_elenco({})['data']['lavori']}
        self.assertEqual((lav['Contratto luce']['stato'], lav['Contratto luce']['progresso']), ('in_corso', 40))
        self.assertEqual(lav['Bozza lettera']['stato'], 'serve_te')

    def test_i_comandi_thread_non_li_vede_l_ia(self):
        import api_orchestratore as AO
        from moduli import Registro
        r = Registro()
        r.aggiungi(AC.modulo_thread(_Chat()))
        self.assertEqual(AO.registro_filtrato(r).strumenti(), [])


if __name__ == '__main__':
    unittest.main()
