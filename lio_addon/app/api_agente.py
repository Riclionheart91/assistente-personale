"""Assistente agentico di Lio (ricerca approfondita, analista dati, compiti a passi) + provider AI + accesso a Internet. Mixin di MailAssistant.

Il motore sta in agente.py, i provider e il web in provider_ai.py, l'anonimizzazione in anonimizza.py. Qui c'e' solo il collegamento
con Lio: fonti (comandi di sola lettura del registro), dati, coda dei lavori (un solo lavoro pesante per volta), notifica a fine lavoro.
Ogni istanza (Riccardo, partner) ha i suoi lavori, i suoi provider, le sue chiavi e il suo budget: niente passa da un profilo all'altro."""
import json
import os
import threading
import time
from datetime import datetime, timedelta

import agente as AG
import anonimizza as AN
import archivio_smb as smb
import provider_ai as PA
import stato_lavoro as SL
import uscita as US
import libreria as LB
from api_orchestratore import registro_filtrato
from moduli import Comando, Modulo, LETTURA, SCRITTURA
from orchestratore import _ripulisci
from proposte import Proposte

_PESANTE = threading.Lock()         # un solo lavoro pesante per volta in tutto il processo
_ARTEFATTI_MAX = 20000
_STORIA_CASA_GIORNI = 30


def _ok(d):
    return {'ok': True, 'data': d, 'error': None}


def _err(m):
    return {'ok': False, 'data': None, 'error': m}


def _scheda(j, completo=False):
    d = {k: j.get(k) for k in ('id', 'tipo', 'titolo', 'stato', 'progresso', 'passo_corrente', 'creato', 'aggiornato', 'errore', 'salvato', 'chiamate', 'token')}
    d['passi'] = j.get('passi') or []
    try:
        d['stato_lavoro'] = SL.livelli(j)      # tre livelli per l'interfaccia (mascherati)
    except Exception:      # noqa: BLE001
        d['stato_lavoro'] = None
    if completo:
        d['risultato'] = j.get('risultato')
        d['input'] = j.get('input')
    else:
        d['anteprima'] = str((j.get('risultato') or {}).get('testo') or '')[:140]
    return d


class AgenteMixin:
    # ----- servizi (creati alla prima richiesta, mai prima: nei test si possono sostituire)
    def _ag_scheda(self, j, completo=False):
        d = _scheda(j, completo)
        if j and j.get('stato') == 'serve_te':
            att = self._ag_us().in_attesa_per(j['id'])
            if att:
                r = att[-1]
                d['uscita'] = {k: r.get(k) for k in ('id', 'servizio', 'nome', 'categorie', 'motivo', 'anteprima', 'quando')}
        return d

    def _ag_lavori(self):
        l = self.__dict__.get('_ag_lav')
        if l is None:
            l = AG.Lavori(self.db.kv_get, self.db.kv_set)
            self.__dict__['_ag_lav'] = l
        return l

    def _ag_impost(self):
        return PA.Impostazioni(self.db.kv_get, self.db.kv_set)

    def _ag_chiavi(self):
        return PA.Chiavi(os.path.join(self.data_dir, 'agente_chiavi.json'))

    def _ag_noti(self):
        """Nomi e contatti che Lio conosce: si mascherano sempre prima di uscire."""
        noti = set()
        try:
            n = (getattr(self, 'profile', None) or {}).get('nome')
            if n:
                noti.add(str(n))
            for p in self.persone.elenco():
                if p.get('nome'):
                    noti.add(str(p['nome']))
        except Exception:      # noqa: BLE001
            pass
        return sorted(noti)

    def _ag_provider_extra(self):
        """Provider dichiarati in apps.yaml (chiavi da secrets.yaml): `agente_providers`, piu' quelli gia' usati da Lio (Gemini, Mistral)."""
        a = getattr(self, 'args', None) or {}
        extra = [dict(x) for x in (a.get('agente_providers') or []) if isinstance(x, dict)]
        for p in (a.get('providers') or []):
            if not isinstance(p, dict) or not p.get('api_key'):
                continue
            nome = 'gemini' if p.get('kind') == 'gemini' else ('mistral' if 'mistral' in str(p.get('base_url', '')) else 'groq' if 'api.groq.com' in str(p.get('base_url', '')) else None)
            if nome and not any(e.get('name') == nome for e in extra):
                extra.append({'name': nome, 'api_key': p['api_key'], 'model': p.get('model'), 'base_url': p.get('base_url')})
        return extra

    def _ag_router(self):
        r = self.__dict__.get('_ag_rt')
        if r is None:
            kv = (self.db.kv_get, self.db.kv_set)
            r = PA.Router(self._ag_impost(), PA.Consumi(*kv), self._ag_chiavi(), self._ag_provider_extra(), log=self.log,
                          noti=self._ag_noti, audit_kv=kv, gate=self._ag_gate)
            self.__dict__['_ag_rt'] = r
        return r

    def _ag_web(self):
        w = self.__dict__.get('_ag_wb')
        if w is None:
            kv = (self.db.kv_get, self.db.kv_set)
            router = self._ag_router()
            w = PA.Web(self._ag_impost(), self._ag_chiavi(), (getattr(self, 'args', None) or {}).get('agente_web') or {},
                       noti=self._ag_noti, audit=router._audit, gate=self._ag_gate)
            self.__dict__['_ag_wb'] = w
        return w

    # ----- controllo di uscita (uscita.py): l'utente decide cosa lascia la Pi, con l'anteprima di cio' che uscirebbe
    def _ag_us(self):
        u = self.__dict__.get('_ag_usc')
        if u is None:
            u = US.Uscite(self.db.kv_get, self.db.kv_set, notifica=self._ag_notifica_uscita)
            self.__dict__['_ag_usc'] = u
        return u

    def _ag_gate(self, servizio, nome, categorie, anteprima, motivo, jid):
        if not self._perm_esterne_ok():       # permessi: «Internet e AI esterne» a «nessuno» = niente esce
            return 'no'
        titolo = ''
        if jid:
            try:
                titolo = (self._ag_lavori().get(jid) or {}).get('titolo', '')
            except Exception:      # noqa: BLE001
                titolo = ''
        return self._ag_us().valuta(servizio, nome, categorie, anteprima, motivo, jid, titolo)

    def _ag_notifica_uscita(self, r):
        testo = 'Lio vuole usare %s%s. Guarda cosa uscirebbe e decidi.' % (r['nome'], (' per «%s»' % r['compito']) if r.get('compito') else '')
        try:
            self.notify('Serve il tuo ok', testo[:140], tag='uscita-' + r['id'], categoria='proposte', vai='oggi')
        except Exception as e:      # noqa: BLE001
            self.log('assistente: notifica di uscita non inviata (%s)' % type(e).__name__)

    def _ag_reg(self, tipo, dettaglio):
        try:
            self.assistant.registra(tipo, dettaglio)
        except Exception:      # noqa: BLE001
            pass

    # ----- fonti
    SORGENTI = {      # fonte -> (comando del registro, categoria di dato)
        'posta': 'mail', 'pratiche': 'pratiche', 'documenti': 'documenti_elenco', 'archivio': 'archivio_smb_cerca', 'cloud': 'cloud_cerca',
        'soldi': 'wallet_cerca', 'casa': 'casa_elenco', 'agenda': 'promemoria', 'inventario': 'inventario_cerca'}

    def _ag_fonti(self):
        membro = bool(getattr(self, '_membro', False))
        out = []
        for f, cmd in self.SORGENTI.items():
            if membro and f in ('casa', 'archivio'):
                continue
            try:
                if self.moduli.ha(cmd):
                    out.append(f)
            except Exception:      # noqa: BLE001
                pass
        if self._ag_web().attivo():
            out.append('web')
        return out

    def _ag_cmd(self, nome, args):
        r = self._ia_esegui_comando(nome, args)
        if not isinstance(r, dict) or not r.get('ok'):
            raise AG.ErroreAgente(str((r or {}).get('error') or 'non risponde')[:100])
        return r.get('data')

    def _ag_cerca(self, fonte, q):
        """Risultati come {titolo, dettaglio, rif}: solo titoli e metadati, mai corpi di mail o documenti interi."""
        q = AG.pulisci(q, 80)
        words = AG.parole_chiave(q) or [q.lower()]
        out = []
        if fonte == 'posta':
            for m in (self._ag_cmd('mail', {'q': q, 'limit': 10, 'filtro': 'tutte'}) or {}).get('mail', []):
                out.append({'titolo': m.get('titolo'), 'dettaglio': '%s, %s' % (m.get('mittente', ''), str(m.get('ricevuta') or '')[:10]), 'rif': 'mail:%s' % m.get('key')})
        elif fonte == 'pratiche':
            for p in (self._ag_cmd('pratiche', {'q': q, 'filtro': 'tutte', 'limit': 10}) or []):
                out.append({'titolo': p.get('titolo') or p.get('oggetto'), 'dettaglio': ('scadenza %s' % p['scadenza']) if p.get('scadenza') else str(p.get('stato') or ''), 'rif': 'pratica:%s' % p.get('id')})
        elif fonte == 'documenti':
            for d in (self._ag_cmd('documenti_elenco', {'q': q, 'limite': 10}) or {}).get('documenti', []):
                out.append({'titolo': d.get('titolo'), 'dettaglio': '%s %s' % (d.get('categoria') or '', d.get('data_doc') or ''), 'rif': 'documento:%s' % d.get('id')})
        elif fonte in ('archivio', 'cloud'):
            cmd = 'archivio_smb_cerca' if fonte == 'archivio' else 'cloud_cerca'
            for f in (self._ag_cmd(cmd, {'q': q, 'limit': 10}) or {}).get('file', []):
                nome = f.get('n') or f.get('nome') or str(f.get('percorso') or '').rsplit('/', 1)[-1]
                perc = f.get('p') or f.get('percorso') or ''
                out.append({'titolo': nome, 'dettaglio': str(perc)[:120], 'rif': '%s:%s' % (fonte, perc)})
        elif fonte == 'soldi':
            for m in (self._ag_cmd('wallet_cerca', {'q': q, 'giorni': 120}) or {}).get('movimenti', [])[:10]:
                out.append({'titolo': m.get('desc'), 'dettaglio': '%s, %s, %s' % (m.get('data'), AG.eur(m.get('importo') or 0), m.get('cat_nome') or 'senza categoria'), 'rif': 'movimento:%s' % m.get('id')})
        elif fonte == 'inventario':
            for v in (self._ag_cmd('inventario_cerca', {'q': q}) or {}).get('voci', [])[:10]:
                out.append({'titolo': v.get('nome') or str(v)[:60], 'dettaglio': str(v.get('dove') or v.get('quantita') or ''), 'rif': 'inventario:%s' % (v.get('nome') or '')})
        elif fonte == 'agenda':
            for v in (self._ag_cmd('promemoria', {}) or {}).get('voci', []):
                t = str(v.get('titolo') or v.get('nome') or '')
                if any(w in t.lower() for w in words):
                    out.append({'titolo': t, 'dettaglio': str(v.get('scadenza') or '')[:25], 'rif': 'promemoria:%s' % t[:40]})
        elif fonte == 'casa':
            def piatto(x, acc, prof=0):
                if prof > 5:
                    return
                if isinstance(x, dict):
                    if x.get('id') and x.get('nome'):
                        acc.append(x)
                    for v in x.values():
                        piatto(v, acc, prof + 1)
                elif isinstance(x, list):
                    for v in x:
                        piatto(v, acc, prof + 1)
            acc = []
            piatto(self._ag_cmd('casa_elenco', {}), acc)
            for e in acc:
                if any(w in str(e['nome']).lower() for w in words):
                    out.append({'titolo': e['nome'], 'dettaglio': '%s, %s' % (e.get('area') or '', e.get('stato') or ''), 'rif': 'casa:%s' % e['id']})
        return [o for o in out if o.get('titolo')][:10]

    def _ag_web_cerca(self, q, jid=None):
        web = self._ag_web()
        try:
            res = web.cerca(q, 5, jid=jid)
        except US.ServeConsenso:
            raise AG.Fermo('consenso')
        except AN.ErroreAnonimizzazione:
            raise AG.ErroreAgente('Ricerca web saltata: la domanda contiene dati che non possono uscire.')
        except PA.ErroreWeb as e:
            raise AG.ErroreAgente(str(e))
        out = []
        for r in res:
            extra = ''
            if self._ag_impost().leggi()['web_fetch'] and len(out) < 2:
                try:
                    extra = web.leggi_pagina(r['url']).get('testo', '')[:400]
                except (PA.ErroreWeb, Exception):      # noqa: BLE001
                    extra = ''
            out.append({'titolo': r['titolo'], 'dettaglio': (r['estratto'] + (' ' + extra if extra else ''))[:300], 'rif': r['url']})
        return out

    # ----- dati per l'analista
    def _ag_dati(self, dataset, inp):
        oggi = self.assistant.now().date()
        spec = AG.spec_euristica(inp['domanda'], oggi)
        if dataset == 'soldi':
            a = self.assistant
            if not a._wallet_ok():
                raise AG.ErroreAgente('Wallet non collegato.')
            reali = a._wallet_reali()
            recs = a.wallet.records((oggi - timedelta(days=spec['giorni'] + 1)).isoformat(), (oggi + timedelta(days=1)).isoformat(), max_pages=8)
            righe = []
            for r in recs:
                if r.get('accountId') not in reali or r.get('transfer'):
                    continue
                v = float((r.get('amount') or {}).get('value') or 0)
                righe.append({'data': AG_giorno(r.get('recordDate')), 'importo': abs(v), 'tipo': 'spesa' if v < 0 else 'entrata',
                              'voce': (r.get('counterParty') or r.get('note') or '')[:60], 'categoria': (r.get('category') or {}).get('name') or ''})
            return righe, {'fonte': 'Wallet (conti reali, senza giroconti)', 'vuoto': 'Non ci sono movimenti nel periodo.'}
        if dataset == 'csv':
            if bool(getattr(self, '_membro', False)):
                raise AG.ErroreAgente('L\'archivio in rete non e\' disponibile per questo profilo.')
            try:
                base = self.assistant._smb_base()
                reale = smb.risolvi(base, inp['percorso'])
            except smb.ErroreArchivio as e:
                raise AG.ErroreAgente(str(e))
            if not os.path.isfile(reale) or not reale.lower().endswith(('.csv', '.txt')):
                raise AG.ErroreAgente('Indica un file CSV dell\'archivio.')
            if os.path.getsize(reale) > 2 * 1024 * 1024:
                raise AG.ErroreAgente('Il file e\' troppo grande (oltre 2 MB).')
            with open(reale, 'rb') as f:
                testo = f.read().decode('utf-8-sig', 'replace')
            return AG.righe_da_csv(testo), {'fonte': 'File %s dell\'archivio' % os.path.basename(reale), 'vuoto': 'Il file non ha righe utili.'}
        if dataset == 'casa':
            if bool(getattr(self, '_membro', False)):
                raise AG.ErroreAgente('La Casa non e\' analizzabile da questo profilo.')
            consentite = set(self._casa_cfg()['entita'])
            eid = inp.get('entita') or ''
            if not eid:
                parole = AG.parole_chiave(inp['domanda'])
                for e in self._casa_tutte():
                    if e['id'] in consentite and e['id'].startswith('sensor.') and any(w in str(e['nome']).lower() for w in parole):
                        eid = e['id']
                        break
            if eid not in consentite:
                raise AG.ErroreAgente('Indica un sensore che Lio puo\' leggere (impostazioni di Casa).')
            serie = self._ctl_storia(eid, min(max(1, spec['giorni']), _STORIA_CASA_GIORNI))
            righe = []
            for t, v in serie:
                try:
                    x = float(v)
                except (TypeError, ValueError):
                    continue
                righe.append({'data': datetime.fromtimestamp(t).date().isoformat(), 'importo': abs(x), 'tipo': 'spesa', 'voce': eid, 'categoria': ''})
            return righe, {'fonte': 'Storico di %s letto da Home Assistant (max %d giorni)' % (eid, _STORIA_CASA_GIORNI), 'vuoto': 'Il sensore non ha dati numerici nel periodo.'}
        raise AG.ErroreAgente('Dati non disponibili.')

    # ----- IA: sempre anonimizzata
    def _ag_llm(self, ctx):
        def chiedi(compito, sistema, prompt, categorie=(), in_json=False):
            a = self.assistant
            if not a.setting('usa_ia'):
                return None
            resta_m, resta_g = self._ia_resta()
            if resta_m <= 0 or resta_g <= 0:
                return None
            self._ia_conta()
            if not in_json:
                sistema = self._pers_sistema(sistema)
            r = self._ag_router().chiedi(compito, sistema, prompt, categorie, uso_job=ctx.uso, in_json=in_json, jid=ctx.jid)
            if r:
                return r
            # motore storico di Lio (Gemini gratuito...): anche qui SEMPRE anonimizzato e fail-closed
            conf = self._ag_impost().leggi()
            if self._ag_router().candidati(compito) == [] and getattr(a, 'llm', None) is not None and getattr(a.llm, 'providers', None):
                anon = AN.Anonimizzatore(conf['privacy'], noti=self._ag_noti())
                try:
                    s2, p2 = anon.maschera(sistema), anon.maschera(prompt)
                except AN.ErroreAnonimizzazione:
                    return None
                if self._ag_gate('motore_storico', 'il motore di Lio (Gemini/Groq)', categorie, p2, compito, ctx.jid) != 'ok':
                    return None
                out = a.llm.generate(s2, p2, in_json, 'agente')
                if out:
                    self._ag_router()._audit({'quando': datetime.now().isoformat(timespec='seconds'), 'compito': compito, 'provider': 'motore_storico',
                                              'esito': 'anonimizzato', 'categorie': anon.audit(), 'caratteri': len(s2) + len(p2), 'categorie_dato': sorted(set(categorie))})
                    return anon.ripristina(out)
            return None
        return chiedi

    def _ag_ctx(self, jid, tipo):
        ctx = AG.Contesto(self._ag_lavori(), jid, tipo, self._ag_fonti())
        ctx.cerca = self._ag_cerca
        ctx.web_attivo = lambda: self._ag_web().attivo()
        ctx.web_cerca = lambda q, _j=jid: self._ag_web_cerca(q, _j)
        ctx.llm = self._ag_llm(ctx)
        ctx.dati = self._ag_dati
        filtrato = registro_filtrato(self.moduli)
        ctx.letture = lambda: frozenset(s['nome'] for s in filtrato.strumenti(solo_lettura=True))
        ctx.proponibili = lambda: frozenset(s['nome'] for s in filtrato.strumenti() if s['tipo'] != LETTURA)
        ctx.leggi = lambda nome, args: _ripulisci(self._ia_esegui_comando(nome, args))
        tutti = {s['nome']: s for s in filtrato.strumenti()}

        def proponi(nome, args, titolo):
            s = tutti.get(nome)
            if not s:
                return None
            if not self._perm_proponi(nome):
                return None
            return self.proposte().crea(s['dominio'], nome, titolo, 'Richiesta da un compito dell\'Assistente', 'agente', 'incerto', {'comando': nome, 'args': args})
        ctx.proponi = proponi
        ctx.contesto_acquisti = lambda: self._acq_contesto()
        ctx.mcp = self._mcp_per_compito(jid) if self._mcp_reg().elenco() else None

        def scrivi(nome, testo):
            area = os.path.join(self.data_dir, 'agente', jid)
            os.makedirs(area, exist_ok=True)
            n = AG.nome_file_sicuro(nome)
            dest, k = os.path.join(area, n), 1
            while os.path.exists(dest):
                k += 1
                dest = os.path.join(area, '%d-%s' % (k, n))
            if os.path.dirname(os.path.realpath(dest)) != os.path.realpath(area):
                return None
            with open(dest, 'w', encoding='utf-8') as f:
                f.write(str(testo)[:_ARTEFATTI_MAX])
            base = os.path.basename(dest)
            self._lib().registra(nome, 'bozza', tipo, jid, os.path.join(jid, base))
            return base
        ctx.scrivi_bozza = scrivi
        return ctx

    # ----- coda e lavoratore
    def _ag_sveglia(self):
        """Due corsie: i lavori leggeri (analisi) girano subito, in parallelo; i pesanti (ricerca, compito) uno alla volta."""
        if getattr(self, '_ag_sincrono', False):
            self._ag_ciclo(True)
            self._ag_ciclo(False)
            return
        for pesante in (True, False):
            chiave = '_ag_th_p' if pesante else '_ag_th_l'
            t = self.__dict__.get(chiave)
            if t is None or not t.is_alive():
                t = threading.Thread(target=self._ag_ciclo, args=(pesante,), daemon=True)
                self.__dict__[chiave] = t
                t.start()

    def _ag_ciclo(self, pesante=True):
        lav = self._ag_lavori()
        while True:
            j = lav.prossimo(solo_pesanti=pesante, solo_leggeri=not pesante)
            if not j:
                return
            if pesante:
                with _PESANTE:
                    AG.esegui_lavoro(lav, j['id'], self._ag_ctx, self._ag_alla_fine)
            else:
                AG.esegui_lavoro(lav, j['id'], self._ag_ctx, self._ag_alla_fine)

    def _ag_alla_fine(self, j):
        consegna = getattr(self, '_lav_consegna', None)      # lavoro partito dalla chat: il risultato torna li'
        if consegna:
            try:
                consegna(j)
            except Exception as e:      # noqa: BLE001  la notifica deve partire comunque
                self.log('assistente: risultato non consegnato in chat (%s)' % type(e).__name__)
        if j.get('notificato'):
            return
        self._ag_lavori().aggiorna(j['id'], notificato=True)
        if j['stato'] == 'annullato':
            return
        testo = ('Ho finito: %s' % j['titolo']) if j['stato'] == 'finito' else ('Non sono riuscito: %s' % j['titolo'])
        try:
            self.notify('Assistente', testo[:120], tag='agente-' + j['id'], categoria='proposte', vai='oggi')
        except Exception as e:      # noqa: BLE001
            self.log('assistente: notifica non inviata (%s)' % type(e).__name__)

    def agente_giro_avvio(self, kwargs=None):
        """Dopo un riavvio: i lavori rimasti a meta' ripartono (il compito dal passo dopo l'ultimo fatto)."""
        try:
            if AG.riprendi_dopo_riavvio(self._ag_lavori()):
                self._ag_sveglia()
        except Exception as e:      # noqa: BLE001
            self.log('assistente: ripresa lavori non riuscita (%s)' % type(e).__name__)

    # ----- comandi
    def _ag_avvia(self, tipo, args):
        try:
            inp, titolo = AG.valida_input(tipo, args)
        except AG.ErroreAgente as e:
            return _err(str(e))
        if tipo == 'ricerca' and 'web' in inp['fonti'] and not self._ag_web().attivo():
            inp['fonti'] = [f for f in inp['fonti'] if f != 'web'] or [f for f in AG.FONTI if f != 'web']
        lav = self._ag_lavori()
        with self.__dict__.setdefault('_ag_blocco', threading.Lock()):
            if lav.avvii_ultima_ora() >= AG.MAX_AVVII_ORA:
                return _err('Hai gia\' avviato molti lavori in quest\'ora: riprova tra poco.')
            if len(lav.attivi()) >= 1 + AG.MAX_CODA:
                return _err('Ho gia\' altri lavori in coda: aspetta che finiscano.')
            j = lav.crea(tipo, titolo, inp)
        self._ag_reg('assistente', '%s avviata' % tipo)
        self._ag_sveglia()
        return _ok(self._ag_scheda(lav.get(j['id']) or j))

    def _ag_lavoro(self, args, tipo=None):
        jid = str((args or {}).get('id') or '')
        j = self._ag_lavori().get(jid) if jid.isalnum() and len(jid) < 20 else None
        if not j or (tipo and j['tipo'] != tipo):
            return None
        return j

    def _ag_stato(self, tipo):
        def f(args):
            j = self._ag_lavoro(args, tipo)
            return _ok(self._ag_scheda(j)) if j else _err('Non trovo il lavoro.')
        return f

    def _ag_risultato(self, tipo):
        def f(args):
            j = self._ag_lavoro(args, tipo)
            return _ok(self._ag_scheda(j, True)) if j else _err('Non trovo il lavoro.')
        return f

    def _ag_annulla(self, tipo):
        def f(args):
            j = self._ag_lavoro(args, tipo)
            if not j:
                return _err('Non trovo il lavoro.')
            if j['stato'] in AG.FINALI:
                return _ok(self._ag_scheda(j))
            self._ag_lavori().aggiorna(j['id'], stato='annullato')
            return _ok(self._ag_scheda(self._ag_lavori().get(j['id'])))
        return f

    def compito_pausa(self, args):
        j = self._ag_lavoro(args, 'compito')
        if not j:
            return _err('Non trovo il compito.')
        if j['stato'] == 'in_coda':
            self._ag_lavori().aggiorna(j['id'], stato='in_pausa')
        elif j['stato'] == 'in_corso':
            self._ag_lavori().aggiorna(j['id'], pausa_richiesta=True)
        return _ok(self._ag_scheda(self._ag_lavori().get(j['id'])))

    def compito_riprendi(self, args):
        j = self._ag_lavoro(args, 'compito')
        if not j or j['stato'] != 'in_pausa':
            return _err('Il compito non e\' in pausa.')
        self._ag_lavori().aggiorna(j['id'], stato='in_coda', pausa_richiesta=False)
        self._ag_sveglia()
        return _ok(self._ag_scheda(self._ag_lavori().get(j['id'])))

    def agente_lavori(self, args=None):
        return _ok({'lavori': [self._ag_scheda(j) for j in self._ag_lavori().elenco()[:30]]})

    # ----- libreria (libreria.py): tutto cio' che Lio ha prodotto, solo nella sua cartella
    def _lib(self):
        l = self.__dict__.get('_lib_obj')
        if l is None:
            base = os.path.join(self.data_dir, 'agente')
            os.makedirs(base, exist_ok=True)
            l = LB.Libreria(self.db.kv_get, self.db.kv_set, base)
            self.__dict__['_lib_obj'] = l
        return l

    def _lib_sincronizza(self):
        """I lavori finiti entrano da soli in libreria (una volta sola, con la loro voce)."""
        lib = self._lib()
        gia = {v.get('chiave') for v in lib._voci()} | lib.rimossi()
        for j in self._ag_lavori().elenco():
            if j.get('stato') != 'finito' or not j.get('risultato') or ('job:' + j['id']) in gia:
                continue
            try:
                area = os.path.join(self.data_dir, 'agente', 'libreria')
                os.makedirs(area, exist_ok=True)
                nome = '%s.md' % j['id']
                with open(os.path.join(area, nome), 'w', encoding='utf-8') as f:
                    f.write('\n'.join(self._ag_righe_report(j)))
                lib.registra(j['titolo'], 'analisi' if j.get('tipo') == 'analisi' else 'report', j.get('tipo') or 'ricerca',
                             j['id'], os.path.join('libreria', nome), chiave='job:' + j['id'])
            except Exception:      # noqa: BLE001
                continue

    def libreria_elenco(self, args=None):
        a = args or {}
        self._lib_sincronizza()
        return _ok({'voci': self._lib().elenco(a.get('q') or '', a.get('tipo') or '', a.get('origine') or '')})

    def libreria_anteprima(self, args):
        r = self._lib().anteprima(str((args or {}).get('id') or ''))
        return _ok(r) if r else _err('Non trovo questo file.')

    def libreria_scarica(self, args):
        r = self._lib().scarica(str((args or {}).get('id') or ''))
        return _ok(r) if r else _err('Non trovo questo file.')

    def libreria_elimina(self, args):
        a = args or {}
        if a.get('conferma') is not True:
            return _err('Serve la tua conferma per eliminare.')
        if not self._lib().elimina(str(a.get('id') or '')):
            return _err('Non trovo questo file.')
        self._ag_reg('assistente', 'libreria: file eliminato')
        return _ok({'eliminato': True})

    def _ag_righe_report(self, j):
        r = j['risultato']
        righe = ['# %s' % j['titolo'], '', r.get('testo', '')]
        if r.get('tipo') == 'acquisto':
            righe += ['', '| Venditore | Prezzo | Esito |', '|---|---|---|'] + [
                '| %s | %s | %s |' % (t.get('venditore'), ('%.2f €' % t['prezzo']) if t.get('prezzo') is not None else 'n.d.', t.get('livello')) for t in r.get('tabella') or []]
            righe += ['', 'Avvisi:'] + ['- %s' % a for a in r.get('avvisi') or []] + ['', 'Ne vale la pena?'] + ['- %s' % a for a in r.get('consigli') or []]
            righe += ['', 'Il pagamento lo fai tu sul sito del venditore: Lio non inserisce dati di carta e non paga.']
        elif r.get('tabella'):
            righe += ['', '| Voce | Valore |', '|---|---|'] + ['| %s | %s |' % (t['voce'], t['valore']) for t in r['tabella']]
        if r.get('metodo') and r.get('tipo') == 'analisi':
            righe += ['', 'Metodo: %s' % r['metodo']]
        if r.get('fonti'):
            righe += ['', 'Fonti:'] + ['[%s] %s (%s) %s' % (f.get('n'), f.get('titolo'), f.get('fonte'), f.get('rif') or '') for f in r['fonti']]
        return righe

    def agente_salva(self, args):
        """Salva il risultato in un file di testo nella cartella dell'Assistente (nella cartella dati di Lio, mai fuori)."""
        j = self._ag_lavoro(args)
        if not j or j['stato'] != 'finito' or not j.get('risultato'):
            return _err('Non c\'e\' ancora un risultato da salvare.')
        righe = self._ag_righe_report(j)
        area = os.path.join(self.data_dir, 'agente', 'salvati')
        os.makedirs(area, exist_ok=True)
        nome = '%s-%s.md' % (datetime.now().strftime('%Y%m%d'), AG.nome_file_sicuro(j['titolo']).rsplit('.', 1)[0][:40])
        with open(os.path.join(area, nome), 'w', encoding='utf-8') as f:
            f.write('\n'.join(righe))
        self._ag_lavori().aggiorna(j['id'], salvato=True)
        self._lib().registra(j['titolo'], 'analisi' if j.get('tipo') == 'analisi' else 'report', j.get('tipo') or 'ricerca', j['id'], os.path.join('salvati', nome), chiave='job:' + j['id'])
        return _ok({'file': nome})

    def agente_elimina(self, args):
        if args.get('conferma') is not True:
            return _err('Serve la tua conferma esplicita.')
        j = self._ag_lavoro(args)
        if not j:
            return _err('Non trovo il lavoro.')
        if j['stato'] not in AG.FINALI and j['stato'] not in ('in_pausa', 'serve_te'):
            return _err('Il lavoro e\' in corso: annullalo prima.')
        self._ag_lavori().elimina(j['id'])
        return _ok({'eliminato': True})

    def agente_stato(self, args=None):
        c = self._ag_impost().leggi()
        rt, web = self._ag_router(), self._ag_web()
        cons = rt.consumi.leggi()
        return _ok({'fonti': self._ag_fonti(), 'dataset': [d for d in AG.DATASET if not (getattr(self, '_membro', False) and d in ('casa', 'csv'))],
                    'provider': rt.stato(), 'web': web.stato(), 'config': c, 'token_mese': rt.consumi.totale_token(), 'mese': cons['mese'],
                    'profilo': 'personale' if getattr(self, '_membro', False) else 'principale',
                    'limiti': {k: dict(v) for k, v in AG.LIMITI.items()}, 'categorie_dato': list(PA.CATEGORIE_DATI)})

    def agente_uscite(self, args=None):
        return _ok({'uscite': self._ag_router().uscite(40)})

    # ----- controllo di uscita: comandi (non stanno tra quelli che l'Assistente puo' usare: il consenso lo da' solo l'utente)
    def uscita_stato(self, args=None):
        us = self._ag_us()
        return _ok({'attiva': us.impostazioni()['attiva'], 'regole': us.regole(), 'richieste': us.richieste(),
                    'in_attesa': len([r for r in us.richieste(True)])})

    def uscita_rispondi(self, args):
        rid = str((args or {}).get('id') or '')
        modo = str((args or {}).get('modo') or '')
        if modo not in US.MODI:
            return _err('Scegli una risposta: una volta, sempre, mai.')
        try:
            r = self._ag_us().rispondi(rid, modo)
        except ValueError:
            return _err('Risposta non valida.')
        if not r:
            return _err('Non trovo la richiesta (forse e\' scaduta).')
        self._ag_reg('assistente', 'uscita %s: %s' % (r.get('servizio'), modo))
        jid = r.get('jid')
        if jid:      # il lavoro riparte: se hai detto no, prosegue senza quel servizio
            j = self._ag_lavori().get(jid)
            if j and j.get('stato') == 'serve_te':
                self._ag_lavori().aggiorna(jid, stato='in_coda', passo_corrente='')
                self._ag_sveglia()
        return _ok({'richiesta': {k: r.get(k) for k in ('id', 'stato', 'servizio', 'categorie')}})

    def uscita_regola_togli(self, args):
        if args.get('conferma') is not True:
            return _err('Serve la tua conferma esplicita.')
        ok = self._ag_us().togli_regola(str(args.get('id') or ''))
        return _ok({'tolta': ok}) if ok else _err('Non trovo la regola.')

    def uscita_config(self, args):
        if args.get('conferma') is not True:
            return _err('Serve la tua conferma esplicita.')
        if not isinstance(args.get('attiva'), bool):
            return _err('Scegli acceso o spento.')
        return _ok(self._ag_us().imposta(args['attiva']))

    def agente_config(self, args):
        """Interruttori, privacy e tetti. Serve la conferma."""
        if args.get('conferma') is not True:
            return _err('Serve la tua conferma esplicita.')
        imp = self._ag_impost()
        c = imp.leggi()
        if isinstance(args.get('attivi'), dict):
            for k, v in args['attivi'].items():
                if k in {p['id'] for p in self._ag_router().elenco()} and isinstance(v, bool):
                    c['attivi'][k] = v
        if isinstance(args.get('categorie'), dict):
            for k, v in args['categorie'].items():
                if k in PA.CATEGORIE_DATI and isinstance(v, bool):
                    c['categorie'][k] = v
        if args.get('privacy') in AN.LIVELLI:
            c['privacy'] = args['privacy']
        for k in ('web', 'web_fetch'):
            if isinstance(args.get(k), bool):
                c[k] = args[k]
        if args.get('web_provider') in PA.CATALOGO_WEB or args.get('web_provider') == '':
            c['web_provider'] = args['web_provider']
        for k in ('budget_mese', 'budget_job'):
            if args.get(k) is not None:
                try:
                    c[k] = int(args[k])
                except (TypeError, ValueError):
                    return _err('Il tetto deve essere un numero.')
        imp.salva(c)
        c = imp.leggi()
        self._ag_reg('assistente', 'Impostazioni dell\'Assistente aggiornate')
        return _ok({'config': c})

    def agente_provider_collega(self, args):
        """Collega un provider incollando la chiave: file riservato dell'istanza, mai mostrata ne' registrata."""
        try:
            if args.get('conferma') is not True:
                return _err('Serve la tua conferma esplicita.')
            nome = str(args.get('nome') or '')
            if not self._ag_router().provider(nome):
                return _err('Provider sconosciuto.')
            if self._ag_router().provider(nome)['locale'] and not args.get('chiave'):
                self._ag_router()._extra.setdefault(nome, {'name': nome})
            else:
                self._ag_chiavi().metti(nome, args.get('chiave'))
            c = self._ag_impost().leggi()
            c['attivi'][nome] = True
            self._ag_impost().salva(c)
            self._ag_reg('assistente', 'Provider %s collegato' % nome)
            return _ok({'provider': self._ag_router().stato()})
        except PA.ErroreProvider as e:
            return _err(str(e))
        finally:
            AG_azzera(args)

    def agente_provider_scollega(self, args):
        if args.get('conferma') is not True:
            return _err('Serve la tua conferma esplicita.')
        nome = str(args.get('nome') or '')
        self._ag_chiavi().togli(nome)
        c = self._ag_impost().leggi()
        c['attivi'][nome] = False
        self._ag_impost().salva(c)
        self._ag_reg('assistente', 'Provider %s scollegato' % nome)
        return _ok({'provider': self._ag_router().stato()})

    def agente_provider_prova(self, args):
        ok, msg = self._ag_router().prova(str(args.get('nome') or ''))
        return _ok({'ok': ok, 'messaggio': msg})

    def agente_web_collega(self, args):
        try:
            if args.get('conferma') is not True:
                return _err('Serve la tua conferma esplicita.')
            k = str(args.get('servizio') or '')
            if k not in PA.CATALOGO_WEB:
                return _err('Servizio sconosciuto.')
            c = self._ag_impost().leggi()
            if k == 'searxng':
                if args.get('indirizzo') is not None:
                    url = PA.indirizzo_searxng(args.get('indirizzo'))
                    if not url:
                        return _err('Indirizzo non valido: deve iniziare con http:// o https://.')
                    c['searxng_url'] = url
                elif not self._ag_web().base_searxng():
                    return _err('Scrivi prima l\'indirizzo del tuo SearXNG.')
            c['web_provider'], c['web'] = k, True
            self._ag_impost().salva(c)
            self._ag_reg('assistente', 'Ricerca web: %s' % k)
            return _ok({'web': self._ag_web().stato()})
        except PA.ErroreProvider as e:
            return _err(str(e))
        finally:
            AG_azzera(args)

    def agente_web_prova(self, args=None):
        try:
            r = self._ag_web().cerca('meteo Roma oggi', 1)
            return _ok({'ok': True, 'messaggio': 'Funziona (%d risultati).' % len(r)})
        except (PA.ErroreWeb, AN.ErroreAnonimizzazione) as e:
            return _ok({'ok': False, 'messaggio': str(e)[:120]})
        except Exception:      # noqa: BLE001
            return _ok({'ok': False, 'messaggio': 'Il servizio non risponde.'})


def AG_giorno(rd):
    from core_base import giorno_locale
    return giorno_locale(rd)


def AG_azzera(args):
    from moduli import azzera_sensibili
    azzera_sensibili(args)


def modulo_agente(app):
    c = Comando
    com = [
        c('ricerca_avvia', lambda a: app._ag_avvia('ricerca', a), SCRITTURA, descrizione='Avvia una ricerca approfondita nelle fonti di Lio e sul web'),
        c('analisi_avvia', lambda a: app._ag_avvia('analisi', a), SCRITTURA, descrizione='Avvia un\'analisi dei dati (numeri calcolati dal codice)'),
        c('compito_avvia', lambda a: app._ag_avvia('compito', a), SCRITTURA, descrizione='Avvia un compito a passi (le azioni esterne diventano proposte)'),
        c('compito_pausa', app.compito_pausa, SCRITTURA, descrizione='Mette in pausa un compito'),
        c('compito_riprendi', app.compito_riprendi, SCRITTURA, descrizione='Riprende un compito in pausa'),
        c('agente_lavori', app.agente_lavori, LETTURA, descrizione='Cronologia dei lavori dell\'Assistente'),
        c('agente_stato', app.agente_stato, LETTURA, descrizione='Fonti, provider, web, budget e consumi dell\'Assistente'),
        c('agente_uscite', app.agente_uscite, LETTURA, descrizione='Registro di cosa e\' uscito verso servizi esterni (solo categorie e conteggi)'),
        c('agente_salva', app.agente_salva, SCRITTURA, descrizione='Salva il risultato di un lavoro in un file'),
        c('agente_elimina', app.agente_elimina, SCRITTURA, conferma=True, descrizione='Elimina un lavoro dalla cronologia'),
        c('agente_config', app.agente_config, SCRITTURA, conferma=True, descrizione='Interruttori, privacy e tetti dell\'Assistente'),
        c('agente_provider_collega', app.agente_provider_collega, SCRITTURA, conferma=True, descrizione='Collega un provider AI con la sua chiave'),
        c('agente_provider_scollega', app.agente_provider_scollega, SCRITTURA, conferma=True, descrizione='Scollega un provider AI'),
        c('agente_provider_prova', app.agente_provider_prova, LETTURA, lento=True, descrizione='Prova la connessione a un provider AI'),
        c('agente_web_collega', app.agente_web_collega, SCRITTURA, conferma=True, descrizione='Sceglie e collega il servizio di ricerca web'),
        c('agente_web_prova', app.agente_web_prova, LETTURA, lento=True, descrizione='Prova la ricerca web'),
    ]
    for tipo in AG.TIPI:
        com.append(c('%s_stato' % tipo, app._ag_stato(tipo), LETTURA, descrizione='Avanzamento di un lavoro'))
        com.append(c('%s_risultato' % tipo, app._ag_risultato(tipo), LETTURA, descrizione='Risultato di un lavoro'))
        com.append(c('%s_annulla' % tipo, app._ag_annulla(tipo), SCRITTURA, descrizione='Annulla un lavoro'))
    return Modulo('agente', com, 'Assistente: ricerca approfondita, analista dati e compiti a passi')


def modulo_uscita(app):
    c = Comando
    return Modulo('uscita', [
        c('uscita_stato', app.uscita_stato, LETTURA, descrizione='Regole e richieste del controllo di uscita'),
        c('uscita_rispondi', app.uscita_rispondi, SCRITTURA, descrizione='Risponde a una richiesta di uscita: una volta, sempre, mai'),
        c('uscita_regola_togli', app.uscita_regola_togli, SCRITTURA, conferma=True, descrizione='Toglie una regola del controllo di uscita'),
        c('uscita_config', app.uscita_config, SCRITTURA, conferma=True, descrizione='Accende o spegne il controllo di uscita'),
    ], 'Controllo di uscita: cosa lascia la Pi, verso quale servizio, con il tuo ok')


def modulo_libreria(app):
    c = Comando
    return Modulo('libreria', [
        c('libreria_elenco', app.libreria_elenco, LETTURA, descrizione='Elenco dei file prodotti da Lio, con ricerca'),
        c('libreria_anteprima', app.libreria_anteprima, LETTURA, descrizione='Anteprima di un file prodotto da Lio'),
        c('libreria_scarica', app.libreria_scarica, LETTURA, descrizione='Contenuto di un file prodotto da Lio, per scaricarlo o condividerlo'),
        c('libreria_elimina', app.libreria_elimina, SCRITTURA, conferma=True, descrizione='Elimina un file prodotto da Lio (mai file tuoi)'),
    ], 'Libreria: tutto ciò che Lio ha prodotto')
