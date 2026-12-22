"""Comandi dei Richiami («osservatori_*»): lavori lunghi che Lio tiene d'occhio e ti richiamano quando cambia qualcosa.
Un richiamo LEGGE soltanto (dati locali, o pagine pubbliche col browser integrato se acceso e permesso) e poi ti avvisa o prepara
una PROPOSTA da confermare: non compra, non paga, non scrive. Motore puro in osservatori_lavori.py."""
import json
import re
import threading
from datetime import datetime

import acquisti as AQ
import browser as BR
import osservatori_lavori as OL
from moduli import Comando, Modulo, LETTURA, SCRITTURA
from uscita import ServeConsenso

_LOCK = threading.Lock()


def _ok(d):
    return {'ok': True, 'data': d, 'error': None}


def _err(m):
    return {'ok': False, 'data': None, 'error': m}


def _sicuro(f):
    """Un errore di dominio diventa messaggio, mai traccia. Nessun dato di pagamento in nessun argomento."""
    def w(self, args=None):
        a = args if isinstance(args, dict) else {}
        try:
            AQ.blocca_dati_pagamento({k: v for k, v in a.items() if k != 'conferma'})
            return _ok(f(self, a))
        except (OL.ErroreRichiami, AQ.ErroreAcquisti) as e:
            return _err(str(e))
    w.__doc__ = f.__doc__
    w.__name__ = f.__name__
    return w


def _pubblico(v):
    """Cio' che vede il pannello: valore estratto e stato, mai testo di pagine."""
    k = ('id', 'titolo', 'fonte', 'parametri', 'condizione', 'stato', 'ogni_min', 'scade', 'ultimo_controllo', 'ultimo_esito', 'ultimo_valore',
         'ultimo_stato', 'scatti', 'ultimo_scatto', 'visto', 'ripeti', 'proponi', 'errori', 'creato', 'in_attesa')
    o = {x: v[x] for x in k if x in v}
    o['fonte_nome'] = OL.NOMI_FONTE.get(v.get('fonte'), '')
    o['descrizione'] = OL.descrivi(v)
    o['storico'] = [{'quando': s.get('quando'), 'valore': s.get('valore')} for s in (v.get('storico') or [])[:10]]
    return o


class RichiamiMixin:
    def _ric(self):
        return OL.Richiami(self.db.kv_get, self.db.kv_set)

    # ----- permessi: ogni fonte dipende dal suo collegamento
    def _ric_permesso(self, fonte):
        """Solleva FonteNonPronta se il collegamento della fonte e' a «nessuno»: non e' un errore, si aspetta."""
        conn = OL.CONNESSIONE_FONTE.get(fonte)
        if conn is None:
            return
        try:
            if conn == 'esterne':
                ok = self._perm_esterne_ok()
            else:
                ok = self._perm().consenti(conn, 'lettura', 'lio')
        except Exception:      # noqa: BLE001
            ok = False
        if not ok:
            raise OL.FonteNonPronta('permesso mancante: %s' % conn)

    # ----- fonti (backend reali; nei test se ne passano di finti a `OL.Richiami.controlla`)
    def _ric_fonti(self):
        def mk(n, f):
            def leggi(par):
                self._ric_permesso(n)
                return f(par)
            return OL.Fonte(n, leggi)
        return {'bolletta': mk('bolletta', self._ric_bolletta), 'pratica': mk('pratica', self._ric_pratica), 'wallet': mk('wallet', self._ric_wallet),
                'inventario': mk('inventario', self._ric_inventario), 'calendario': mk('calendario', self._ric_calendario),
                'tracking': mk('tracking', self._ric_tracking), 'web': mk('web', self._ric_web)}

    def _ric_bolletta(self, par):
        righe = [r for r in self.assistant._bollette_righe() if r.get('stato') != 'ignorata']
        tipo, forn = str(par.get('tipo') or '').lower(), str(par.get('fornitore') or '').lower()
        if tipo:
            righe = [r for r in righe if str(r.get('tipo') or '').lower() == tipo]
        if forn:
            righe = [r for r in righe if forn in str(r.get('fornitore') or '').lower()]
        if not righe:
            return {'stato': 'non_trovata'}
        aperte = sorted([r for r in righe if r.get('stato') == 'da_pagare'], key=lambda r: str(r.get('scadenza') or '9999'))
        r = aperte[0] if aperte else righe[0]
        return {'valore': r.get('importo'), 'stato': 'pagata' if r.get('stato') == 'pagata' else 'da_pagare', 'scadenza': r.get('scadenza')}

    def _ric_pratica(self, par):
        q = '%' + re.sub(r'([%_\\])', r'\\\1', str(par.get('testo') or '')) + '%'
        rows = self.assistant.db.all("SELECT titolo, stato, scadenza, importo FROM pratiche WHERE titolo LIKE ? ESCAPE '\\' ORDER BY id DESC LIMIT 1", (q,))
        if not rows:
            return {'stato': 'non_trovata'}
        r = rows[0]
        return {'valore': r.get('importo'), 'stato': 'chiusa' if r.get('stato') == 'chiusa' else 'aperta', 'scadenza': r.get('scadenza')}

    def _ric_wallet(self, par):
        a = self.assistant
        if not a._wallet_ok():
            raise OL.FonteNonPronta('Wallet non collegato')
        try:
            s = a.wallet_saldo()
        except Exception as e:      # noqa: BLE001
            raise OL.ErroreFonte(type(e).__name__)
        conto = str(par.get('conto') or '').lower()
        if not conto:
            return {'valore': s['totale']}
        for c in s['conti']:
            if conto in str(c['nome']).lower():
                return {'valore': c['saldo']}
        raise OL.ErroreFonte('conto non trovato')

    def _ric_inventario(self, par):
        a = self.assistant
        if not a._inv_ok():
            raise OL.FonteNonPronta('Inventario non configurato')
        esito, err = a._inv_manca_cache()
        if err or not esito:
            raise OL.ErroreFonte('inventario non raggiungibile')
        t = str(par.get('testo') or '').lower()
        manca = any(t in str(v.get('nome') or '').lower() for v in esito.get('voci') or [])
        return {'stato': 'manca' if manca else 'ok', 'valore': 1 if manca else 0}

    def _ric_calendario(self, par):
        c = self.assistant._kv_json('promemoria_apple', {})
        t = str(par.get('testo') or '').lower()
        for x in c.get('voci', []):
            if t in str(x.get('titolo') or '').lower():
                return {'stato': 'presente', 'scadenza': x.get('scadenza')}
        return {'stato': 'assente'}

    def _ric_tracking(self, par):
        """Spedizioni: guarda se dopo la creazione del richiamo e' arrivata una mail di consegna (solo oggetto e mittente, mai il testo)."""
        dal = str(par.get('_dal') or '')
        t = str(par.get('testo') or '').lower()
        rows = self.assistant.db.all('SELECT oggetto, mittente FROM messaggi WHERE ricevuto >= ? ORDER BY ricevuto DESC LIMIT 200', (dal,))
        for r in rows:
            og = '%s %s' % (r.get('oggetto') or '', r.get('mittente') or '')
            if re.search(r'consegnat|recapitat|delivered|ritirat', og, re.I) and (not t or t in og.lower()):
                return {'stato': 'consegnato'}
        return {'stato': 'in_arrivo'}

    def _ric_web(self, par):
        """Pagina pubblica col browser integrato: SOLO se acceso, collegato e permesso. Altrimenti «in attesa del browser»."""
        try:
            b = self._br()
        except BR.ErroreBrowserLio:
            raise OL.FonteNonPronta('in attesa del browser')
        try:
            occupato = b.stato().get('attivo')
        except BR.ErroreBrowserLio:
            raise OL.FonteNonPronta('in attesa del browser')
        if occupato:
            raise OL.FonteNonPronta('browser occupato: riprovo dopo')       # non chiudo la pagina che stai guardando tu
        try:
            b.apri(par['url'], 'Richiamo: leggere una pagina pubblica', None)
            p = b.leggi()
        except ServeConsenso:
            raise OL.FonteNonPronta('serve il tuo ok per leggere il sito')
        except BR.ErroreBrowserLio as e:
            raise OL.ErroreFonte(str(e)[:60])
        finally:
            try:
                b.chiudi()
            except Exception:      # noqa: BLE001
                pass
        out = OL.lettura_da_pagina(p.get('testo', ''), par)
        out['sospetta'] = out['sospetta'] or bool(p.get('istruzioni_sospette'))
        return out

    # ----- esecuzione e richiamo
    def _ric_esegui(self, rid, forza=False):
        """Un controllo, uno alla volta. Ritorna l'esito per l'utente. Non fa mai azioni: al massimo avvisa e propone."""
        with _LOCK:
            v = next((x for x in self._ric().elenco() if x['id'] == rid), None)
            if not v:
                raise OL.ErroreRichiami('Richiamo non trovato.')
            res = self._ric().controlla(rid, self._ric_fonti(), forza)
        if res.get('scatto'):
            self._ric_richiama(v, res)
        return res

    def _ric_richiama(self, v, res):
        """Una notifica per scatto (la chiave impedisce i doppioni) e, se serve, una proposta che l'utente conferma in Chat."""
        testo = res.get('domanda') or res.get('testo') or ''
        try:
            self.notify(res.get('titolo') or v['titolo'], testo[:140], tag='ric-' + v['id'], categoria='proposte', vai='oggi',
                        chiave='ric:%s:%s' % (v['id'], v.get('scatti', 0) + 1))
        except Exception as e:      # noqa: BLE001
            self.log('richiami: notifica non inviata (%s)' % type(e).__name__)
        self._ag_reg('richiamo_scattato', v['titolo'][:60])
        if res.get('domanda') and self._perm_proponi('acquisti_aggiungi'):
            try:
                nome = re.sub(r'^prezzo\s+(?:di\s+)?', '', v['titolo'], flags=re.I)[:80]
                self.proposte().crea('acquisti', 'richiamo_lista', 'Aggiungo «%s» alla lista?' % nome[:60], res.get('testo', '')[:200], 'richiami', 'incerto',
                                     {'comando': 'acquisti_aggiungi', 'args': {'nome': nome}})
            except Exception as e:      # noqa: BLE001
                self.log('richiami: proposta non creata (%s)' % type(e).__name__)

    def richiami_giro(self, kwargs=None):
        """Ticker (ogni 30 minuti): pochi controlli per volta, in fila, mai a raffica. Gli errori non fanno rumore."""
        try:
            dovuti = self._ric().dovuti(OL.MAX_PER_GIRO)
        except Exception as e:      # noqa: BLE001
            self.log('richiami: giro saltato (%s)' % type(e).__name__)
            return
        for v in dovuti:
            try:
                self._ric_esegui(v['id'])
            except Exception as e:      # noqa: BLE001
                self.log('richiami: controllo fallito (%s)' % type(e).__name__)

    # ----- comandi
    @_sicuro
    def osservatori_elenca(self, a):
        """Elenco dei richiami (cose che Lio tiene d'occhio per te), con stato, ultima lettura e limiti."""
        e = self._ric()
        voci = e.elenco()
        ordine = {'scattato': 0, 'attivo': 1, 'pausa': 2, 'scaduto': 3}
        voci.sort(key=lambda v: (ordine.get(v['stato'], 9), v.get('creato') or ''))
        try:
            br = self._br_cfg()['attivo'] and bool(self._br_args()[0])
        except Exception:      # noqa: BLE001
            br = False
        return {'ora': datetime.now().isoformat(timespec='minutes'), 'richiami': [_pubblico(v) for v in voci], 'da_vedere': len([v for v in voci if v['stato'] == 'scattato' and not v.get('visto')]),
                'limiti': {'max_attivi': OL.MAX_ATTIVI, 'freq_min': OL.FREQ_MIN, 'freq_predefinita': OL.FREQ_PREDEFINITA, 'scadenza_giorni': OL.SCADENZA_PREDEFINITA},
                'attivi': len([v for v in voci if v['stato'] == 'attivo']), 'fonti': [{'id': f, 'nome': OL.NOMI_FONTE[f]} for f in OL.FONTI], 'browser': br}

    @_sicuro
    def osservatori_crea(self, a):
        """Crea un richiamo da una frase («avvisami se il prezzo di X scende sotto 40 €», «dimmi quando arriva il pacco») o da campi.
        Con anteprima=true mostra solo cosa controllerei; per salvare serve la conferma (conferma=true). Legge soltanto: non compra e non paga."""
        campi = self._ric_campi(a)
        if a.get('anteprima') is True:
            tmp = OL.Richiami(lambda k, d=None: None, lambda k, v: None, datetime.now)
            v = tmp.crea(**campi)
            avvisi = []
            if v['fonte'] == 'web':
                try:
                    self._br()
                except BR.ErroreBrowserLio:
                    avvisi.append('Serve il browser integrato (acceso nei Permessi): finché non c\'è resto «in attesa del browser».')
            return {'anteprima': _pubblico(v), 'frase': OL.descrivi(v), 'avvisi': avvisi}
        if a.get('conferma') is not True:
            raise OL.ErroreRichiami('Serve la tua conferma.')
        with _LOCK:
            v = self._ric().crea(**campi)
        self._ag_reg('richiamo_nuovo', '%s: %s' % (v['fonte'], v['titolo'][:60]))
        return {'richiamo': _pubblico(v), 'frase': OL.descrivi(v)}

    def _ric_campi(self, a):
        if a.get('frase'):
            c = OL.da_frase(a['frase'])
        else:
            c = {'titolo': a.get('titolo'), 'fonte': a.get('fonte'), 'parametri': a.get('parametri'), 'condizione': a.get('condizione'),
                 'proponi': a.get('proponi') or ''}
        for k in ('ogni_min', 'scade_giorni', 'ripeti'):
            if a.get(k) is not None:
                c[k] = a[k]
        if a.get('url') and c.get('fonte') == 'web':
            c['parametri'] = dict(c.get('parametri') or {}, url=a['url'])
        return {k: c[k] for k in ('titolo', 'fonte', 'parametri', 'condizione', 'ogni_min', 'scade_giorni', 'proponi', 'ripeti') if k in c}

    @_sicuro
    def osservatori_pausa(self, a):
        """Mette in pausa un richiamo: non lo controllo più finché non lo riprendi."""
        with _LOCK:
            return {'richiamo': _pubblico(self._ric().pausa(str(a.get('id') or '')))}

    @_sicuro
    def osservatori_riprendi(self, a):
        """Riprende un richiamo in pausa o già scattato (rimette a zero gli errori). Massimo 20 richiami attivi."""
        with _LOCK:
            return {'richiamo': _pubblico(self._ric().riprendi(str(a.get('id') or '')))}

    @_sicuro
    def osservatori_elimina(self, a):
        """Toglie un richiamo per sempre. Serve la conferma."""
        if a.get('conferma') is not True:
            raise OL.ErroreRichiami('Serve la tua conferma.')
        with _LOCK:
            self._ric().elimina(str(a.get('id') or ''))
        self._ag_reg('richiamo_tolto', str(a.get('id'))[:20])
        return {'tolto': True}

    @_sicuro
    def osservatori_esegui_ora(self, a):
        """Controlla subito un richiamo (anche in pausa), senza aspettare il prossimo giro. Conta come un controllo normale."""
        rid = str(a.get('id') or '')
        res = self._ric_esegui(rid, forza=True)
        nuovo = next((x for x in self._ric().elenco() if x['id'] == rid), None)
        return {'esito': res.get('esito'), 'scatto': bool(res.get('scatto')), 'richiamo': _pubblico(nuovo) if nuovo else None}

    @_sicuro
    def osservatori_visti(self, a):
        """Segna come visti i richiami scattati (toglie il badge in Chat)."""
        with _LOCK:
            self._ric().segna_visti()
        return {'visti': True}


def modulo_richiami(app):
    c = Comando
    return Modulo('richiami', [
        c('osservatori_elenca', app.osservatori_elenca, LETTURA, descrizione='Richiami: cose che Lio tiene d\'occhio per te e ti segnala quando cambiano'),
        c('osservatori_crea', app.osservatori_crea, SCRITTURA, conferma=True,
          descrizione='Crea un richiamo da una frase («avvisami se il prezzo di X scende sotto 40 €», «dimmi quando arriva il pacco», «avvisami se la bolletta non è pagata entro il 10»): args {"frase": "..."}'),
        c('osservatori_pausa', app.osservatori_pausa, SCRITTURA, descrizione='Mette in pausa un richiamo'),
        c('osservatori_riprendi', app.osservatori_riprendi, SCRITTURA, descrizione='Riprende un richiamo'),
        c('osservatori_elimina', app.osservatori_elimina, SCRITTURA, conferma=True, descrizione='Toglie un richiamo'),
        c('osservatori_esegui_ora', app.osservatori_esegui_ora, SCRITTURA, lento=True, descrizione='Controlla subito un richiamo'),
        c('osservatori_visti', app.osservatori_visti, SCRITTURA, descrizione='Segna come visti i richiami scattati'),
    ], 'Richiami: lavori lunghi che leggono e ti richiamano (non agiscono mai da soli)')
