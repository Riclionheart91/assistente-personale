"""Controllo di uscita: ogni volta che Lio vuole mandare qualcosa a Internet o a un'AI esterna, l'utente decide.

Motore PURO (niente rete, niente AppDaemon): lo stato sta in kv del profilo (ogni profilo ha il suo database), la notifica e'
iniettata. Regole che qui non si allentano:
- FAIL-CLOSED: se manca la risposta dell'utente non esce niente (il lavoro si ferma in «serve te» e riprende solo dopo il consenso);
- l'anteprima e' sempre il testo GIA' anonimizzato, quello che uscirebbe davvero (mai l'originale);
- tre risposte per volta: «una volta» (per questo compito), «sempre» per quel servizio e quella categoria, «mai» (regola di divieto);
  piu' «no, solo questa volta» che nega per il compito senza fissare una regola;
- le regole si vedono e si tolgono in Impostazioni; il consenso non lo da' mai l'Assistente stesso (i comandi di risposta non
  stanno tra quelli che l'orchestratore e i compiti possono usare)."""
import hashlib
import json
import threading
import uuid
from datetime import datetime, timedelta

KV_REGOLE, KV_RICHIESTE, KV_IMPOST = 'uscita_regole', 'uscita_richieste', 'uscita_impost'
MODI = ('una_volta', 'sempre', 'mai', 'no_una_volta')
MAX_RICHIESTE, MAX_REGOLE, SCADENZA_ORE, ANTEPRIMA_MAX = 60, 80, 24, 500
GENERICA = 'generico'


class ServeConsenso(Exception):
    """L'uscita aspetta la risposta dell'utente: il lavoro si ferma in «serve te»."""

    def __init__(self, rid):
        super().__init__(rid)
        self.rid = rid


def _json(v, d):
    try:
        x = json.loads(v) if v else d
    except (ValueError, TypeError):
        return d
    return x if isinstance(x, type(d)) else d


def _cats(categorie):
    c = sorted({str(x)[:30] for x in (categorie or ()) if str(x).strip()})
    return c or [GENERICA]


def firma(jid, servizio, categorie):
    return hashlib.sha256(('%s|%s|%s' % (jid or '-', servizio, ','.join(_cats(categorie)))).encode()).hexdigest()[:16]


class Uscite:
    def __init__(self, kv_get, kv_set, adesso=datetime.now, notifica=None):
        self._get, self._set, self._adesso, self._notifica = kv_get, kv_set, adesso, notifica
        self._lock = threading.RLock()

    # ----- impostazioni
    def impostazioni(self):
        d = _json(self._get(KV_IMPOST), {})
        return {'attiva': bool(d.get('attiva', True))}

    def imposta(self, attiva):
        with self._lock:
            self._set(KV_IMPOST, json.dumps({'attiva': bool(attiva)}))
        return self.impostazioni()

    # ----- regole
    def regole(self):
        return [r for r in _json(self._get(KV_REGOLE), []) if isinstance(r, dict) and r.get('id')]

    def _salva_regole(self, lst):
        self._set(KV_REGOLE, json.dumps(lst[-MAX_REGOLE:], ensure_ascii=False))

    def metti_regola(self, servizio, categoria, modo, nome=''):
        if modo not in ('sempre', 'mai'):
            raise ValueError('modo non valido')
        with self._lock:
            lst = [r for r in self.regole() if not (r['servizio'] == servizio and r['categoria'] == categoria)]
            r = {'id': 'r' + uuid.uuid4().hex[:8], 'servizio': str(servizio)[:40], 'nome': str(nome or servizio)[:60],
                 'categoria': str(categoria)[:30], 'modo': modo, 'creata': self._adesso().isoformat(timespec='seconds')}
            lst.append(r)
            self._salva_regole(lst)
            return r

    def togli_regola(self, rid):
        with self._lock:
            lst = self.regole()
            nuova = [r for r in lst if r['id'] != rid]
            self._salva_regole(nuova)
            return len(nuova) != len(lst)

    def _regola(self, servizio, categoria):
        specifica = generale = None
        for r in self.regole():
            if r['servizio'] != servizio:
                continue
            if r['categoria'] == categoria:
                specifica = r
            elif r['categoria'] == '*':
                generale = r
        return specifica or generale

    # ----- richieste
    def _richieste(self):
        return [r for r in _json(self._get(KV_RICHIESTE), []) if isinstance(r, dict) and r.get('id')]

    def _salva_richieste(self, lst):
        self._set(KV_RICHIESTE, json.dumps(lst[-MAX_RICHIESTE:], ensure_ascii=False))

    def _scadi(self, lst):
        limite = (self._adesso() - timedelta(hours=SCADENZA_ORE)).isoformat(timespec='seconds')
        for r in lst:
            if r.get('stato') == 'attesa' and r.get('quando', '') < limite:
                r['stato'] = 'scaduta'
        return lst

    def richieste(self, solo_attesa=False):
        with self._lock:
            lst = self._scadi(self._richieste())
            return [r for r in reversed(lst) if (r['stato'] == 'attesa' or not solo_attesa)][:30]

    def richiesta(self, rid):
        for r in self._richieste():
            if r['id'] == rid:
                return r
        return None

    def in_attesa_per(self, jid):
        return [r for r in self._scadi(self._richieste()) if r.get('stato') == 'attesa' and r.get('jid') == jid]

    # ----- decisione
    def valuta(self, servizio, nome, categorie, anteprima, motivo='', jid=None, compito=''):
        """'ok' se puo' uscire, 'no' se e' vietato; alza ServeConsenso se serve la risposta dell'utente."""
        cats = _cats(categorie)
        if 'benessere' in cats:      # salute e sonno non escono MAI, con il controllo acceso o spento e qualsiasi regola
            return 'no'
        if not self.impostazioni()['attiva']:
            return 'ok'
        esiti = [self._regola(servizio, c) for c in cats]
        if any(r and r['modo'] == 'mai' for r in esiti):
            return 'no'
        if all(r and r['modo'] == 'sempre' for r in esiti):
            return 'ok'
        sig = firma(jid, servizio, cats)
        with self._lock:
            lst = self._scadi(self._richieste())
            for r in reversed(lst):
                if r.get('firma') != sig:
                    continue
                if r['stato'] in ('una_volta', 'no_una_volta'):
                    if jid is None:        # fuori da un lavoro la risposta vale per UNA sola uscita
                        esito = 'ok' if r['stato'] == 'una_volta' else 'no'
                        r['stato'] = 'usata'
                        self._salva_richieste(lst)
                        return esito
                    return 'ok' if r['stato'] == 'una_volta' else 'no'
                if r['stato'] == 'attesa':
                    raise ServeConsenso(r['id'])
            r = {'id': 'u' + uuid.uuid4().hex[:8], 'quando': self._adesso().isoformat(timespec='seconds'), 'stato': 'attesa',
                 'servizio': str(servizio)[:40], 'nome': str(nome or servizio)[:60], 'categorie': cats, 'motivo': str(motivo)[:160],
                 'compito': str(compito)[:80], 'jid': jid, 'firma': sig, 'anteprima': str(anteprima or '')[:ANTEPRIMA_MAX]}
            lst.append(r)
            self._salva_richieste(lst)
        if self._notifica:
            try:
                self._notifica(r)
            except Exception:      # noqa: BLE001  mai bloccare per una notifica
                pass
        raise ServeConsenso(r['id'])

    def rispondi(self, rid, modo):
        """Applica la risposta. Ritorna la richiesta aggiornata o None se non c'e' (piu')."""
        if modo not in MODI:
            raise ValueError('modo non valido')
        with self._lock:
            lst = self._scadi(self._richieste())
            for r in lst:
                if r['id'] != rid:
                    continue
                if r['stato'] != 'attesa':
                    return r
                r['stato'] = {'sempre': 'una_volta', 'mai': 'no_una_volta'}.get(modo, modo)
                r['risposta'] = modo
                r['risposta_quando'] = self._adesso().isoformat(timespec='seconds')
                self._salva_richieste(lst)
                if modo in ('sempre', 'mai'):
                    for c in r['categorie']:
                        self.metti_regola(r['servizio'], c, modo, r['nome'])
                return r
        return None
