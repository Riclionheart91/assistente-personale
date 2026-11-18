import json
import os
import sys
import unittest
from datetime import date, datetime, time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import assistant_core as ac  # noqa: E402

NOW = datetime(2026, 11, 18, 10, 0)  # mercoledi'


def mk(uid, subject, body, from_addr='mario@example.com', date_='2026-11-17T10:00:00', **kw):
    m = {'uid': str(uid), 'message_id': '<m%s@x>' % uid, 'from_name': 'Mario', 'from_addr': from_addr,
         'reply_to': '', 'subject': subject, 'date': date_, 'body': body, 'list_unsubscribe': False,
         'references': '', 'in_reply_to': '', 'to': 'me@example.com', 'attachments': [], 'graph_id': None}
    m.update(kw)
    return m


class FakeLLM:
    def __init__(self, analisi=None, bozza='Ciao Mario, ok!\nRiccardo', budget=True):
        self.analisi, self.bozza, self.budget, self.calls = analisi, bozza, budget, []

    def generate(self, system, prompt, want_json=False, purpose='analisi'):
        self.calls.append((purpose, prompt))
        if not self.budget:
            return None
        return self.analisi if purpose == 'analisi' else self.bozza


def make(llm=None, senders=None, settings=None, now=NOW):
    sent = []

    def sender(meta, subject, to, body):
        sent.append((meta, subject, to, body))
    a = ac.Assistant(ac.DB(':memory:'), llm, {'nome': 'Riccardo', 'firma': 'Riccardo'},
                     {'gmail': sender} if senders is None else senders, settings or {},
                     now=lambda: now, log=lambda *a: None)
    return a, sent


class TestOrari(unittest.TestCase):
    def test_silenzio(self):
        d = date(2026, 11, 18)
        self.assertTrue(ac.in_quiet_hours(datetime.combine(d, time(22, 0))))
        self.assertTrue(ac.in_quiet_hours(datetime.combine(d, time(23, 59))))
        self.assertTrue(ac.in_quiet_hours(datetime.combine(d, time(0, 0))))
        self.assertTrue(ac.in_quiet_hours(datetime.combine(d, time(7, 29))))
        self.assertFalse(ac.in_quiet_hours(datetime.combine(d, time(7, 30))))
        self.assertFalse(ac.in_quiet_hours(datetime.combine(d, time(21, 59))))

    def test_brief_time_settimana(self):
        atteso = [time(7, 30)] * 4 + [time(8, 30), time(9, 0), time(9, 0)]
        for i in range(7):
            self.assertEqual(ac.brief_time(date(2026, 11, 16 + i)), atteso[i])

    def test_brief_due(self):
        # venerdi' 20: non prima delle 8:30
        d = date(2026, 11, 20)
        self.assertFalse(ac.brief_due(datetime.combine(d, time(8, 0)), None))
        self.assertTrue(ac.brief_due(datetime.combine(d, time(8, 30)), None))
        self.assertFalse(ac.brief_due(datetime.combine(d, time(8, 30)), d))
        # sabato 21 alle 8:45 no, alle 9:00 si'
        d = date(2026, 11, 21)
        self.assertFalse(ac.brief_due(datetime.combine(d, time(8, 45)), None))
        self.assertTrue(ac.brief_due(datetime.combine(d, time(9, 0)), date(2026, 11, 20)))

    def test_zero_eccezioni_silenzio(self):
        for i in range(7):
            d = date(2026, 11, 16 + i)
            for t in (time(22, 0), time(23, 30), time(3, 0), time(7, 29)):
                n = datetime.combine(d, t)
                self.assertFalse(ac.brief_due(n, None))
                self.assertFalse(ac.can_notify(n))


class TestPromemoria(unittest.TestCase):
    def test_scalare(self):
        o = date(2026, 11, 1)
        ds = ac.reminder_dates(o, None)
        for d in (2, 4, 8, 15, 29):
            self.assertIn(date(2026, 11, d), ds)
        self.assertNotIn(date(2026, 11, 3), ds)
        self.assertTrue(ac.reminder_due(o, None, None, date(2026, 11, 2)))
        self.assertFalse(ac.reminder_due(o, None, date(2026, 11, 2), date(2026, 11, 3)))
        self.assertTrue(ac.reminder_due(o, None, date(2026, 11, 2), date(2026, 11, 4)))
        self.assertFalse(ac.reminder_due(o, None, None, date(2026, 11, 1)))

    def test_con_scadenza(self):
        ds = ac.reminder_dates(date(2026, 11, 10), date(2026, 11, 25))
        for d in (date(2026, 11, 18), date(2026, 11, 22), date(2026, 11, 24), date(2026, 11, 25),
                  date(2026, 11, 28), date(2026, 12, 1), date(2026, 12, 4)):
            self.assertIn(d, ds)

    def test_promemoria_saltato_recuperato(self):
        o = date(2026, 11, 1)
        self.assertTrue(ac.reminder_due(o, None, date(2026, 11, 2), date(2026, 11, 10)))


class TestTesto(unittest.TestCase):
    ref = date(2026, 11, 18)

    def test_date(self):
        self.assertEqual(ac.extract_dates('il 25/11/2026 alle 18', self.ref), [date(2026, 11, 25)])
        self.assertEqual(ac.extract_dates('entro 25-11-26', self.ref), [date(2026, 11, 25)])
        self.assertEqual(ac.extract_dates('assemblea 25 novembre', self.ref), [date(2026, 11, 25)])
        self.assertEqual(ac.extract_dates('5 novembre', self.ref), [date(2026, 11, 5)])
        self.assertEqual(ac.extract_dates('10 ottobre', self.ref), [date(2027, 10, 10)])
        self.assertEqual(ac.extract_dates('1 gennaio 2027', self.ref), [date(2027, 1, 1)])
        self.assertEqual(ac.extract_dates('31/02/2026 e 1.234,56', self.ref), [])

    def test_importi(self):
        self.assertEqual(ac.extract_amounts('Totale € 1.234,56 entro'), [1234.56])
        self.assertEqual(ac.extract_amounts('importo 45,90 euro'), [45.9])
        self.assertEqual(sorted(ac.extract_amounts('50 EUR e €7')), [7.0, 50.0])
        self.assertEqual(ac.extract_amounts('1234,56 €'), [1234.56])
        self.assertEqual(ac.extract_amounts('nessun importo, solo 12 mele'), [])

    def test_lingua(self):
        self.assertEqual(detect_lang_it(), 'it')
        self.assertEqual(ac.detect_lang('Hello, can you send me the invoice for this month? Thanks'), 'en')

    def test_sanitize(self):
        t = ac.sanitize('IBAN IT60X0542811101000000123456 codice 12345678901 ok')
        self.assertNotIn('0542811101', t)
        self.assertNotIn('12345678901', t)
        self.assertIn('[IBAN]', t)
        self.assertLessEqual(len(ac.sanitize('a' * 10000)), 3000)

    def test_oggetto_e_cross(self):
        self.assertEqual(ac.normalize_subject('Re: FWD: Fw:  Ciao  Mondo'), 'ciao mondo')
        a = mk(1, 'Fattura', 'x')
        b = mk(2, 'Fwd: Fattura', 'x')
        self.assertEqual(ac.cross_key(a), ac.cross_key(b))


def detect_lang_it():
    return ac.detect_lang('Ciao, puoi mandarmi la fattura di questo mese? Grazie')


class TestClassifica(unittest.TestCase):
    today = date(2026, 11, 18)

    def test_assemblea(self):
        c = ac.classify(mk(1, 'Convocazione assemblea', 'Assemblea condominiale il 25 novembre alle 18. '
                           'Puoi confermare la presenza?'), self.today)
        self.assertEqual(c['categoria'], 'pratica')
        self.assertTrue(c['richiede_risposta'])
        self.assertEqual(c['scadenza'], date(2026, 11, 25))

    def test_newsletter(self):
        m = mk(2, 'Offerte della settimana', 'Sconti!', from_addr='noreply@shop.it', list_unsubscribe=True)
        self.assertEqual(ac.classify(m, self.today)['categoria'], 'newsletter')

    def test_newsletter_con_parole_forti(self):
        m = mk(3, 'Fattura disponibile', 'Scadenza pagamento 30/11/2026, importo 89,90 euro.',
               from_addr='noreply@luce.it', list_unsubscribe=True)
        c = ac.classify(m, self.today)
        self.assertEqual(c['categoria'], 'pratica')
        self.assertFalse(c['richiede_risposta'])
        self.assertEqual(c['importo'], 89.9)
        self.assertEqual(c['scadenza'], date(2026, 11, 30))

    def test_due_ambiguo(self):
        c = ac.classify(mk(4, 'Foto', 'Ci vediamo tra due giorni, ecco le foto.'), self.today)
        self.assertEqual(c['categoria'], 'info')

    def test_inglese(self):
        c = ac.classify(mk(5, 'Invoice', 'Please confirm the payment before the deadline 2026-12-01 or 30/11/2026.'),
                        self.today)
        self.assertEqual(c['categoria'], 'pratica')
        self.assertTrue(c['richiede_risposta'])


ANALISI = json.dumps({'titolo': 'Assemblea condominio 25/11', 'azione': 'Confermare presenza',
                      'scadenza': '2026-11-25', 'importo': None, 'richiede_risposta': True, 'priorita': 'alta'})
MAIL = lambda uid=1: mk(uid, 'Convocazione assemblea', 'Assemblea il 25 novembre. Puoi confermare?')  # noqa: E731


class TestIngest(unittest.TestCase):
    def test_fallback_senza_ia(self):
        a, _ = make(llm=None)
        ids = a.ingest('gmail', [MAIL()])
        self.assertEqual(len(ids), 1)
        p = a.open_pratiche()[0]
        self.assertEqual(p['scadenza'], '2026-11-25')
        self.assertEqual(p['ia'], 0)
        self.assertEqual(a.pending_drafts(5), [])

    def test_con_llm_json(self):
        llm = FakeLLM(analisi='```json\n' + ANALISI + '\n```')
        a, _ = make(llm=llm)
        a.ingest('gmail', [MAIL()])
        p = a.open_pratiche()[0]
        self.assertEqual(p['titolo'], 'Assemblea condominio 25/11')
        self.assertEqual(p['priorita'], 'alta')
        self.assertEqual(p['ia'], 1)
        self.assertEqual(len(a.pending_drafts(5)), 1)

    def test_json_rotto_usa_regole(self):
        a, _ = make(llm=FakeLLM(analisi='boh'))
        a.ingest('gmail', [MAIL()])
        self.assertEqual(a.open_pratiche()[0]['ia'], 0)

    def test_budget_esaurito(self):
        a, _ = make(llm=FakeLLM(budget=False))
        ids = a.ingest('gmail', [MAIL()])
        self.assertEqual(len(ids), 1)
        self.assertEqual(a.pending_drafts(5), [])

    def test_email_vecchia_non_va_in_ia(self):
        llm = FakeLLM(analisi=ANALISI)
        a, _ = make(llm=llm)
        a.ingest('gmail', [mk(1, 'Convocazione', 'Puoi confermare?', date_='2026-08-01T10:00:00')])
        self.assertEqual([c for c in llm.calls if c[0] == 'analisi'], [])

    def test_ia_riceve_testo_sanificato(self):
        llm = FakeLLM(analisi=ANALISI)
        a, _ = make(llm=llm)
        a.ingest('gmail', [mk(1, 'Pagamento', 'Puoi pagare su IT60X0542811101000000123456 ?')])
        self.assertTrue(llm.calls)
        for _, pr in llm.calls:
            self.assertNotIn('0542811101', pr)

    def test_dedup_stessa_key_e_cross_account(self):
        a, _ = make(llm=None, senders={})
        self.assertEqual(len(a.ingest('gmail', [MAIL(1)])), 1)
        self.assertEqual(a.ingest('gmail', [MAIL(1)]), [])
        fwd = mk(9, 'Fwd: Convocazione assemblea', 'Assemblea il 25 novembre. Puoi confermare?')
        self.assertEqual(a.ingest('outlook', [fwd]), [])
        self.assertEqual(len(a.open_pratiche()), 1)
        r = a.db.one("SELECT corpo, categoria FROM messaggi WHERE key='outlook:9'")
        self.assertEqual((r['corpo'], r['categoria']), ('', 'duplicato'))

    def test_newsletter_senza_corpo(self):
        a, _ = make()
        a.ingest('gmail', [mk(1, 'Offerte', 'Sconti', from_addr='noreply@s.it', list_unsubscribe=True)])
        r = a.db.one("SELECT corpo, categoria FROM messaggi WHERE key='gmail:1'")
        self.assertEqual((r['corpo'], r['categoria']), ('', 'newsletter'))
        self.assertEqual(a.open_pratiche(), [])

    def test_limite_bozze_giornaliere(self):
        a, _ = make(llm=FakeLLM(analisi=ANALISI), settings={'max_auto_drafts_per_day': 1})
        a.ingest('gmail', [MAIL(1), mk(2, 'Altra convocazione', 'Puoi confermare?')])
        self.assertEqual(len(a.pending_drafts(5)), 1)
        self.assertEqual(len(a.open_pratiche()), 2)

    def test_riapre_pratica_in_attesa(self):
        a, _ = make(llm=FakeLLM(analisi=ANALISI))
        a.ingest('gmail', [MAIL(1)])
        bid = a.pending_drafts(1)[0]['id']
        a.handle_action('SEND_%d' % bid)
        self.assertEqual(a.open_pratiche()[0]['stato'], 'in_attesa')
        a.ingest('gmail', [mk(2, 'Re: Convocazione assemblea', 'Grazie, ricevuto.', references='<m1@x>',
                              in_reply_to='<m1@x>')])
        self.assertEqual(a.open_pratiche()[0]['stato'], 'da_fare')


class TestBozzeEAzioni(unittest.TestCase):
    def setUp(self):
        self.a, self.sent = make(llm=FakeLLM(analisi=ANALISI))
        self.a.ingest('gmail', [mk(1, 'Convocazione assemblea', 'Assemblea il 25 novembre. Puoi confermare?',
                                   reply_to='mario.reply@example.com')])
        self.d = self.a.pending_drafts(1)[0]

    def test_pending_drafts(self):
        self.assertEqual(self.d['to'], 'mario.reply@example.com')
        self.assertIn('Ciao Mario', self.d['testo'])

    def test_send(self):
        self.a.mark_draft_notified(self.d['id'])
        self.assertEqual(self.a.pending_drafts(5), [])
        r = self.a.handle_action('SEND_%d' % self.d['id'])
        self.assertTrue(r['ok'], r)
        meta, subj, to, body = self.sent[0]
        self.assertEqual(to, 'mario.reply@example.com')
        self.assertEqual(subj, 'Re: Convocazione assemblea')
        self.assertEqual(meta['message_id'], '<m1@x>')
        self.assertEqual(self.a.open_pratiche()[0]['stato'], 'in_attesa')
        self.assertFalse(self.a.handle_action('SEND_%d' % self.d['id'])['ok'])
        self.assertEqual(len(self.sent), 1)

    def test_send_fallito(self):
        def boom(*a):
            raise RuntimeError('smtp giu')
        self.a.senders['gmail'] = boom
        r = self.a.handle_action('SEND_%d' % self.d['id'])
        self.assertFalse(r['ok'])
        self.assertEqual(self.a.open_pratiche()[0]['stato'], 'da_fare')
        self.assertEqual(len(self.a.pending_drafts(5)), 1)

    def test_edit(self):
        self.a.llm.bozza = 'Versione corta'
        self.assertFalse(self.a.handle_action('EDIT_%d' % self.d['id'])['ok'])
        r = self.a.handle_action('EDIT_%d' % self.d['id'], 'piu\' breve')
        self.assertTrue(r['ok'])
        self.assertEqual(r['draft']['testo'], 'Versione corta')
        self.assertNotEqual(r['draft']['id'], self.d['id'])
        self.assertEqual([x['id'] for x in self.a.pending_drafts(5)], [r['draft']['id']])

    def test_discard(self):
        self.assertTrue(self.a.handle_action('DISCARD_%d' % self.d['id'])['ok'])
        self.assertEqual(self.a.pending_drafts(5), [])

    def test_close(self):
        self.assertTrue(self.a.handle_action('CLOSE_%d' % self.d['pratica_id'])['ok'])
        self.assertEqual(self.a.open_pratiche(), [])
        self.assertEqual(self.a.pending_drafts(5), [])

    def test_event_e_ignore(self):
        pid = self.d['pratica_id']
        ev = self.a.pending_events(5)
        self.assertEqual(ev[0]['pratica_id'], pid)
        self.a.mark_event_proposed(pid)
        self.assertEqual(self.a.pending_events(5), [])
        r = self.a.handle_action('EVENT_%d' % pid)
        self.assertEqual(r['event'], {'titolo': 'Assemblea condominio 25/11', 'scadenza': '2026-11-25'})
        self.assertEqual(self.a.db.one('SELECT evento FROM pratiche WHERE id=?', (pid,))['evento'], 2)
        self.assertTrue(self.a.handle_action('IGNORE_%d' % pid)['ok'])
        self.assertEqual(self.a.db.one('SELECT evento FROM pratiche WHERE id=?', (pid,))['evento'], 3)

    def test_azioni_sbagliate(self):
        self.assertFalse(self.a.handle_action('FOO_1')['ok'])
        self.assertFalse(self.a.handle_action('SEND_999')['ok'])
        self.assertFalse(self.a.handle_action('CLOSE_999')['ok'])
        self.assertFalse(self.a.handle_action('boh')['ok'])

    def test_todo_e_close_by_summary(self):
        p = self.a.open_pratiche()[0]
        s = self.a.todo_summary(p)
        self.assertEqual(s, 'Assemblea condominio 25/11 (#%d)' % p['id'])
        self.assertTrue(self.a.close_by_summary(s))
        self.assertFalse(self.a.close_by_summary(s))
        self.assertFalse(self.a.close_by_summary('senza id'))

    def test_status(self):
        st = self.a.status()
        self.assertEqual((st['aperte'], st['in_attesa'], st['bozze_pronte']), (1, 0, 1))


class TestBrief(unittest.TestCase):
    def test_vuoto(self):
        a, _ = make()
        b = a.build_brief(NOW)
        self.assertEqual(b['text'], 'Niente di urgente oggi.')
        self.assertEqual(b['due_ids'], [])

    def test_con_contenuti(self):
        a, _ = make(llm=FakeLLM(analisi=ANALISI))
        a.ingest('gmail', [MAIL()])
        a.queue_notification('Mail', 'arrivata di notte')
        b = a.build_brief(NOW)
        t = b['text']
        self.assertIn('In scadenza:', t)
        self.assertIn('il 25/11', t)
        self.assertIn('1 bozza da confermare', t)
        self.assertIn('Nuove da ieri:', t)
        self.assertIn('arrivata di notte', t)
        a.mark_brief_sent(NOW, b['due_ids'])
        self.assertEqual(a.db.all('SELECT * FROM coda'), [])
        self.assertEqual(a.status()['ultimo_briefing'], NOW.isoformat(timespec='seconds'))

    def test_promemoria_dovuti_una_volta(self):
        a, _ = make(llm=None)
        a.ingest('gmail', [MAIL()])
        dopo = datetime(2026, 11, 19, 7, 30)  # +1 giorno
        b = a.build_brief(dopo)
        self.assertEqual(len(b['due_ids']), 1)
        self.assertIn('Da fare:', b['text'])
        a.mark_brief_sent(dopo, b['due_ids'])
        self.assertEqual(a.build_brief(datetime(2026, 11, 19, 15, 0))['due_ids'], [])

    def test_scaduta(self):
        a, _ = make(llm=None)
        a.ingest('gmail', [MAIL()])
        b = a.build_brief(datetime(2026, 11, 27, 7, 30))
        self.assertIn('scaduta il 25/11', b['text'])


if __name__ == '__main__':
    unittest.main()
