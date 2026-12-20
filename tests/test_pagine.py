"""Pagine condivisibili: token mai salvato, scadenza, revoca, 404 identici, intestazioni, XSS, anonimizzazione, server GET."""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
sys.path.insert(0, os.path.dirname(__file__))
import pagine as PG  # noqa: E402
import api_pagine as AP  # noqa: E402
import libreria as LB  # noqa: E402
import server_persone as SP  # noqa: E402
import test_uscita as TU  # noqa: E402


class Orologio:
    def __init__(self):
        self.t = datetime(2026, 12, 20, 12, 0, 0)

    def __call__(self):
        return self.t


def _pg():
    kv, ck = TU.KV(), Orologio()
    return PG.Pagine(kv.get, kv.set, ck), kv, ck


class Motore(unittest.TestCase):
    def test_token_non_salvato_e_pagina_servita_con_intestazioni(self):
        p, kv, _ = _pg()
        v, tok = p.crea('Viaggio', '# Roma\n- museo\n- cena', 'testo')
        self.assertNotIn(tok, json.dumps(kv.d))
        st, corpo, h = p.servi(tok, {}, '1.1.1.1')
        self.assertEqual(st, 200)
        hd = dict(h)
        self.assertIn("default-src 'none'", hd['Content-Security-Policy'])
        self.assertEqual(hd['Cache-Control'], 'no-store')
        self.assertEqual(hd['Referrer-Policy'], 'no-referrer')
        self.assertIn(b'<li>museo</li>', corpo)
        self.assertNotIn(b'<script', corpo)
        self.assertNotIn(b'http', corpo)
        self.assertEqual(p.elenco()[0]['visite'], 1)
        self.assertNotIn('token_hash', p.elenco()[0])

    def test_404_identici_per_sconosciuto_scaduto_revocato(self):
        p, _, ck = _pg()
        _, t1 = p.crea('A', 'testo', giorni=1)
        _, t2 = p.crea('B', 'testo')
        p.revoca(p.elenco()[0]['id'])           # B
        ck.t += timedelta(days=2)               # A scade
        r = [p.servi(t, {}, '2.2.2.2') for t in (t1, t2, 'x' * 43)]
        self.assertTrue(all(x == r[0] for x in r))
        self.assertEqual(r[0][0], 404)

    def test_limite_tentativi(self):
        p, _, _ = _pg()
        for _i in range(PG.MAX_MANCATI):
            p.servi('a' * 43, {}, '3.3.3.3')
        self.assertEqual(p.servi('a' * 43, {}, '3.3.3.3')[0], 429)
        _, tok = p.crea('A', 'ok')
        self.assertEqual(p.servi(tok, {}, '4.4.4.4')[0], 200)   # un altro indirizzo non e' toccato

    def test_xss_escape(self):
        p, _, _ = _pg()
        _, tok = p.crea('<img src=x onerror=alert(1)>', '<script>alert(1)</script>\n[x](javascript:alert(1))\n| a | <b> |\n| - | - |\n| 1 | <i> |')
        corpo = p.servi(tok, {}, 'x')[1].decode()
        self.assertNotIn('<script>', corpo)
        self.assertNotIn('<img', corpo)
        self.assertNotIn('<i>', corpo)
        self.assertIn('&lt;script&gt;', corpo)
        self.assertNotIn('href=', corpo)

    def test_funnel_e_pubbliche(self):
        p, _, _ = _pg()
        _, priv = p.crea('P', 'x')
        self.assertEqual(p.servi(priv, {'Tailscale-Funnel-Request': '?1'}, 'i')[0], 404)
        _, pub = p.crea('Q', 'x', pubblica=True)
        self.assertEqual(p.servi(pub, {'Tailscale-Funnel-Request': '?1'}, 'i')[0], 404)    # opzione spenta
        p.imposta_pubbliche(True)
        self.assertEqual(p.servi(pub, {'Tailscale-Funnel-Request': '?1'}, 'i')[0], 200)
        self.assertEqual(p.servi(priv, {'Tailscale-Funnel-Request': '?1'}, 'i')[0], 404)
        p.imposta_pubbliche(False)
        self.assertEqual(p.servi(pub, {}, 'i')[0], 404)

    def test_durata_limiti_e_vuoto(self):
        p, _, _ = _pg()
        v, _t = p.crea('A', 'x', giorni=999)
        self.assertLessEqual((datetime.fromisoformat(v['scade']) - datetime(2026, 12, 20, 12)).days, PG.TTL_MAX)
        v, _t = p.crea('A', 'x', giorni=99, pubblica=True)
        self.assertLessEqual((datetime.fromisoformat(v['scade']) - datetime(2026, 12, 20, 12)).days, PG.TTL_MAX_PUBBLICA)
        with self.assertRaises(ValueError):
            p.crea('A', '   ')

    def test_profili_separati(self):
        a, _, _ = _pg()
        b, _, _ = _pg()
        _, tok = a.crea('A', 'x')
        self.assertEqual(b.servi(tok, {}, 'i')[0], 404)


class App(AP.PagineMixin):
    def __init__(self):
        self.kv = TU.KV()
        self.args = {}
        self.db = type('D', (), {'kv_get': self.kv.get, 'kv_set': self.kv.set})()
        self.rad = tempfile.mkdtemp()
        self.log_ = []
        self._lib_obj = LB.Libreria(self.kv.get, self.kv.set, self.rad)

    def registra(self, *a, **k):
        self.log_.append(a)

    def _lib(self):
        return self._lib_obj

    def _lib_sincronizza(self):
        pass

    def aggiungi_file(self, titolo, testo):
        rel = 'a/%s.md' % len(self.log_)
        os.makedirs(os.path.join(self.rad, 'a'), exist_ok=True)
        with open(os.path.join(self.rad, rel), 'w', encoding='utf-8') as f:
            f.write(testo)
        return self._lib().registra(titolo, 'report', 'test', 'j', rel)['id']


class Comandi(unittest.TestCase):
    def setUp(self):
        self.a = App()
        self.a.kv.set(AP.KV_BASE, 'https://pi.tail1234.ts.net:8443')

    def _crea(self, **k):
        arg = {'fonte': 'testo', 'titolo': 'Viaggio', 'testo': 'Cena con Mario Rossi, tel 333 1234567', 'giorni': 3}
        arg.update(k)
        an = self.a.pagine_anteprima(arg)
        self.assertTrue(an['ok'], an)
        arg.update({'impronta': an['data']['impronta'], 'conferma': True})
        return arg, an['data']

    def test_anteprima_maschera_e_rivelazione_solo_ammessa(self):
        a = self.a
        arg = {'fonte': 'testo', 'testo': 'Scrivi a mario@x.it, chiama 333 1234567'}
        r = a.pagine_anteprima(arg)['data']
        for v in ('mario@x.it', '333 1234567'):
            self.assertNotIn(v, r['testo'])
        arg['rivela'] = ['EMAIL', 'IBAN', 'CARTA']
        r = a.pagine_anteprima(arg)['data']
        self.assertEqual(r['rivela'], [])
        self.assertNotIn('mario@x.it', r['testo'])
        self.assertFalse(a.pagine_anteprima({'fonte': 'testo', 'testo': 'IT60X0542811101000000123456'})['ok'])   # banca: fail-closed

    def test_salute_banca_fail_closed(self):
        r = self.a.pagine_anteprima({'fonte': 'testo', 'testo': 'Esito della visita e diagnosi del medico, terapia con farmaco'})
        self.assertFalse(r['ok'])

    def test_crea_richiede_conferma_impronta_e_base(self):
        a = self.a
        arg, _ = self._crea()
        self.assertFalse(a.pagine_crea(dict(arg, conferma=False))['ok'])
        self.assertFalse(a.pagine_crea(dict(arg, testo='altro testo'))['ok'])      # contenuto cambiato dopo l'anteprima
        a.kv.set(AP.KV_BASE, '')
        self.assertFalse(a.pagine_crea(arg)['ok'])
        a.kv.set(AP.KV_BASE, 'https://pi.tail1234.ts.net:8443')
        r = a.pagine_crea(arg)
        self.assertTrue(r['ok'], r)
        link = r['data']['link']
        self.assertTrue(link.startswith('https://pi.tail1234.ts.net:8443/p/'))
        self.assertNotIn(link.split('/p/')[1], json.dumps(a.kv.d))
        el = a.pagine_elenco()['data']['pagine']
        self.assertEqual(len(el), 1)
        self.assertNotIn(link.split('/p/')[1], json.dumps(el))
        st = a._pagine_get('/p/' + link.split('/p/')[1], {}, '1.2.3.4')
        self.assertEqual(st[0], 200)
        self.assertNotIn(b'333 1234567', st[1])
        self.assertTrue(a.pagine_revoca({'id': el[0]['id'], 'conferma': True})['ok'])
        self.assertEqual(a._pagine_get('/p/' + link.split('/p/')[1], {}, '1.2.3.4')[0], 404)

    def test_base_url_solo_https(self):
        self.assertFalse(self.a.pagine_config({'base_url': 'http://x.it', 'conferma': True})['ok'])
        self.assertFalse(self.a.pagine_config({'base_url': 'https://x.it/<script>', 'conferma': True})['ok'])
        self.assertTrue(self.a.pagine_config({'base_url': 'https://x.ts.net:8443', 'conferma': True})['ok'])

    def test_pubbliche_doppia_conferma_e_niente_rivelazioni(self):
        a = self.a
        self.assertFalse(a.pagine_config({'pubbliche': True, 'conferma': True})['ok'])
        self.assertTrue(a.pagine_config({'pubbliche': True, 'conferma': True, 'conferma_pubblica': True})['ok'])
        arg = {'fonte': 'testo', 'titolo': 'T', 'testo': 'Cena 45 euro con Mario Rossi', 'rivela': ['IMPORTO', 'NOME'], 'pubblica': True}
        an = a.pagine_anteprima(arg)['data']
        self.assertEqual(an['rivela'], [])
        self.assertEqual(an['livello'], 'rigoroso')
        arg.update({'impronta': an['impronta'], 'conferma': True})
        self.assertFalse(a.pagine_crea(arg)['ok'])                                  # manca conferma_pubblica
        arg['conferma_pubblica'] = True
        self.assertTrue(a.pagine_crea(arg)['ok'])
        a.pagine_config({'pubbliche': False, 'conferma': True})
        self.assertFalse(a.pagine_crea(arg)['ok'])

    def test_fonte_libreria_e_errori(self):
        a = self.a
        vid = a.aggiungi_file('Report', '# Luce\nconsumo alto')
        self.assertTrue(a.pagine_anteprima({'fonte': 'libreria', 'ref': vid})['ok'])
        self.assertFalse(a.pagine_anteprima({'fonte': 'libreria', 'ref': '../../etc/passwd'})['ok'])
        self.assertFalse(a.pagine_anteprima({'fonte': 'boh'})['ok'])
        self.assertFalse(a.pagine_anteprima({'fonte': 'pratica', 'ref': 'x'})['ok'])
        self.assertFalse(a.pagine_anteprima({'fonte': 'spese'})['ok'])    # nessun Wallet nel test: errore chiaro, non un crash

    def test_servi_interno_istanza(self):
        a = self.a
        arg, _ = self._crea()
        tok = a.pagine_crea(arg)['data']['link'].split('/p/')[1]
        self.assertTrue(a.pagine_servi_interno({'token': tok, 'ip': '1.1.1.1'})['ok'])
        self.assertFalse(a.pagine_servi_interno({'token': tok, 'funnel': True})['ok'])
        self.assertFalse(a.pagine_servi_interno({'token': 'x'})['ok'])


class Server(unittest.TestCase):
    def test_get_pagine_e_post_invariato(self):
        p, _, _ = _pg()
        _, tok = p.crea('Ciao', 'testo')
        srv = SP.crea_server(0, lambda d, ip: ({'ok': True}, 200), [], lambda *a: None, rotta_get=lambda pc, h, ip: p.servi(pc[3:], h, ip))
        porta = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            r = urllib.request.urlopen('http://127.0.0.1:%d/p/%s' % (porta, tok))
            self.assertEqual(r.status, 200)
            self.assertIn('Content-Security-Policy', r.headers)
            self.assertIn(b'Ciao', r.read())
            for pc in ('/p/', '/p', '/altro', '/p/' + 'z' * 43):
                with self.assertRaises(urllib.error.HTTPError) as c:
                    urllib.request.urlopen('http://127.0.0.1:%d%s' % (porta, pc))
                self.assertEqual(c.exception.code, 404)
            rq = urllib.request.Request('http://127.0.0.1:%d/lio' % porta, data=b'{"a":1}', method='POST')
            self.assertEqual(urllib.request.urlopen(rq).status, 200)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == '__main__':
    unittest.main()
