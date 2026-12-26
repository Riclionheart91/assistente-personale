"""Comandi dei collegamenti MCP (strumenti esterni). Mixin di MailAssistant.
Regole: ogni server lo aggiunge l'utente con la conferma; token mai restituito; la risposta di un server e' un DATO;
cio' che esce e' anonimizzato e passa dal Controllo di uscita; pagamenti, invii ed eliminazioni non sono mai automatici."""
import json
import os
import threading
from datetime import datetime

import agente as AG
import anonimizza as AN
import mcp as M
import proposte_mcp as PM
import uscita as US
from moduli import Comando, Modulo, LETTURA, SCRITTURA, azzera_sensibili

KV_REG = 'mcp_registro'
KV_PROPOSTE = 'mcp_proposte'              # la chat propone connettori: spento di default
KV_PROPOSTE_VISTE = 'mcp_proposte_viste'  # {chiave: giorno}: la stessa proposta al massimo una volta al giorno
_TL = threading.local()       # 'lio' mentre un comando gira per l'orchestratore/Assistente; altrimenti e' un tocco dell'utente


def segna_origine_lio(attivo):
    _TL.origine = 'lio' if attivo else None


def _ok(d):
    return {'ok': True, 'data': d, 'error': None}


def _err(m):
    return {'ok': False, 'data': None, 'error': m}


def _sicuro(f):
    def w(self, args=None):
        a = args if isinstance(args, dict) else {}
        try:
            return _ok(f(self, a))
        except M.ErroreMcp as e:
            return _err(str(e))
        except AN.ErroreAnonimizzazione as e:
            return _err('Non esce niente: ' + (str(e) or 'dati non anonimizzabili') + '.')
        finally:
            azzera_sensibili(a)
            if isinstance(a, dict):
                for k in ('token', 'mcp_token'):
                    if k in a:
                        a[k] = ''
    w.__doc__ = f.__doc__
    w.__name__ = f.__name__
    return w


class McpMixin:
    # ----- parti
    def _mcp_reg(self):
        return M.Registro(self.db.kv_get, self.db.kv_set)

    def _mcp_chiavi(self):
        return M.Chiavi(os.path.join(self.data_dir, 'mcp_chiavi.json'))

    def _mcp_lim(self):
        l = self.__dict__.get('_mcp_limiti')
        if l is None:
            l = M.Limiti()
            self.__dict__['_mcp_limiti'] = l
        return l

    def _mcp_whitelist(self):
        a = getattr(self, 'args', None) or {}
        w = a.get('mcp_stdio_whitelist') if a.get('mcp_stdio_attivo') is True else None
        return [x for x in (w or []) if isinstance(x, dict) and x.get('nome') and isinstance(x.get('comando'), list)]

    def _mcp_trasporto(self, s):
        """Il trasporto del server. `_mcp_fabbrica` e' un gancio per i test; in produzione non e' mai impostato."""
        fab = self.__dict__.get('_mcp_fabbrica')
        if fab:
            return fab(s, self._mcp_chiavi().dai(s['id']))
        tok = self._mcp_chiavi().dai(s['id'])
        if s['trasporto'] == 'http':
            return M.TrasportoHttp(s['url'], s['rete'], tok)
        if s['trasporto'] == 'sse':
            return M.TrasportoSse(s['url'], s['rete'], tok)
        wl = self._mcp_whitelist()
        voce = next((x for x in wl if x['nome'] == s.get('comando')), None)
        if not voce:
            raise M.ErroreMcp('Il programma locale non e\' (piu\') ammesso.')
        return M.TrasportoStdio(voce['comando'], [voce['comando']], attivo=True)

    def _mcp_perm(self, tipo, attore):
        if not self._perm().consenti('mcp', tipo, attore):
            raise M.ErroreMcp('Gli strumenti esterni sono bloccati nei Permessi.')

    def _mcp_attore(self):
        return 'lio' if getattr(_TL, 'origine', None) == 'lio' else 'utente'

    def _mcp_server(self, a):
        s = self._mcp_reg().get(str(a.get('server') or ''))
        if not s:
            raise M.ErroreMcp('Server non trovato.')
        return s

    def _mcp_scrivi_reg(self, tipo, dettaglio):
        """Registro proprio (ultime 100 voci, mai contenuti) + registro attivita' di Lio."""
        try:
            try:
                lst = json.loads(self.db.kv_get(KV_REG) or '[]')
            except (ValueError, TypeError):
                lst = []
            lst.append({'quando': datetime.now().isoformat(timespec='seconds'), 'tipo': tipo, 'dettaglio': str(dettaglio)[:160]})
            self.db.kv_set(KV_REG, json.dumps(lst[-100:], ensure_ascii=False))
            self._ag_reg('mcp_' + tipo, str(dettaglio)[:160])
        except Exception:      # noqa: BLE001
            pass

    # ----- comandi
    @_sicuro
    def mcp_server_elenco(self, a):
        """Server collegati, con stato, ultimo uso e rischio di ogni strumento."""
        reg = self._mcp_reg()
        return {'server': [reg.pubblico(s) for s in reg.elenco()], 'stdio_attivo': bool(self._mcp_whitelist()),
                'programmi': [x['nome'] for x in self._mcp_whitelist()], 'permesso': self._perm().livello('mcp'),
                'limiti': {'minuto': M.LIMITE_MINUTO, 'ora': M.LIMITE_ORA, 'compito': M.LIMITE_COMPITO}}

    @_sicuro
    def mcp_server_aggiungi(self, a):
        """Collega un server MCP (solo con la tua conferma). Il token si salva in un file riservato e non si rivede."""
        if a.get('conferma') is not True:
            raise M.ErroreMcp('Serve la tua conferma.')
        if self._mcp_attore() != 'utente':
            raise M.ErroreMcp('Un server lo collega solo tu.')
        self._mcp_perm('scrittura', 'utente')
        tr = str(a.get('trasporto') or 'http')
        rete = str(a.get('rete') or 'pubblica')
        nome = a.get('nome')
        token = str(a.get('token') or '').strip()
        if tr == 'stdio':
            prog = str(a.get('programma') or '')
            if not any(x['nome'] == prog for x in self._mcp_whitelist()):
                raise M.ErroreMcp('Questo programma non e\' nella lista ammessa in apps.yaml (i server locali sono spenti di default).')
            s = self._mcp_reg().aggiungi(nome or prog, '', 'stdio', 'privata', comando=prog)
        else:
            if tr not in ('http', 'sse'):
                raise M.ErroreMcp('Trasporto non valido.')
            if rete == 'privata' and a.get('conferma_rete_privata') is not True:
                raise M.ErroreMcp('Confermi che e\' un tuo server in casa o sulla tua rete privata?')
            M.valida_indirizzo(a.get('url'), rete, _test_locale=bool(self.__dict__.get('_mcp_fabbrica')))
            s = self._mcp_reg().aggiungi(nome, a.get('url'), tr, rete)
        if token:
            try:
                self._mcp_chiavi().metti(s['id'], token)
            except M.ErroreMcp:
                self._mcp_reg().toglie(s['id'])
                raise
        self._mcp_scrivi_reg('server_aggiunto', '%s (%s, rete %s)' % (s['nome'], s['trasporto'], s['rete']))
        return {'server': self._mcp_reg().pubblico(s), 'con_token': self._mcp_chiavi().ha(s['id'])}

    @_sicuro
    def mcp_server_togli(self, a):
        """Scollega un server e cancella il suo token. Revoca immediata."""
        if a.get('conferma') is not True:
            raise M.ErroreMcp('Serve la tua conferma.')
        s = self._mcp_server(a)
        self._mcp_reg().toglie(s['id'])
        self._mcp_chiavi().togli(s['id'])
        self._mcp_scrivi_reg('server_tolto', s['nome'])
        return {'tolto': True}

    @_sicuro
    def mcp_server_scopri(self, a):
        """Chiede al server quali strumenti offre e ne calcola il rischio. Nessuno strumento si accende da solo."""
        s = self._mcp_server(a)
        self._mcp_perm('lettura', self._mcp_attore())
        if s.get('stato') != 'attivo':
            raise M.ErroreMcp('Il server e\' sospeso.')
        self._mcp_lim().usa(s['id'])
        cl = M.Client(self._mcp_trasporto(s))
        try:
            info = cl.inizializza()
            trovati = cl.strumenti()
        finally:
            cl.chiudi()
        nuovi = M.unisci_strumenti(s.get('strumenti'), trovati)
        s2 = self._mcp_reg().aggiorna(s['id'], strumenti=nuovi, info=info)
        self._mcp_scrivi_reg('server_scoperto', '%s: %d strumenti' % (s['nome'], len(nuovi)))
        return {'server': self._mcp_reg().pubblico(s2)}

    @_sicuro
    def mcp_server_imposta(self, a):
        """Livello del server (solo lettura, lettura e proposta, scrittura con conferma) e sospensione."""
        if a.get('conferma') is not True:
            raise M.ErroreMcp('Serve la tua conferma.')
        if self._mcp_attore() != 'utente':
            raise M.ErroreMcp('Lo decidi tu.')
        s = self._mcp_server(a)
        campi = {}
        if 'livello' in a:
            if a['livello'] not in M.LIVELLI_SERVER:
                raise M.ErroreMcp('Livello non valido.')
            campi['livello'] = a['livello']
        if 'stato' in a:
            if a['stato'] not in ('attivo', 'sospeso'):
                raise M.ErroreMcp('Stato non valido.')
            campi['stato'] = a['stato']
        s2 = self._mcp_reg().aggiorna(s['id'], **campi)
        self._mcp_scrivi_reg('server_impostato', '%s: %s' % (s['nome'], ', '.join('%s=%s' % kv for kv in campi.items())))
        return {'server': self._mcp_reg().pubblico(s2)}

    @_sicuro
    def mcp_strumento_imposta(self, a):
        """Accende o spegne uno strumento. Le azioni esterne o critiche chiedono di aver capito il rischio."""
        if a.get('conferma') is not True:
            raise M.ErroreMcp('Serve la tua conferma.')
        if self._mcp_attore() != 'utente':
            raise M.ErroreMcp('Lo decidi tu.')
        s = self._mcp_server(a)
        n = str(a.get('strumento') or '')
        st = dict(s.get('strumenti') or {})
        if n not in st:
            raise M.ErroreMcp('Strumento sconosciuto: aggiorna l\'elenco del server.')
        acceso = bool(a.get('abilitato'))
        if acceso and st[n].get('rischio') in ('azione_esterna', 'critico') and a.get('accetto_rischio') is not True:
            raise M.ErroreMcp('Questo strumento agisce fuori da Lio (invia, paga, cancella): conferma di aver capito il rischio.')
        st[n] = dict(st[n], abilitato=acceso)
        self._mcp_reg().aggiorna(s['id'], strumenti=st)
        self._mcp_scrivi_reg('strumento', '%s/%s %s' % (s['nome'], n, 'acceso' if acceso else 'spento'))
        return {'strumento': n, 'abilitato': acceso}

    def _mcp_esegui(self, s, nome, argomenti, attore, jid):
        """Una chiamata vera: anonimizza, chiede il Controllo di uscita, rispetta i tetti, ripulisce la risposta."""
        reg = self._mcp_reg()
        privacy = AN.RIGOROSO if s['rete'] == 'pubblica' else AN.EQUILIBRATO
        anon = AN.Anonimizzatore(privacy, noti=self._ag_noti())
        pronti = M.prepara_argomenti(argomenti, anon)            # fail-closed
        anteprima = '%s › %s: %s' % (s['nome'], nome, str(pronti)[:500])
        if s['trasporto'] != 'stdio':
            if self._ag_gate('mcp:' + s['id'], s['nome'], ('web',) if s['rete'] == 'pubblica' else (), anteprima, 'strumento esterno', jid) != 'ok':
                raise M.ErroreMcp('Il Controllo di uscita non lascia uscire questa chiamata.')
        self._mcp_lim().usa(s['id'], jid)
        cl = M.Client(self._mcp_trasporto(s))
        try:
            cl.inizializza()
            ris = cl.chiama(nome, pronti)
        finally:
            cl.chiudi()
        testo, errore_srv = M.estrai_testo(ris)
        out = M.sanifica_output(testo, s['nome'], nome)
        reg.aggiorna(s['id'], ultimo_uso=datetime.now().isoformat(timespec='seconds'), usi=int(s.get('usi', 0)) + 1)
        rischio = (s.get('strumenti') or {}).get(nome, {}).get('rischio', '?')
        self._mcp_scrivi_reg('chiamata', '%s/%s [%s] %s%s' % (s['nome'], nome, rischio, attore,
                                                             ' SOSPETTO' if out['sospetto_injection'] else ''))
        out['errore_del_server'] = errore_srv
        out['mascherati'] = anon.audit()
        return out

    @_sicuro
    def mcp_chiama(self, a):
        """Usa uno strumento di un server. Solo le letture partono da sole; il resto e' una proposta o la tua conferma."""
        attore = self._mcp_attore()
        s = self._mcp_server(a)
        nome = str(a.get('strumento') or '')
        self._mcp_perm('lettura', attore)
        esito = M.decidi(s, nome, attore, a.get('conferma'), a.get('accetto_rischio'))
        argomenti = a.get('argomenti') if isinstance(a.get('argomenti'), dict) else {}
        if esito == 'proponi':
            return {'proposta': True, 'messaggio': 'Questo strumento non e\' di sola lettura: lo propongo, lo esegui tu.'}
        jid = str(a.get('jid') or '') or None
        try:
            out = self._mcp_esegui(s, nome, argomenti, attore, jid)
        except US.ServeConsenso:
            return {'serve_consenso': True, 'messaggio': 'Aspetto il tuo ok nel Controllo di uscita.'}
        return out

    @_sicuro
    def mcp_registro(self, a):
        """Cosa e' stato fatto con gli strumenti esterni (solo cio' che e' passato, mai i contenuti)."""
        try:
            voci = json.loads(self.db.kv_get(KV_REG) or '[]')
        except (ValueError, TypeError):
            voci = []
        return {'voci': list(reversed(voci[-40:]))}

    # ----- la chat propone, non attiva (proposte_mcp.py). Si aggancia alla chat senza toccare api_chat.py: in MailAssistant
    #       questo mixin viene prima di ChatMixin.
    def chat(self, args):
        res = super().chat(args)
        try:
            self._mcp_accoda_proposta(args, res)
        except Exception as e:      # noqa: BLE001  una proposta non deve mai rompere la chat
            self.log('mcp: proposta non aggiunta (%s)' % type(e).__name__)
        return res

    def _mcp_accoda_proposta(self, args, res):
        if self.db.kv_get(KV_PROPOSTE) != '1' or not (isinstance(res, dict) and res.get('ok')):
            return
        d = res.get('data')
        risposta = str((d or {}).get('testo') or '')
        # mai in mezzo a una conferma o a una domanda: un «si'» deve restare riferito a quella
        if not risposta or d.get('tocco') or d.get('scelte') or risposta.rstrip().endswith('?') or self.db.kv_get('chat_pending'):
            return
        if not self._perm().consenti('mcp', 'proposta', 'lio'):
            return
        p = PM.proponi(str((args or {}).get('text') or '')[:500], self._mcp_reg().elenco())
        if not p:
            return
        chiave, frase = p
        try:
            viste = json.loads(self.db.kv_get(KV_PROPOSTE_VISTE) or '{}')
        except (ValueError, TypeError):
            viste = {}
        oggi = datetime.now().date().isoformat()
        viste = {k: v for k, v in (viste if isinstance(viste, dict) else {}).items() if v == oggi}
        if chiave in viste:
            return
        viste[chiave] = oggi
        self.db.kv_set(KV_PROPOSTE_VISTE, json.dumps(viste))
        d['testo'] = '%s\n\n%s' % (risposta, frase)

    @_sicuro
    def mcp_proposte_stato(self, a):
        """Se la chat puo' proporre di collegare strumenti esterni."""
        return {'attivo': self.db.kv_get(KV_PROPOSTE) == '1'}

    @_sicuro
    def mcp_proposte_imposta(self, a):
        """Accende o spegne le proposte di connettori in chat."""
        if self._mcp_attore() != 'utente':
            raise M.ErroreMcp('Lo decidi tu.')
        if not isinstance(a.get('attivo'), bool):
            raise M.ErroreMcp('Valore non valido.')
        self.db.kv_set(KV_PROPOSTE, '1' if a['attivo'] else '0')
        return {'attivo': a['attivo']}

    # ----- per i compiti dell'Assistente
    def _mcp_per_compito(self, jid):
        """Funzione per `ctx.mcp`: legge senza chiedere, il resto diventa una proposta. Mai altro."""
        def f(server, strumento, argomenti, titolo=''):
            s = self._mcp_reg().get(str(server))
            if not s:
                raise AG.ErroreAgente('Server non collegato.')
            try:
                self._mcp_perm('lettura', 'lio')
                esito = M.decidi(s, str(strumento), 'lio')
            except M.ErroreMcp as e:
                raise AG.ErroreAgente(str(e))
            if esito == 'proponi':
                if not self._perm_proponi('mcp_chiama'):
                    raise AG.ErroreAgente('Gli strumenti esterni non possono fare proposte (Permessi).')
                pid = self.proposte().crea('mcp', 'mcp_chiama', titolo or '%s › %s' % (s['nome'], strumento), 'Richiesta da un compito dell\'Assistente',
                                           'agente', 'incerto', {'comando': 'mcp_chiama', 'args': {'server': s['id'], 'strumento': str(strumento), 'argomenti': argomenti}})
                return {'proposta': pid}
            try:
                out = self._mcp_esegui(s, str(strumento), argomenti if isinstance(argomenti, dict) else {}, 'lio', jid)
            except US.ServeConsenso:
                raise AG.Fermo('consenso')
            except (M.ErroreMcp, AN.ErroreAnonimizzazione) as e:
                raise AG.ErroreAgente(str(e) or 'Strumento non raggiungibile.')
            return {'testo': out['testo'], 'sospetto': out['sospetto_injection']}
        return f


def modulo_mcp(app):
    c = Comando
    return Modulo('mcp', [
        c('mcp_server_elenco', app.mcp_server_elenco, LETTURA, descrizione='Server MCP collegati, stato e rischio degli strumenti'),
        c('mcp_server_aggiungi', app.mcp_server_aggiungi, SCRITTURA, lento=True, conferma=True, descrizione='Collega un server MCP (solo tu, con conferma)'),
        c('mcp_server_togli', app.mcp_server_togli, SCRITTURA, conferma=True, descrizione='Scollega un server MCP e cancella il suo token'),
        c('mcp_server_scopri', app.mcp_server_scopri, LETTURA, lento=True, descrizione='Aggiorna l\'elenco degli strumenti di un server'),
        c('mcp_server_imposta', app.mcp_server_imposta, SCRITTURA, conferma=True, descrizione='Livello o sospensione di un server MCP'),
        c('mcp_strumento_imposta', app.mcp_strumento_imposta, SCRITTURA, conferma=True, descrizione='Accende o spegne uno strumento di un server MCP'),
        c('mcp_chiama', app.mcp_chiama, SCRITTURA, lento=True, conferma=True, descrizione='Usa uno strumento di un server MCP (letture da sole, il resto con conferma)'),
        c('mcp_proposte_stato', app.mcp_proposte_stato, LETTURA, descrizione='La chat propone connettori: acceso/spento'),
        c('mcp_proposte_imposta', app.mcp_proposte_imposta, SCRITTURA, descrizione='Accende o spegne le proposte di connettori in chat'),
        c('mcp_registro', app.mcp_registro, LETTURA, descrizione='Registro dell\'uso degli strumenti esterni'),
    ], 'Strumenti esterni (MCP): server collegati da te, con rischio per strumento e conferma per tutto cio\' che agisce fuori')
