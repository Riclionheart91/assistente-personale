"""Test dell'API dei comandi per il pannello (Assistant.api). Senza rete."""
import json
import os
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import assistant_core as ac  # noqa: E402

NOW = datetime(2026, 11, 18, 10, 0)


class FakeLLM:
    def __init__(self):
        self.n = 0

    def generate(self, system, prompt, want_json=False, purpose='analisi'):
        self.n += 1
        return None if want_json else 'Ciao, ok. Riccardo'


class FakeGraph:
    def __init__(self):
        self.calls = []

    def ensure_folder(self, percorso):
        self.calls.append(('ensure', percorso))
        return 'F1'

    def move_message(self, gid, folder):
        self.calls.append(('move', gid, folder))

    def trash_message(self, gid):
        self.calls.append(('trash', gid))

    def list_folders_tree(self, salta=None, tempo=None):
        return [{'nome': n} for n in ('Pratiche/2026/Bollette', 'Pratiche/2026/Condominio', 'Pratiche/2026/Viaggi')]


def mail(uid, subject, body='Testo', frm='Mario Rossi <mario@esempio.it>', date='2026-11-17T09:00:00'):
    nome, addr = frm.split(' <')
    return {'uid': uid, 'message_id': '<%s@x>' % uid, 'from_name': nome, 'from_addr': addr.rstrip('>'),
            'reply_to': '', 'subject': subject, 'date': date, 'body': body, 'list_unsubscribe': False,
            'references': '', 'in_reply_to': '', 'to': 'me@outlook.it', 'attachments': [],
            'graph_id': 'G' + uid}


def make(llm=None, senders=None):
    sent = []
    a = ac.Assistant(ac.DB(':memory:'), llm, {'nome': 'Riccardo', 'firma': 'Riccardo'},
                     senders if senders is not None else {'outlook': lambda *x: sent.append(x)},
                     {}, now=lambda: NOW, log=lambda *x: None)
    a.graph = FakeGraph()
    return a, sent


class StoricoGraph(FakeGraph):
    def __init__(self):
        super().__init__()
        self.cart = {'sentitems': [], 'inbox': [], 'archive': []}

    def list_folders_tree(self):
        return [{'id': 'X1', 'nome': 'Posta inviata'}, {'id': 'X2', 'nome': 'Lavoro'}, {'id': 'X3', 'nome': 'Lavoro/Clienti'}]

    def mail_pages(self, da, cartella, **kw):
        return list(self.cart.get(cartella, []))


class Base(unittest.TestCase):
    def setUp(self):
        self.a, self.sent = make(FakeLLM())
        ids = self.a.ingest('outlook', [
            mail('1', 'Convocazione assemblea condominiale', 'Assemblea il 25/11/2026. Fammi sapere se confermi.'),
            mail('2', 'Fattura energia', 'Importo 82,50 euro, scadenza 30/11/2026. Puoi confermare?',
                 frm='Dolomiti Energia <info@dolomiti.it>'),
        ])
        self.p1, self.p2 = ids

    def call(self, cmd, **args):
        return self.a.api(cmd, args)


class TestComandi(Base):
    def test_sconosciuto_e_args_non_dict(self):
        self.assertFalse(self.a.api('boh', {})['ok'])
        self.assertFalse(self.a.api('__init__', {})['ok'])
        self.assertTrue(self.a.api('status', None)['ok'])

    def test_status(self):
        self.a.flags = {'outlook': 'collegato', 'ia_attiva': True}
        d = self.call('status')['data']
        self.assertEqual(d['aperte'], 2)
        self.assertTrue(d['outlook_collegato'])
        self.assertTrue(d['ia_attiva'])
        self.call('settings_set', conferma=True, key='usa_ia', value=False)
        self.assertFalse(self.call('status')['data']['ia_attiva'])

    def test_today(self):
        d = self.call('today')['data']
        self.assertEqual(d['data'], '2026-11-18')
        self.assertEqual(d['saluto_ora'], 'Buongiorno')
        self.assertIn('title', d['briefing'])
        self.assertTrue(d['scadenze'])
        self.assertEqual(d['bozze_pronte'], 2)
        card = d['scadenze'][0]
        for k in ('id', 'titolo', 'mittente', 'ricevuta', 'scadenza', 'importo', 'stato', 'priorita',
                  'richiede_risposta', 'ha_bozza', 'azione'):
            self.assertIn(k, card)

    def test_pratiche_filtri(self):
        self.assertEqual(len(self.call('pratiche')['data']), 2)
        self.assertEqual(self.call('pratiche', filtro='attesa')['data'], [])
        self.assertEqual(len(self.call('pratiche', filtro='tutte')['data']), 2)
        self.call('chiudi', id=self.p1)
        self.assertEqual(len(self.call('pratiche', filtro='aperte')['data']), 1)
        self.assertEqual([c['id'] for c in self.call('pratiche', filtro='chiuse')['data']], [self.p1])
        self.assertEqual(len(self.call('pratiche', filtro='tutte')['data']), 2)
        self.assertFalse(self.call('pratiche', filtro='xx')['ok'])

    def test_pratiche_ricerca_e_limite(self):
        r = self.call('pratiche', filtro='tutte', q='dolomiti')['data']
        self.assertEqual([c['id'] for c in r], [self.p2])
        self.assertEqual(len(self.call('pratiche', filtro='tutte', limit=1)['data']), 1)
        self.assertFalse(self.call('pratiche', limit='x')['ok'])

    def test_pratica_dettaglio(self):
        d = self.call('pratica', id=self.p2)['data']
        self.assertEqual(d['card']['id'], self.p2)
        self.assertEqual(d['messaggio']['da_addr'], 'info@dolomiti.it')
        self.assertLessEqual(len(d['messaggio']['corpo']), 4000)
        self.assertEqual(len(d['bozze']), 1)
        self.assertEqual(d['evento'], 0)
        self.assertEqual(d['cartella_proposta'], 'Pratiche/2026/Bollette')
        self.assertFalse(self.call('pratica', id=999)['ok'])
        self.assertFalse(self.call('pratica', id='abc')['ok'])

    def test_bozza_send_discard_edit(self):
        bid = self.call('pratica', id=self.p1)['data']['bozze'][0]['id']
        r = self.call('bozza', id=bid, azione='edit', istruzione='piu breve')
        self.assertTrue(r['ok'])
        nuova = r['data']['draft']['id']
        self.assertNotEqual(nuova, bid)
        self.assertTrue(self.call('bozza', id=nuova, azione='send', conferma=True)['ok'])
        self.assertEqual(len(self.sent), 1)
        self.assertFalse(self.call('bozza', id=nuova, azione='send', conferma=True)['ok'])  # gia' inviata
        bid2 = self.call('pratica', id=self.p2)['data']['bozze'][0]['id']
        self.assertTrue(self.call('bozza', id=bid2, azione='discard')['ok'])
        self.assertFalse(self.call('bozza', id=bid2, azione='boh')['ok'])

    def test_chiudi(self):
        self.assertTrue(self.call('chiudi', id=self.p1)['ok'])
        self.assertEqual(self.a.db.one('SELECT stato FROM pratiche WHERE id=?', (self.p1,))['stato'], 'chiusa')
        self.assertFalse(self.call('chiudi', id=999)['ok'])

    def test_evento(self):
        r = self.call('evento', id=self.p1, azione='add')
        self.assertTrue(r['ok'])
        self.assertEqual(r['data']['event']['scadenza'], '2026-11-25')
        self.assertEqual(self.call('pratica', id=self.p1)['data']['evento'], 2)
        self.assertTrue(self.call('evento', id=self.p2, azione='ignore')['ok'])
        self.assertEqual(self.call('pratica', id=self.p2)['data']['evento'], 3)
        self.assertFalse(self.call('evento', id=self.p1, azione='x')['ok'])


class TestStorico(Base):
    def test_scansione_trova_solo_le_senza_risposta(self):
        g = StoricoGraph()
        self.a.graph = g
        a1 = mail('s1', 'Preventivo cucina', 'Puoi dirmi se va bene?', date='2026-10-01T10:00:00')
        a2 = mail('s2', 'Orario visita', 'Mi confermi l\'orario?', date='2026-10-02T10:00:00')
        a3 = mail('s3', 'Offerta speciale', 'Scopri', date='2026-10-03T10:00:00')
        a3['list_unsubscribe'] = True
        g.cart['inbox'] = [a1, a2, a3]
        r = mail('r1', 'Re: Orario visita', 'Confermo', date='2026-10-02T15:00:00')
        r['in_reply_to'] = '<s2@x>'
        q = mail('q1', 'Disponibilita sabato', 'Ciao, riesci a venire sabato?', date='2026-11-10T10:00:00')
        q['to'] = 'luca@falegname.it'
        q['from_addr'] = 'me@outlook.it'
        g.cart['sentitems'] = [r, q]
        g.cart['X3'] = [mail('c1', 'Fattura ottobre', 'Ti chiedo di confermare il pagamento', date='2026-11-12T09:00:00')]
        st = self.a.storico_scansiona(180)
        self.assertEqual(st['stato'], 'finito')
        self.assertEqual(sorted(c['titolo'] for c in st['candidati']),
                         ['Disponibilita sabato', 'Fattura ottobre', 'Preventivo cucina'])
        self.assertEqual(st['cartelle'], 3)  # arrivo, Lavoro, Lavoro/Clienti (inviata esclusa)
        att = [c for c in st['candidati'] if c.get('tipo') == 'attesa'][0]
        pa = self.call('storico_aggiungi', key=att['key'])['data']['id']
        self.assertEqual(self.call('pratica', id=pa)['data']['card']['stato'], 'in_attesa')
        prev = [c for c in st['candidati'] if c['titolo'] == 'Preventivo cucina'][0]
        pid = self.call('storico_aggiungi', key=prev['key'])['data']['id']
        self.assertEqual(self.call('pratica', id=pid)['data']['card']['titolo'], 'Preventivo cucina')
        self.assertEqual([c['key'] for c in self.call('storico_stato')['data']['candidati']], ['outlook:c1'])
        st2 = self.a.storico_scansiona(180)  # non riproporre
        self.assertEqual(st2['candidati'], [])

    def test_titolo_pulito(self):
        self.assertEqual(ac.clean_title('Invio Bolletta 616 [102739_1027393082495677]'), 'Invio Bolletta 616')


class TestCartelle(Base):
    def test_regole_cartella(self):
        self.assertEqual(self.call('sposta_proponi', id=self.p1)['data']['cartella'], 'Pratiche/2026/Condominio')
        self.assertEqual(self.call('sposta_proponi', id=self.p2)['data']['cartella'], 'Pratiche/2026/Bollette')
        ids = self.a.ingest('outlook', [mail('3', 'Preventivo cucina', 'Puoi dirmi se va bene? Entro 28/11/2026.',
                                            frm='Luca/Bianchi <luca@falegname.it>')])
        self.assertEqual(self.call('sposta_proponi', id=ids[0])['data']['cartella'], 'Pratiche/2026/Luca Bianchi')

    def test_archivio_da_notifica(self):
        self.call('chiudi', id=self.p1)
        pm = self.a.pending_moves()
        self.assertEqual([m['pratica_id'] for m in pm], [self.p1])
        self.assertEqual(self.a.graph.calls, [])
        self.a.mark_move_proposed(self.p1)
        self.assertEqual(self.a.pending_moves(), [])
        r = self.a.handle_action('MOVE_%d' % self.p1)
        self.assertTrue(r['ok'])
        self.assertEqual(self.a.graph.calls[-1][0], 'move')

    def test_archivio_lascia_e_auto(self):
        self.call('chiudi', id=self.p1)
        self.assertTrue(self.a.handle_action('KEEP_%d' % self.p1)['ok'])
        self.assertEqual(self.a.graph.calls, [])
        self.assertEqual(self.a.pending_moves(), [])
        self.call('chiudi', id=self.p2)
        self.assertEqual(self.a.auto_move_pending(), 0)  # flag spento: non muove
        self.assertEqual(self.a.graph.calls, [])
        self.call('settings_set', conferma=True, key='auto_move', value=True)
        self.assertEqual(self.a.auto_move_pending(), 1)

    def test_rifiuto_senza_conferma(self):
        for cmd in ('sposta', 'cestina'):
            for conf in (None, False, 'true', 1):
                args = {'id': self.p1, 'cartella': 'Pratiche/2026/X'}
                if conf is not None:
                    args['conferma'] = conf
                self.assertFalse(self.a.api(cmd, args)['ok'], (cmd, conf))
        self.assertEqual(self.a.graph.calls, [])
        self.assertEqual(self.call('pratica', id=self.p1)['data']['card']['stato'], 'da_fare')

    def test_sposta(self):
        r = self.call('sposta', id=self.p1, cartella='Pratiche/2026/Condominio', conferma=True)
        self.assertTrue(r['ok'])
        self.assertEqual(self.a.graph.calls, [('ensure', 'Pratiche/2026/Condominio'), ('move', 'G1', 'F1')])
        d = self.call('pratica', id=self.p1)['data']
        self.assertEqual(d['card']['stato'], 'chiusa')
        self.assertEqual(d['ultima_azione']['tipo'], 'spostata')
        self.assertEqual(d['ultima_azione']['cartella'], 'Pratiche/2026/Condominio')

    def test_sposta_cartella_non_valida(self):
        for c in ('', '../x', 'A//B', 'a/b/c/d/e', 'x:y'):
            self.assertFalse(self.call('sposta', id=self.p1, cartella=c, conferma=True)['ok'], c)
        self.assertEqual(self.a.graph.calls, [])

    def test_cestina_non_cancella_definitivamente(self):
        r = self.call('cestina', id=self.p2, conferma=True)
        self.assertTrue(r['ok'])
        self.assertEqual(self.a.graph.calls, [('trash', 'G2')])
        self.assertEqual(self.a.db.one("SELECT categoria FROM messaggi WHERE pratica_id=?", (self.p2,))['categoria'],
                         'cestinata')
        self.assertEqual(self.call('pratica', id=self.p2)['data']['ultima_azione']['tipo'], 'cestinata')
        self.assertEqual(self.call('pratica', id=self.p2)['data']['card']['stato'], 'chiusa')

    def test_solo_outlook_con_graph(self):
        a, _ = make(None, senders={})
        a.graph = None
        pid = a.ingest('outlook', [mail('9', 'Convocazione', 'Il 25/11/2026. Fammi sapere.')])[0]
        self.assertFalse(a.api('cestina', {'id': pid, 'conferma': True})['ok'])
        a.graph = FakeGraph()
        a.db.q("UPDATE messaggi SET account='gmail' WHERE pratica_id=?", (pid,))
        self.assertFalse(a.api('cestina', {'id': pid, 'conferma': True})['ok'])

    def test_errore_graph_generico(self):
        class Rotto(FakeGraph):
            def move_message(self, gid, folder):
                raise RuntimeError('token=SEGRETO')
        self.a.graph = Rotto()
        r = self.call('sposta', id=self.p1, cartella='Pratiche/2026/X', conferma=True)
        self.assertFalse(r['ok'])
        self.assertNotIn('SEGRETO', json.dumps(r))
        self.assertEqual(self.call('pratica', id=self.p1)['data']['card']['stato'], 'da_fare')


class TestImpostazioni(unittest.TestCase):
    def test_default_e_set(self):
        a, _ = make()
        d = a.api('settings_get')['data']
        attesi = {'auto_move': False, 'bozze': True, 'briefing': True,
                  'promemoria': True, 'usa_ia': True, 'impara_inviata': True, 'soglia_risparmio': 30,
                  'giorni_sollecito': 4}
        self.assertEqual({k: d[k] for k in attesi}, attesi)   # le impostazioni aggiunte dopo non rompono i valori base
        r = a.api('settings_set', {'conferma': True, 'key': 'auto_move', 'value': True})
        self.assertTrue(r['data']['auto_move'])
        self.assertTrue(a.auto_move_enabled())
        self.assertFalse(a.api('settings_set', {'conferma': True, 'key': 'x', 'value': True})['ok'])
        self.assertFalse(a.api('settings_set', {'conferma': True, 'key': 'bozze', 'value': 'forse'})['ok'])
        a.api('settings_set', {'conferma': True, 'key': 'bozze', 'value': 'false'})
        self.assertFalse(a.setting('bozze'))

    def test_usa_ia_false_non_chiama_llm(self):
        llm = FakeLLM()
        a, _ = make(llm)
        a.api('settings_set', {'conferma': True, 'key': 'usa_ia', 'value': False})
        a.ingest('outlook', [mail('1', 'Convocazione', 'Il 25/11/2026. Fammi sapere.')])
        self.assertEqual(llm.n, 0)

    def test_bozze_false_nessuna_bozza_automatica(self):
        a, _ = make(FakeLLM())
        a.api('settings_set', {'conferma': True, 'key': 'bozze', 'value': False})
        a.ingest('outlook', [mail('1', 'Convocazione', 'Il 25/11/2026. Fammi sapere.')])
        self.assertEqual(a.db.one('SELECT COUNT(*) n FROM bozze')['n'], 0)

    def test_briefing_e_promemoria(self):
        a, _ = make(FakeLLM())
        a.ingest('outlook', [mail('1', 'Convocazione', 'Il 25/11/2026. Fammi sapere.')])
        self.assertTrue(a.brief_enabled())
        self.assertIn('Da fare:', a.build_brief(NOW)['text'])
        a.api('settings_set', {'conferma': True, 'key': 'promemoria', 'value': False})
        b = a.build_brief(NOW)
        self.assertEqual(b['due_ids'], [])
        self.assertNotIn('Da fare:', b['text'])
        a.api('settings_set', {'conferma': True, 'key': 'briefing', 'value': False})
        self.assertFalse(a.brief_enabled())

    def test_servizio_stato(self):
        a, _ = make()
        a.flags = {'outlook': 'collegato', 'icloud': 'errore', 'ia_attiva': True}
        s = {x['nome']: x['stato'] for x in a.api('servizio_stato')['data']}
        self.assertEqual(s, {'Outlook': 'collegato', 'iCloud calendario': 'errore',
                             'Wallet': 'non_configurato', 'Inventario': 'da configurare', 'IA': 'attiva'})
        a.api('settings_set', {'conferma': True, 'key': 'usa_ia', 'value': False})
        self.assertEqual({x['nome']: x['stato'] for x in a.api('servizio_stato')['data']}['IA'], 'spenta')


class RecLLM:
    def __init__(self, out='Ciao, ok. Riccardo'):
        self.out, self.systems = out, []

    def generate(self, system, prompt, want_json=False, purpose='analisi'):
        self.systems.append(system)
        return None if want_json else self.out


class TestTipoBozza(unittest.TestCase):
    def _pid(self, a, ogg, corpo):
        return a.ingest('outlook', [mail('9', ogg, corpo)])[0]

    def test_tipo_a_regole_nel_prompt_e_salvato(self):
        llm = RecLLM()
        a, _ = make(llm)
        pid = a.ingest('outlook', [mail('9', 'Conferma appuntamento', 'Puoi confermare la visita di giovedi?')])[0]
        bid = a.make_draft(pid)
        self.assertIn('Tipo di risposta: conferma', llm.systems[-1])
        self.assertNotIn('TIPO:', llm.systems[-1])
        self.assertEqual(a.db.one('SELECT tipo FROM bozze WHERE id=?', (bid,))['tipo'], 'conferma')
        self.assertEqual(a.api('pratica', {'id': pid})['data']['bozze'][0]['tipo'], 'conferma')
        self.assertEqual(a._bozza_dict(a.db.one('SELECT * FROM bozze WHERE id=?', (bid,)))['tipo'], 'conferma')

    def test_incerto_sceglie_la_chiamata_di_scrittura(self):
        llm = RecLLM('TIPO: risposta_informativa\nCiao, ecco. Riccardo')
        a, _ = make(llm)
        pid = a.ingest('outlook', [mail('9', 'Ciao', 'Come va?')])[0]
        bid = a.make_draft(pid)
        self.assertIn('Scrivi come prima riga', llm.systems[-1])
        b = a.db.one('SELECT * FROM bozze WHERE id=?', (bid,))
        self.assertEqual(b['tipo'], 'risposta_informativa')
        self.assertTrue(b['testo'].startswith('Ciao, ecco'))
        # tipo inventato: scartato, il testo resta pulito
        llm.out = 'TIPO: boh\nTesto'
        b2 = a.db.one('SELECT * FROM bozze WHERE id=?', (a.make_draft(pid),))
        self.assertIsNone(b2['tipo'])
        self.assertEqual(b2['testo'], 'Testo')

    def test_revisione_usa_istruzione(self):
        llm = RecLLM()
        a, _ = make(llm)
        pid = a.ingest('outlook', [mail('9', 'Ciao', 'Come va?')])[0]
        bid = a.make_draft(pid)
        llm.out = 'No grazie, non posso. Riccardo'
        nid = a.revise_draft(bid, 'digli di no')
        self.assertIn('Tipo di risposta: rifiuto', llm.systems[-1])
        self.assertEqual(a.db.one('SELECT tipo FROM bozze WHERE id=?', (nid,))['tipo'], 'rifiuto')

    def test_migrazione_colonna(self):
        import sqlite3
        import tempfile
        p = os.path.join(tempfile.mkdtemp(), 'v.db')
        c = sqlite3.connect(p)
        c.execute('CREATE TABLE bozze(id INTEGER PRIMARY KEY AUTOINCREMENT, pratica_id INTEGER, testo TEXT, stato TEXT, creata TEXT)')
        c.commit()
        c.close()
        d = ac.DB(p)
        d.q("INSERT INTO bozze(pratica_id,testo,stato,creata,tipo) VALUES(1,'x','pronta','',NULL)")
        ac.DB(p).close()  # seconda apertura: ALTER gia' fatto, nessun errore
        d.close()


class TestRegistro(unittest.TestCase):
    def setUp(self):
        self.a, self.sent = make(FakeLLM())
        self.ids = self.a.ingest('outlook', [mail('1', 'Fattura energia', 'Importo 82,50 euro, scadenza 30/11/2026.'),
                                            mail('2', 'Convocazione assemblea', 'Assemblea il 25/11/2026. Fammi sapere se confermi. Testo segreto da non loggare')])

    def tipi(self):
        return [r['tipo'] for r in self.a.api('registro', {})['data']['righe']]

    def test_azioni_registrate(self):
        a = self.a
        p1, p2 = self.ids
        bid = a.make_draft(p1)
        a.handle_action('SEND_%d' % bid)
        bid2 = a.make_draft(p2)
        a.handle_action('DISCARD_%d' % bid2)
        a.api('sposta', {'id': p1, 'cartella': 'Bollette', 'conferma': True})
        a.api('cestina', {'id': p2, 'conferma': True})
        t = self.tipi()
        for x in ('risposta_inviata', 'bozza_scartata', 'mail_spostata', 'mail_cestinata'):
            self.assertIn(x, t)
        self.assertNotIn('pratica_chiusa', t)  # sposta/cestina non raddoppiano la riga
        a.api('chiudi', {'id': p1})
        self.assertEqual(self.tipi()[0], 'pratica_chiusa')
        tutto = json.dumps(a.api('registro', {})['data'])
        self.assertNotIn('segreto', tutto)
        self.assertNotIn('Ciao, ok', tutto)

    def test_nuova_stile_memoria(self):
        a = self.a
        a.graph.send_new = lambda *x: None
        a.invia_nuova('x@y.it', 'Oggetto nuovo', 'corpo privato')
        self.assertFalse(a.api('stile_azzera', {})['ok'])
        self.assertEqual(self.tipi().count('stile_azzera'), 0)
        a.api('stile_azzera', {'conferma': True})
        a.api('memoria_elimina', {'id': 'm1', 'conferma': True})
        t = self.tipi()
        self.assertEqual(t[:3], ['memoria_eliminata', 'stile_azzera', 'mail_inviata'])
        self.assertNotIn('corpo privato', json.dumps(a.api('registro', {})['data']))

    def test_invio_fallito_esito(self):
        a, _ = make(FakeLLM())
        def boom(*x):
            raise RuntimeError('no')
        a.graph.send_new = boom
        with self.assertRaises(RuntimeError):
            a.invia_nuova('x@y.it', 'Ogg', 'c')
        r = a.api('registro', {})['data']['righe'][0]
        self.assertEqual((r['tipo'], r['esito']), ('mail_inviata', 'errore'))

    def test_wallet(self):
        a = self.a
        self.assertFalse(a.api('wallet_approva', {'items': [{'id': 'U1'}]})['ok'])
        self.assertEqual(self.tipi(), [])
        self.assertTrue(a.api('wallet_approva', {'items': [{'id': 'U1'}, {'id': 'U2'}], 'conferma': True})['ok'])
        r = a.api('registro', {})['data']['righe'][0]
        self.assertEqual(r['tipo'], 'wallet_approvate')
        self.assertIn('2 spese', r['dettaglio'])

    def test_filtro_paginazione_e_tetto(self):
        a = self.a
        for i in range(1005):
            a.registra('prova' if i % 2 else 'altro', 'riga %d' % i)
        d = a.api('registro', {})['data']
        self.assertEqual(len(d['righe']), 100)
        self.assertTrue(d['altre'])
        self.assertEqual(d['totale'], 1000)
        self.assertEqual(d['righe'][0]['dettaglio'], 'riga 1004')
        p2 = a.api('registro', {'offset': 100, 'limit': 5000})['data']
        self.assertEqual(len(p2['righe']), 100)
        self.assertEqual(p2['righe'][0]['dettaglio'], 'riga 904')
        f = a.api('registro', {'tipo': 'prova'})['data']
        self.assertTrue(all(r['tipo'] == 'prova' for r in f['righe']))
        self.assertIn('prova', f['tipi'])
        self.assertFalse(a.api('registro', {'limit': 'x'})['ok'])
        self.assertEqual(a.db.one('SELECT COUNT(*) n FROM registro')['n'], 1000)


if __name__ == '__main__':
    unittest.main()


class TestSemafori(unittest.TestCase):
    def test_mail_con_semafori(self):
        a, _ = make()
        fn = lambda acc, m: a.ingest(acc, [m])
        fn('outlook', mail('1', 'Fattura luce da pagare entro il 30 novembre', 'Importo 80,00 euro. Puoi confermare?'))
        fn('outlook', mail('2', 'Ciao, come stai', 'Ci vediamo sabato.'))
        fn('outlook', mail('3', 'Black Friday: sconto 50%', 'Offerta', frm='Shop <promo@shop.it>'))
        fn('outlook', mail('4', 'Hai vinto un premio! Clicca qui', 'x', frm='Boh <x@y.it>'))
        fn('outlook', mail('5', 'Notifica accesso', 'x', frm='Banca <noreply@banca.it>'))
        r = a.api('mail', {})['data']
        sem = {x['titolo']: x['semaforo'] for x in r['mail']}
        self.assertEqual(sem['Fattura luce da pagare entro il 30 novembre'], 'rosso')
        self.assertEqual(sem['Ciao, come stai'], 'leggere')
        self.assertEqual(sem['Black Friday: sconto 50%'], 'pub')
        self.assertEqual(sem['Hai vinto un premio! Clicca qui'], 'spam')
        self.assertEqual(sem['Notifica accesso'], 'auto')
        self.assertEqual(r['mail'][0]['semaforo'], 'rosso')
        scarta = a.api('mail', {'filtro': 'scartare'})['data']['mail']
        self.assertEqual(len(scarta), 3)
        self.assertFalse(a.api('mail', {'filtro': 'xx'})['ok'])


class FakeWallet:
    def accounts(self):
        return [{'id': 'B', 'name': 'CONTO BBVA', 'balance': {'currentBalance': 100}},
                {'id': 'S', 'name': 'Home - Condominio', 'balance': {'currentBalance': -668.92}},
                {'id': 'X', 'name': 'Investimenti', 'excludeFromStats': True, 'balance': {'currentBalance': 5}}]

    def records(self, dal, al, **f):
        acc = f.get('accountId')
        if acc == 'S':
            return [{'recordDate': '2026-08-24T10:00:00Z', 'amount': {'value': 751.6}, 'note': 'Rata 4'},
                    {'recordDate': '2026-10-28T10:00:00Z', 'amount': {'value': -200}},
                    {'recordDate': '2026-09-28T10:00:00Z', 'amount': {'value': -200}}]
        if acc == 'B':
            return [{'recordDate': '2026-11-10T10:00:00Z', 'amount': {'value': -751.6}, 'accountName': 'CONTO BBVA',
                     'counterParty': 'Bonifico Condominio Lunigiana', 'category': {'name': 'Spese condominiali'}}]
        return [{'accountId': 'B', 'amount': {'value': -50}, 'category': {'name': 'Groceries'}},
                {'accountId': 'B', 'amount': {'value': -25}, 'category': {'name': 'Groceries'}},
                {'accountId': 'B', 'amount': {'value': -10}, 'category': {'name': 'Altro'}, 'transfer': {'type': 'paired'}},
                {'accountId': 'S', 'amount': {'value': -200}, 'category': {'name': 'Transfer'}},
                {'accountId': 'X', 'amount': {'value': -99}, 'category': {'name': 'Fondo'}},
                {'accountId': 'B', 'amount': {'value': 300}, 'category': {'name': 'Stipendio'}}]


class TestWallet(unittest.TestCase):
    def test_spese_e_condominio(self):
        a, _ = make()
        self.assertFalse(a.api('wallet', {})['ok'])
        a.wallet = FakeWallet()
        d = a.api('wallet', {})['data']
        self.assertEqual(d['totale'], 75.0)
        self.assertEqual(d['categorie'][0], {'nome': 'Groceries', 'importo': 75.0})
        c = a.api('wallet', {'cosa': 'condominio'})['data']
        self.assertEqual(c['accantonato'], 668.92)
        self.assertEqual(c['versamento_mensile'], 200)
        self.assertEqual(c['da_rilasciare'][0]['importo'], 751.6)
        self.assertFalse(a.api('wallet', {'mese': '2026-13'})['ok'])

    def test_scheda(self):
        a, _ = make()
        self.assertFalse(a.api('wallet_scheda', {})['ok'])
        a.wallet = FakeWallet()
        d = a.api('wallet_scheda', {})['data']
        self.assertEqual(d['spese']['totale'], 75.0)
        self.assertEqual(d['condominio']['accantonato'], 668.92)
        self.assertIn('totale', d['precedente'])
        self.assertNotIn('categorie', d['precedente'])
        self.assertEqual(a.api('wallet_scheda', {'mese': 'x'})['data']['mese'][:2], '20')

    def test_periodo_budget(self):
        from datetime import date
        self.assertEqual(ac.inizio_periodo(2026, 11), date(2026, 11, 27))   # venerdi'
        self.assertEqual(ac.inizio_periodo(2026, 12), date(2026, 12, 28))   # 27 domenica -> lunedi' 28
        self.assertEqual(ac.inizio_periodo(2027, 2), date(2027, 3, 1))      # 27 sabato -> lunedi' 1 marzo
        self.assertEqual(ac.periodo_budget(date(2026, 11, 20))[:2], (2026, 10))
        self.assertEqual(ac.periodo_budget(date(2026, 11, 27))[:2], (2026, 11))
        self.assertEqual(ac.periodo_budget(date(2026, 12, 27))[:2], (2026, 11))  # ancora nel periodo di novembre
        self.assertEqual(ac.periodo_budget(date(2026, 12, 28))[:2], (2026, 12))

    def test_da_verificare_e_approva(self):
        a, _ = make()
        a.wallet = FakeWallet()
        base = a.wallet.records

        def recs(dal, al, **f):
            r = list(base(dal, al, **f))
            if not f:
                r.append({'id': 'U1', 'accountId': 'B', 'recordState': 'uncleared', 'recordDate': '2026-11-19T00:00:00Z',
                          'amount': {'value': -5.6}, 'note': 'PAGO // Foorban', 'category': {'name': 'Restaurants'}})
            return r
        a.wallet.records = recs
        a.wallet.cambi = []
        a.wallet.set_categories = lambda items: a.wallet.cambi.extend(items)
        v = a.api('wallet_verifica', {})['data']
        self.assertEqual([x['id'] for x in v], ['U1'])
        self.assertFalse(a.api('wallet_approva', {'items': [{'id': 'U1'}]})['ok'])  # senza conferma
        r = a.api('wallet_approva', {'conferma': True, 'items': [{'id': 'U1', 'categoryId': 'C9'}]})['data']
        self.assertEqual((r['approvate'], r['categorie_cambiate']), (1, 1))
        self.assertEqual(a.wallet.cambi, [{'id': 'U1', 'categoryId': 'C9'}])
        self.assertEqual(a.api('wallet_verifica', {})['data'], [])

    def test_intenti_wallet(self):
        i = ac.chat_intent('quanto ho speso a ottobre?', NOW)
        self.assertEqual((i['tipo'], i['mese_n']), ('spese', 10))
        self.assertEqual(ac.chat_intent('a che punto è la rata del condominio', NOW)['tipo'], 'condominio')
        self.assertEqual(ac.chat_intent('ricordami di pagare la rata domani', NOW)['tipo'], 'promemoria')


class TestCestinaMail(unittest.TestCase):
    def test_dettaglio_e_cestina(self):
        a, _ = make()
        a.graph.message_body = lambda gid: 'Testo della newsletter'
        a.ingest('outlook', [mail('3', 'Black Friday: sconto 50%', 'Offerta', frm='Shop <noreply@shop.it>')])
        k = [x for x in a.api('mail', {})['data']['mail'] if x['semaforo'] == 'pub'][0]['key']
        d = a.api('mail_dettaglio', {'key': k})['data']
        self.assertIn('newsletter', d['corpo'])
        self.assertFalse(a.api('mail_cestina', {'keys': [k]})['ok'])  # senza conferma
        self.assertEqual(a.graph.calls, [])
        r = a.api('mail_cestina', {'keys': [k], 'conferma': True})
        self.assertEqual(r['data']['cestinate'], 1)
        self.assertEqual(a.graph.calls, [('trash', 'G3')])
        self.assertFalse([x for x in a.api('mail', {})['data']['mail'] if x['key'] == k])


class TestSplitwise(unittest.TestCase):
    def test_saldi(self):
        a, _ = make()
        self.assertFalse(a.api('splitwise', {})['ok'])

        class FS:
            def friends(self):
                return [{'first_name': 'Marco', 'last_name': 'R', 'balance': [{'currency_code': 'EUR', 'amount': '25.5'}]},
                        {'first_name': 'Anna', 'balance': [{'currency_code': 'EUR', 'amount': '-10.0'}]},
                        {'first_name': 'Zero', 'balance': [{'currency_code': 'EUR', 'amount': '0.0'}]}]
        a.splitwise = FS()
        d = a.api('splitwise', {})['data']
        self.assertEqual((d['totale_credito'], d['totale_debito']), (25.5, 10.0))
        self.assertEqual(d['ti_devono'][0]['nome'], 'Marco R')
        self.assertEqual(ac.chat_intent('chi mi deve dei soldi?', NOW)['tipo'], 'splitwise')


class TestSplitwiseWallet(unittest.TestCase):
    def test_da_wallet(self):
        a, _ = make()

        class FW:
            def accounts(self):
                return [{'id': 'SP', 'name': 'SPLITWISE - OTHERS', 'balance': {'currentBalance': -41.4}}]

            def records(self, dal, al, **f):
                return [{'recordDate': '2026-11-13T11:00:00Z', 'amount': {'value': 4.25}, 'note': 'Apple'}]
        a.wallet = FW()
        d = a.api('splitwise', {})['data']
        self.assertEqual((d['fonte'], d['saldo']), ('wallet', -41.4))
        self.assertEqual(d['ultimi'][0]['nota'], 'Apple')


class TestMascheraEWalletCategorie(unittest.TestCase):
    def test_maschera_reversibile(self):
        mp = {}
        t = ac.mask_reversibile('Scrivi a mario@x.it, IBAN IT60X0542811101000000123456, CF RSSMRA85T10A562S, tel 333 123 4567, importo 80,50', mp)
        for orig in ('mario@x.it', 'IT60X0542811101000000123456', 'RSSMRA85T10A562S', '333 123 4567'):
            self.assertNotIn(orig, t)
        self.assertIn('80,50', t)
        self.assertEqual(ac.smaschera(t, mp).count('mario@x.it'), 1)

    def test_gen_non_manda_dati_in_chiaro(self):
        visti = []

        class L:
            def generate(self, system, prompt, want_json=False, purpose='chat'):
                visti.append(prompt)
                return 'Risposto a ' + prompt.split('a ')[1].split(' ')[0]
        a, _ = make(llm=L())
        a.settings['usa_ia'] = True
        out = a._gen('sys', 'scrivi a mario@x.it ora', False, 'chat')
        self.assertNotIn('mario@x.it', visti[0])
        self.assertIn('mario@x.it', out)

    def test_intent_categorizza_non_e_spese(self):
        self.assertEqual(ac.chat_intent('Ci sono spese nuove da categorizzare?', NOW)['tipo'], 'categorizza')
        self.assertEqual(ac.chat_intent('quanto ho speso a ottobre?', NOW)['tipo'], 'spese')

    def test_proposte_e_applicazione(self):
        a, _ = make()
        patched = []

        class FW:
            def accounts(self):
                return [{'id': 'B', 'name': 'CONTO BBVA', 'balance': {'currentBalance': 1}}]

            def categories(self):
                return [{'id': 'C1', 'name': 'Groceries'}, {'id': 'C2', 'name': 'Shopping'}]

            def records(self, dal, al, **f):
                if f.get('categoryId') == 'unknown':
                    return [{'id': 'R1', 'accountId': 'B', 'recordDate': '2026-11-19T10:00:00Z', 'amount': {'value': -45.2},
                             'counterParty': 'ESSELUNGA 123'},
                            {'id': 'R2', 'accountId': 'B', 'recordDate': '2026-11-19T10:00:00Z', 'amount': {'value': -9.0},
                             'counterParty': 'Negozio X'}]
                return [{'id': 'S1', 'accountId': 'B', 'recordDate': '2026-10-01T10:00:00Z', 'amount': {'value': -30},
                         'counterParty': 'ESSELUNGA 456', 'category': {'id': 'C1', 'name': 'Groceries'}}]

            def set_categories(self, items):
                patched.extend(items)
                return {}
        a.wallet = FW()
        r = a.api('wallet_categorie', {})['data']
        self.assertEqual((r[0]['cat_nome'], r[0]['fonte']), ('Groceries', 'storia'))
        self.assertIsNone(r[1]['cat_id'])
        self.assertFalse(a.api('wallet_categorie_applica', {})['ok'])
        self.assertEqual(patched, [])
        self.assertEqual(a.api('wallet_categorie_applica', {'conferma': True})['data']['applicate'], 1)
        self.assertEqual(patched, [{'id': 'R1', 'categoryId': 'C1'}])


class TestRicategorizza(unittest.TestCase):
    def _w(self):
        a, _ = make()
        patched = []

        class FW:
            def accounts(self):
                return [{'id': 'B', 'name': 'CONTO BBVA', 'balance': {'currentBalance': 1}}]

            def categories(self):
                return [{'id': 'C1', 'name': 'Spesa'}, {'id': 'T', 'name': 'Transfer'}]

            def records(self, dal, al, **f):
                return [{'id': 'R1', 'accountId': 'B', 'recordDate': '2026-11-19T10:00:00Z', 'amount': {'value': -45.2},
                         'counterParty': 'ESSELUNGA 123', 'category': {'id': 'C9', 'name': 'Shopping'}},
                        {'id': 'R2', 'accountId': 'B', 'recordDate': '2026-11-18T10:00:00Z', 'amount': {'value': -9.0},
                         'counterParty': 'Bar Roma'},
                        {'id': 'R3', 'accountId': 'B', 'recordDate': '2026-11-17T10:00:00Z', 'amount': {'value': -1.0},
                         'counterParty': 'Esselunga', 'transfer': {'type': 'paired'}}]

            def set_categories(self, items):
                patched.extend(items)
                return {}
        a.wallet = FW()
        return a, patched

    def test_cerca_e_elenco(self):
        a, _ = self._w()
        self.assertFalse(a.api('wallet_cerca', {'q': 'e'})['ok'])
        r = a.api('wallet_cerca', {'q': 'esselunga'})['data']
        self.assertEqual([x['id'] for x in r['movimenti']], ['R1'])  # il giroconto e' escluso
        self.assertEqual(r['movimenti'][0]['cat_nome'], 'Shopping')
        self.assertEqual([c['nome'] for c in a.api('wallet_categorie_elenco', {})['data']], ['Spesa'])

    def test_cambia_categoria_gia_presente(self):
        a, patched = self._w()
        self.assertFalse(a.api('wallet_ricategorizza', {'ids': ['R1'], 'categoryId': 'C1'})['ok'])  # senza conferma
        self.assertFalse(a.api('wallet_ricategorizza', {'conferma': True, 'ids': ['R1'], 'categoryId': 'T'})['ok'])  # Transfer no
        self.assertEqual(patched, [])
        r = a.api('wallet_ricategorizza', {'conferma': True, 'ids': ['R1', 'R2'], 'categoryId': 'C1'})['data']
        self.assertEqual((r['cambiati'], r['categoria']), (2, 'Spesa'))
        self.assertEqual(patched, [{'id': 'R1', 'categoryId': 'C1'}, {'id': 'R2', 'categoryId': 'C1'}])


class TestSparite(Base):
    def test_segnala_e_chiude(self):
        class G:
            def dove_e(self, gid):
                return {'g1': 'sparita', 'g2': 'altrove'}.get(gid, 'inbox')
        a = self.a
        a.graph = G()
        n0 = len(a.db.all("SELECT id FROM pratiche WHERE stato!='chiusa'"))
        a.db.q("UPDATE messaggi SET account='outlook', ricevuto=?, meta=? WHERE key=(SELECT msg_key FROM pratiche WHERE id=?)",
               (a.now().isoformat(timespec='seconds'), json.dumps({'graph_id': 'g1'}), self.p1))
        t = a.controlla_sparite(forza=True)
        self.assertEqual([x['id'] for x in t], [self.p1])
        self.assertEqual(t[0]['dove'], 'sparita')
        self.assertFalse(a.api('sparite_chiudi', {})['ok'])  # senza conferma
        self.assertEqual(a.api('sparite', {})['data'][0]['id'], self.p1)
        self.assertEqual(a.api('decisioni', {})['data']['sparite'][0]['id'], self.p1)
        r = a.api('sparite_chiudi', {'conferma': True, 'ids': [self.p1]})
        self.assertTrue(r['ok'])
        self.assertEqual(len(a.db.all("SELECT id FROM pratiche WHERE stato!='chiusa'")), n0 - 1)
        self.assertEqual(a.api('sparite', {})['data'], [])

    def test_se_outlook_non_risponde_non_segnala(self):
        class G:
            def dove_e(self, gid):
                raise RuntimeError('rete')
        a = self.a
        a.graph = G()
        a.db.q("UPDATE messaggi SET account='outlook', ricevuto=?, meta=? WHERE key=(SELECT msg_key FROM pratiche WHERE id=?)",
               (a.now().isoformat(timespec='seconds'), json.dumps({'graph_id': 'g1'}), self.p1))
        self.assertEqual(a.controlla_sparite(forza=True), [])


class TestCercaPosta(Base):
    def test_cerca_per_parole_in_oggetto_e_testo(self):
        r = self.a.cerca_posta('fattura energia')
        self.assertEqual(len(r), 1)
        self.assertIn('Fattura', r[0]['oggetto'])
        self.assertIn('82,50', r[0]['estratto'])
        self.assertEqual(self.a.cerca_posta('assemblea')[0]['oggetto'][:12], 'Convocazione')
        self.assertEqual(self.a.cerca_posta('inesistentexyz'), [])
        self.assertEqual(self.a.cerca_posta('a'), [])


class TestHome(unittest.TestCase):
    def test_home_unisce_oggi_e_stato(self):
        a, _ = make()
        d = a.api('home', {})['data']
        self.assertIn('today', d)
        self.assertIn('status', d)
        self.assertIn('briefing', d['today'])


NDR = ("Your message to mario@esempio.it couldn't be delivered.\n"
       "Remote Server returned '550 5.7.501 Access denied, spam abuse detected (AS(130))'\n"
       "Subject: Preventivo cucina")


class GraphInvio(FakeGraph):
    def __init__(self):
        super().__init__()
        self.inviate = []

    def send_new(self, to, oggetto, testo):
        self.inviate.append((to, oggetto, testo))


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


class FollowBase(unittest.TestCase):
    def setUp(self):
        self.clock = Clock(datetime(2026, 11, 18, 10, 0))
        self.a = ac.Assistant(ac.DB(':memory:'), FakeLLM(), {'nome': 'Riccardo', 'firma': 'Riccardo'},
                              {'outlook': lambda *x: None}, {}, now=self.clock, log=lambda *x: None)
        self.a.graph = GraphInvio()

    def giorno(self, n):
        self.clock.t = datetime(2026, 11, 18, 10, 0) + timedelta(days=n)

    def invia(self, to='mario@esempio.it', ogg='Preventivo cucina'):
        self.a.invia_nuova(to, ogg, 'Ciao Mario, mi mandi il preventivo? Riccardo')
        return self.a.db.one("SELECT * FROM pratiche ORDER BY id DESC LIMIT 1")


class TestRimbalzi(FollowBase):
    def test_rimbalzo_non_crea_pratica_ed_e_rosso(self):
        self.a.ingest('outlook', [mail('9', 'Undeliverable: Preventivo cucina', NDR,
                                       frm='Microsoft Outlook <postmaster@outlook.com>')])
        self.assertEqual(self.a.db.one('SELECT COUNT(*) n FROM pratiche')['n'], 0)
        r = self.a.api('mail', {'filtro': 'vedere'})['data']
        self.assertEqual(len(r['mail']), 1)
        x = r['mail'][0]
        self.assertEqual(x['semaforo'], 'rimbalzo')
        self.assertEqual(x['etichetta'], 'Non consegnata')
        self.assertEqual(x['rimbalzo']['destinatario'], 'mario@esempio.it')
        self.assertIn('Microsoft', x['rimbalzo']['motivo'])
        self.assertEqual(r['conteggi'], {'rimbalzo': 1})
        d = self.a.api('mail_dettaglio', {'key': x['key']})['data']
        self.assertEqual(d['rimbalzo']['codice'], '550 5.7.501 AS(130)')

    def test_mail_normale_non_e_rimbalzo(self):
        self.a.ingest('outlook', [mail('3', 'Undeliverable?', 'Ciao, ti e\' arrivata la mia mail? Fammi sapere.')])
        self.assertEqual(self.a.db.one("SELECT COUNT(*) n FROM messaggi WHERE categoria='rimbalzo'")['n'], 0)

    def test_collega_alla_pratica_inviata_e_segnala_invio_fallito(self):
        p = self.invia()
        self.assertEqual(p['stato'], 'in_attesa')
        self.giorno(1)
        self.a.ingest('outlook', [mail('9', 'Undeliverable: Preventivo cucina', NDR,
                                       frm='Microsoft Outlook <postmaster@outlook.com>')])
        m = self.a.db.one("SELECT * FROM messaggi WHERE categoria='rimbalzo'")
        self.assertEqual(m['pratica_id'], p['id'])
        c = self.a.api('pratica', {'id': p['id']})['data']['card']
        self.assertTrue(c['invio_fallito'])
        self.assertIn('Microsoft', c['motivo_rimbalzo'])
        self.assertEqual(c['stato'], 'da_fare')
        # niente solleciti per un invio mai arrivato
        self.giorno(20)
        self.assertEqual(self.a.prepara_solleciti(), [])

    def test_brief_cita_il_rimbalzo_una_volta(self):
        self.a.ingest('outlook', [mail('9', 'Undeliverable', NDR, frm='Microsoft Outlook <postmaster@outlook.com>')])
        b = self.a.build_brief(self.clock())
        self.assertIn('Mail non consegnate', b['text'])
        self.assertIn('mario@esempio.it', b['text'])
        self.a.mark_brief_sent(self.clock(), b['due_ids'])
        self.assertNotIn('Mail non consegnate', self.a.build_brief(self.clock())['text'])


class TestFollowUp(FollowBase):
    def test_invia_nuova_crea_pratica_in_attesa_nascosta_nella_posta(self):
        p = self.invia()
        self.assertEqual(p['stato'], 'in_attesa')
        self.assertEqual(self.a.graph.inviate[0][0], 'mario@esempio.it')
        at = self.a._attesa_get(p['id'])
        self.assertEqual(at['fino'], '2026-11-22')  # 4 giorni di default
        self.assertEqual(self.a.api('mail', {})['data']['totale'], 0)
        # stesso destinatario e oggetto: aggiorna, non duplica
        self.invia()
        self.assertEqual(self.a.db.one('SELECT COUNT(*) n FROM pratiche')['n'], 1)

    def test_giorni_sollecito_impostazione(self):
        self.assertEqual(self.a.api('settings_get')['data']['giorni_sollecito'], 4)
        self.assertTrue(self.a.api('settings_set', {'conferma': True, 'key': 'giorni_sollecito', 'value': 2})['ok'])
        self.assertEqual(self.a.setting('giorni_sollecito'), 2)
        for v in (0, 31, 'x', True, 2.5):
            self.assertFalse(self.a.api('settings_set', {'conferma': True, 'key': 'giorni_sollecito', 'value': v})['ok'], v)
        self.assertEqual(self.a.setting('giorni_sollecito'), 2)
        p = self.invia()
        self.assertEqual(self.a._attesa_get(p['id'])['fino'], '2026-11-20')

    def test_risposta_SEND_registra_attesa(self):
        ids = self.a.ingest('outlook', [mail('1', 'Convocazione assemblea', 'Assemblea il 25/11/2026. Fammi sapere se confermi.')])
        bid = self.a.make_draft(ids[0])
        self.a.senders['outlook'] = lambda meta, subj, to, body: None
        r = self.a.api('bozza', {'azione': 'send', 'id': bid, 'conferma': True})
        self.assertTrue(r['ok'])
        at = self.a._attesa_get(ids[0])
        self.assertEqual(at['to'], ['mario@esempio.it'])
        self.assertEqual(at['fino'], '2026-11-22')

    def test_nessun_sollecito_prima_della_data(self):
        self.invia()
        self.giorno(3)
        self.assertEqual(self.a.prepara_solleciti(), [])

    def test_sollecito_una_sola_bozza_mai_inviata_da_sola(self):
        p = self.invia()
        self.giorno(5)
        self.assertEqual(self.a.prepara_solleciti(), [p['id']])
        self.assertEqual(self.a.prepara_solleciti(), [])  # una sola volta
        bozze = self.a.db.all('SELECT * FROM bozze WHERE pratica_id=?', (p['id'],))
        self.assertEqual(len(bozze), 1)
        self.assertEqual(bozze[0]['stato'], 'pronta')
        self.assertEqual(len(self.a.graph.inviate), 1)  # solo l'invio originale
        b = self.a.build_brief(self.clock())
        self.assertIn('non ha risposto da 5 giorni', b['text'])
        self.a.mark_brief_sent(self.clock(), b['due_ids'])
        self.assertNotIn('non ha risposto', self.a.build_brief(self.clock())['text'])  # citato una volta

    def test_sollecito_usa_contesto_e_maschera(self):
        class Spia(FakeLLM):
            prompt = ''

            def generate(self, system, prompt, want_json=False, purpose='analisi'):
                Spia.prompt = prompt
                return 'Ciao Mario, ci sei? Riccardo'
        self.a.llm = Spia()
        self.a.ingest('outlook', [mail('1', 'Info', 'Ti scrivo da 0471 123456', date='2026-11-10T09:00:00')])
        self.a.invia_nuova('mario@esempio.it', 'Preventivo', 'Chiamami al 333 1234567')
        self.giorno(5)
        self.a.prepara_solleciti()
        self.assertNotIn('333 1234567', Spia.prompt)
        self.assertIn('non ha risposto', Spia.prompt)

    def test_invio_sollecito_e_nuova_attesa(self):
        p = self.invia()
        self.giorno(5)
        self.a.prepara_solleciti()
        bid = self.a.db.one('SELECT id FROM bozze WHERE pratica_id=?', (p['id'],))['id']
        r = self.a.api('bozza', {'azione': 'send', 'id': bid, 'conferma': True})
        self.assertTrue(r['ok'])
        self.assertEqual(len(self.a.graph.inviate), 2)  # parte solo dopo l'azione esplicita
        self.assertEqual(self.a.graph.inviate[1][0], 'mario@esempio.it')
        at = self.a._attesa_get(p['id'])
        self.assertEqual(at['sollecito'], '2026-11-23')
        self.assertEqual(at['fino'], '2026-11-27')
        self.giorno(8)
        self.assertEqual(self.a.prepara_solleciti(), [])  # non prima di altri 4 giorni
        self.giorno(9)
        self.assertEqual(self.a.prepara_solleciti(), [p['id']])

    def test_bozza_scartata_non_si_ripete_subito(self):
        p = self.invia()
        self.giorno(5)
        self.a.prepara_solleciti()
        bid = self.a.db.one('SELECT id FROM bozze WHERE pratica_id=?', (p['id'],))['id']
        self.a.api('bozza', {'azione': 'discard', 'id': bid})
        self.giorno(6)
        self.assertEqual(self.a.prepara_solleciti(), [])

    def test_se_risponde_niente_sollecito(self):
        p = self.invia()
        self.giorno(5)
        self.a.ingest('outlook', [mail('5', 'Re: Preventivo cucina', 'Ecco il preventivo.', date='2026-11-21T09:00:00')])
        self.assertEqual(self.a.prepara_solleciti(), [])
        self.assertIsNone(self.a._attesa_get(p['id']))

    def test_pratica_chiusa_niente_sollecito(self):
        p = self.invia()
        self.a.close_pratica(p['id'])
        self.giorno(9)
        self.assertEqual(self.a.prepara_solleciti(), [])
