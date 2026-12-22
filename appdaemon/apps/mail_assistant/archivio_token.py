"""Archivio protetto per token e chiavi API di servizi esterni. Motore puro (nessuna rete, nessun Home Assistant).

SOLO chiavi API e token di accesso: MAI password, carte, IBAN (si rifiutano al salvataggio).

Come funziona:
  * ogni token e' legato a UN solo host (es. api.esempio.it): `valore_per_chiamata` lo consegna solo se l'host e' quello;
  * il file sta nella cartella dati dell'istanza, permessi 600, ed e' cifrato a riposo con AES-256-GCM (libreria `cryptography`,
    la stessa gia' usata per le notifiche push); la chiave deriva (HKDF-SHA256) dal segreto di istanza `istanza_segreto`
    (in apps.yaml via `!secret lio_istanza_segreto`, almeno 32 caratteri). Non ci sono cifrari fatti in casa;
  * chi chiama l'API interna vede solo riferimenti (`token:nome`) e metadati mascherati (al massimo gli ultimi 4 caratteri);
    il valore reale esce da qui solo dentro il processo, per mettere l'intestazione di una richiesta HTTP gia' validata;
  * `oscura(testo)` toglie dal testo ogni token noto (anche codificato): si applica a risposte, errori e log.

Limiti (vedi docs/connettori.md): chi ha accesso al file E al segreto di istanza (o al processo in esecuzione) legge i token;
la cifratura protegge da copie del file, backup e sguardi sulla cartella dati, non da un'intrusione nel sistema in funzione.
Cambiando `istanza_segreto` i token salvati non si leggono piu': vanno reinseriti."""
import base64
import ipaddress
import json
import os
import re
import tempfile
import threading
import urllib.parse
from datetime import datetime

import browser_sicurezza as BS

SEGRETO_MIN = 32
PREFISSO = 'token:'
_NOME = re.compile(r'^[a-z0-9][a-z0-9_-]{1,30}$')
_HOST = re.compile(r'^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?$')
MIN_VALORE, MAX_VALORE, MAX_TOKEN = 16, 400, 40
AMBITI = ('lettura', 'scrittura')
OSCURATO = '[TOKEN OSCURATO]'
MSG_NON_CHIAVE = 'Qui solo chiavi API, non password o carte.'
_AAD = b'lio-archivio-token-v1'
_INFO = b'lio-archivio-token-chiave-v1'


class ErroreToken(Exception):
    """Il messaggio e' gia' pronto per chi usa Lio e non contiene MAI un valore di token."""


def _b64(b):
    return base64.b64encode(b).decode('ascii')


def _unb64(s):
    return base64.b64decode(str(s).encode('ascii'))


def cripto_disponibile():
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: F401
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF  # noqa: F401
        return True
    except Exception:      # noqa: BLE001
        return False


# ------------------------------------------------------------------------------------------------ controlli sui valori
def _luhn(cifre):
    s, alt = 0, False
    for c in reversed(cifre):
        d = int(c)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        s += d
        alt = not alt
    return s % 10 == 0


def _iban_valido(t):
    raw = re.sub(r'[\s-]', '', t).upper()
    if not re.fullmatch(r'[A-Z]{2}\d{2}[A-Z0-9]{11,30}', raw):
        return False
    if raw.startswith('IT') and len(raw) == 27:
        return True
    ruotato = raw[4:] + raw[:4]
    num = ''.join(str(int(c, 36)) for c in ruotato)
    return int(num) % 97 == 1


_PAROLE_PASSWORD = re.compile(r'(passw|pwd|parola\W*d.?ordine|\bpin\b|\bcvv|\bcvc|\botp\b)', re.I)
_PAROLA_SEMPLICE = re.compile(r'^(?:[A-Za-z]{4,15})\d{0,4}[!@#$%^&*._-]?$')


def valida_valore(valore):
    """Ritorna il valore pulito o alza ErroreToken. Euristiche: non provano che sia una chiave, scartano i casi evidenti
    di carta (Luhn), IBAN, password (frasi, parole semplici, parole tipo «password»)."""
    v = str(valore if valore is not None else '').strip()
    if v.lower().startswith('bearer '):
        v = v[7:].strip()
    if not v:
        raise ErroreToken('Incolla la chiave API.')
    if re.search(r'\s', v):
        raise ErroreToken(MSG_NON_CHIAVE)
    cifre = re.sub(r'[\s-]', '', v)
    if cifre.isdigit() and 13 <= len(cifre) <= 19 and _luhn(cifre):
        raise ErroreToken(MSG_NON_CHIAVE)
    if _iban_valido(v):
        raise ErroreToken(MSG_NON_CHIAVE)
    if _PAROLE_PASSWORD.search(v) or _PAROLA_SEMPLICE.match(v):
        raise ErroreToken(MSG_NON_CHIAVE)
    if len(v) < MIN_VALORE:
        raise ErroreToken('Non sembra una chiave API: troppo corta (almeno %d caratteri). %s' % (MIN_VALORE, MSG_NON_CHIAVE))
    if len(v) > MAX_VALORE:
        raise ErroreToken('Non sembra una chiave API: troppo lunga.')
    if re.search(r'[\x00-\x1f\x7f]', v) or not v.isascii():
        raise ErroreToken('La chiave contiene caratteri non validi.')
    if len(set(v)) < 8:
        raise ErroreToken(MSG_NON_CHIAVE)
    return v


def valida_nome(nome):
    n = str(nome or '').strip().lower()
    if not _NOME.match(n):
        raise ErroreToken('Nome non valido: lettere minuscole, numeri, - e _ (da 2 a 31 caratteri).')
    return n


def valida_host(host):
    """Host (non URL) ammesso per un token: un nome pubblico, mai un IP, mai un indirizzo interno."""
    h = str(host or '').strip().lower()
    if '://' in h or '/' in h:
        try:
            h = (urllib.parse.urlsplit(h if '://' in h else 'https://' + h).hostname or '')
        except ValueError:
            h = ''
    h = h.rstrip('.')
    if not h or not _HOST.match(h) or '.' not in h or '..' in h:
        raise ErroreToken('Indica l\'host del servizio (es. api.esempio.it).')
    if BS._ip_numerico(h) is not None:
        raise ErroreToken('Serve il nome del servizio, non un indirizzo numerico.')
    try:
        ipaddress.ip_address(h)
        raise ErroreToken('Serve il nome del servizio, non un indirizzo numerico.')
    except ValueError:
        pass
    if h in BS.NOMI_INTERNI or h.endswith(BS.SUFFISSI_INTERNI):
        raise ErroreToken('Non si possono collegare indirizzi della rete di casa.')
    return h


def mascherato(valore):
    """Mai piu' degli ultimi 4 caratteri, e solo se il token e' abbastanza lungo."""
    n = len(valore)
    if n >= 24:
        return '••••' + valore[-4:]
    if n >= 16:
        return '••••' + valore[-2:]
    return '••••'


def rif(nome):
    return PREFISSO + nome


def nome_da_rif(r):
    s = str(r or '').strip()
    if not s.startswith(PREFISSO):
        raise ErroreToken('Riferimento al token non valido.')
    return valida_nome(s[len(PREFISSO):])


def e_riferimento(s):
    return isinstance(s, str) and s.strip().lower().startswith(PREFISSO)


# ------------------------------------------------------------------------------------------------ archivio
class ArchivioToken:
    def __init__(self, percorso, segreto, adesso=datetime.now):
        self.percorso = percorso
        self._segreto = str(segreto or '')
        self._adesso = adesso
        self._lock = threading.RLock()
        self._chiave_cache = {}

    def __repr__(self):       # mai valori, mai segreti
        return '<ArchivioToken>'

    def disponibile(self):
        """(True, '') oppure (False, motivo in italiano)."""
        if not cripto_disponibile():
            return False, 'Manca la libreria di cifratura (cryptography).'
        if len(self._segreto) < SEGRETO_MIN:
            return False, 'Serve `istanza_segreto` (almeno %d caratteri) nella configurazione di Lio.' % SEGRETO_MIN
        return True, ''

    def _controlla(self):
        ok, motivo = self.disponibile()
        if not ok:
            raise ErroreToken(motivo)

    def _chiave(self, salt):
        k = self._chiave_cache.get(salt)
        if k is None:
            from cryptography.hazmat.primitives import hashes
            from cryptography.hazmat.primitives.kdf.hkdf import HKDF
            k = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=_INFO).derive(self._segreto.encode('utf-8'))
            self._chiave_cache = {salt: k}
        return k

    def _leggi(self):
        self._controlla()
        try:
            with open(self.percorso, 'r', encoding='utf-8') as f:
                busta = json.load(f)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            raise ErroreToken('L\'archivio dei token non si legge.')
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            salt = _unb64(busta['salt'])
            chiaro = AESGCM(self._chiave(salt)).decrypt(_unb64(busta['nonce']), _unb64(busta['ct']), _AAD)
            d = json.loads(chiaro.decode('utf-8'))
        except Exception:      # noqa: BLE001  (chiave diversa o file alterato: mai dettagli)
            raise ErroreToken('L\'archivio dei token non si apre (segreto di istanza cambiato o file alterato): reinserisci i token.')
        return d if isinstance(d, dict) else {}

    def _scrivi(self, d):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        salt, nonce = os.urandom(16), os.urandom(12)
        ct = AESGCM(self._chiave(salt)).encrypt(nonce, json.dumps(d, ensure_ascii=False).encode('utf-8'), _AAD)
        busta = {'v': 1, 'alg': 'AES-256-GCM+HKDF-SHA256', 'salt': _b64(salt), 'nonce': _b64(nonce), 'ct': _b64(ct)}
        cartella = os.path.dirname(self.percorso) or '.'
        os.makedirs(cartella, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=cartella, prefix='.token_')
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(busta, f)
            os.replace(tmp, self.percorso)
            os.chmod(self.percorso, 0o600)
        except OSError:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise ErroreToken('Non riesco a salvare l\'archivio dei token.')

    # ----- operazioni
    def salva(self, nome, host, ambito, valore):
        """Salva (o sostituisce) un token. Ritorna i metadati mascherati."""
        n, h = valida_nome(nome), valida_host(host)
        amb = str(ambito or 'lettura').strip().lower()
        if amb not in AMBITI:
            raise ErroreToken('Ambito non valido: lettura o scrittura.')
        v = valida_valore(valore)
        with self._lock:
            d = self._leggi()
            if n not in d and len(d) >= MAX_TOKEN:
                raise ErroreToken('Troppi token salvati: eliminane qualcuno.')
            d[n] = {'host': h, 'ambito': amb, 'creato': self._adesso().isoformat(timespec='seconds'), 'valore': v}
            self._scrivi(d)
            return self._pubblico(n, d[n])

    @staticmethod
    def _pubblico(n, e):
        return {'nome': n, 'rif': rif(n), 'host': e['host'], 'ambito': e['ambito'], 'creato': e['creato'], 'mascherato': mascherato(e['valore'])}

    def elenco(self):
        with self._lock:
            d = self._leggi()
        return [self._pubblico(n, d[n]) for n in sorted(d)]

    def ha(self, nome):
        try:
            with self._lock:
                return valida_nome(nome) in self._leggi()
        except ErroreToken:
            return False

    def meta(self, riferimento):
        n = nome_da_rif(riferimento)
        with self._lock:
            d = self._leggi()
        if n not in d:
            raise ErroreToken('Token non trovato.')
        return self._pubblico(n, d[n])

    def elimina(self, nome):
        n = valida_nome(nome)
        with self._lock:
            d = self._leggi()
            if n not in d:
                raise ErroreToken('Token non trovato.')
            del d[n]
            self._scrivi(d)
        return True

    def valore_per_chiamata(self, riferimento, host):
        """USO INTERNO: solo il costruttore delle richieste HTTP. Consegna il valore se (e solo se) `host` e' quello del token.
        Mai da chiamare per rispondere a un comando, mai da restituire o registrare."""
        n = nome_da_rif(riferimento)
        with self._lock:
            d = self._leggi()
        if n not in d:
            raise ErroreToken('Token non trovato: aggiungilo da «Servizi API».')
        if str(host or '').strip().lower().rstrip('.') != d[n]['host']:
            raise ErroreToken('Questo token e\' legato a un altro servizio: non lo invio qui.')
        return d[n]['valore']

    def oscura(self, testo):
        """Toglie dal testo ogni token noto, anche in forma codificata (url, json). Se l'archivio non si apre non si fida: nessun
        valore da cercare ma neppure da esporre."""
        t = str(testo if testo is not None else '')
        try:
            with self._lock:
                valori = [e['valore'] for e in self._leggi().values()]
        except ErroreToken:
            return t
        for v in valori:
            for forma in {v, urllib.parse.quote(v, safe=''), urllib.parse.quote_plus(v), json.dumps(v)[1:-1], _b64(v.encode())}:
                if len(forma) >= 8:
                    t = t.replace(forma, OSCURATO)
        return t
