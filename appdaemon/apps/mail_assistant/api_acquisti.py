"""Comandi degli Acquisti. Qui NON esiste nessun comando che compra, paga o inserisce dati: Lio cerca, confronta, avvisa e prepara,
poi e' l'utente a completare l'ordine sul sito del venditore."""
import json
import threading
from datetime import datetime

import acquisti as AQ
import agente as AG
import uscita as US
from moduli import Comando, Modulo, LETTURA, SCRITTURA

KV_CONFIG = 'acquisti_config'
_LOCK = threading.Lock()


def _ok(d):
    return {'ok': True, 'data': d, 'error': None}


def _err(m):
    return {'ok': False, 'data': None, 'error': m}


def _sicuro(f):
    """Esegue il comando; un errore di dominio diventa messaggio, mai traccia. Tutti gli argomenti passano dal filtro dei dati di pagamento."""
    def w(self, args=None):
        a = args if isinstance(args, dict) else {}
        try:
            AQ.blocca_dati_pagamento({k: v for k, v in a.items() if k != 'conferma'})
            return _ok(f(self, a))
        except AQ.ErroreAcquisti as e:
            return _err(str(e))
        except AG.ErroreAgente as e:
            return _err(str(e))
    w.__doc__ = f.__doc__
    w.__name__ = f.__name__
    return w


class AcquistiMixin:
    def _acq_lista(self):
        return AQ.Lista(self.db.kv_get, self.db.kv_set)

    def _acq_monitor(self):
        return AQ.Monitor(self.db.kv_get, self.db.kv_set)

    def _acq_cfg(self):
        try:
            d = json.loads(self.db.kv_get(KV_CONFIG) or '{}')
        except (ValueError, TypeError):
            d = {}
        d = d if isinstance(d, dict) else {}
        try:
            mx = int(d.get('controlli_giorno', AQ.CONTROLLI_GIORNO_PREDEFINITO))
        except (TypeError, ValueError):
            mx = AQ.CONTROLLI_GIORNO_PREDEFINITO
        return {'controlli_giorno': max(0, min(mx, 24)), 'monitor_attivo': d.get('monitor_attivo', True) is not False}

    # ----- contesto per «ne vale la pena?» (solo dati dell'istanza, mai il web)
    def _acq_contesto(self):
        c = {}
        try:
            b = self.wallet_budget_mensile()
            if b:
                c['budget_mensile'] = b['mensile']
                oggi = self.now()
                tot = self.wallet_spese(oggi.year, oggi.month)
                tot = tot[0] if isinstance(tot, (tuple, list)) else tot
                if isinstance(tot, (int, float)):
                    c['spesa_mese'] = round(float(tot), 2)
        except Exception:      # noqa: BLE001
            pass
        return c

    def _acq_contesto_prodotto(self, nome):
        c = self._acq_contesto()
        try:
            r = self._api_inventario_cerca({'q': nome})
            voci = ((r or {}).get('data') or {}).get('voci') or []
            c['in_casa'] = [str(v.get('nome') if isinstance(v, dict) else v) for v in voci[:3]]
        except Exception:      # noqa: BLE001
            pass
        return c

    # ----- comandi
    @_sicuro
    def acquisti_lista(self, a):
        """Lista della spesa e desideri, monitor dei prezzi e limiti."""
        mon = []
        for m in self._acq_monitor().elenco():
            mm = {k: m.get(k) for k in ('id', 'nome', 'soglia', 'dominio', 'ultimo_controllo', 'avvisato_sotto', 'lista_id')}
            mm['storico'] = (m.get('storico') or [])[-30:]
            mm.update(AQ.riepilogo_storico(m.get('storico')))
            mon.append(mm)
        return {'lista': self._acq_lista().elenco(), 'monitor': mon, 'config': self._acq_cfg(), 'controlli_oggi': self._acq_monitor().controlli_oggi()}

    @_sicuro
    def acquisti_aggiungi(self, a):
        """Aggiunge un prodotto alla lista."""
        return self._acq_lista().aggiungi(a.get('nome'), a.get('nota', ''), a.get('criteri'), a.get('url', ''))

    @_sicuro
    def acquisti_segna(self, a):
        """Segna una voce come comprata o da comprare."""
        return self._acq_lista().segna(str(a.get('id') or ''), str(a.get('stato') or ''))

    @_sicuro
    def acquisti_togli(self, a):
        """Toglie una voce dalla lista."""
        if a.get('conferma') is not True:
            raise AQ.ErroreAcquisti('Serve la tua conferma.')
        self._acq_lista().togli(str(a.get('id') or ''))
        return {'tolto': True}

    @_sicuro
    def acquisti_monitor_crea(self, a):
        """Avvisami se il prezzo scende sotto una soglia."""
        return self._acq_monitor().crea(a.get('nome'), a.get('soglia'), a.get('query', ''), a.get('url', ''), a.get('lista_id', ''))

    @_sicuro
    def acquisti_monitor_togli(self, a):
        """Toglie un monitor dei prezzi."""
        if a.get('conferma') is not True:
            raise AQ.ErroreAcquisti('Serve la tua conferma.')
        self._acq_monitor().togli(str(a.get('id') or ''))
        return {'tolto': True}

    @_sicuro
    def acquisti_config(self, a):
        """Interruttore del monitor e tetto di controlli al giorno."""
        if a.get('conferma') is not True:
            raise AQ.ErroreAcquisti('Serve la tua conferma.')
        c = self._acq_cfg()
        if 'monitor_attivo' in a:
            c['monitor_attivo'] = bool(a['monitor_attivo'])
        if 'controlli_giorno' in a:
            try:
                c['controlli_giorno'] = max(0, min(int(a['controlli_giorno']), 24))
            except (TypeError, ValueError):
                raise AQ.ErroreAcquisti('Numero non valido.')
        self.db.kv_set(KV_CONFIG, json.dumps(c))
        return c

    @_sicuro
    def acquisto_avvia(self, a):
        """Avvia il confronto prezzi (solo ricerca e calcolo: non compra)."""
        if self._perm().livello('acquisti') == 'nessuno':
            raise AQ.ErroreAcquisti('Gli acquisti sono chiusi in Impostazioni › Permessi.')
        if not self._perm_esterne_ok():
            raise AQ.ErroreAcquisti('Internet e AI esterne sono chiusi in Impostazioni › Permessi.')
        args = dict(a)
        if args.get('lista_id') and not args.get('prodotto'):
            v = self._acq_lista().get(str(args['lista_id']))
            if not v:
                raise AQ.ErroreAcquisti('Voce non trovata.')
            args['prodotto'] = v['nome']
            args['criteri'] = v.get('criteri') or {}
        r = self._ag_avvia('acquisto', args)
        if not r.get('ok'):
            raise AQ.ErroreAcquisti(r.get('error') or 'Non riesco ad avviare.')
        return r['data']

    @_sicuro
    def acquisti_prepara(self, a):
        """Bozza d'ordine da portare sul sito: la salva in Libreria. Non completa nessun ordine."""
        j = self._ag_lavori().get(str(a.get('id') or ''))
        ris = (j or {}).get('risultato') or {}
        if not j or j.get('tipo') != 'acquisto' or not ris:
            raise AQ.ErroreAcquisti('Non trovo il confronto.')
        n = a.get('n')
        riga = next((r for r in ris.get('tabella') or [] if r.get('n') == n), None) if n else ris.get('migliore')
        if not riga:
            raise AQ.ErroreAcquisti('Non c\'e\' un\'offerta da preparare.')
        if riga.get('livello') == 'rischio':
            raise AQ.ErroreAcquisti('Questa offerta ha segnali di rischio: non preparo l\'ordine.')
        testo = AQ.riepilogo_ordine(ris.get('prodotto') or j['titolo'], riga, ris.get('criteri'), ris.get('avvisi')[:2] if riga is ris.get('migliore') else ())
        import os
        area = os.path.join(self.data_dir, 'agente', j['id'])
        os.makedirs(area, exist_ok=True)
        nome = 'ordine-%s.md' % AG.nome_file_sicuro(riga.get('venditore') or 'venditore').replace('.md', '')
        with open(os.path.join(area, nome), 'w', encoding='utf-8') as f:
            f.write(testo)
        self._lib().registra('Bozza d\'ordine: ' + (ris.get('prodotto') or '')[:60], 'bozza', 'acquisto', j['id'], os.path.join(j['id'], nome))
        return {'testo': testo, 'url': riga.get('url'), 'file': nome}

    @_sicuro
    def acquisti_registra_soldi(self, a):
        """Propone di registrare in Soldi una spesa gia' fatta. Solo proposta: la conferma e' tua."""
        try:
            imp = round(float(str(a.get('importo')).replace(',', '.')), 2)
        except (TypeError, ValueError):
            raise AQ.ErroreAcquisti('Indica l\'importo pagato.')
        if not 0 < imp < 1_000_000:
            raise AQ.ErroreAcquisti('Importo non valido.')
        nome = AQ.pulisci(a.get('nome'), 80)
        if not nome:
            raise AQ.ErroreAcquisti('Scrivi cosa hai comprato.')
        if not self._perm_proponi('wallet_proponi'):
            raise AQ.ErroreAcquisti('Soldi e\' in sola lettura: non posso nemmeno proporre.')
        p = self.proposte().crea('soldi', 'registra_acquisto', 'Registra in Soldi: %s (%.2f €)' % (nome, imp),
                                 'Acquisto fatto da te: lo registro solo se confermi', 'acquisti', 'incerto',
                                 {'comando': '', 'args': {'nota': 'Da registrare in Soldi: %s, %.2f €' % (nome, imp)}})   # informativa: nessuna scrittura automatica
        return {'proposta': p.get('id') if isinstance(p, dict) else None}

    # ----- monitor dei prezzi (ogni ora, dentro i tetti: mai a raffica, mai senza consenso)
    def acquisti_giro(self, kwargs=None):
        if not self.giro_attivo('spesa'):
            return
        try:
            self._acq_giro()
        except Exception as e:      # noqa: BLE001
            self.log('acquisti: giro non riuscito (%s)' % type(e).__name__)

    def _acq_giro(self):
        cfg = self._acq_cfg()
        if not cfg['monitor_attivo'] or not cfg['controlli_giorno']:
            return
        if self._perm().livello('acquisti') == 'nessuno' or not self._perm_esterne_ok():
            return
        web = self._ag_web()
        if not web.attivo():
            return
        mon = self._acq_monitor()
        with _LOCK:
            dovuti = mon.dovuti(cfg['controlli_giorno'])
        for m in dovuti:
            try:
                items = self._ag_web_cerca(m['query'] + ' prezzo')
            except AG.Fermo:
                continue         # consenso mancante: niente da fare ora, nessun rumore
            except AG.ErroreAgente:
                continue
            risultati = [{'n': i + 1, 'titolo': x.get('titolo'), 'url': x.get('rif'), 'estratto': x.get('dettaglio')} for i, x in enumerate(items or [])]
            righe, _ = AQ.righe_confronto(risultati)
            r = AQ.scegli_per_monitor(righe, m)
            with _LOCK:
                ev = mon.registra(m['id'], r['prezzo'] if r else None, r['venditore'] if r else '')
            if ev == 'sotto_soglia' and r:
                try:
                    self.notify('Prezzo sceso', '%s: %.2f € da %s (soglia %.2f €)' % (m['nome'][:40], r['prezzo'], r['venditore'], m['soglia']),
                                tag='acq-' + m['id'], categoria='proposte', vai='oggi')
                except Exception as e:      # noqa: BLE001
                    self.log('acquisti: notifica non inviata (%s)' % type(e).__name__)


def modulo_acquisti(app):
    c = Comando
    return Modulo('acquisti', [
        c('acquisti_lista', app.acquisti_lista, LETTURA, descrizione='Lista della spesa, monitor dei prezzi e limiti'),
        c('acquisti_aggiungi', app.acquisti_aggiungi, SCRITTURA, descrizione='Aggiunge un prodotto alla lista'),
        c('acquisti_segna', app.acquisti_segna, SCRITTURA, descrizione='Segna una voce come comprata'),
        c('acquisti_togli', app.acquisti_togli, SCRITTURA, conferma=True, descrizione='Toglie una voce dalla lista'),
        c('acquisti_monitor_crea', app.acquisti_monitor_crea, SCRITTURA, descrizione='Avvisa se il prezzo scende sotto una soglia'),
        c('acquisti_monitor_togli', app.acquisti_monitor_togli, SCRITTURA, conferma=True, descrizione='Toglie un monitor dei prezzi'),
        c('acquisti_config', app.acquisti_config, SCRITTURA, conferma=True, descrizione='Interruttore del monitor e tetto di controlli al giorno'),
        c('acquisto_avvia', app.acquisto_avvia, SCRITTURA, descrizione='Confronta i prezzi di un prodotto sul web (non compra)'),
        c('acquisti_prepara', app.acquisti_prepara, SCRITTURA, descrizione='Prepara la bozza d\'ordine da completare tu sul sito'),
        c('acquisti_registra_soldi', app.acquisti_registra_soldi, SCRITTURA, descrizione='Propone di registrare in Soldi un acquisto fatto'),
    ], 'Acquisti: lista, confronto prezzi, monitor e bozza d\'ordine (il pagamento lo fai sempre tu)')
