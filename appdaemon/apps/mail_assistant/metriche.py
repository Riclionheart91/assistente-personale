"""Misure di Lio: quanto ci mette ogni comando, quanto rispondono i modelli, come va la chat.

Tutto sta in memoria (poche centinaia di numeri): un riepilogo per giorno finisce su SQLite ogni tanto,
mai una scrittura per ogni comando, cosi' la scheda SD del Raspberry non ne risente.
Solo libreria standard, nessuna dipendenza da AppDaemon.
"""
import threading
from collections import deque

FINESTRA = 200          # ultimi tempi tenuti per voce (servono per mediana e 95esimo percentile)
GIORNI_STORICO = 60     # quanti giorni di riepilogo tengo su SQLite


def percentile(valori, p):
    """Percentile semplice (rango piu' vicino) su una lista di numeri; 0 se vuota."""
    v = sorted(valori)
    if not v:
        return 0
    k = max(0, min(len(v) - 1, int(round(p / 100.0 * (len(v) - 1)))))
    return v[k]


class Metriche:
    def __init__(self, finestra=FINESTRA):
        self._lock = threading.Lock()
        self._finestra = finestra
        self._v = {}        # voce -> {'n','err','tot','max','ult': deque}
        self._da_scrivere = {}   # voce -> [n, err, tot, max] non ancora su SQLite

    def registra(self, voce, ms, ok=True):
        """Un tempo (millisecondi) per una voce, es. 'chat', 'lio_suggerimenti', 'llm:gemini'. Mai solleva errori."""
        try:
            ms = max(0, int(ms))
            voce = str(voce)[:60]
            with self._lock:
                v = self._v.get(voce)
                if v is None:
                    v = self._v[voce] = {'n': 0, 'err': 0, 'tot': 0, 'max': 0, 'ult': deque(maxlen=self._finestra)}
                v['n'] += 1
                v['err'] += 0 if ok else 1
                v['tot'] += ms
                v['max'] = max(v['max'], ms)
                v['ult'].append(ms)
                s = self._da_scrivere.setdefault(voce, [0, 0, 0, 0])
                s[0] += 1
                s[1] += 0 if ok else 1
                s[2] += ms
                s[3] = max(s[3], ms)
        except Exception:
            pass

    def riepilogo(self):
        """[{voce, n, err, media_ms, p50_ms, p95_ms, max_ms}] dall'ultimo avvio, chi pesa di piu' (tempo totale) per primo."""
        with self._lock:
            righe = []
            for voce, v in self._v.items():
                ult = list(v['ult'])
                righe.append({'voce': voce, 'n': v['n'], 'err': v['err'],
                              'media_ms': int(v['tot'] / v['n']) if v['n'] else 0,
                              'p50_ms': percentile(ult, 50), 'p95_ms': percentile(ult, 95), 'max_ms': v['max'],
                              '_tot': v['tot']})
        righe.sort(key=lambda r: -r['_tot'])
        for r in righe:
            del r['_tot']
        return righe

    def da_salvare(self):
        """Prende (e azzera) i totali non ancora scritti: {voce: [n, err, tot_ms, max_ms]}."""
        with self._lock:
            out, self._da_scrivere = self._da_scrivere, {}
        return out

    def rimetti(self, righe):
        """Se la scrittura su SQLite fallisce, i totali tornano in coda (niente misure perse)."""
        with self._lock:
            for voce, (n, err, tot, mx) in righe.items():
                s = self._da_scrivere.setdefault(voce, [0, 0, 0, 0])
                s[0] += n
                s[1] += err
                s[2] += tot
                s[3] = max(s[3], mx)

    def salva(self, db, giorno):
        """Scrive su SQLite i totali del giorno e toglie i riepiloghi troppo vecchi. Ritorna quante voci ha scritto."""
        righe = self.da_salvare()
        if not righe:
            return 0
        try:
            with db.lock:
                for voce, (n, err, tot, mx) in righe.items():
                    db.conn.execute('INSERT OR IGNORE INTO metriche(giorno,voce,n,err,tot_ms,max_ms) VALUES(?,?,0,0,0,0)',
                                    (giorno, voce))
                    db.conn.execute('UPDATE metriche SET n=n+?, err=err+?, tot_ms=tot_ms+?, max_ms=MAX(max_ms,?) '
                                    'WHERE giorno=? AND voce=?', (n, err, tot, mx, giorno, voce))
                db.conn.execute('DELETE FROM metriche WHERE giorno < date(?, ?)', (giorno, '-%d days' % GIORNI_STORICO))
                db.conn.commit()
        except Exception:
            self.rimetti(righe)
            return 0
        return len(righe)
