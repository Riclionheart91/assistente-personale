"""Inventario Casa (sola lettura) e consigli pratici dichiarativi: mixin di Assistant.

I dati dell'inventario arrivano a un'IA solo come risultato di uno strumento della chat,
cioe' dentro il prompt che passa da Assistant._gen (maschera dati sensibili).
"""
import re
import time
from datetime import date, timedelta
from inventario import InventarioErrore

GIORNI = ['lunedì', 'martedì', 'mercoledì', 'giovedì', 'venerdì', 'sabato', 'domenica']
_CAT_SPESA = re.compile(r'grocer|spesa|supermerc|aliment', re.I)
CACHE_SEC = 300


class InventarioMixin:
    def _inv_ok(self):
        return getattr(self, 'inventario', None) is not None

    def _inv_manca_cache(self):
        """manca() con cache breve; ritorna (esito, errore). Ricorda l'ultimo stato per Impostazioni."""
        c = getattr(self, '_inv_c', None)
        if c and time.monotonic() - c[0] < CACHE_SEC:
            return c[1], c[2]
        try:
            esito, err = self.inventario.manca(), None
            self._inv_stato = 'ok'
        except InventarioErrore as e:
            esito, err = None, str(e)
            self._inv_stato = 'non raggiungibile'
        except Exception as e:
            self.log('inventario manca errore: %s' % type(e).__name__)
            esito, err = None, "L'inventario non risponde adesso."
            self._inv_stato = 'non raggiungibile'
        self._inv_c = (time.monotonic(), esito, err)
        return esito, err

    def _inv_stato_servizio(self):
        if not self._inv_ok():
            return 'da configurare'
        self._inv_manca_cache()
        return getattr(self, '_inv_stato', 'non raggiungibile')

    def _api_inventario_manca(self, args):
        if not self._inv_ok():
            return self._err('Inventario non configurato.')
        esito, err = self._inv_manca_cache()
        if err:
            return self._err(err)
        voci = esito['voci']
        out = {'testo': esito['testo'], 'voci': voci[:40], 'totale': len(voci), 'strutturato': esito['strutturato'], 'finendo': (esito.get('finendo') or [])[:40],
               'consiglio': None}
        if voci:
            try:
                out['consiglio'] = self.inventario_consiglio(len(voci))
            except Exception as e:  # il consiglio e' un extra: non deve rompere la lista
                self.log('inventario consiglio errore: %s' % type(e).__name__)
        return self._ok(out)

    def _api_inventario_cerca(self, args):
        if not self._inv_ok():
            return self._err('Inventario non configurato.')
        try:
            esito = self.inventario.cerca(args.get('q'))
        except InventarioErrore as e:
            return self._err(str(e))
        except Exception as e:
            self.log('inventario cerca errore: %s' % type(e).__name__)
            return self._err("L'inventario non risponde adesso.")
        return self._ok({'testo': esito['testo'], 'voci': esito['voci'][:20]})

    # --- briefing e consigli -------------------------------------------------
    def inventario_riga_brief(self):
        """Una riga per il briefing se ci sono articoli mancanti (mai errori: se non risponde, niente riga)."""
        if not self._inv_ok():
            return None
        esito, err = self._inv_manca_cache()
        if err or not esito or not esito['voci']:
            return None
        nomi = [v['nome'] for v in esito['voci']]
        n = len(nomi)
        elenco = ', '.join(nomi[:4]) + (' e altri %d' % (n - 4) if n > 4 else '')
        return 'In casa %s: %s.' % ('manca 1 articolo' if n == 1 else 'mancano %d articoli' % n, elenco)

    def _spesa_abituale(self):
        """Supermercato piu' frequente e giorno piu' frequente negli ultimi 60 giorni di Wallet (solo conti reali)."""
        def calcola():
            oggi = self.now().date()
            reali = self._wallet_reali()
            recs = self.wallet.records((oggi - timedelta(days=60)).isoformat(), (oggi + timedelta(days=1)).isoformat(), max_pages=4)
            per = {}
            for r in recs:
                v = (r.get('amount') or {}).get('value') or 0
                if r.get('accountId') not in reali or r.get('transfer') or v >= 0:
                    continue
                if not _CAT_SPESA.search((r.get('category') or {}).get('name') or ''):
                    continue
                nome = ((r.get('counterParty') or '').split(' // ')[0]).strip()
                d = (r.get('recordDate') or '')[:10]
                if nome and d:
                    per.setdefault(nome, []).append(d)
            if not per:
                return None
            nome, date_ = max(per.items(), key=lambda kv: len(kv[1]))
            return {'nome': nome, 'date': sorted(date_)}
        return self._wallet_cache('inv_spesa', 6, calcola)

    def inventario_consiglio(self, n_voci):
        """Solo fatti dichiarati: nessuna previsione. Richiede Wallet e almeno 3 spese dallo stesso supermercato."""
        if not n_voci or not getattr(self, 'wallet', None):
            return None
        s = self._spesa_abituale()
        if not s or len(s['date']) < 3:
            return None
        oggi = self.now().date()
        giorni = [date.fromisoformat(d).weekday() for d in s['date']]
        top = max(set(giorni), key=giorni.count)
        testo = 'In lista hai %d %s. Negli ultimi 60 giorni hai fatto la spesa da %s %d volte' % (
            n_voci, 'articolo' if n_voci == 1 else 'articoli', s['nome'], len(s['date']))
        if giorni.count(top) >= 2:
            testo += ', di solito di %s' % GIORNI[top]
            prossimo = oggi + timedelta(days=(top - oggi.weekday()) % 7)
            testo += (' (oggi)' if prossimo == oggi else ' (il prossimo è il %s)' % prossimo.strftime('%d/%m'))
        testo += '.'
        ultima = (oggi - date.fromisoformat(s['date'][-1])).days
        if ultima >= 0:
            testo += ' L\'ultima volta è stata %s.' % ('oggi' if ultima == 0 else 'ieri' if ultima == 1 else '%d giorni fa' % ultima)
        return testo
