"""Feed della posta: schede, azioni (mai pagare/inviare), ricevute informative, profili separati, filtro in linguaggio naturale."""
import json
import os
import sys
import unittest
from datetime import date, datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
sys.path.insert(0, os.path.dirname(__file__))
import assistant_core as ac  # noqa: E402
import feed as F  # noqa: E402
import test_core as TC  # noqa: E402

NOW = datetime(2026, 12, 20, 10, 0)
MAILS = [
    ('k1', 'Netflix', 'info@netflix.com', 'Nuovo accesso al tuo account Netflix', 'Abbiamo rilevato un nuovo accesso da Windows a Milano il 20/12/2026 alle 09:30. Se non sei stato tu cambia la password.'),
    ('k2', 'Enel Energia', 'fatture@enel.it', 'La tua bolletta luce', 'Totale da pagare: 87,40 euro. Scadenza: 28/12/2026. IBAN IT60X0542811101000000123456'),
    ('k3', 'PayPal', 'service@paypal.it', 'Pagamento inviato a Roberta Vergani', 'Hai inviato un pagamento di 14,90 EUR a Roberta Vergani.'),
    ('k4', 'Zalando', 'news@zalando.it', 'Saldi fino al 50%', 'Scopri le offerte. Per annullare l\'iscrizione clicca qui.'),
]


def app():
    a, _ = TC.make(now=NOW)
    for i, (k, n, ad, o, c) in enumerate(MAILS):
        a.db.q("INSERT INTO messaggi(key, cross, account, uid, mittente, mittente_addr, oggetto, ricevuto, categoria, corpo, meta) "
               "VALUES(?,?,?,?,?,?,?,?,?,?,?)", (k, k, 'gmail', i, n, ad, o, '2026-12-20T0%d:00:00' % i, 'altro', c, '{}'))
    return a


class Feed(unittest.TestCase):
    def test_schede_e_tipi(self):
        r = app()._api_mail_feed({})
        self.assertTrue(r['ok'], r)
        tipi = {s['key']: s['tipo'] for s in r['data']['schede']}
        self.assertEqual(tipi['k1'], 'sicurezza')
        self.assertEqual(tipi['k2'], 'bolletta')
        info = {s['key'] for s in r['data']['informative']['schede']}
        self.assertIn('k3', info)
        self.assertNotIn('k3', tipi)
        self.assertEqual(r['data']['schede'][0]['key'], 'k1')

    def test_iban_mascherato(self):
        r = app()._api_mail_feed({})
        b = next(s for s in r['data']['schede'] if s['key'] == 'k2')
        self.assertNotIn('IT60X0542811101000000123456', json.dumps(b))

    def test_sicurezza_checklist_senza_scritture(self):
        a = app()
        r = a._api_mail_feed_azione({'key': 'k1', 'azione': 'facciamolo'})
        self.assertEqual(r['data']['tipo'], 'checklist')
        self.assertIsNone(a.db.kv_get('promemoria_coda'))

    def test_pagamento_solo_promemoria_con_conferma(self):
        a = app()
        r = a._api_mail_feed_azione({'key': 'k2', 'azione': 'facciamolo'})
        self.assertTrue(r['data']['serve_conferma'])
        self.assertFalse(a.db.kv_get('promemoria_coda'))
        r = a._api_mail_feed_azione({'key': 'k2', 'azione': 'facciamolo', 'conferma': True})
        self.assertTrue(r['ok'], r)
        self.assertEqual(len(json.loads(a.db.kv_get('promemoria_coda'))), 1)
        a._api_mail_feed_azione({'key': 'k2', 'azione': 'facciamolo', 'conferma': True})
        self.assertEqual(len(json.loads(a.db.kv_get('promemoria_coda'))), 1)  # niente doppioni

    def test_chiudi_richiede_conferma_e_nasconde(self):
        a = app()
        self.assertFalse(a._api_mail_feed_azione({'key': 'k2', 'azione': 'chiudi'})['ok'])
        a._api_mail_feed_azione({'key': 'k2', 'azione': 'chiudi', 'conferma': True})
        r = a._api_mail_feed({})
        self.assertNotIn('k2', [s['key'] for s in r['data']['schede']])

    def test_sicurezza_non_si_silenzia(self):
        a = app()
        self.assertFalse(a._api_mail_feed_azione({'key': 'k1', 'azione': 'non_importante', 'conferma': True})['ok'])

    def test_feedback_rende_informativo(self):
        a = app()
        a._api_mail_feed_azione({'key': 'k4', 'azione': 'non_importante', 'conferma': True})
        r = a._api_mail_feed({})
        self.assertIn('k4', {s['key'] for s in r['data']['informative']['schede']})

    def test_filtro_naturale_e_viste(self):
        a = app()
        r = a._api_mail_feed({'testo': 'solo bollette'})
        self.assertEqual({s['tipo'] for s in r['data']['schede']}, {'bolletta'})
        self.assertFalse(a._api_mail_feed_viste({'azione': 'salva', 'testo': 'solo bollette'})['ok'])
        v = a._api_mail_feed_viste({'azione': 'salva', 'testo': 'solo bollette', 'conferma': True})
        vid = v['data']['viste'][0]['id']
        r = a._api_mail_feed({'vista': vid})
        self.assertEqual({s['tipo'] for s in r['data']['schede']}, {'bolletta'})

    def test_profili_separati(self):
        a, b = app(), TC.make(now=NOW)[0]
        a._api_mail_feed_azione({'key': 'k2', 'azione': 'chiudi', 'conferma': True})
        self.assertEqual(b._api_mail_feed({})['data']['totale'], 0)

    def test_perche(self):
        r = app()._api_mail_feed_perche({'key': 'k1'})
        self.assertTrue(r['data']['perche'])


if __name__ == '__main__':
    unittest.main()
