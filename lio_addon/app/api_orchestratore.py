"""Orchestratore di Lio collegato all'IA: comandi `lio_chiedi`, `ia_stato`, `ia_imposta`. Mixin di MailAssistant.

Regole ferme: l'orchestratore ragiona solo in LETTURA, solo sui domini sicuri e mai su corpi di mail, allegati o
documenti interi; ogni scrittura chiesta dal modello diventa una proposta da approvare (mai eseguita qui).
L'IA si raggiunge solo da `Assistant._gen` (mascheramento dei dati e interruttore 'usa_ia'); ogni chiamata e' contata
e c'e' un tetto al mese e al giorno."""
import fnmatch
import json
from datetime import datetime

from moduli import Comando, Modulo, Registro, LETTURA, SCRITTURA
from orchestratore import Orchestratore

DOMINI_SICURI = ('soldi', 'posta', 'pratiche', 'inventario', 'agenda', 'casa', 'connettori')
# Comandi che l'orchestratore NON vede mai (nemmeno come proposta): corpi di mail, allegati, documenti interi, segreti.
ESCLUSI = ('mail_dettaglio', 'documento_*', 'documenti_*', '*allegato*', '*allegati*', 'cartelle_*', 'mega_*', 'archivio_smb*', 'automazioni_param_imposta', 'automazioni_applica', 'automazioni_annulla', 'cloud_*', 'notifica_ingresso', 'cloud_collega*', 'cloud_rclone*', 'cloud_scollega*', 'cloud_spazio*', 'cloud_sfoglia*', 'cloud_cartella*', 'cloud_rinomina*', 'cloud_sposta*', 'cloud_cestina*', 'cloud_ripristina*', 'cloud_carica*', 'casa_nuovi*', 'voce_*', 'salute_*', 'impostazioni*', '*token*', '*segret*', '*password*')
TETTO_MESE, TETTO_GIORNO = 300, 40
MAX_MESE, MAX_GIORNO = 5000, 500
MAX_TESTO, MAX_STORIA = 500, 6
KV_CONTEGGIO, KV_TETTI = 'ia_conteggio', 'ia_tetti'


def e_escluso(nome):
    n = str(nome).lower()
    return any(fnmatch.fnmatchcase(n, p) for p in ESCLUSI)


def registro_filtrato(registro):
    """Nuovo Registro con i soli comandi dei domini sicuri e non esclusi. Le letture si offrono al modello; le scritture
    restano note solo perche' una richiesta di scrittura diventi una proposta (il motore non le esegue)."""
    nuovo = Registro()
    per_dominio = {}
    for s in registro.strumenti():
        if s['dominio'] in DOMINI_SICURI and not e_escluso(s['nome']):
            per_dominio.setdefault(s['dominio'], []).append(s)
    for dom, voci in sorted(per_dominio.items()):
        nuovo.aggiungi(Modulo(dom, comandi=[
            Comando(s['nome'], (lambda a, n=s['nome']: registro.esegui(n, a)), s['tipo'], False, s['conferma'],
                    s['descrizione'], registro.delega(s['nome'])) for s in voci]))
    return nuovo


def _intero(v, minimo, massimo, nome):
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        raise ValueError('%s: serve un numero intero' % nome)
    try:
        f = float(v)
    except ValueError:
        raise ValueError('%s: serve un numero intero' % nome)
    if f != int(f):
        raise ValueError('%s: serve un numero intero' % nome)
    n = int(f)
    if not minimo <= n <= massimo:
        raise ValueError('%s: deve essere tra %d e %d' % (nome, minimo, massimo))
    return n


class OrchestratoreMixin:
    def _ia_adesso(self):
        return datetime.now()

    def _ia_leggi(self, chiave, default):
        try:
            v = json.loads(self.db.kv_get(chiave) or 'null')
        except (ValueError, TypeError):
            v = None
        return v if isinstance(v, dict) else default

    def _ia_tetti(self):
        t = self._ia_leggi(KV_TETTI, {})
        try:
            m = _intero(t.get('tetto_mese', TETTO_MESE), 0, MAX_MESE, 'tetto_mese')
            g = _intero(t.get('tetto_giorno', TETTO_GIORNO), 0, MAX_GIORNO, 'tetto_giorno')
        except ValueError:
            m, g = TETTO_MESE, TETTO_GIORNO
        return m, g

    def _ia_conteggio(self):
        """(chiamate_mese, chiamate_oggi), azzerate se il mese o il giorno sono cambiati."""
        ora = self._ia_adesso()
        mese, oggi = ora.strftime('%Y-%m'), ora.strftime('%Y-%m-%d')
        c = self._ia_leggi(KV_CONTEGGIO, {})
        n_mese = int(c.get('chiamate') or 0) if c.get('mese') == mese else 0
        o = c.get('oggi') if isinstance(c.get('oggi'), dict) else {}
        n_oggi = int(o.get('n') or 0) if o.get('data') == oggi and c.get('mese') == mese else 0
        return n_mese, n_oggi

    def _ia_conta(self):
        n_mese, n_oggi = self._ia_conteggio()
        ora = self._ia_adesso()
        self.db.kv_set(KV_CONTEGGIO, json.dumps({'mese': ora.strftime('%Y-%m'), 'chiamate': n_mese + 1,
                                                 'oggi': {'data': ora.strftime('%Y-%m-%d'), 'n': n_oggi + 1}}))

    def _ia_resta(self):
        tm, tg = self._ia_tetti()
        n_mese, n_oggi = self._ia_conteggio()
        return max(0, tm - n_mese), max(0, tg - n_oggi)

    def _ia_esegui_comando(self, nome, args):
        """Un comando del registro senza passare dalla rete."""
        if not self.moduli.ha(nome):
            raise KeyError(nome)
        try:
            self._perm_controlla(nome, 'lio')
        except Exception as e:      # noqa: BLE001  (NonPermesso)
            if hasattr(e, 'messaggio'):
                return {'ok': False, 'data': None, 'error': e.messaggio}
            raise
        blocco = self._ctl_gate(nome, args, 'lio')      # controllore indipendente: Lio non puo' auto-confermare
        if blocco:
            return blocco
        from api_mcp import segna_origine_lio
        segna_origine_lio(True)         # gli strumenti esterni distinguono Lio dall'utente
        try:
            if self.moduli.delega(nome):
                return self.assistant.api(nome, args)
            return self.moduli.esegui(nome, args)
        finally:
            segna_origine_lio(False)

    def _ia_chiama_llm(self, sistema, messaggi):
        testo = '\n\n'.join('%s: %s' % ('Utente' if m.get('role') == 'user' else 'Lio', m.get('content', ''))
                            for m in messaggi)
        self._ia_conta()
        sistema = self._pers_sistema(sistema)
        out = self.assistant._gen(sistema, testo, False, 'orchestratore')
        if out is None:
            raise RuntimeError('IA non disponibile')   # il motore passa al ripiego
        return out

    # --- comandi ---------------------------------------------------------
    def lio_chiedi(self, args=None):
        args = args if isinstance(args, dict) else {}
        testo = str(args.get('testo') or '').strip()[:MAX_TESTO]
        if not testo:
            return {'ok': False, 'data': None, 'error': 'Scrivi una domanda.'}
        if not self.assistant.setting('usa_ia'):
            return {'ok': False, 'data': None, 'error': "L'IA e' spenta nelle Impostazioni: accendila per chiedere a Lio."}
        resta_m, resta_g = self._ia_resta()
        if resta_m <= 0:
            return {'ok': False, 'data': None, 'error': "Hai esaurito le richieste all'IA di questo mese: riprova il mese prossimo o alza il tetto."}
        if resta_g <= 0:
            return {'ok': False, 'data': None, 'error': "Hai esaurito le richieste all'IA di oggi: riprova domani o alza il tetto."}
        storia = []
        for m in (args.get('storia') if isinstance(args.get('storia'), list) else [])[-MAX_STORIA:]:
            if isinstance(m, dict) and str(m.get('testo') or '').strip():
                storia.append({'role': 'assistant' if m.get('ruolo') in ('assistant', 'assistente', 'lio') else 'user',
                               'content': str(m['testo'])[:MAX_TESTO]})
        orc = Orchestratore(registro_filtrato(self.moduli), self._ia_esegui_comando, self._ia_chiama_llm,
                            proposte=self.proposte(), adesso=self._ia_adesso, budget_chiamate=min(resta_m, resta_g))
        try:
            with self._ctl_contesto(testo):
                r = orc.esegui(testo, storia)
        except Exception as e:
            self.log('orchestratore errore: %s' % type(e).__name__)
            return {'ok': False, 'data': None, 'error': 'Adesso non riesco a rispondere: usa le schermate.'}
        return {'ok': True, 'error': None, 'data': {k: r.get(k) for k in ('risposta', 'traccia', 'passi', 'proposte')}}

    def ia_stato(self, args=None):
        tm, tg = self._ia_tetti()
        n_mese, n_oggi = self._ia_conteggio()
        return {'ok': True, 'error': None, 'data': {
            'attiva': bool(self.assistant.setting('usa_ia')), 'chiamate_mese': n_mese, 'tetto_mese': tm,
            'chiamate_oggi': n_oggi, 'tetto_giorno': tg, 'resta_mese': max(0, tm - n_mese)}}

    def ia_imposta(self, args=None):
        args = args if isinstance(args, dict) else {}
        if args.get('conferma') is not True:
            return {'ok': False, 'data': None, 'error': 'Serve la conferma.'}
        tm, tg = self._ia_tetti()
        try:
            if args.get('tetto_mese') is not None:
                tm = _intero(args['tetto_mese'], 0, MAX_MESE, 'tetto_mese')
            if args.get('tetto_giorno') is not None:
                tg = _intero(args['tetto_giorno'], 0, MAX_GIORNO, 'tetto_giorno')
        except ValueError as e:
            return {'ok': False, 'data': None, 'error': str(e)}
        self.db.kv_set(KV_TETTI, json.dumps({'tetto_mese': tm, 'tetto_giorno': tg}))
        return {'ok': True, 'error': None, 'data': {'tetto_mese': tm, 'tetto_giorno': tg}}


def modulo_orchestratore(app):
    return Modulo('orchestratore', descrizione="Chiedi a Lio: ragiona su piu' aree in sola lettura", comandi=[
        Comando('lio_chiedi', app.lio_chiedi, LETTURA, lento=True,
                descrizione="Chiede a Lio: ragiona in sola lettura su soldi, posta, pratiche, casa; le scritture diventano proposte"),
        Comando('ia_stato', app.ia_stato, LETTURA, descrizione="Uso dell'IA: chiamate del mese e di oggi, tetti"),
        Comando('ia_imposta', app.ia_imposta, SCRITTURA, conferma=True,
                descrizione="Imposta i tetti di chiamate all'IA (mese e giorno)"),
    ])
