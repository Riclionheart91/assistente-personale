"""Comandi della Spesa assistita (Esselunga). Qui NON esiste nessun comando che paga, compila il checkout o inserisce credenziali:
Lio legge l'inventario, cerca, confronta, aggiunge al carrello e si ferma. «Apri il carrello e paga tu.»
Il browser vero arrivera' dopo: finche' manca, `NegozioEsselunga` usa un backend che dice la verita' (non collegato) e non inventa prodotti."""
import json
import threading

import acquisti as AQ
import motore_spesa as MS
import negozio_esselunga as NE
import stato_lavoro as SL
from moduli import Comando, Modulo, LETTURA, SCRITTURA

KV_SESSIONE = 'spesa_sessione'
_LOCK = threading.RLock()


def _ok(d):
    return {'ok': True, 'data': d, 'error': None}


def _err(m):
    return {'ok': False, 'data': None, 'error': m}


def _sicuro(f):
    """Esegue il comando; errori di dominio diventano messaggio, mai traccia. Ogni argomento passa dal filtro dei dati di pagamento."""
    def w(self, args=None):
        a = args if isinstance(args, dict) else {}
        try:
            AQ.blocca_dati_pagamento({k: v for k, v in a.items() if k != 'conferma'})
            return _ok(f(self, a))
        except (MS.ErroreSpesa, NE.ErroreNegozio, AQ.ErroreAcquisti) as e:
            return _err(str(e))
    w.__doc__ = f.__doc__
    w.__name__ = f.__name__
    return w


class SpesaMixin:
    # ----- stato
    def _sp_carica(self):
        try:
            d = json.loads(self.db.kv_get(KV_SESSIONE) or '')
        except (ValueError, TypeError):
            return None
        return MS.Sessione(d) if isinstance(d, dict) and d.get('id') else None

    def _sp_salva(self, s):
        self.db.kv_set(KV_SESSIONE, json.dumps(s.d, ensure_ascii=False))

    def _sp_neg(self):
        """Il negozio. `spesa_backend` lo imposta il worker browser quando esiste (o un test); altrimenti non e' collegato."""
        if self._perm().livello('acquisti') == 'nessuno':
            raise MS.ErroreSpesa('Gli acquisti sono chiusi in Impostazioni › Permessi.')
        return NE.NegozioEsselunga(getattr(self, 'spesa_backend', None))

    def _sp_sessione(self, crea=False):
        s = self._sp_carica()
        if s is None:
            if not crea:
                raise MS.ErroreSpesa('Non c\'è una spesa in corso: parti dall\'inventario.')
            s = MS.Sessione()
        return s

    def _sp_cerca_voce(self, neg, s, v):
        """Cerca nel negozio e prepara le opzioni di una voce."""
        s.imposta_fase('offerte')
        self._sp_salva(s)
        s.riempi_candidati(v, neg.cerca(v['nome']))
        s.imposta_fase('confronto')
        self._sp_salva(s)
        if v['candidati']:
            s.ricalcola(v)
            if not v['opzioni']:
                v['stato'] = 'senza_risultati'

    def _sp_fine(self, s, stato='scelta'):
        s.d['fase'] = None
        s.d['stato'] = stato
        s.d['errore'] = ''
        self._sp_salva(s)
        return s.vista()

    def _sp_guasto(self, s, e, stato='lista'):
        """Il negozio non risponde o chiede il login: la sessione resta, il messaggio e' per l'utente."""
        s.d['fase'] = None
        s.d['stato'] = stato
        s.d['errore'] = str(e)
        self._sp_salva(s)
        raise e

    # ----- 1. lista a spunte dall'inventario
    @_sicuro
    def acquisti_spesa_inventario(self, a):
        """Da inventario: cosa aggiungo? Prodotti finiti o sotto scorta, preselezionati (solo lettura)."""
        if not self._inv_ok():
            raise MS.ErroreSpesa('L\'inventario non è collegato.')
        esito, err = self._inv_manca_cache()
        if err:
            raise MS.ErroreSpesa(err)
        voci = MS.proposta_da_inventario(esito)
        return {'titolo': 'Da inventario: cosa aggiungo?', 'voci': voci, 'negozio': 'Esselunga',
                'testo': '' if voci else 'In casa non manca niente: se vuoi, aggiungi tu un prodotto.'}

    # ----- 2-3. avvio: cerca, confronta, propone
    @_sicuro
    def acquisti_spesa_avvia(self, a):
        """Parte la spesa con i prodotti spuntati: cerca in negozio e confronta i prezzi (non compra)."""
        nomi = a.get('nomi')
        if not isinstance(nomi, list) or not [n for n in nomi if AQ.pulisci(n, 80)]:
            raise MS.ErroreSpesa('Spunta almeno un prodotto.')
        neg = self._sp_neg()
        with _LOCK:
            s = MS.Sessione()
            if isinstance(a.get('criterio'), str):
                m = MS.criterio_da_frase(a['criterio'])
                if m:
                    s.d['criterio'] = MS.aggiorna_criterio_da(s.d['criterio'], m)
            s.imposta_fase('inventario')
            quante = a.get('qta') if isinstance(a.get('qta'), dict) else {}
            for n in nomi[:MS.MAX_VOCI]:
                q = quante.get(n)
                s.aggiungi_voce(n, min(max(q, 1), 20) if type(q) is int else 1)
            self._sp_salva(s)
        try:
            for v in list(s.attive()):
                self._sp_cerca_voce(neg, s, v)
        except NE.ErroreNegozio as e:
            self._sp_guasto(s, e)
        return self._sp_fine(s)

    @_sicuro
    def acquisti_spesa_stato(self, a):
        """Stato della spesa: fase, opzioni, carrello e totale parziale."""
        s = self._sp_carica()
        if not s:
            return {'stato': None, 'riga_stato': '', 'voci': [], 'carrello': MS.Carrello().riepilogo()}
        v = s.vista()
        try:
            v['stato_lavoro'] = SL.livelli(SL.da_spesa(v))
        except Exception:      # noqa: BLE001
            v['stato_lavoro'] = None
        return v

    # ----- 4. scelta e carrello
    @_sicuro
    def acquisti_spesa_scegli(self, a):
        """Sceglie A, B o C per un prodotto e lo aggiunge al carrello (non paga)."""
        neg = self._sp_neg()
        with _LOCK:
            s = self._sp_sessione()
            v = s.per_id_o_nome(a.get('voce'))
            o = s.opzione(v, a.get('opzione'))
            try:
                qta = int(a.get('qta') or v['qta'] or 1)
            except (TypeError, ValueError):
                raise MS.ErroreSpesa('Quantità non valida.')
            c = s.carrello()
            try:
                if v['scelta'] and v['scelta'] != o['id']:      # cambia idea: prima toglie la scelta precedente
                    neg.togli(v['scelta'])
                    c.togli(pid=v['scelta'])
                s.imposta_fase('aggiungo')
                self._sp_salva(s)
                if v['scelta'] == o['id']:
                    neg.togli(o['id'])
                    c.togli(pid=o['id'])
                neg.aggiungi(o['id'], qta)
                c.aggiungi(o, v['id'], qta)
                v.update({'scelta': o['id'], 'scelta_nome': o['nome'], 'qta': qta, 'stato': 'scelto'})
                s.salva_carrello(c)
                s.imposta_fase('verifica')
                self._sp_salva(s)
                s.d['avvisi'] = c.confronta(neg.leggi_carrello())
            except NE.ErroreNegozio as e:
                s.salva_carrello(c)
                self._sp_guasto(s, e, 'scelta')
            return self._sp_fine(s)

    @_sicuro
    def acquisti_spesa_togli(self, a):
        """Toglie un prodotto dalla spesa (e dal carrello se c'era già)."""
        neg = self._sp_neg()
        with _LOCK:
            s = self._sp_sessione()
            v = s.per_id_o_nome(a.get('nome') or a.get('voce'))
            self._sp_togli_voce(neg, s, v)
            return self._sp_fine(s, s.d['stato'] if s.d['stato'] != 'lavoro' else 'scelta')

    def _sp_togli_voce(self, neg, s, v):
        if v['scelta']:
            try:
                neg.togli(v['scelta'])
            except NE.ErroreNegozio as e:
                self._sp_guasto(s, e, 'scelta')
            c = s.carrello()
            c.togli(pid=v['scelta'])
            s.salva_carrello(c)
        v.update({'stato': 'tolto', 'scelta': '', 'scelta_nome': '', 'opzioni': []})

    @_sicuro
    def acquisti_spesa_sostituisci(self, a):
        """Sostituisce un prodotto con un altro: toglie il primo e cerca il secondo."""
        neg = self._sp_neg()
        with _LOCK:
            s = self._sp_sessione()
            v = s.per_id_o_nome(a.get('da'))
            nuovo = AQ.testo_web(a.get('a'), 80)
            if len(nuovo) < 2:
                raise MS.ErroreSpesa('Dimmi con cosa lo sostituisco.')
            self._sp_togli_voce(neg, s, v)
            n = s.aggiungi_voce(nuovo, v['qta'])
            try:
                self._sp_cerca_voce(neg, s, n)
            except NE.ErroreNegozio as e:
                self._sp_guasto(s, e, 'scelta')
            return self._sp_fine(s)

    @_sicuro
    def acquisti_spesa_opzioni(self, a):
        """Opzioni per un prodotto; con 'altri' mostra anche altre varianti (gusti, formati)."""
        with _LOCK:
            s = self._sp_sessione()
            v = s.per_id_o_nome(a.get('nome') or a.get('voce'))
            if not v['candidati']:
                self._sp_cerca_voce(self._sp_neg(), s, v)
            else:
                s.ricalcola(v, n=6 if a.get('altri') else 3, altri=bool(a.get('altri')))
            return self._sp_fine(s, s.d['stato'] if s.d['stato'] != 'lavoro' else 'scelta')

    @_sicuro
    def acquisti_spesa_aggiungi(self, a):
        """Aggiunge un prodotto alla spesa a metà lavoro (es. «aggiungi detergente intimo»)."""
        neg = self._sp_neg()
        with _LOCK:
            s = self._sp_sessione(crea=True)
            v = s.aggiungi_voce(a.get('nome'), a.get('qta') or 1)
            try:
                self._sp_cerca_voce(neg, s, v)
            except NE.ErroreNegozio as e:
                self._sp_guasto(s, e, 'scelta' if s.d['voci'][:-1] else 'lista')
            return self._sp_fine(s)

    @_sicuro
    def acquisti_spesa_criterio(self, a):
        """Cambia il criterio (prezzo al chilo, solo offerte, marca preferita, marche escluse) e ricalcola le opzioni."""
        with _LOCK:
            s = self._sp_sessione()
            mod = MS.criterio_da_frase(a['frase']) if isinstance(a.get('frase'), str) else {
                k: a[k] for k in ('ordine', 'solo_offerte', 'marca_preferita', 'escludi_marche') if k in a}
            if not mod:
                raise MS.ErroreSpesa('Non ho capito il criterio: prova «prezzo al chilo», «solo offerte» o «preferisco <marca>».')
            s.d['criterio'] = MS.aggiorna_criterio_da(s.d['criterio'], mod)
            for v in s.attive():
                if v['candidati'] and v['stato'] in ('da_scegliere', 'senza_risultati'):
                    s.ricalcola(v)
                    v['stato'] = 'da_scegliere' if v['opzioni'] else 'senza_risultati'
            return self._sp_fine(s, s.d['stato'] if s.d['stato'] != 'lavoro' else 'scelta')

    # ----- 4. stop prima del checkout
    @_sicuro
    def acquisti_spesa_riepilogo(self, a):
        """Verifica il carrello nel negozio e mostra il riepilogo: poi lo apri e paghi tu."""
        neg = self._sp_neg()
        with _LOCK:
            s = self._sp_sessione()
            c = s.carrello()
            if not c.righe:
                raise MS.ErroreSpesa('Il carrello è vuoto: scegli almeno un prodotto.')
            s.imposta_fase('verifica')
            self._sp_salva(s)
            try:
                s.d['avvisi'] = c.confronta(neg.leggi_carrello())
            except NE.ErroreNegozio as e:
                self._sp_guasto(s, e, 'scelta')
            return self._sp_fine(s, 'riepilogo')

    @_sicuro
    def acquisti_spesa_frase(self, a):
        """Applica una frase in italiano («togli X», «sostituisci X con Y», «dammi le opzioni per X», «aggiungi X», «fatto»)."""
        r = MS.interpreta_frase(a.get('frase'))
        if r is None:
            return {'azione': None, 'messaggio': 'Non ho capito: prova «togli», «sostituisci … con …», «dammi le opzioni per …» o «aggiungi …».'}
        az = r['azione']
        if az == 'vietata':
            return {'azione': 'vietata', 'messaggio': r['messaggio']}
        if az in ('fatto', 'riepilogo'):
            if self._sp_carica() is None:
                return {'azione': 'serve_lista', 'messaggio': 'Prima spunta i prodotti dall\'inventario e tocca Conferma.'}
            return {'azione': 'riepilogo', 'spesa': self.acquisti_spesa_riepilogo({})}
        mappa = {'togli': (self.acquisti_spesa_togli, {'nome': r.get('nome')}),
                 'sostituisci': (self.acquisti_spesa_sostituisci, {'da': r.get('da'), 'a': r.get('a')}),
                 'opzioni': (self.acquisti_spesa_opzioni, {'nome': r.get('nome'), 'altri': r.get('altri')}),
                 'aggiungi': (self.acquisti_spesa_aggiungi, {'nome': r.get('nome')}),
                 'criterio': (self.acquisti_spesa_criterio, {'frase': a.get('frase')})}
        fn, args = mappa[az]
        res = fn(args)
        if not res['ok']:
            raise MS.ErroreSpesa(res['error'])
        return {'azione': az, 'spesa': res}

    @_sicuro
    def acquisti_spesa_chiudi(self, a):
        """Chiude la spesa e scarta la lista (il carrello nel negozio non lo tocco)."""
        if a.get('conferma') is not True:
            raise MS.ErroreSpesa('Serve la tua conferma.')
        self.db.kv_set(KV_SESSIONE, '')
        return {'chiusa': True}


def modulo_spesa(app):
    c = Comando
    return Modulo('spesa', [
        c('acquisti_spesa_inventario', app.acquisti_spesa_inventario, LETTURA, lento=True, descrizione='Da inventario: prodotti finiti o sotto scorta da aggiungere alla spesa'),
        c('acquisti_spesa_stato', app.acquisti_spesa_stato, LETTURA, descrizione='Stato della spesa assistita: fase, opzioni, carrello e totale parziale'),
        c('acquisti_spesa_avvia', app.acquisti_spesa_avvia, SCRITTURA, lento=True, descrizione='Avvia la spesa con i prodotti spuntati: cerca e confronta (non compra)'),
        c('acquisti_spesa_scegli', app.acquisti_spesa_scegli, SCRITTURA, lento=True, descrizione='Sceglie un\'opzione e la aggiunge al carrello (non paga)'),
        c('acquisti_spesa_togli', app.acquisti_spesa_togli, SCRITTURA, lento=True, descrizione='Toglie un prodotto dalla spesa e dal carrello'),
        c('acquisti_spesa_sostituisci', app.acquisti_spesa_sostituisci, SCRITTURA, lento=True, descrizione='Sostituisce un prodotto con un altro'),
        c('acquisti_spesa_opzioni', app.acquisti_spesa_opzioni, SCRITTURA, lento=True, descrizione='Opzioni per un prodotto, anche altre varianti'),
        c('acquisti_spesa_aggiungi', app.acquisti_spesa_aggiungi, SCRITTURA, lento=True, descrizione='Aggiunge un prodotto alla spesa a metà lavoro'),
        c('acquisti_spesa_criterio', app.acquisti_spesa_criterio, SCRITTURA, descrizione='Cambia il criterio di confronto e ricalcola le opzioni'),
        c('acquisti_spesa_riepilogo', app.acquisti_spesa_riepilogo, SCRITTURA, lento=True, descrizione='Verifica il carrello e mostra il riepilogo: il pagamento lo fai tu'),
        c('acquisti_spesa_frase', app.acquisti_spesa_frase, SCRITTURA, lento=True, descrizione='Applica una frase in italiano alla spesa (togli, sostituisci, opzioni, aggiungi)'),
        c('acquisti_spesa_chiudi', app.acquisti_spesa_chiudi, SCRITTURA, conferma=True, descrizione='Chiude la spesa e scarta la lista'),
    ], 'Spesa assistita Esselunga: lista da inventario, confronto prezzi, carrello (il pagamento lo fai sempre tu)')
