"""Ponte con l'app Promemoria di Apple tramite Comandi (Shortcuts): Lio non scrive nelle liste, le legge e passa la coda.

- promemoria_sync: i Comandi mandano le voci aperte delle liste vere (sola copia, in kv).
- promemoria_coda: i Comandi leggono cosa creare in Promemoria; promemoria_coda_fatti li segna come passati.
"""
import json
from datetime import datetime


class PromemoriaMixin:
    def _kv_json(self, k, default):
        try:
            v = json.loads(self.db.kv_get(k) or '')
            return v if isinstance(v, type(default)) else default
        except ValueError:
            return default

    def _api_promemoria_sync(self, args):
        voci = args.get('voci')
        if not isinstance(voci, list):
            return self._err('Mancano le voci.')
        out = []
        for v in voci[:500]:
            if not isinstance(v, dict):
                continue
            titolo = str(v.get('titolo') or '').strip()[:200]
            if not titolo:
                continue
            out.append({'titolo': titolo, 'lista': str(v.get('lista') or '')[:60],
                        'scadenza': str(v.get('scadenza') or '')[:25] or None})
        self.db.kv_set('promemoria_apple', json.dumps({'quando': datetime.now().isoformat(timespec='seconds'), 'voci': out}))
        return self._ok({'ricevute': len(out)})

    def _api_promemoria(self, args):
        """Per il pannello: le voci vere (ultima copia) e quelle in attesa di passare ad Apple."""
        c = self._kv_json('promemoria_apple', {})
        coda = [x for x in self._kv_json('promemoria_coda', []) if not x.get('fatto')]
        return self._ok({'voci': c.get('voci', []), 'aggiornato': c.get('quando'), 'in_attesa': coda})

    def _api_promemoria_coda(self, args):
        return self._ok([x for x in self._kv_json('promemoria_coda', []) if not x.get('fatto')])

    def _api_promemoria_coda_fatti(self, args):
        ids = {str(i) for i in (args.get('ids') or [])}
        coda = self._kv_json('promemoria_coda', [])
        n = 0
        for x in coda:
            if str(x.get('id')) in ids and not x.get('fatto'):
                x['fatto'] = True
                n += 1
        self.db.kv_set('promemoria_coda', json.dumps(coda[-200:]))
        return self._ok({'segnati': n})
