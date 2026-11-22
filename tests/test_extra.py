"""Stile dalla posta inviata, bollette, confronto offerte e archivio. Senza rete."""
import os
import sys
import tempfile
import unittest
from datetime import date, datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import assistant_core as ac  # noqa: E402
import extra  # noqa: E402

NOW = datetime(2026, 11, 20, 10, 0)

BOLLETTA = """Gentile cliente, la tua bolletta luce e' disponibile.
Periodo di fatturazione dal 01/09/2026 al 31/10/2026
Consumo fatturato: 312 kWh
Totale da pagare: 87,40 euro
Scadenza: 12/12/2026
Numero cliente 1234567890123"""


class TestStile(unittest.TestCase):
    def test_pulisci_toglie_il_citato(self):
        t = 'Ciao Luca,\nva bene sabato.\nA presto\nRiccardo\n\nDa: Luca <l@x.it>\nInviato: ieri\nFammi sapere'
        self.assertEqual(extra.pulisci_inviata(t), 'Ciao Luca,\nva bene sabato.\nA presto\nRiccardo')
        self.assertEqual(extra.pulisci_inviata('Ok\n> citato\nGrazie'), 'Ok\nGrazie')

    def test_analisi(self):
        testi = ['Ciao Marco,\nti confermo che sabato ci sono, porto io le sedie.\nA presto\nRiccardo'] * 3 + \
                ['Ciao Anna,\ngrazie per la mail, ti rispondo domani con calma.\nA presto\nRiccardo'] * 3
        st = extra.analizza_stile(testi)
        self.assertEqual(st['n'], 6)
        self.assertEqual(st['saluti'][0], 'Ciao {nome},')
        self.assertIn('A presto', st['chiusure'])
        self.assertEqual(st['firma'], ['Riccardo'])
        self.assertTrue(st['informale'])
        d = extra.descrivi_stile(st)
        self.assertIn('Ciao {nome},', d)
        self.assertIsNone(extra.analizza_stile(testi[:2]))  # troppo poco per imparare


class TestBollette(unittest.TestCase):
    def test_estrazione(self):
        d = extra.estrai_bolletta('Bolletta luce ottobre', 'Enel Energia Servizio Clienti', 'noreply@enel.it', BOLLETTA)
        self.assertEqual((d['tipo'], d['importo'], d['scadenza']), ('luce', 87.4, '2026-12-12'))
        self.assertEqual((d['periodo_dal'], d['periodo_al'], d['consumo'], d['unita']), ('2026-09-01', '2026-10-31', 312.0, 'kwh'))
        self.assertEqual(d['fornitore'], 'Enel Energia')
        self.assertAlmostEqual(d['costo_unitario'], 0.2801, 3)

    def test_non_bolletta(self):
        self.assertFalse(extra.e_bolletta('Offerta luce: sconto del 20%', 'promo@x.it', 'scopri'))
        self.assertTrue(extra.e_bolletta('La tua fattura di ottobre', 'a@b.it', ''))
        self.assertIsNone(extra.estrai_bolletta('Fattura', 'X', 'x@y.it', 'nessun dato qui'))

    def test_confronto(self):
        righe = [{'stato': 'da_pagare', 'consumo': 300.0, 'importo': 90.0, 'unita': 'kwh', 'ricevuta': '2026-10-31T00:00:00',
                  'periodo_dal': '2026-09-01', 'periodo_al': '2026-10-31'},
                 {'stato': 'pagata', 'consumo': 280.0, 'importo': 80.0, 'unita': 'kwh', 'ricevuta': '2026-08-31T00:00:00',
                  'periodo_dal': '2026-07-01', 'periodo_al': '2026-08-31'}]
        r = extra.confronta_offerta(righe, date(2026, 11, 20), 0.25, 5)
        self.assertEqual(r['bollette'], 2)
        self.assertGreater(r['attuale_annuo'], 0)
        self.assertAlmostEqual(r['risparmio_annuo'], r['attuale_annuo'] - r['nuovo_annuo'], 1)
        self.assertIsNone(extra.confronta_offerta([], date(2026, 11, 20), 0.2))

    def test_nome_archivio_sicuro(self):
        n = extra.nome_file_archivio('luce', 'Enel/../x', '2026-10-31T10:00:00', '../../etc/passwd.pdf')
        self.assertNotIn('..', n.replace('._', ''))
        self.assertTrue(n.startswith('2026/luce/2026-10-31_'))


class FakeLLM:
    def generate(self, system, prompt, want_json=False, purpose='analisi'):
        self.ultimo = system
        return None if want_json else 'Ciao. Riccardo'


class FakeGraph:
    def __init__(self):
        self.inviate, self.inbox = [], []

    def mail_pages(self, da, cartella, **kw):
        return {'sentitems': self.inviate, 'inbox': self.inbox}.get(cartella, [])

    def allegati_testo(self, gid):
        return []

    def allegati_dati(self, gid):
        return [{'nome': '../fattura.pdf', 'dati': b'%PDF-1.4 x'}]


def m(uid, ogg, corpo, frm='noreply@enel.it', nome='Enel', **k):
    d = {'uid': uid, 'message_id': '<%s@x>' % uid, 'from_name': nome, 'from_addr': frm, 'reply_to': '', 'subject': ogg,
         'date': '2026-10-31T09:00:00', 'body': corpo, 'list_unsubscribe': False, 'references': '', 'in_reply_to': '',
         'to': 'me@outlook.it', 'attachments': [], 'graph_id': 'G' + uid}
    d.update(k)
    return d


def make(tmp=None):
    llm = FakeLLM()
    a = ac.Assistant(ac.DB(':memory:'), llm, {'nome': 'Riccardo', 'firma': 'Riccardo'}, {},
                     {'data_dir': tmp} if tmp else {}, now=lambda: NOW, log=lambda *x: None)
    a.graph = FakeGraph()
    return a, llm


class TestApi(unittest.TestCase):
    def test_stile_e_bozza(self):
        a, llm = make()
        a.graph.inviate = [m(str(i), 'Re: ok', 'Ciao Marco,\nti confermo che sabato ci sono, porto io le sedie.\nA presto\nRiccardo',
                             frm='me@outlook.it') for i in range(6)]
        self.assertEqual(a.api('stile_stato', {})['data']['stato'], 'mai')
        st = a.stile_impara()
        self.assertEqual(st['stato'], 'finito')
        self.assertIn('Ciao {nome},', a._system_bozza('it'))
        a.db.kv_set('setting:impara_inviata', '0')
        self.assertNotIn('Ciao {nome},', a._system_bozza('it'))
        self.assertFalse(a.api('stile_azzera', {})['ok'])  # serve la conferma
        a.db.kv_set('setting:impara_inviata', '1')
        a.api('stile_azzera', {'conferma': True})
        self.assertNotIn('Ciao {nome},', a._system_bozza('it'))

    def test_bollette_scansione_e_lista(self):
        a, _ = make()
        a.graph.inbox = [m('b1', 'Bolletta luce ottobre', BOLLETTA), m('p1', 'Offerta luce -20%', 'scopri', nome='Promo')]
        st = a.bollette_scansiona()
        self.assertEqual((st['stato'], st['trovate']), ('finito', 1))
        self.assertEqual(a.bollette_scansiona()['trovate'], 0)  # nessun doppione
        d = a.api('bollette', {})['data']
        self.assertEqual(d['riepilogo']['da_pagare'], 87.4)
        b = d['bollette'][0]
        self.assertEqual((b['tipo'], b['giorni']), ('luce', 22))
        self.assertFalse(a.api('bolletta_stato', {'id': b['id'], 'stato': 'boh'})['ok'])
        a.api('bolletta_stato', {'id': b['id'], 'stato': 'pagata'})
        self.assertEqual(a.api('bollette', {})['data']['riepilogo']['da_pagare'], 0)

    def test_arrivo_nuova_mail_registra_bolletta(self):
        a, _ = make()
        a.ingest('outlook', [m('b2', 'La tua fattura gas', 'Importo da pagare: 45,10 euro. Scadenza: 05/12/2026')])
        self.assertEqual(a.api('bollette', {})['data']['bollette'][0]['tipo'], 'gas')

    def test_archivia_e_confronta(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, _ = make(tmp)
            a.graph.inbox = [m('b1', 'Bolletta luce ottobre', BOLLETTA)]
            a.bollette_scansiona()
            bid = a.api('bollette', {})['data']['bollette'][0]['id']
            self.assertFalse(a.api('bolletta_archivia', {'id': bid})['ok'])  # senza conferma
            r = a.api('bolletta_archivia', {'id': bid, 'conferma': True})['data']['salvati']
            self.assertEqual(len(r), 1)
            dentro = os.path.join(tmp, 'archivio')
            self.assertTrue(os.path.isfile(os.path.join(dentro, r[0])))
            self.assertTrue(os.path.realpath(os.path.join(dentro, r[0])).startswith(os.path.realpath(dentro)))
            c = a.api('bollette_confronta', {'tipo': 'luce', 'prezzo': 0.2, 'quota_mensile': 5})
            self.assertTrue(c['ok'])
            self.assertFalse(a.api('bollette_confronta', {'tipo': 'acqua', 'prezzo': 1})['ok'])
            self.assertFalse(a.api('bollette_confronta', {'tipo': 'luce', 'prezzo': 'x'})['ok'])

    def test_trova_destinatari_e_invio_nuova(self):
        a, _ = make()
        a.ingest('outlook', [m('x1', 'Computo lavori', 'Allego il computo', frm='studio@montagna-arch.it', nome='Studio Montagna'),
                             m('x2', 'Newsletter', 'ciao', frm='noreply@montagna.it', nome='Montagna News')])
        r = a.trova_destinatari("architetto Montagna")
        self.assertEqual(r[0]['addr'], 'studio@montagna-arch.it')
        self.assertTrue(all('noreply' not in x['addr'] for x in r))
        self.assertEqual(a.trova_destinatari('Zzzzz'), [])
        inviate = []
        a.graph.send_new = lambda to, o, t: inviate.append((to, o, t))
        a.invia_nuova('studio@montagna-arch.it', 'Novita', 'Ciao')
        self.assertEqual(inviate, [('studio@montagna-arch.it', 'Novita', 'Ciao')])
        b = a.bozza_nuova('Montagna', 'novita')  # FakeLLM non risponde in JSON
        self.assertIsNone(b)

    def test_intento_scrivi(self):
        i = ac.chat_intent("Devi scrivere all'architetto montagna per avere novità sulla ristrutturazione della casa", NOW)
        self.assertEqual((i['tipo'], i['dest']), ('scrivi', 'architetto montagna'))
        self.assertIn('novità', i['argomento'])
        self.assertNotEqual(ac.chat_intent('ricordami di scrivere a Luca domani', NOW)['tipo'], 'scrivi')

    def test_intento_chat(self):
        self.assertEqual(ac.chat_intent('quali bollette devo pagare?', NOW)['tipo'], 'bollette')
        self.assertEqual(ac.chat_intent('quanto devo pagare', NOW)['tipo'], 'importi')


if __name__ == '__main__':
    unittest.main()


class TestRimbalzo(unittest.TestCase):
    MS = 'Microsoft Outlook <MicrosoftExchange329e71ec88ae4615bbc36ab6ce41109e@x.onmicrosoft.com>'

    def test_blocco_microsoft(self):
        c = ("Your message to mario@esempio.it couldn't be delivered.\n"
             "Remote Server returned '550 5.7.501 Access denied, spam abuse detected (AS(130))'")
        r = extra.e_rimbalzo('Undeliverable: Preventivo', self.MS, c)
        self.assertEqual(r['destinatario'], 'mario@esempio.it')
        self.assertEqual(r['codice'], '550 5.7.501 AS(130)')
        self.assertIn('Microsoft ha bloccato', r['motivo'])

    def test_indirizzo_inesistente_in_italiano(self):
        r = extra.e_rimbalzo('Non recapitabile: ciao', 'postmaster@x.it',
                             "Il messaggio non è stato recapitato a luca@x.it. 550 5.1.1 User unknown")
        self.assertEqual(r['destinatario'], 'luca@x.it')
        self.assertEqual(r['codice'], '550 5.1.1')
        self.assertIn('non esiste', r['motivo'])

    def test_casella_piena_e_dsn(self):
        r = extra.e_rimbalzo('Delivery Status Notification (Failure)', 'Mail Delivery Subsystem <mailer-daemon@googlemail.com>',
                             'Final-Recipient: rfc822; anna@x.com\nStatus: 5.2.2\nDiagnostic-Code: smtp; 552 5.2.2 mailbox full')
        self.assertEqual(r['destinatario'], 'anna@x.com')
        self.assertIn('piena', r['motivo'])

    def test_codice_sconosciuto_motivo_generico(self):
        r = extra.e_rimbalzo('Mail delivery failed', 'mailer-daemon@x.it', 'Delivery has failed. 554 5.9.9 boh a pippo@x.it')
        self.assertIn('non è stata consegnata', r['motivo'])
        self.assertIn('5.9.9', r['codice'])

    def test_non_rimbalzi(self):
        self.assertIsNone(extra.e_rimbalzo('Undeliverable?', 'Mario <mario@x.it>', 'Ti è arrivata la mia mail?'))
        self.assertIsNone(extra.e_rimbalzo('Riunione domani', 'Mario <mario@x.it>', 'Ci vediamo alle 10.'))
        self.assertIsNone(extra.e_rimbalzo('Bolletta', 'postmaster@enel.it', 'Totale 80 euro'))
        self.assertIsNone(extra.e_rimbalzo('', '', ''))
        self.assertIsNone(extra.e_rimbalzo(None, None, None))

    def test_ritardo_non_e_fallimento(self):
        self.assertIsNone(extra.e_rimbalzo('Delayed: ciao', self.MS, "Delivery is delayed, still trying. 4.4.7"))


class TestFollowUpPuro(unittest.TestCase):
    def test_data_attesa(self):
        self.assertEqual(extra.data_attesa(date(2026, 11, 18), 4), date(2026, 11, 22))
        self.assertEqual(extra.data_attesa(date(2026, 11, 18), 30), date(2026, 12, 18))
        self.assertEqual(extra.data_attesa(date(2026, 11, 18), 0), date(2026, 11, 22))  # fuori range: default
        self.assertEqual(extra.data_attesa(date(2026, 11, 18), 'x'), date(2026, 11, 22))

    def test_sollecito_dovuto(self):
        self.assertFalse(extra.sollecito_dovuto(date(2026, 11, 22), date(2026, 11, 21)))
        self.assertTrue(extra.sollecito_dovuto(date(2026, 11, 22), date(2026, 11, 22)))
        self.assertFalse(extra.sollecito_dovuto(None, date(2026, 11, 22)))
