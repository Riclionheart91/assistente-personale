"""Benessere (salute e sonno): motore puro, senza Home Assistant. I dati arrivano dai Comandi rapidi di iOS, restano SOLO su questo Raspberry
in un file 0600 per profilo, non vanno mai a servizi esterni, agli altoparlanti, alle pagine condivise o alla memoria generale.
Niente diagnosi: solo medie e piccoli suggerimenti, con l'avviso fisso."""
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import threading
import time
from datetime import date, datetime, timedelta

CATEGORIA_USCITA = 'benessere'      # categoria che il Controllo di uscita rifiuta SEMPRE
AVVISO = 'Questo non è un consiglio medico e Lio non fa diagnosi: per qualsiasi dubbio sulla salute parla con il tuo medico.'
CATEGORIE = ('sonno', 'attivita', 'cuore')
# campo -> (categoria, minimo, massimo)
CAMPI = {'sonno_ore': ('sonno', 0, 24), 'sonno_profondo_min': ('sonno', 0, 1440), 'sonno_rem_min': ('sonno', 0, 1440),
         'passi': ('attivita', 0, 100000), 'energia_kcal': ('attivita', 0, 20000), 'allenamento_min': ('attivita', 0, 1440),
         'fc_riposo': ('cuore', 20, 250)}
PERMESSI_EXTRA = ('giorno', 'fonte')
RITENZIONE_MIN, RITENZIONE_MAX, RITENZIONE_PRED = 7, 365, 90
MAX_DISPOSITIVI = 5
RATE_MAX, RATE_FINESTRA = 30, 60          # richieste al minuto per indirizzo
BLOCCO_ERRORI, BLOCCO_SECONDI = 10, 600  # dopo 10 token sbagliati l'indirizzo è bloccato 10 minuti
MAX_CORPO_CAMPI = 12


class ErroreSalute(Exception):
    pass


def _ora():
    return time.time()


class Archivio:
    """File JSON 0600 per profilo; scrittura atomica. Contiene configurazione, token (solo hash) e misure giornaliere."""

    def __init__(self, cartella, nome='salute.json'):
        self.cartella = cartella
        self.percorso = os.path.join(cartella, nome)
        self._lock = threading.RLock()

    def _vuoto(self):
        return {'attivo': False, 'consensi': {}, 'ritenzione': RITENZIONE_PRED, 'dispositivi': {}, 'giorni': {}, 'ultimo_ricevuto': None}

    def leggi(self):
        with self._lock:
            try:
                with open(self.percorso, 'r', encoding='utf-8') as f:
                    d = json.load(f)
                return d if isinstance(d, dict) else self._vuoto()
            except (OSError, ValueError):
                return self._vuoto()

    def scrivi(self, d):
        with self._lock:
            os.makedirs(self.cartella, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.cartella, prefix='.salute_')
            try:
                os.fchmod(fd, 0o600)
                with os.fdopen(fd, 'w', encoding='utf-8') as f:
                    json.dump(d, f, ensure_ascii=False)
                os.replace(tmp, self.percorso)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise

    def cancella_tutto(self):
        """Un tasto: via misure, consensi e token. Il file sparisce."""
        with self._lock:
            try:
                os.unlink(self.percorso)
            except OSError:
                pass


class Salute:
    def __init__(self, archivio, adesso=datetime.now):
        self.a = archivio
        self._adesso = adesso
        self._rate = {}
        self._errori = {}
        self._l = threading.Lock()

    # ----- impostazioni e consenso
    def stato(self):
        d = self.a.leggi()
        return {'attivo': bool(d.get('attivo')), 'consensi': {c: bool(d.get('consensi', {}).get(c)) for c in CATEGORIE},
                'ritenzione': d.get('ritenzione', RITENZIONE_PRED), 'dispositivi': [{'id': k, 'nome': v.get('nome', k), 'creato': v.get('creato'),
                'ultimo': v.get('ultimo')} for k, v in (d.get('dispositivi') or {}).items()], 'giorni': len(d.get('giorni') or {}),
                'ultimo_ricevuto': d.get('ultimo_ricevuto'), 'avviso': AVVISO}

    def imposta(self, attivo=None, consensi=None, ritenzione=None):
        d = self.a.leggi()
        if attivo is not None:
            d['attivo'] = bool(attivo)
        if isinstance(consensi, dict):
            c = d.setdefault('consensi', {})
            for k, v in consensi.items():
                if k in CATEGORIE:
                    c[k] = bool(v)
                    if not v:      # tolto il consenso: i dati di quella categoria spariscono subito
                        for g in d.get('giorni', {}).values():
                            for campo, (cat, _a, _b) in CAMPI.items():
                                if cat == k:
                                    g.pop(campo, None)
        if ritenzione is not None:
            try:
                r = int(ritenzione)
            except (TypeError, ValueError):
                raise ErroreSalute('Durata non valida.')
            d['ritenzione'] = max(RITENZIONE_MIN, min(RITENZIONE_MAX, r))
        self._pota(d)
        self.a.scrivi(d)
        return self.stato()

    def _pota(self, d):
        limite = (self._adesso().date() - timedelta(days=int(d.get('ritenzione', RITENZIONE_PRED)))).isoformat()
        g = d.get('giorni') or {}
        for k in [k for k in g if k < limite or not g[k]]:
            del g[k]

    def cancella_tutto(self):
        self.a.cancella_tutto()
        return self.stato()

    # ----- dispositivi e token
    def nuovo_dispositivo(self, nome):
        """Restituisce il token UNA volta sola; si conserva solo l'hash. Ruotare = rifare il dispositivo (il vecchio token smette)."""
        d = self.a.leggi()
        disp = d.setdefault('dispositivi', {})
        nome = re.sub(r'[^\w .-]', '', str(nome or 'iPhone'))[:30] or 'iPhone'
        for k in [k for k, v in disp.items() if v.get('nome') == nome]:
            del disp[k]
        if len(disp) >= MAX_DISPOSITIVI:
            raise ErroreSalute('Troppi dispositivi collegati: toglierne uno.')
        did = 'd' + secrets.token_hex(3)
        segreto = secrets.token_urlsafe(24)
        disp[did] = {'nome': nome, 'hash': hashlib.sha256(segreto.encode()).hexdigest(), 'creato': self._adesso().isoformat(timespec='seconds'), 'ultimo': None}
        self.a.scrivi(d)
        return {'id': did, 'token': '%s.%s' % (did, segreto)}

    def togli_dispositivo(self, did):
        d = self.a.leggi()
        if (d.get('dispositivi') or {}).pop(str(did), None) is None:
            raise ErroreSalute('Dispositivo non trovato.')
        self.a.scrivi(d)
        return self.stato()

    def _verifica(self, token):
        d = self.a.leggi()
        try:
            did, seg = str(token).split('.', 1)
        except ValueError:
            return None, d
        disp = (d.get('dispositivi') or {}).get(did)
        if not disp:
            return None, d
        h = hashlib.sha256(seg.encode()).hexdigest()
        return (did if hmac.compare_digest(h, disp.get('hash', '')) else None), d

    # ----- ricezione dai Comandi rapidi
    def _limite(self, ip):
        n = _ora()
        with self._l:
            blocco = self._errori.get(ip)
            if blocco and blocco[0] >= BLOCCO_ERRORI and n - blocco[1] < BLOCCO_SECONDI:
                return 429
            r = [t for t in self._rate.get(ip, []) if n - t < RATE_FINESTRA]
            if len(r) >= RATE_MAX:
                self._rate[ip] = r
                return 429
            r.append(n)
            self._rate[ip] = r
        return 0

    def _errore_token(self, ip):
        with self._l:
            c, t = self._errori.get(ip, (0, 0))
            self._errori[ip] = (c + 1, _ora())

    def autorizza(self, dati, ip='-'):
        """-> (did, d, None) oppure (None, None, (risposta, stato)). Limite per indirizzo e blocco dopo troppi token sbagliati."""
        if self._limite(ip):
            return None, None, ({'ok': False, 'data': None, 'error': 'Troppe richieste.'}, 429)
        if not isinstance(dati, dict) or not isinstance(dati.get('token'), str):
            self._errore_token(ip)
            return None, None, ({'ok': False, 'data': None, 'error': 'Non autorizzato.'}, 401)
        did, d = self._verifica(dati['token'])
        if did is None:
            self._errore_token(ip)
            return None, None, ({'ok': False, 'data': None, 'error': 'Non autorizzato.'}, 401)
        with self._l:
            self._errori.pop(ip, None)
        return did, d, None

    def ricevi(self, dati, ip='-'):
        """-> (risposta, stato HTTP). Schema rigido: o tutto valido o niente. Nessun dato nei messaggi di errore."""
        did, d, rifiuto = self.autorizza(dati, ip)
        if rifiuto:
            return rifiuto
        if not d.get('attivo'):
            return {'ok': False, 'data': None, 'error': 'Benessere spento.'}, 403
        try:
            misure, giorno = self._valida(dati, d)
        except ErroreSalute as e:
            return {'ok': False, 'data': None, 'error': str(e)}, 400
        g = d.setdefault('giorni', {}).setdefault(giorno, {})
        g.update(misure)
        d['dispositivi'][did]['ultimo'] = d['ultimo_ricevuto'] = self._adesso().isoformat(timespec='seconds')
        self._pota(d)
        self.a.scrivi(d)
        return {'ok': True, 'data': {'giorno': giorno, 'campi': sorted(misure)}, 'error': None}, 200

    def _valida(self, dati, d):
        extra = {k: v for k, v in dati.items() if k != 'token'}
        if not extra or len(extra) > MAX_CORPO_CAMPI:
            raise ErroreSalute('Dati non validi.')
        oggi = self._adesso().date()
        giorno = oggi.isoformat()
        misure = {}
        for k, v in extra.items():
            if k == 'giorno':
                if not isinstance(v, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', v):
                    raise ErroreSalute('Dati non validi.')
                try:
                    gd = date.fromisoformat(v)
                except ValueError:
                    raise ErroreSalute('Dati non validi.')
                if gd > oggi or (oggi - gd).days > 31:
                    raise ErroreSalute('Dati non validi.')
                giorno = v
            elif k == 'fonte':
                if not isinstance(v, str) or len(v) > 30:
                    raise ErroreSalute('Dati non validi.')
            elif k in CAMPI:
                cat, lo, hi = CAMPI[k]
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not (lo <= v <= hi):
                    raise ErroreSalute('Dati non validi.')
                if not (d.get('consensi') or {}).get(cat):
                    raise ErroreSalute('Categoria non autorizzata.')
                misure[k] = round(float(v), 2) if k == 'sonno_ore' else int(v)
            else:
                raise ErroreSalute('Dati non validi.')      # campo sconosciuto: tutto rifiutato
        if not misure:
            raise ErroreSalute('Dati non validi.')
        return misure, giorno

    # ----- lettura e consigli (mai testo libero dall'esterno)
    def serie(self, giorni=14):
        d = self.a.leggi()
        oggi = self._adesso().date()
        out = []
        for i in range(giorni - 1, -1, -1):
            k = (oggi - timedelta(days=i)).isoformat()
            r = {'giorno': k}
            r.update((d.get('giorni') or {}).get(k, {}))
            out.append(r)
        return out

    @staticmethod
    def _media(v):
        v = [x for x in v if x is not None]
        return round(sum(v) / len(v), 1) if v else None

    def riepilogo(self):
        s = self.serie(14)
        ult, prec = s[7:], s[:7]
        out = {'avviso': AVVISO, 'serie': s}
        for campo in CAMPI:
            a = self._media([x.get(campo) for x in ult])
            b = self._media([x.get(campo) for x in prec])
            if a is not None:
                out[campo] = {'media7': a, 'prec7': b}
        out['suggerimenti'] = self._suggerimenti(out)
        return out

    def _suggerimenti(self, r):
        sug = []
        so = (r.get('sonno_ore') or {}).get('media7')
        if so is not None and so < 6.5:
            sug.append({'id': 'sonno_poco', 'testo': 'Questa settimana hai dormito in media %s ore. Vuoi che stasera ti ricordi di andare a letto un po\' prima?' % str(so).replace('.', ',')})
        elif so is not None and so >= 7:
            sug.append({'id': 'sonno_ok', 'testo': 'Sonno regolare questa settimana (%s ore in media).' % str(so).replace('.', ',')})
        pa = (r.get('passi') or {}).get('media7')
        pp = (r.get('passi') or {}).get('prec7')
        if pa is not None and pp and pa < pp * 0.7:
            sug.append({'id': 'passi_meno', 'testo': 'Ti sei mosso meno della settimana scorsa. Se il meteo regge, una camminata breve? Posso guardare il clima e proporti un momento libero in agenda.'})
        return sug[:3]

    def sonno_ultima_notte(self):
        s = self.serie(2)
        for x in reversed(s):
            if x.get('sonno_ore') is not None:
                return x['sonno_ore']
        return None


def _anonimo(*_a, **_k):    # segnaposto: la salute non ha MAI una versione anonimizzabile da inviare fuori
    raise ErroreSalute('I dati di Benessere non escono da questo dispositivo.')
