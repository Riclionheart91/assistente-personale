"""Comandi degli Obiettivi. Nessun comando qui paga, compra, invia o muove soldi: i soldi si leggono (se il permesso Soldi lo consente)
e si propongono. Ogni profilo ha i suoi obiettivi (kv dell'istanza); il partner non vede mai quelli di Riccardo e viceversa."""
import json
import os
import threading
from datetime import datetime

import obiettivi as OB
from acquisti import blocca_dati_pagamento, ErroreAcquisti
from core_base import in_quiet_hours
from moduli import Comando, Modulo, LETTURA, SCRITTURA

KV_NUDGE = 'obiettivi_nudge_oggi'
_LOCK = threading.Lock()
MAX_MESI_SOLDI = 12


def _ok(d):
    return {'ok': True, 'data': d, 'error': None}


def _err(m):
    return {'ok': False, 'data': None, 'error': m}


def _sicuro(f):
    """Un errore di dominio diventa messaggio, mai traccia. Dati di pagamento rifiutati in qualunque argomento."""
    def w(self, args=None):
        a = args if isinstance(args, dict) else {}
        try:
            blocca_dati_pagamento({k: v for k, v in a.items() if k != 'conferma'})
            return _ok(f(self, a))
        except (OB.ErroreObiettivi, ErroreAcquisti) as e:
            return _err(str(e))
    w.__doc__ = f.__doc__
    w.__name__ = f.__name__
    return w


class ObiettiviMixin:
    def _ob(self):
        return OB.Obiettivi(self.db.kv_get, self.db.kv_set, datetime.now)

    # ----- Soldi: solo lettura, solo se il permesso lo consente, solo se l'obiettivo indica una categoria
    def _ob_speso_soldi(self, g):
        nome = (g.get('categoria_soldi') or '').strip().lower()
        if not nome or not hasattr(self, 'wallet_spese'):
            return None
        try:
            if self._perm().livello('soldi') == 'nessuno':
                return None
            ini = datetime.fromisoformat(g['inizio'])
            ora = datetime.now()
            y, m, tot, n = ini.year, ini.month, 0.0, 0
            while (y, m) <= (ora.year, ora.month) and n < MAX_MESI_SOLDI:
                for c in (self.wallet_spese(y, m) or {}).get('categorie', []):
                    if str(c.get('nome', '')).strip().lower() == nome:
                        tot += float(c.get('importo') or 0)
                y, m, n = (y + 1, 1, n + 1) if m == 12 else (y, m + 1, n + 1)
            return round(tot, 2)
        except Exception:      # noqa: BLE001  (Soldi non raggiungibile: l'obiettivo resta valido senza)
            return None

    def _ob_scheda(self, g):
        s = OB.scheda(g, datetime.now(), self._ob_speso_soldi(g))
        s.pop('ultimo_nudge', None)
        s['collegamenti'] = [self._ob_link(l) for l in s.get('collegamenti') or []]
        return s

    def _ob_link(self, l):
        """Arricchisce un collegamento con lo stato attuale, se il modulo c'e'; altrimenti resta il riferimento (interfaccia debole)."""
        out = dict(l)
        try:
            if l['tipo'] == 'pratica':
                p = self.pratiche().get(int(l['rif']))
                if p:
                    out['stato'] = p['stato']
                    out['dettaglio'] = p['titolo']
                    out['scadenza'] = p['scadenza']
        except Exception:      # noqa: BLE001
            pass
        return out

    # ----- lettura
    @_sicuro
    def obiettivi_elenco(self, a):
        """Obiettivi del profilo con indicatori calcolati. stato: attivo|in_pausa|chiuso (vuoto = non chiusi)."""
        st = a.get('stato')
        out = []
        for g in self._ob().elenco():
            if st and g.get('stato') != st or (not st and g.get('stato') == 'chiuso'):
                continue
            out.append(OB.riassunto(g, datetime.now(), self._ob_speso_soldi(g)))
        return {'obiettivi': OB.ordina(out), 'config': self._ob().config()}

    @_sicuro
    def obiettivo_scheda(self, a):
        """Scheda completa: passi, collegamenti, note, storia e indicatori."""
        return self._ob_scheda(self._ob().get(str(a.get('id') or '')))

    @_sicuro
    def obiettivi_modelli(self, a):
        """Modelli pronti (ristrutturazione, condominio, bollette, assicurazione, viaggio...)."""
        salute = self._ob().config()['salute_attiva']
        return {'modelli': [{'id': k, 'nome': m['nome'], 'scopo': m['scopo'], 'categoria': m['categoria'], 'giorni': m['giorni'],
                             'passi': [p[0] for p in m['passi']]} for k, m in OB.MODELLI.items() if salute or k != 'salute']}

    @_sicuro
    def obiettivo_anteprima(self, a):
        """Dalla frase in chat («seguiamo la ristrutturazione del bagno») all'anteprima. Non crea niente."""
        r = OB.interpreta_frase(a.get('testo'))
        return {'anteprima': r}

    @_sicuro
    def obiettivi_piano(self, a):
        """Voci per Oggi e Piano azioni: obiettivi attivi con rischio o un passo in arrivo (solo dati calcolati)."""
        out = []
        for g in self._ob().elenco('attivo'):
            r = OB.riassunto(g, datetime.now(), self._ob_speso_soldi(g))
            if r['rischio'] in ('attenzione', 'a_rischio', 'in_ritardo') or (r['giorni'] is not None and r['giorni'] <= 14):
                out.append(r)
        return {'voci': OB.ordina(out)[:int(a.get('max') or 5)]}

    @_sicuro
    def obiettivo_proponi_soldi(self, a):
        """Proposta (mai una mossa): quanto mettere da parte al mese per restare nel budget. Per salvarla c'e' il comando di accantonamento, con conferma."""
        g = self._ob().get(str(a.get('id') or ''))
        c = OB.calcola(g, datetime.now(), self._ob_speso_soldi(g))
        if not c['proposta_mensile']:
            return {'proposta': None, 'testo': 'Servono budget, scadenza futura e una spesa per proporre una cifra.'}
        return {'proposta': {'importo_mensile': c['proposta_mensile'], 'comando': 'accantonamento_salva', 'eseguita': False},
                'testo': 'Per arrivare a %.0f € entro il %s servono circa %.0f € al mese. Se vuoi, lo preparo come accantonamento: decidi tu.' % (
                    g['budget'], g['scadenza'], c['proposta_mensile'])}

    @_sicuro
    def obiettivi_stato(self, a):
        return {'config': self._ob().config(), 'n': len(self._ob().elenco())}

    # ----- scrittura sui dati dell'obiettivo (con conferma dove cancella, chiude o crea)
    @_sicuro
    def obiettivo_crea(self, a):
        """Crea un obiettivo (da modello o vuoto). Solo dopo l'anteprima e la conferma."""
        if a.get('conferma') is not True:
            raise OB.ErroreObiettivi('Serve la tua conferma.')
        g = self._ob().crea(a.get('titolo'), a.get('modello') or None, a.get('scopo', ''), a.get('scadenza'), a.get('budget'),
                            a.get('categoria'), a.get('categoria_soldi', ''), a.get('passi'))
        return self._ob_scheda(g)

    @_sicuro
    def obiettivo_modifica(self, a):
        campi = {k: a[k] for k in ('titolo', 'scopo', 'scadenza', 'budget', 'categoria_soldi', 'prossima_manuale', 'stato') if k in a}
        return self._ob_scheda(self._ob().modifica(str(a.get('id') or ''), **campi))

    @_sicuro
    def obiettivo_passo_aggiungi(self, a):
        return self._ob_scheda(self._ob().aggiungi_passo(str(a.get('id') or ''), a.get('titolo'), a.get('scadenza')))

    @_sicuro
    def obiettivo_passo_fatto(self, a):
        return self._ob_scheda(self._ob().passo_fatto(str(a.get('id') or ''), str(a.get('passo') or ''), a.get('fatto', True) is not False))

    @_sicuro
    def obiettivo_passo_togli(self, a):
        return self._ob_scheda(self._ob().togli_passo(str(a.get('id') or ''), str(a.get('passo') or '')))

    @_sicuro
    def obiettivo_nota(self, a):
        return self._ob_scheda(self._ob().nota(str(a.get('id') or ''), a.get('testo')))

    @_sicuro
    def obiettivo_spesa(self, a):
        """Segna una spesa fatta (solo un numero e una nota: il pagamento l'hai gia' fatto tu)."""
        return self._ob_scheda(self._ob().spesa(str(a.get('id') or ''), a.get('importo'), a.get('nota', '')))

    @_sicuro
    def obiettivo_collega(self, a):
        return self._ob_scheda(self._ob().collega(str(a.get('id') or ''), a.get('tipo'), a.get('rif'), a.get('etichetta', '')))

    @_sicuro
    def obiettivo_scollega(self, a):
        return self._ob_scheda(self._ob().scollega(str(a.get('id') or ''), a.get('tipo'), a.get('rif')))

    @_sicuro
    def obiettivo_chiudi(self, a):
        """Chiude (o riapre con riapri=true) l'obiettivo. Conferma richiesta."""
        if a.get('conferma') is not True:
            raise OB.ErroreObiettivi('Serve la tua conferma.')
        return self._ob_scheda(self._ob().chiudi(str(a.get('id') or ''), a.get('riapri') is True))

    @_sicuro
    def obiettivo_elimina(self, a):
        """Cancella l'obiettivo e la sua storia. Conferma richiesta."""
        if a.get('conferma') is not True:
            raise OB.ErroreObiettivi('Serve la tua conferma.')
        self._ob().elimina(str(a.get('id') or ''))
        return {'eliminato': True}

    @_sicuro
    def obiettivi_config(self, a):
        """Promemoria on/off, tetto giornaliero, obiettivi di salute (spenti di base). Conferma richiesta."""
        if a.get('conferma') is not True:
            raise OB.ErroreObiettivi('Serve la tua conferma.')
        return {'config': self._ob().imposta_config({k: a[k] for k in ('nudge_attivi', 'nudge_giorno', 'salute_attiva') if k in a})}

    @_sicuro
    def obiettivo_rapporto(self, a):
        """Rapporto di avanzamento in Markdown (solo lettura)."""
        return self._ob_rapporto(dict(a, libreria=False))

    @_sicuro
    def obiettivo_rapporto_libreria(self, a):
        """Salva il rapporto nella Libreria di Lio (solo la sua cartella). Conferma richiesta."""
        if a.get('conferma') is not True:
            raise OB.ErroreObiettivi('Serve la tua conferma.')
        return self._ob_rapporto(dict(a, libreria=True))

    def _ob_rapporto(self, a):
        g = self._ob().get(str(a.get('id') or ''))
        md = OB.rapporto_md(g, datetime.now(), self._ob_speso_soldi(g))
        out = {'markdown': md, 'libreria': None}
        if a.get('libreria') is True:
            try:
                lib = self._lib()
                area = os.path.join(self.data_dir, 'agente', 'libreria')
                os.makedirs(area, exist_ok=True)
                nome = 'obiettivo_%s_%s.md' % (g['id'], datetime.now().strftime('%Y%m%d'))
                with open(os.path.join(area, nome), 'w', encoding='utf-8') as f:
                    f.write(md)
                v = lib.registra('Rapporto: ' + g['titolo'], 'report', 'obiettivi', g['id'], os.path.join('libreria', nome), chiave='ob:%s:%s' % (g['id'], datetime.now().strftime('%Y%m%d')))
                out['libreria'] = {'id': (v or {}).get('id'), 'file': nome}
            except (AttributeError, OSError):
                out['libreria'] = None
                out['avviso'] = 'La Libreria non è disponibile: ti do il rapporto qui.'
        return out

    # ----- giro: promemoria graduali (silenzio notturno e tetto giornaliero rispettati)
    def obiettivi_giro(self, kwargs=None):
        try:
            self._ob_giro()
        except Exception as e:      # noqa: BLE001
            self.log('obiettivi: giro non riuscito (%s)' % type(e).__name__)

    def _ob_giro(self):
        ora = datetime.now()
        arch = self._ob()
        cfg = arch.config()
        if not cfg['nudge_attivi'] or not cfg['nudge_giorno']:
            return
        silenzio = bool(in_quiet_hours(ora))
        if silenzio:
            return
        with _LOCK:
            try:
                st = json.loads(self.db.kv_get(KV_NUDGE) or '{}')
            except (ValueError, TypeError):
                st = {}
            n = st.get('n', 0) if st.get('d') == ora.date().isoformat() else 0
            for g in arch.elenco('attivo'):
                c = OB.calcola(g, ora, self._ob_speso_soldi(g))
                for nd in OB.nudge_dovuti(g, c, ora, cfg, n, False):
                    self.notify('Obiettivo: ' + nd['titolo'], nd['testo'], tag='ob-' + g['id'], categoria='proposte', vai='oggi', chiave='ob:%s:%s' % (g['id'], nd['chiave']))
                    arch.segna_nudge(g['id'], nd['chiave'])
                    n += 1
                if n >= cfg['nudge_giorno']:
                    break
            self.db.kv_set(KV_NUDGE, json.dumps({'d': ora.date().isoformat(), 'n': n}))


def modulo_obiettivi(app):
    c = Comando
    return Modulo('obiettivi', [
        c('obiettivi_elenco', app.obiettivi_elenco, LETTURA, descrizione='Obiettivi a lungo termine con progresso, rischio di ritardo e prossima azione (calcolati dal codice)'),
        c('obiettivo_scheda', app.obiettivo_scheda, LETTURA, descrizione='Scheda di un obiettivo: passi, collegamenti, note, storia, indicatori'),
        c('obiettivi_modelli', app.obiettivi_modelli, LETTURA, descrizione='Modelli pronti: ristrutturazione, condominio, bollette, assicurazione, viaggio...'),
        c('obiettivo_anteprima', app.obiettivo_anteprima, LETTURA, descrizione='Da una frase («seguiamo…») all\'anteprima di un obiettivo; non crea niente'),
        c('obiettivi_piano', app.obiettivi_piano, LETTURA, descrizione='Obiettivi che meritano attenzione adesso, per Oggi e Piano azioni'),
        c('obiettivi_stato', app.obiettivi_stato, LETTURA, descrizione='Impostazioni e numero di obiettivi'),
        c('obiettivo_proponi_soldi', app.obiettivo_proponi_soldi, LETTURA, descrizione='Proposta di cifra mensile per restare nel budget (non muove soldi)'),
        c('obiettivo_crea', app.obiettivo_crea, SCRITTURA, conferma=True, descrizione='Crea un obiettivo dopo l\'anteprima'),
        c('obiettivo_modifica', app.obiettivo_modifica, SCRITTURA, descrizione='Cambia titolo, scopo, scadenza, budget, categoria Soldi, prossima azione, pausa'),
        c('obiettivo_passo_aggiungi', app.obiettivo_passo_aggiungi, SCRITTURA, descrizione='Aggiunge un passo'),
        c('obiettivo_passo_fatto', app.obiettivo_passo_fatto, SCRITTURA, descrizione='Spunta o riapre un passo'),
        c('obiettivo_passo_togli', app.obiettivo_passo_togli, SCRITTURA, descrizione='Toglie un passo'),
        c('obiettivo_nota', app.obiettivo_nota, SCRITTURA, descrizione='Aggiunge una nota'),
        c('obiettivo_spesa', app.obiettivo_spesa, SCRITTURA, descrizione='Segna una spesa gia\' fatta contro il budget'),
        c('obiettivo_collega', app.obiettivo_collega, SCRITTURA, descrizione='Collega pratica, mail, documento, pagamento, osservatore o acquisto'),
        c('obiettivo_scollega', app.obiettivo_scollega, SCRITTURA, descrizione='Toglie un collegamento'),
        c('obiettivo_chiudi', app.obiettivo_chiudi, SCRITTURA, conferma=True, descrizione='Chiude o riapre un obiettivo'),
        c('obiettivo_elimina', app.obiettivo_elimina, SCRITTURA, conferma=True, descrizione='Cancella un obiettivo'),
        c('obiettivi_config', app.obiettivi_config, SCRITTURA, conferma=True, descrizione='Promemoria, tetto giornaliero e obiettivi di salute'),
        c('obiettivo_rapporto', app.obiettivo_rapporto, LETTURA, descrizione='Rapporto di avanzamento in Markdown'),
        c('obiettivo_rapporto_libreria', app.obiettivo_rapporto_libreria, SCRITTURA, conferma=True, descrizione='Salva il rapporto di avanzamento nella Libreria'),
    ], 'Obiettivi: traguardi a lungo termine con passi, budget e promemoria graduali')
