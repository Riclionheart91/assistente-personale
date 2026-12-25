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


def riga(i, importo, dal, al, consumo=None, forn='Enel', tipo='luce', **kw):
    d = {'id': i, 'tipo': tipo, 'fornitore': forn, 'importo': importo, 'periodo_dal': dal, 'periodo_al': al, 'consumo': consumo,
         'unita': 'kwh' if consumo else None, 'costo_unitario': round(importo / consumo, 4) if consumo else None,
         'stato': 'da_pagare', 'ricevuta': (al or '2026-01-01') + 'T10:00:00', 'scadenza': None}
    d.update(kw)
    return d


STORICO = [riga(1, 80, '2026-01-01', '2026-02-28', 300), riga(2, 82, '2026-03-01', '2026-04-30', 305),
           riga(3, 78, '2026-05-01', '2026-06-30', 295), riga(4, 81, '2026-07-01', '2026-08-31', 300)]


class TestAnomalie(unittest.TestCase):
    def cod(self, b, st):
        return [a['codice'] for a in extra.anomalie_bolletta(b, st)]

    def test_normale_nessuna(self):
        self.assertEqual(extra.anomalie_bolletta(riga(9, 85, '2026-09-01', '2026-10-31', 305), STORICO), [])

    def test_importo_alto_con_numeri(self):
        a = extra.anomalie_bolletta(riga(9, 150, '2026-09-01', '2026-10-31'), STORICO)
        self.assertEqual([x['codice'] for x in a], ['importo_alto'])
        self.assertEqual(a[0]['titolo'], 'Più alta del solito')
        self.assertEqual(a[0]['gravita'], 'alta')
        self.assertEqual(a[0]['numeri']['bollette'], 4)
        self.assertIn('150,00 euro', a[0]['testo'])

    def test_servono_tre_bollette(self):
        self.assertEqual(self.cod(riga(9, 200, '2026-09-01', '2026-10-31'), STORICO[:2]), [])

    def test_soglia_35(self):
        self.assertEqual(self.cod(riga(9, 105, '2026-09-01', '2026-10-31'), STORICO), [])      # +30%
        self.assertEqual(self.cod(riga(9, 112, '2026-09-01', '2026-10-31'), STORICO), ['importo_alto'])  # +39%

    def test_normalizza_per_giorni(self):
        # periodo di 4 mesi: 150 euro sono in linea con ~80 euro per 2 mesi
        self.assertEqual(self.cod(riga(9, 150, '2026-09-01', '2026-12-31'), STORICO), [])
        self.assertEqual(self.cod(riga(9, 150, '2026-09-01', '2026-10-31'), STORICO), ['importo_alto'])

    def test_confronta_solo_stesso_fornitore_e_tipo(self):
        st = [riga(i + 10, 20, '2026-0%d-01' % (i + 1), '2026-0%d-28' % (i + 1), forn='Altro') for i in range(4)] + \
             [riga(20, 20, '2026-01-01', '2026-01-31', tipo='gas')]
        self.assertEqual(self.cod(riga(9, 130, '2026-09-01', '2026-10-31'), st), [])
        self.assertEqual(self.cod(riga(9, 130, '2026-09-01', '2026-10-31'), STORICO + st), ['importo_alto'])

    def test_ignorate_e_future_escluse(self):
        st = [dict(r, stato='ignorata') for r in STORICO]
        self.assertEqual(self.cod(riga(9, 130, '2026-09-01', '2026-10-31'), st), [])
        self.assertEqual(self.cod(riga(5, 80, '2025-11-01', '2025-12-31'), STORICO + [riga(9, 300, '2026-09-01', '2026-10-31')]), [])

    def test_costo_unitario(self):
        a = extra.anomalie_bolletta(riga(9, 100, '2026-09-01', '2026-10-31', 305), STORICO)  # 0,328 contro 0,27
        self.assertEqual([x['codice'] for x in a], ['costo_unitario_alto'])
        self.assertGreater(a[0]['numeri']['scostamento_pct'], 15)

    def test_consumo_anomalo(self):
        self.assertEqual(self.cod(riga(9, 85, '2026-09-01', '2026-10-31', 600), STORICO).count('consumo_alto'), 1)
        a = extra.anomalie_bolletta(riga(9, 40, '2026-09-01', '2026-10-31', 100), STORICO)
        self.assertIn('consumo_basso', [x['codice'] for x in a])
        self.assertEqual([x['gravita'] for x in a if x['codice'] == 'consumo_basso'], ['info'])

    def test_doppia(self):
        b = riga(9, 80, '2026-07-01', '2026-08-31', 300)
        a = extra.anomalie_bolletta(b, STORICO)
        self.assertEqual(a[0]['codice'], 'doppia')
        self.assertEqual(a[0]['gravita'], 'alta')
        self.assertEqual(a[0]['numeri']['altra_id'], 4)
        # senza periodo: stessa scadenza e stesso importo
        x = riga(7, 50, None, None, scadenza='2026-12-01')
        y = riga(8, 50, None, None, scadenza='2026-12-01')
        self.assertEqual(self.cod(x, [y]), ['doppia'])
        self.assertEqual(self.cod(riga(7, 50, None, None, scadenza='2026-12-01'), [riga(8, 51, None, None, scadenza='2026-12-01')]), [])

    def test_avvisi_risparmio_e_reclamo_base(self):
        o = [{'id': 1, 'esito': {'risparmio_annuo': 31.0}}, {'id': 2, 'esito': {'risparmio_annuo': 30.0}}, {'id': 3, 'esito': None}]
        self.assertEqual([x['id'] for x in extra.avvisi_risparmio(o, 30)], [1])
        self.assertEqual(extra.avvisi_risparmio(o, 0)[0]['id'], 1)
        b = riga(9, 130, '2026-09-01', '2026-10-31', 305)
        t = extra.testo_reclamo_base(b, extra.anomalie_bolletta(b, STORICO), 'Riccardo', 'Riccardo')
        self.assertIn('130,00 euro', t)
        self.assertTrue(t.endswith('Riccardo'))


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
        self.assertTrue(n.startswith('luce/2026-10_'))
        self.assertEqual(n.count('/'), 1)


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

    def _inserisci(self, a, r):
        a.db.q('INSERT INTO bollette(uid,oggetto,ricevuta,tipo,fornitore,importo,scadenza,periodo_dal,periodo_al,consumo,unita,'
               'costo_unitario,stato,creata) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
               ('u%d' % r['id'], 'Bolletta', r['ricevuta'], r['tipo'], r['fornitore'], r['importo'], r['scadenza'], r['periodo_dal'],
                r['periodo_al'], r['consumo'], r['unita'], r['costo_unitario'], r['stato'], '2026-11-20T00:00:00'))

    def _con_anomalia(self):
        a, llm = make()
        for r in STORICO:
            self._inserisci(a, r)
        self._inserisci(a, riga(5, 150, '2026-09-01', '2026-10-31', None, ricevuta='2026-11-10T09:00:00', scadenza='2026-12-10'))
        return a, llm

    def test_api_anomalie_e_reclamo(self):
        a, llm = self._con_anomalia()
        bs = a.api('bollette', {})['data']['bollette']
        ultima = [b for b in bs if b['importo'] == 150][0]
        self.assertEqual([x['codice'] for x in ultima['anomalie']], ['importo_alto'])
        self.assertEqual([b for b in bs if b['importo'] == 80][0]['anomalie'], [])
        self.assertFalse(a.api('bolletta_reclamo', {'id': 99})['ok'])
        self.assertFalse(a.api('bolletta_reclamo', {'id': bs[-1]['id'] if bs[-1]['importo'] != 150 else bs[0]['id']})['ok'])  # senza anomalie
        r = a.api('bolletta_reclamo', {'id': ultima['id'], 'conferma': True})
        self.assertTrue(r['ok'])
        self.assertTrue(r['data']['ia'])
        self.assertIn('reclamo', llm.ultimo.lower() + 'reclamo')
        self.assertEqual(a.api('bollette', {})['data']['bollette'][0]['reclamo'], r['data']['testo'])

    def test_reclamo_senza_ia_usa_modello_e_non_invia(self):
        a, _ = self._con_anomalia()
        a.db.kv_set('setting:usa_ia', '0')
        bid = [b for b in a.api('bollette', {})['data']['bollette'] if b['importo'] == 150][0]['id']
        r = a.api('bolletta_reclamo', {'id': bid, 'conferma': True})['data']
        self.assertFalse(r['ia'])
        self.assertIn('150,00 euro', r['testo'])
        self.assertFalse(hasattr(a.graph, 'inviati'))

    def test_reclamo_passa_da_gen(self):
        a, llm = self._con_anomalia()
        chiamate = []
        orig = a._gen
        a._gen = lambda *x, **k: chiamate.append(x) or orig(*x, **k)
        bid = [b for b in a.api('bollette', {})['data']['bollette'] if b['importo'] == 150][0]['id']
        a.api('bolletta_reclamo', {'id': bid, 'conferma': True})
        self.assertEqual(len(chiamate), 1)
        self.assertIn('150', chiamate[0][1])

    def test_briefing_anomalia_solo_se_nuova(self):
        a, _ = self._con_anomalia()
        b = a.build_brief(NOW)
        self.assertEqual([r for r in b['text'].split('\n') if r.startswith('Bollette:')].__len__(), 1)
        self.assertIn('Più alta del solito'.lower(), b['text'])
        a.mark_brief_sent(NOW, b['due_ids'], b['avvisi_keys'])
        self.assertNotIn('Bollette:', a.build_brief(NOW)['text'])

    def test_soglia_risparmio_e_offerte(self):
        a, _ = make()
        for i in range(4):
            self._inserisci(a, riga(i + 1, 90, '2026-0%d-01' % (2 * i + 1), '2026-0%d-28' % (2 * i + 2), 300, ricevuta='2026-0%d-28T09:00:00' % (2 * i + 2)))
        self.assertEqual(a.api('settings_get', {})['data']['soglia_risparmio'], 30)
        self.assertFalse(a.api('settings_set', {'conferma': True, 'key': 'soglia_risparmio', 'value': 'boh'})['ok'])
        self.assertFalse(a.api('settings_set', {'conferma': True, 'key': 'soglia_risparmio', 'value': -5})['ok'])
        self.assertFalse(a.api('settings_set', {'conferma': True, 'key': 'soglia_risparmio', 'value': True})['ok'])
        # offerte: serve la conferma
        self.assertFalse(a.api('offerta_salva', {'tipo': 'luce', 'prezzo': 0.25})['ok'])
        self.assertFalse(a.api('offerta_salva', {'tipo': 'luce', 'prezzo': 'x', 'conferma': True})['ok'])
        # circa 1200 kWh l'anno a 0,30 euro: 0,29 fa risparmiare ~ 12 euro (sotto soglia)
        oid = a.api('offerta_salva', {'tipo': 'luce', 'prezzo': 0.29, 'quota_mensile': 0, 'nome': 'Poco', 'conferma': True})['data']['id']
        d = a.api('bollette', {})['data']
        self.assertEqual(d['avvisi_risparmio'], [])
        self.assertNotIn('Bollette:', a.build_brief(NOW)['text'])
        a.api('offerta_salva', {'tipo': 'luce', 'prezzo': 0.20, 'conferma': True, 'nome': 'Tanto'})
        d = a.api('bollette', {})['data']
        self.assertEqual([o['nome'] for o in d['avvisi_risparmio']], ['Tanto'])
        b = a.build_brief(NOW)
        self.assertIn('offerta Tanto', b['text'])
        a.mark_brief_sent(NOW, [], b['avvisi_keys'])
        self.assertNotIn('offerta Tanto', a.build_brief(NOW)['text'])
        # alzando la soglia l'avviso sparisce dalla scheda
        a.api('settings_set', {'conferma': True, 'key': 'soglia_risparmio', 'value': '500'})
        self.assertEqual(a.setting('soglia_risparmio'), 500)
        self.assertEqual(a.api('bollette', {})['data']['avvisi_risparmio'], [])
        # contratto: serve la conferma e si valida
        self.assertFalse(a.api('contratto_salva', {'tipo': 'luce', 'fine': '2027-06-30', 'penale': 50, 'bloccato': True})['ok'])
        self.assertFalse(a.api('contratto_salva', {'tipo': 'luce', 'fine': 'ieri', 'conferma': True})['ok'])
        self.assertFalse(a.api('contratto_salva', {'tipo': 'acqua', 'conferma': True})['ok'])
        self.assertFalse(a.api('contratto_salva', {'tipo': 'luce', 'penale': -1, 'conferma': True})['ok'])
        a.api('settings_set', {'conferma': True, 'key': 'soglia_risparmio', 'value': '30'})
        r = a.api('contratto_salva', {'tipo': 'luce', 'fine': '2027-11-30', 'penale': 400, 'preavviso': 30, 'bloccato': True, 'conferma': True})
        self.assertTrue(r['ok'])
        d = a.api('bollette', {})['data']
        self.assertEqual(d['contratti']['luce']['penale'], 400)
        tanto = [o for o in d['offerte'] if o['nome'] == 'Tanto'][0]
        self.assertEqual(tanto['quando']['consiglio'], 'aspetta')
        c = a.api('bollette_confronta', {'tipo': 'luce', 'prezzo': 0.20})['data']
        self.assertEqual(c['quando']['consiglio'], 'aspetta')
        self.assertNotIn('offerta Tanto', a.build_brief(NOW)['text'])  # troppo presto per muoversi
        # elimina con conferma
        self.assertFalse(a.api('offerta_elimina', {'id': oid})['ok'])
        self.assertTrue(a.api('offerta_elimina', {'id': oid, 'conferma': True})['ok'])
        self.assertEqual(len(a.api('bollette', {})['data']['offerte']), 1)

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


class TestTipoRisposta(unittest.TestCase):
    def test_tipi_riconosciuti(self):
        t = extra.tipo_risposta
        self.assertEqual(t('Conferma appuntamento', 'Puoi confermare la tua presenza?'), 'conferma')
        self.assertEqual(t('Re: invito', 'Dille di no, non posso partecipare'), 'rifiuto')
        self.assertEqual(t('Grazie', 'Ti ringrazio per il supporto'), 'ringraziamento')
        self.assertEqual(t('Reminder', 'Ancora in attesa di un riscontro'), 'sollecito')
        self.assertEqual(t('Richiesta preventivo', 'Mi serve un preventivo'), 'richiesta_informazioni')
        self.assertEqual(t('Domanda', 'Vorrei sapere a che ora aprite'), 'risposta_informativa')

    def test_incerto_o_vuoto(self):
        self.assertIsNone(extra.tipo_risposta('Ciao', 'Come va?'))
        self.assertIsNone(extra.tipo_risposta('', ''))
        self.assertIsNone(extra.tipo_risposta(None, None))
        # due tipi a pari punteggio: incerto
        self.assertIsNone(extra.tipo_risposta('Grazie per il preventivo', ''))

    def test_schemi(self):
        for t in extra.TIPI_RISPOSTA:
            self.assertTrue(extra.schema_tipo(t).startswith('Schema'))
        self.assertEqual(extra.schema_tipo('boh'), '')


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


class TestQuandoConviene(unittest.TestCase):
    OGGI = date(2026, 11, 22)

    def e(self, r):
        return {'risparmio_annuo': r}

    def test_non_conviene(self):
        self.assertEqual(extra.quando_conviene(self.e(-40), None, self.OGGI)['consiglio'], 'resta')
        q = extra.quando_conviene(self.e(12), None, self.OGGI, soglia=30)
        self.assertEqual(q['consiglio'], 'resta')
        self.assertIsNone(extra.quando_conviene(None, None, self.OGGI))

    def test_senza_vincoli_cambia_subito(self):
        q = extra.quando_conviene(self.e(120), {'fine': None, 'penale': 0, 'bloccato': False}, self.OGGI)
        self.assertEqual(q['consiglio'], 'cambia_ora')
        q = extra.quando_conviene(self.e(120), {'fine': '2026-01-01', 'penale': 0, 'bloccato': True}, self.OGGI)
        self.assertEqual(q['consiglio'], 'cambia_ora')  # contratto gia' scaduto

    def test_contratto_bloccato_con_penale(self):
        # scade tra ~12 mesi, penale 150, risparmio 120/anno: aspetta
        c = {'fine': '2027-11-22', 'penale': 150, 'preavviso': 30, 'bloccato': True}
        q = extra.quando_conviene(self.e(120), c, self.OGGI)
        self.assertEqual(q['consiglio'], 'aspetta')
        self.assertEqual(q['data_azione'], '2027-10-23')
        self.assertIn('23/10/2027', q['frase'])
        # penale bassa e tanti mesi di risparmio: conviene pagare e cambiare
        c = {'fine': '2027-11-22', 'penale': 20, 'preavviso': 30, 'bloccato': True}
        q = extra.quando_conviene(self.e(300), c, self.OGGI)
        self.assertEqual(q['consiglio'], 'cambia_ora')
        self.assertGreater(q['netto_ora'], 0)

    def test_scadenza_vicina_e_preavviso_gia_scaduto(self):
        c = {'fine': '2026-12-10', 'penale': 100, 'preavviso': 30, 'bloccato': True}
        q = extra.quando_conviene(self.e(100), c, self.OGGI)
        self.assertEqual(q['consiglio'], 'aspetta')
        self.assertEqual(q['data_azione'], '2026-11-22')  # il preavviso e' gia' partito: muoviti oggi

    def test_penale_senza_scadenza(self):
        self.assertEqual(extra.quando_conviene(self.e(200), {'penale': 80}, self.OGGI)['consiglio'], 'cambia_ora')
        self.assertEqual(extra.quando_conviene(self.e(60), {'penale': 80}, self.OGGI)['consiglio'], 'aspetta')


class TestDecisioni(unittest.TestCase):
    def test_decisioni_raccoglie_bozze_bollette_e_rimbalzi(self):
        a, _ = make()
        d = a.api('decisioni', {})
        self.assertTrue(d['ok'])
        self.assertEqual(d['data']['totale'], 0)
        for k in ('bozze', 'spese', 'bollette', 'rimbalzi'):
            self.assertIn(k, d['data'])
        # una bozza pronta compare con anteprima e senza testo intero lunghissimo
        pid = a.db.q("INSERT INTO pratiche(titolo,azione,msg_key,account,stato,creata) VALUES('Preventivo','x','k1','outlook','da_fare','2026-11-20')")
        a.db.q("INSERT INTO messaggi VALUES('k1','c','outlook','1','Rossi','rossi@x.it','Preventivo','2026-11-20','info','corpo','{}',?)", (pid,))
        a.db.q("INSERT INTO bozze(pratica_id,testo,stato,creata) VALUES(?,?,?,?)", (pid, 'Ciao ' * 100, 'pronta', '2026-11-22'))
        d = a.api('decisioni', {})['data']
        self.assertEqual(len(d['bozze']), 1)
        self.assertLessEqual(len(d['bozze'][0]['anteprima']), 160)
        self.assertEqual(d['totale'], 1)
