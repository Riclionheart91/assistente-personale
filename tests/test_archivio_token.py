"""Archivio protetto dei token (valori FINTI): cifratura a riposo, vincolo di host, il modello non vede mai il valore, rifiuto di
carte/IBAN/password, canale di inserimento dedicato (finestra protetta), token non raggiungibili dall'orchestratore."""
import json
import os
import stat
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import api_connettori as AC  # noqa: E402
import api_mcp as AM  # noqa: E402
import api_orchestratore as AO  # noqa: E402
import archivio_token as AT  # noqa: E402
import moduli as MO  # noqa: E402
import permessi as PM  # noqa: E402

SEGRETO = 'segreto-di-istanza-di-prova-' + 'x' * 16
TOKEN = 'TOKEN-DI-PROVA-0123456789abcdef'
HOST = 'api.esempio.it'


class KV:
    def __init__(self):
        self.d = {}

    def get(self, k, dflt=None):
        return self.d.get(k, dflt)

    def set(self, k, v):
        self.d[k] = v


class App(AC.ConnettoriMixin):
    """Il minimo di MailAssistant che serve al mixin."""

    def __init__(self, segreto=SEGRETO):
        self.kv = KV()
        self.data_dir = tempfile.mkdtemp()
        self.args = {'istanza_segreto': segreto}
        self.db = type('DB', (), {'kv_get': self.kv.get, 'kv_set': self.kv.set})()
        self.permessi = PM.Permessi(self.kv.get, self.kv.set)
        self.reg, self.tempo = [], [1000.0]
        self._con_orologio = lambda: self.tempo[0]

    def _perm(self):
        return self.permessi

    def _ag_noti(self):
        return ['Riccardo']

    def _ag_reg(self, tipo, dettaglio):
        self.reg.append((tipo, dettaglio))

    def _ag_gate(self, servizio, nome, categorie, anteprima, motivo, jid):
        return 'ok'

    def tutto_visibile(self):
        """Tutto cio' che l'app ha scritto in kv e nel registro: non deve contenere il valore."""
        return json.dumps(self.kv.d) + json.dumps(self.reg)


def come_lio(f, *a):
    AM.segna_origine_lio(True)
    try:
        return f(*a)
    finally:
        AM.segna_origine_lio(False)


def salva(app, nome='prova', host=HOST, valore=TOKEN, ambito='lettura'):
    lp = app.token_finestra_apri({})['data']['lasciapassare']
    return app.token_salva({'lasciapassare': lp, 'nome': nome, 'host': host, 'ambito': ambito, 'token': valore, 'conferma': True})


class Cifratura(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.p = os.path.join(self.d, 'token.enc')

    def test_round_trip_e_riapertura(self):
        a = AT.ArchivioToken(self.p, SEGRETO)
        m = a.salva('prova', HOST, 'lettura', TOKEN)
        self.assertEqual(m['rif'], 'token:prova')
        b = AT.ArchivioToken(self.p, SEGRETO)      # nuova istanza, stesso segreto: si legge
        self.assertEqual(b.valore_per_chiamata('token:prova', HOST), TOKEN)
        self.assertEqual([x['nome'] for x in b.elenco()], ['prova'])

    def test_file_cifrato_e_permessi_600(self):
        AT.ArchivioToken(self.p, SEGRETO).salva('prova', HOST, 'lettura', TOKEN)
        self.assertEqual(stat.S_IMODE(os.stat(self.p).st_mode), 0o600)
        grezzo = open(self.p, 'rb').read()
        for cercato in (TOKEN.encode(), HOST.encode(), b'prova'):
            self.assertNotIn(cercato, grezzo)
        busta = json.loads(grezzo)
        self.assertEqual(busta['alg'], 'AES-256-GCM+HKDF-SHA256')

    def test_ogni_scrittura_usa_un_nonce_nuovo(self):
        a = AT.ArchivioToken(self.p, SEGRETO)
        a.salva('prova', HOST, 'lettura', TOKEN)
        n1 = json.load(open(self.p))['nonce']
        a.salva('altro', HOST, 'lettura', TOKEN + 'zz')
        self.assertNotEqual(n1, json.load(open(self.p))['nonce'])

    def test_segreto_diverso_non_apre_e_non_svela(self):
        AT.ArchivioToken(self.p, SEGRETO).salva('prova', HOST, 'lettura', TOKEN)
        with self.assertRaises(AT.ErroreToken) as cm:
            AT.ArchivioToken(self.p, 'un-altro-segreto-' + 'y' * 30).elenco()
        self.assertNotIn(TOKEN, str(cm.exception))

    def test_file_alterato_non_si_apre(self):
        AT.ArchivioToken(self.p, SEGRETO).salva('prova', HOST, 'lettura', TOKEN)
        busta = json.load(open(self.p))
        busta['ct'] = busta['ct'][:-6] + 'AAAAAA'
        json.dump(busta, open(self.p, 'w'))
        with self.assertRaises(AT.ErroreToken):
            AT.ArchivioToken(self.p, SEGRETO).elenco()

    def test_senza_segreto_di_istanza_non_funziona(self):
        a = AT.ArchivioToken(self.p, 'corto')
        self.assertFalse(a.disponibile()[0])
        with self.assertRaises(AT.ErroreToken):
            a.salva('prova', HOST, 'lettura', TOKEN)
        self.assertFalse(os.path.exists(self.p))

    def test_elimina(self):
        a = AT.ArchivioToken(self.p, SEGRETO)
        a.salva('prova', HOST, 'lettura', TOKEN)
        a.elimina('prova')
        self.assertEqual(a.elenco(), [])
        with self.assertRaises(AT.ErroreToken):
            a.valore_per_chiamata('token:prova', HOST)


class Riferimenti(unittest.TestCase):
    def setUp(self):
        self.a = AT.ArchivioToken(os.path.join(tempfile.mkdtemp(), 't.enc'), SEGRETO)
        self.a.salva('prova', HOST, 'lettura', TOKEN)

    def test_elenco_solo_metadati_mascherati(self):
        e = self.a.elenco()[0]
        self.assertEqual(set(e), {'nome', 'rif', 'host', 'ambito', 'creato', 'mascherato'})
        self.assertEqual(e['mascherato'], '••••' + TOKEN[-4:])         # al massimo gli ultimi 4
        self.assertLessEqual(len(e['mascherato'].lstrip('•')), 4)
        self.assertNotIn(TOKEN, json.dumps(e, ensure_ascii=False))
        self.assertNotIn(TOKEN, repr(self.a) + str(self.a.meta('token:prova')))

    def test_mascheratura_corta_non_mostra_niente(self):
        self.assertEqual(AT.mascherato('x' * 16), '••••xx')
        self.assertEqual(AT.mascherato('x' * 30), '••••xxxx')
        self.assertEqual(AT.mascherato('x' * 10), '••••')

    def test_vincolo_di_host(self):
        self.assertEqual(self.a.valore_per_chiamata('token:prova', HOST), TOKEN)
        self.assertEqual(self.a.valore_per_chiamata('token:prova', 'API.Esempio.it.'), TOKEN)
        for altro in ('altro.esempio.it', 'esempio.it', 'evil.com', 'api.esempio.it.evil.com', 'x.api.esempio.it', ''):
            with self.assertRaises(AT.ErroreToken) as cm:
                self.a.valore_per_chiamata('token:prova', altro)
            self.assertNotIn(TOKEN, str(cm.exception))

    def test_riferimenti_non_validi(self):
        for r in ('prova', 'token:', 'token:../x', 'tok:prova', 'token:Prova Uno'):
            with self.assertRaises(AT.ErroreToken):
                self.a.valore_per_chiamata(r, HOST)

    def test_host_validi_e_non(self):
        self.assertEqual(AT.valida_host('https://API.esempio.it/v1'), 'api.esempio.it')
        for male in ('127.0.0.1', '10.0.0.5', 'localhost', 'nas.local', 'homeassistant', '2130706433', 'esempio', 'a b.it', '', '[::1]', 'x.ts.net'):
            with self.assertRaises(AT.ErroreToken, msg=male):
                AT.valida_host(male)

    def test_oscura_anche_forme_codificate(self):
        import base64
        import urllib.parse
        t = 'a %s b %s c %s d %s' % (TOKEN, urllib.parse.quote(TOKEN + '/+', safe=''), json.dumps(TOKEN + '"')[1:-1], base64.b64encode(TOKEN.encode()).decode())
        self.a.salva('doppio', HOST, 'lettura', TOKEN + '/+')
        self.a.salva('virgole', HOST, 'lettura', TOKEN + '"')
        out = self.a.oscura(t)
        self.assertNotIn(TOKEN, out)
        self.assertIn(AT.OSCURATO, out)
        self.assertEqual(self.a.oscura('niente da vedere'), 'niente da vedere')


class RifiutaCarteIbanPassword(unittest.TestCase):
    def setUp(self):
        self.a = AT.ArchivioToken(os.path.join(tempfile.mkdtemp(), 't.enc'), SEGRETO)

    def prova(self, v):
        with self.assertRaises(AT.ErroreToken) as cm:
            self.a.salva('x1', HOST, 'lettura', v)
        if v.strip():
            self.assertNotIn(v.strip(), str(cm.exception))
        return str(cm.exception)

    def test_carta(self):
        for v in ('4111 1111 1111 1111', '4111111111111111', '5500-0000-0000-0004', '378282246310005'):
            self.assertIn('Qui solo chiavi API, non password o carte', self.prova(v), v)

    def test_iban(self):
        for v in ('IT60X0542811101000000123456', 'IT60 X054 2811 1010 0000 0123 456', 'GB82WEST12345698765432', 'DE89370400440532013000'):
            self.assertIn('Qui solo chiavi API, non password o carte', self.prova(v), v)

    def test_password(self):
        for v in ('Password123!', 'la mia password lunga', 'correct horse battery staple', 'MiaPassword2026', 'password-di-casa-mia-1', 'Ciaociao2020!'):
            self.assertIn('Qui solo chiavi API, non password o carte', self.prova(v), v)

    def test_non_sembra_una_chiave(self):
        for v in ('', '   ', 'abc123', 'x' * 500, 'aaaaaaaaaaaaaaaaaaaaaaaa', 'chiave-api\nsegreta-1234567890'):
            self.prova(v)
        self.assertEqual(self.a.elenco(), [])

    def test_accetta_chiavi_vere_e_toglie_bearer(self):
        for i, v in enumerate((TOKEN, 'CHIAVE-FINTA-Ab3dE5gH7jK9mN1pQ3rS5', 'FINTO_aB3dE5gH7jK9mN1pQ3rS5tU7vW9x', 'Bearer ' + TOKEN, '0123456789abcdef0123456789abcdef')):
            self.a.salva('ok%d' % i, HOST, 'lettura', v)
        self.assertEqual(self.a.valore_per_chiamata('token:ok3', HOST), TOKEN)

    def test_nomi_e_ambiti(self):
        for n in ('', 'A', 'con spazi', '../x', 'x' * 40):
            with self.assertRaises(AT.ErroreToken):
                self.a.salva(n, HOST, 'lettura', TOKEN)
        with self.assertRaises(AT.ErroreToken):
            self.a.salva('ok', HOST, 'admin', TOKEN)


class CanaleProtetto(unittest.TestCase):
    def setUp(self):
        self.app = App()

    def test_senza_finestra_non_si_salva(self):
        for a in ({'nome': 'prova', 'host': HOST, 'token': TOKEN, 'conferma': True},
                  {'lasciapassare': 'inventato', 'nome': 'prova', 'host': HOST, 'token': TOKEN, 'conferma': True}):
            r = self.app.token_salva(dict(a))
            self.assertFalse(r['ok'])
            self.assertIn('finestra protetta', r['error'])
        self.assertEqual(self.app.token_elenca({})['data']['token'], [])
        self.assertFalse(os.path.exists(os.path.join(self.app.data_dir, AC.FILE_ARCHIVIO)))

    def test_il_lasciapassare_vale_una_volta_sola(self):
        lp = self.app.token_finestra_apri({})['data']['lasciapassare']
        a = {'lasciapassare': lp, 'nome': 'prova', 'host': HOST, 'token': TOKEN, 'conferma': True}
        self.assertTrue(self.app.token_salva(dict(a))['ok'])
        self.assertFalse(self.app.token_salva(dict(a))['ok'])

    def test_il_lasciapassare_si_consuma_anche_con_valore_sbagliato(self):
        lp = self.app.token_finestra_apri({})['data']['lasciapassare']
        r = self.app.token_salva({'lasciapassare': lp, 'nome': 'prova', 'host': HOST, 'token': 'Password123!', 'conferma': True})
        self.assertFalse(r['ok'])
        self.assertFalse(self.app.token_salva({'lasciapassare': lp, 'nome': 'prova', 'host': HOST, 'token': TOKEN, 'conferma': True})['ok'])

    def test_il_lasciapassare_scade(self):
        lp = self.app.token_finestra_apri({})['data']['lasciapassare']
        self.app.tempo[0] += AC.NONCE_SCADENZA + 1
        self.assertFalse(self.app.token_salva({'lasciapassare': lp, 'nome': 'prova', 'host': HOST, 'token': TOKEN, 'conferma': True})['ok'])

    def test_lio_non_puo_aprire_la_finestra_ne_salvare(self):
        r = come_lio(self.app.token_finestra_apri, {})
        self.assertFalse(r['ok'])
        lp = self.app.token_finestra_apri({})['data']['lasciapassare']      # anche con un lasciapassare in mano, per conto di Lio no
        r = come_lio(self.app.token_salva, {'lasciapassare': lp, 'nome': 'prova', 'host': HOST, 'token': TOKEN, 'conferma': True})
        self.assertFalse(r['ok'])
        self.assertEqual(self.app.token_elenca({})['data']['token'], [])
        self.assertNotIn(TOKEN, self.app.tutto_visibile())

    def test_serve_la_conferma(self):
        lp = self.app.token_finestra_apri({})['data']['lasciapassare']
        self.assertFalse(self.app.token_salva({'lasciapassare': lp, 'nome': 'prova', 'host': HOST, 'token': TOKEN})['ok'])

    def test_salva_ok_e_il_valore_non_torna_mai(self):
        r = salva(self.app)
        self.assertTrue(r['ok'], r)
        self.assertNotIn(TOKEN, json.dumps(r, ensure_ascii=False))
        e = self.app.token_elenca({})
        self.assertEqual(e['data']['token'][0]['rif'], 'token:prova')
        self.assertNotIn(TOKEN, json.dumps(e, ensure_ascii=False))
        st = self.app.servizi_api_stato({})
        self.assertNotIn(TOKEN, json.dumps(st, ensure_ascii=False))
        self.assertNotIn(TOKEN, self.app.tutto_visibile())
        self.assertNotIn(TOKEN.encode(), open(os.path.join(self.app.data_dir, AC.FILE_ARCHIVIO), 'rb').read())

    def test_il_valore_negli_argomenti_si_svuota(self):
        lp = self.app.token_finestra_apri({})['data']['lasciapassare']
        a = {'lasciapassare': lp, 'nome': 'prova', 'host': HOST, 'token': TOKEN, 'conferma': True}
        self.app.token_salva(a)
        self.assertEqual(a['token'], '')

    def test_rifiuta_carte_iban_password_dalla_finestra(self):
        for v in ('4111 1111 1111 1111', 'IT60X0542811101000000123456', 'Password123!'):
            r = salva(self.app, valore=v)
            self.assertFalse(r['ok'])
            self.assertIn('Qui solo chiavi API, non password o carte', r['error'])
            self.assertNotIn(v, json.dumps(r) + self.app.tutto_visibile())

    def test_senza_segreto_di_istanza_lo_dice_chiaro(self):
        r = App(segreto='')
        out = r.token_finestra_apri({})
        self.assertFalse(out['ok'])
        self.assertIn('istanza_segreto', out['error'])
        self.assertFalse(r.servizi_api_stato({})['data']['archivio']['disponibile'])

    def test_elimina_chiede_conferma_ed_e_solo_dell_utente(self):
        salva(self.app)
        self.assertFalse(self.app.token_elimina({'nome': 'prova'})['ok'])
        self.assertFalse(come_lio(self.app.token_elimina, {'nome': 'prova', 'conferma': True})['ok'])
        self.assertEqual(len(self.app.token_elenca({})['data']['token']), 1)
        self.assertTrue(self.app.token_elimina({'nome': 'prova', 'conferma': True})['ok'])
        self.assertEqual(self.app.token_elenca({})['data']['token'], [])

    def test_elenca_e_elimina_funzionano_anche_con_permesso_nessuno(self):
        salva(self.app)
        self.app.permessi.imposta('connettori', 'nessuno')
        self.assertEqual(PM.connessione_di('token_elenca'), None)
        self.assertEqual(PM.connessione_di('token_elimina'), None)
        self.assertTrue(self.app.token_elimina({'nome': 'prova', 'conferma': True})['ok'])      # la revoca c'e' sempre


class NonRaggiungibileDalModello(unittest.TestCase):
    def test_orchestratore_non_vede_i_comandi_dei_token(self):
        app = App()
        reg = MO.Registro()
        reg.aggiungi(AC.modulo_connettori(app))
        reg.aggiungi(AC.modulo_servizi_api(app))
        visti = {s['nome'] for s in AO.registro_filtrato(reg).strumenti()}
        for n in ('token_salva', 'token_finestra_apri', 'token_elenca', 'token_elimina', 'token_prova'):
            self.assertIn(n, {s['nome'] for s in reg.strumenti()})
            self.assertNotIn(n, visti, n)
            self.assertTrue(AO.e_escluso(n), n)
        for n in ('servizio_api_aggiungi', 'servizio_api_togli', 'servizi_api_stato'):      # la gestione non e' nel dominio dell'orchestratore
            self.assertNotIn(n, visti, n)
        self.assertTrue({'connettore_elenco', 'connettore_chiama', 'connettore_proponi', 'connettore_scrivi'} <= visti)

    def test_nessun_comando_dei_token_e_di_sola_lettura_per_il_modello_e_nessuna_proposta_ne_porta_il_valore(self):
        import proposte as PR
        self.assertIn('token', ''.join(PR._CHIAVI_VIETATE))      # una proposta non conserva mai un argomento «token»
        app = App()
        lp = app.token_finestra_apri({})['data']['lasciapassare']
        # un'azione arrivata da una proposta non porta ne' il valore ne' il lasciapassare: non salva niente
        r = app.token_salva({'nome': 'prova', 'host': HOST, 'conferma': True})
        self.assertFalse(r['ok'])
        self.assertIn(lp, app._con_nonce())      # e non ha consumato il lasciapassare dell'utente

    def test_argomenti_con_token_sono_oscurati_nei_log(self):
        self.assertEqual(MO.oscura_args({'token': TOKEN, 'nome': 'x'})['token'], '***')

    def test_permessi_della_connessione_e_prefisso(self):
        self.assertEqual(PM.PREDEFINITI['connettori'], 'nessuno')
        for c in ('connettore_chiama', 'connettore_scrivi', 'connettore_elenco'):
            self.assertEqual(PM.connessione_di(c), 'connettori')
        self.assertIsNone(PM.connessione_di('servizi_api_stato'))
        self.assertIsNone(PM.connessione_di('token_salva'))
        self.assertEqual(PM.tipo_di('connettore_proponi'), 'lettura')
        self.assertEqual(PM.tipo_di('connettore_scrivi', 'scrittura'), 'scrittura')


if __name__ == '__main__':
    unittest.main()
