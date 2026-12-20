"""Estrazione locale di testo e campi da allegati di bollette (PDF/immagini).

Ordine: testo nativo del PDF (pdftotext, pdfminer, pypdf), poi OCR locale (tesseract, italiano)
solo se il testo manca. Un PDF scansionato (una foto JPEG per pagina, come quelli di iPhone e degli scanner d'ufficio) si
legge con il solo Tesseract: le immagini si estraggono in puro Python, senza poppler. Nessun servizio esterno. Le dipendenze
opzionali sono rilevate a runtime: se mancano si degrada senza errori. Il testo estratto e' sensibile: prima di mandarlo a un LLM
passarlo da maschera_testo(); i campi restituiti da estrai_campi() hanno POD/PDR gia' mascherati.
"""
from __future__ import annotations

import contextvars
import glob
import io
import os
import re
import shutil
import struct
import subprocess
import tempfile
import time
import zlib
from datetime import date

MAX_PAGINE = 4
MIN_TESTO = 40          # sotto questa lunghezza il testo nativo e' considerato assente
EXT_IMMAGINI = ('.jpg', '.jpeg', '.png', '.tif', '.tiff', '.bmp', '.webp')


# ------------------------------------------------------------------ dipendenze opzionali
def _modulo(nome):
    try:
        return __import__(nome)
    except Exception:
        return None


def dipendenze():
    """{nome: bool} di cio' che e' disponibile in questo ambiente."""
    return {
        'tesseract': shutil.which('tesseract') is not None,
        'pdftotext': shutil.which('pdftotext') is not None,
        'pdftoppm': shutil.which('pdftoppm') is not None,
        'pdfminer': _modulo('pdfminer') is not None,
        'pypdf': _modulo('pypdf') is not None,
        'pil': _modulo('PIL') is not None,
        'pytesseract': _modulo('pytesseract') is not None,
    }


STATO_INSTALLAZIONE = '/config/ocr_install.status'   # lo scrive lo script che installa Tesseract in sottofondo


def installazione():
    """'ok' | 'installazione' | 'fallita' | '' (nessuna installazione automatica in corso o richiesta)."""
    try:
        with open(STATO_INSTALLAZIONE, encoding='utf-8') as fh:
            t = fh.read().strip().lower()
    except OSError:
        return ''
    return t if t in ('ok', 'installazione', 'fallita') else ''


def stato():
    """Sintesi per il pannello: {'ocr_pronto', 'ocr_foto', 'pdf_scansionati', 'testo_pdf', 'mancano': [...], 'installazione'}.

    ocr_foto: basta Tesseract con la lingua italiana per leggere una foto (il binario puo' comparire prima del pacchetto della
    lingua, mentre l'installazione e' ancora in corso: finche' manca l'italiano non si legge, per non salvare un testo fatto con
    l'inglese). pdf_scansionati: basta lo stesso anche per un PDF fatto di foto JPEG (iPhone, scanner): le immagini si estraggono
    da sole. ocr_pronto: con poppler (o PIL) si leggono anche i PDF con altre codifiche delle immagini."""
    d = dipendenze()
    testo_pdf = d['pdftotext'] or d['pdfminer'] or d['pypdf']
    italiano = bool(d['tesseract'] and 'ita' in lingue_tesseract())
    ocr = italiano and (d['pdftoppm'] or d['pil'])
    mancano = []
    if not d['tesseract']:
        mancano.append('tesseract-ocr (+ lingua italiana)')
    elif not italiano:
        mancano.append('lingua italiana (tesseract-ocr-ita)')
    if not d['pdftoppm']:
        mancano.append('poppler-utils')
    if not testo_pdf:
        mancano.append('lettore PDF')
    return {'ocr_pronto': bool(ocr), 'ocr_foto': italiano, 'pdf_scansionati': italiano,
            'testo_pdf': bool(testo_pdf), 'mancano': mancano, 'installazione': installazione()}


# ------------------------------------------------------------------ testo nativo e OCR
def testo_pdf_nativo(dati):
    """Testo incorporato nel PDF, '' se assente o illeggibile."""
    if shutil.which('pdftotext'):
        try:
            r = subprocess.run(['pdftotext', '-layout', '-l', str(MAX_PAGINE * 3), '-', '-'],
                               input=dati, capture_output=True, timeout=30)
            if r.returncode == 0:
                t = r.stdout.decode('utf-8', 'replace')
                if len(t.strip()) >= MIN_TESTO:
                    return t
        except Exception:
            pass
    m = _modulo('pdfminer.high_level')
    if m is not None:
        try:
            from pdfminer.high_level import extract_text
            t = extract_text(io.BytesIO(dati), maxpages=MAX_PAGINE * 3) or ''
            if len(t.strip()) >= MIN_TESTO:
                return t
        except Exception:
            pass
    if _modulo('pypdf') is not None:
        try:
            import pypdf
            r = pypdf.PdfReader(io.BytesIO(dati))
            t = '\n'.join((p.extract_text() or '') for p in r.pages[:MAX_PAGINE * 3])
            if len(t.strip()) >= MIN_TESTO:
                return t
        except Exception:
            pass
    return ''


_LINGUE_TTL = 3600           # secondi: l'elenco con l'italiano non cambia piu' (a 120 s la prima richiesta delle impostazioni dopo una pausa costava ~4 s)
_LINGUE_TTL_SENZA_ITA = 15   # un elenco senza l'italiano (o vuoto) puo' cambiare da un momento all'altro: l'installazione e' in corso
_lingue = (0.0, frozenset())
# Sauvola: soglia calcolata zona per zona, regge luce storta e ombre delle foto; Otsu (standard) va bene sulle scansioni pulite
_SAUVOLA = ('-c', 'thresholding_method=2')


def _comando(argv):
    """Il lettore gira con la priorita' piu' bassa e un solo thread: sul Raspberry non deve rubare tempo ad AppDaemon."""
    nice = shutil.which('nice')
    return ([nice, '-n', '19'] if nice else []) + list(argv)


def lingue_tesseract():
    """Lingue installate. Cache breve (15 s finche' manca l'italiano): il lettore puo' comparire mentre AppDaemon gia' gira."""
    global _lingue
    t, v = _lingue
    if t and time.monotonic() - t < (_LINGUE_TTL if 'ita' in v else _LINGUE_TTL_SENZA_ITA):
        return v
    try:
        r = subprocess.run(['tesseract', '--list-langs'], capture_output=True, text=True, timeout=20)
        righe = (r.stdout + '\n' + r.stderr).splitlines()
        v = frozenset(x.strip() for x in righe if x.strip() and not x.startswith('List of'))
    except Exception:
        v = frozenset()
    _lingue = (time.monotonic(), v)
    return v


def _lingue_da_provare():
    l = lingue_tesseract()
    if l and 'ita' not in l:
        return ['eng']                      # senza il pacchetto italiano meglio l'inglese che niente
    return ['ita', 'eng'] if not l else ['ita']


TIMEOUT_TESSERACT = 90  # secondi per una singola lettura di Tesseract
MAX_PIXEL = 25_000_000  # oltre non si legge: Tesseract arriva a circa 120 MB a 25 megapixel e cresce con i pixel (non con i byte)

_LETTURA = contextvars.ContextVar('ocr_lettura', default=None)


class Lettura:
    """Contesto di una lettura in sottofondo (un thread alla volta). `scadenza` (time.monotonic) e' il tempo concesso al
    documento: scaduto, nessuna nuova lettura parte e quella in corso non va oltre. `guasti` conta le volte in cui il lettore
    stesso si e' rotto (errore, timeout, codice d'uscita diverso da 0): "non c'e' testo" e "non sono riuscito a leggere" non
    sono la stessa cosa, e chi chiama riprova solo nel secondo caso. Senza questo contesto nulla cambia."""

    def __init__(self, scadenza=None):
        self.scadenza = scadenza
        self.guasti = 0

    def __enter__(self):
        self._tk = _LETTURA.set(self)
        return self

    def __exit__(self, *_):
        _LETTURA.reset(self._tk)
        return False


def _tempo_che_resta():
    """Secondi che restano alla lettura in corso; None se non c'e' un limite."""
    l = _LETTURA.get()
    return None if l is None or l.scadenza is None else l.scadenza - time.monotonic()


def _guasto():
    l = _LETTURA.get()
    if l is not None:
        l.guasti += 1


CONF_SICURA = 60        # una parola con questa confidenza (0-100) o piu' la consideriamo letta davvero
CONF_MINIMA = 20        # sotto, e' quasi sempre rumore (macchie, timbri, bordi): non entra nel testo


def da_tsv(out):
    """Output `tsv` di Tesseract -> (testo, caratteri_sicuri, caratteri_letti). La confidenza di Tesseract distingue bene un
    foglio letto (circa 95) da rumore (sotto 55): con poche parole in croce non serve indovinare se hanno senso."""
    righe, ultima, sicuri, letti = [], None, 0, 0
    for x in (out or '').splitlines()[1:]:
        c = x.split('\t')
        if len(c) < 12 or c[0] != '5' or not c[11].strip():
            continue
        try:
            conf = float(c[10])
        except ValueError:
            continue
        if conf < CONF_MINIMA:
            continue
        parola = c[11].strip()
        letti += len(parola)
        if conf >= CONF_SICURA:
            sicuri += len(parola)
        chiave = (c[1], c[2], c[3], c[4])      # pagina, blocco, paragrafo, riga
        if ultima is None or chiave != ultima:
            if ultima is not None and chiave[:3] != ultima[:3]:
                righe.append('')               # riga vuota fra un paragrafo e l'altro, come nel testo semplice
            righe.append(parola)
        else:
            righe[-1] += ' ' + parola
        ultima = chiave
    return '\n'.join(righe) + ('\n' if righe else ''), sicuri, letti


def _tess(percorso, psm, extra=()):
    """(testo, sicuri, letti) di una lettura; ('', 0, 0) se non legge nulla."""
    for lingua in _lingue_da_provare():
        resto = _tempo_che_resta()
        if resto is not None and resto < 1:
            return '', 0, 0                 # il tempo concesso a questo documento e' finito
        try:
            r = subprocess.run(_comando(['tesseract', percorso, 'stdout', '-l', lingua, '--psm', str(psm), *extra, 'tsv']),
                               capture_output=True, encoding='utf-8', errors='replace', env=dict(os.environ, OMP_THREAD_LIMIT='1'),
                               timeout=TIMEOUT_TESSERACT if resto is None else min(TIMEOUT_TESSERACT, resto))
        except Exception:
            _guasto()
            return '', 0, 0
        if r.returncode == 0:
            t = da_tsv(r.stdout)
            if t[0].strip():
                return t
        else:
            _guasto()
    return '', 0, 0


def _abbastanza_buono(sicuri, letti):
    return sicuri >= 100 and sicuri >= 0.75 * letti


def _dimensioni_immagine(dati):
    """(larghezza, altezza) di un JPEG o di un PNG dai primi byte; None se non si capisce (altri formati compresi)."""
    if dati[:8] == b'\x89PNG\r\n\x1a\n':
        return struct.unpack('>II', dati[16:24]) if len(dati) >= 24 else None
    return _dimensioni_jpeg(dati)


def _troppo_grande(percorso):
    """True se l'immagine ha piu' di MAX_PIXEL pixel: la memoria di Tesseract dipende dai pixel, non dai byte (un JPEG di
    81 megapixel puo' pesare 1 MB). Si guarda solo l'intestazione, senza decodificare nulla."""
    try:
        with open(percorso, 'rb') as fh:
            dim = _dimensioni_immagine(fh.read(1_000_000))
    except OSError:
        return False
    return bool(dim) and dim[0] * dim[1] > MAX_PIXEL


def _tesseract_file(percorso):
    """Legge un'immagine. Prima la soglia adattiva (foto), poi quella standard (scansioni e pagine pulite), infine la
    modalita' che riconosce anche le pagine fotografate di traverso (psm 1). Si ferma al primo tentativo che basta; altrimenti
    tiene quello con piu' caratteri sicuri. Se il tempo concesso al documento finisce, tiene il meglio avuto fin li'."""
    if _troppo_grande(percorso):
        return ''
    migliore, voto = '', -1
    for psm, extra in ((6, _SAUVOLA), (6, ()), (1, ())):
        resto = _tempo_che_resta()
        if resto is not None and resto < 1:
            break
        testo, sicuri, letti = _tess(percorso, psm, extra)
        if not testo.strip():
            continue
        if _abbastanza_buono(sicuri, letti):
            return testo
        if sicuri > voto:
            migliore, voto = testo, sicuri
    return migliore


def ocr_immagine(dati, estensione='.png'):
    if not shutil.which('tesseract'):
        return ''
    try:
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, 'img' + (estensione if estensione.startswith('.') else '.png'))
            with open(f, 'wb') as fh:
                fh.write(dati)
            return _tesseract_file(f)
    except Exception:
        return ''


# ------------------------------------------------------------------ PDF scansionati: le immagini JPEG incorporate
# Una scansione (iPhone «Scansiona documenti», scanner d'ufficio) e' quasi sempre un PDF con una foto JPEG per pagina: basta
# tirarla fuori cosi' com'e' e darla a Tesseract, senza poppler. Solo libreria standard; mai eccezioni verso chi chiama.
MAX_IMMAGINI_PDF = 3               # come le pagine lette da api_documenti (MAX_PAGINE_LETTE): titolo, data e luogo stanno in testa
MAX_IMMAGINE_PDF = 15_000_000      # byte: una scansione piu' grossa non la leggo (il Raspberry ci metterebbe minuti)
MIN_LATO_IMMAGINE = 200            # pixel: sotto sono loghi, timbri e righe decorative, non una pagina
MAX_PDF = 60_000_000               # byte: un PDF piu' grosso non lo apro
LATO_PAGINA_POPPLER = 2400         # pixel del lato lungo delle pagine rese da poppler (se c'e')
MAX_FLUSSO_COMPRESSO = 30_000_000  # byte dopo l'inflate di un flusso di oggetti: oltre e' una bomba, non un documento
MAX_PAGINE_ALBERO = 300            # pagine esaminate nell'albero /Pages
_SPAZI = b' \t\r\n\x0c\x00'
_DELIMITATORI = b'()<>[]{}/%'
_OGGETTO = re.compile(rb'(?<![0-9A-Za-z_])(\d{1,10})[ \t\r\n]+\d{1,5}[ \t\r\n]+obj(?![0-9A-Za-z_])')
_RIFERIMENTO = re.compile(rb'[ \t\r\n\x0c\x00]+\d{1,5}[ \t\r\n\x0c\x00]+R(?![0-9A-Za-z_])')
_INTERO = re.compile(rb'[+-]?\d+')
_REALE = re.compile(rb'[+-]?(?:\d+\.\d*|\.\d+)')
_ESCAPE_NOME = re.compile(rb'#([0-9A-Fa-f]{2})')
_ROOT = re.compile(rb'/Root[ \t\r\n]+(\d+)[ \t\r\n]+\d+[ \t\r\n]+R')
_SOF = frozenset((0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF))


class _Nome(str):
    """Nome di un PDF (/Type)."""
    __slots__ = ()


class _Rif(int):
    """Riferimento indiretto «N G R»: del numero di generazione non serve nulla."""
    __slots__ = ()


def _salta(b, i):
    n = len(b)
    while i < n:
        c = b[i]
        if c in _SPAZI:
            i += 1
        elif c == 0x25:                                  # % commento fino a fine riga
            while i < n and b[i] not in b'\r\n':
                i += 1
        else:
            break
    return i


def _leggi(b, i, prof=0):
    """Un valore PDF da b[i:] -> (valore, posizione dopo). ValueError se non e' ben formato. Dizionari -> dict con chiavi
    _Nome, array -> list, riferimenti -> _Rif, stringhe -> bytes grezzi."""
    if prof > 40:
        raise ValueError('troppo annidato')
    i = _salta(b, i)
    n = len(b)
    if i >= n:
        raise ValueError('fine dei dati')
    if b.startswith(b'<<', i):
        d, i = {}, i + 2
        while True:
            i = _salta(b, i)
            if b.startswith(b'>>', i):
                return d, i + 2
            chiave, i = _leggi(b, i, prof + 1)
            if not isinstance(chiave, _Nome):
                raise ValueError('chiave non valida')
            d[chiave], i = _leggi(b, i, prof + 1)
    c = b[i]
    if c == 0x5b:                                        # [ ... ]
        a, i = [], i + 1
        while True:
            i = _salta(b, i)
            if i >= n:
                raise ValueError('array aperto')
            if b[i] == 0x5d:
                return a, i + 1
            v, i = _leggi(b, i, prof + 1)
            a.append(v)
    if c == 0x2f:                                        # /Nome
        j = i + 1
        while j < n and b[j] not in _SPAZI and b[j] not in _DELIMITATORI:
            j += 1
        nome = _ESCAPE_NOME.sub(lambda m: bytes([int(m.group(1), 16)]), b[i + 1:j])
        return _Nome(nome.decode('latin-1')), j
    if c == 0x28:                                        # (stringa) con parentesi annidate e \ di escape
        livello, j = 1, i + 1
        while j < n and livello:
            x = b[j]
            if x == 0x5c:
                j += 1
            elif x == 0x28:
                livello += 1
            elif x == 0x29:
                livello -= 1
            j += 1
        if livello:
            raise ValueError('stringa aperta')
        return b[i + 1:j - 1], j
    if c == 0x3c:                                        # <esadecimale>
        j = b.find(b'>', i)
        if j < 0:
            raise ValueError('stringa esadecimale aperta')
        return b[i + 1:j], j + 1
    j = i
    while j < n and b[j] not in _SPAZI and b[j] not in _DELIMITATORI:
        j += 1
    if j == i:
        raise ValueError('carattere inatteso')
    t = b[i:j]
    if _INTERO.fullmatch(t):
        m = _RIFERIMENTO.match(b, j)
        if m and t.isdigit():
            return _Rif(int(t)), m.end()
        return int(t), j
    if _REALE.fullmatch(t):
        return float(t), j
    if t in (b'true', b'false'):
        return t == b'true', j
    if t == b'null':
        return None, j
    raise ValueError('parola chiave')


def _dimensioni_jpeg(dati):
    """(larghezza, altezza) dal primo marcatore SOF; None se non e' un JPEG o e' troncato prima."""
    if not dati or dati[:3] != b'\xff\xd8\xff':
        return None
    i, n = 2, len(dati)
    while i + 4 <= n:
        if dati[i] != 0xFF:
            return None
        m = dati[i + 1]
        if m == 0xFF:
            i += 1
        elif m == 0x01 or 0xD0 <= m <= 0xD8:
            i += 2
        elif m in (0xD9, 0xDA):
            return None
        else:
            lung = (dati[i + 2] << 8) | dati[i + 3]
            if lung < 2:
                return None
            if m in _SOF:
                if i + 9 > n:
                    return None
                return (dati[i + 7] << 8) | dati[i + 8], (dati[i + 5] << 8) | dati[i + 6]
            i += 2 + lung
    return None


class _Pdf:
    """Lettura minima di un PDF. L'indice degli oggetti si ricava scorrendo il file (regge xref rotte e aggiornamenti
    incrementali: vince l'ultima versione di un oggetto); gli oggetti compressi in /ObjStm si aprono con zlib."""

    def __init__(self, dati):
        self.b = dati
        self.oggetti = [(m.start(), int(m.group(1)), m.end()) for m in _OGGETTO.finditer(dati)]   # (inizio, numero, corpo)
        self.pos = {num: corpo for _inizio, num, corpo in self.oggetti}
        self._compressi = None
        self._cache = {}

    # --- oggetti
    def valore(self, n):
        if n in self._cache:
            return self._cache[n]
        self._cache[n] = None                            # un oggetto che rimanda a se' stesso non fa girare a vuoto
        v = None
        try:
            corpo = self.pos.get(n)
            dentro = self._oggetti_compressi().get(n)
            if dentro and (corpo is None or dentro[0] > corpo):   # vale la versione piu' avanti nel file
                v = _leggi(dentro[1], dentro[2])[0]
            elif corpo is not None:
                v = _leggi(self.b, corpo)[0]
        except (ValueError, IndexError):
            v = None
        self._cache[n] = v
        return v

    def risolvi(self, v):
        for _ in range(8):
            if not isinstance(v, _Rif):
                return v
            v = self.valore(int(v))
        return None

    def _filtri(self, d):
        f = self.risolvi(d.get('Filter'))
        if f is None:
            return []
        return [str(self.risolvi(x)) for x in f] if isinstance(f, list) else [str(f)]

    def _grezzo(self, d, j, massimo):
        """Byte del flusso che segue il dizionario d (finito in j), non decodificati; None se manca o supera `massimo`."""
        b = self.b
        j = _salta(b, j)
        if not b.startswith(b'stream', j):
            return None
        j += 6
        if b.startswith(b'\r\n', j):
            j += 2
        elif b[j:j + 1] in (b'\n', b'\r'):
            j += 1
        lun = self.risolvi(d.get('Length'))
        if isinstance(lun, int) and not isinstance(lun, bool) and 0 <= lun <= len(b) - j \
                and re.match(rb'[ \t\r\n]*endstream', b[j + lun:j + lun + 16]):
            fine = j + lun
        else:                                            # /Length sbagliata o illeggibile: si cerca la fine del flusso
            fine = b.find(b'endstream', j)
            if fine < 0:
                return None
            if b[fine - 2:fine] == b'\r\n':
                fine -= 2
            elif b[fine - 1:fine] in (b'\n', b'\r'):
                fine -= 1
        return b[j:fine] if fine - j <= massimo else None

    def _inflate(self, d, grezzo):
        """Contenuto di un flusso di oggetti: non compresso o FlateDecode semplice (senza predittori); None altrimenti."""
        filtri = self._filtri(d)
        if not filtri:
            return grezzo
        if filtri != ['FlateDecode']:
            return None
        parametri = self.risolvi(d.get('DecodeParms'))
        if isinstance(parametri, list):
            parametri = self.risolvi(parametri[0]) if parametri else None
        if isinstance(parametri, dict) and (self.risolvi(parametri.get('Predictor')) or 1) != 1:
            return None
        z = zlib.decompressobj()
        fuori = z.decompress(grezzo, MAX_FLUSSO_COMPRESSO)
        return None if z.unconsumed_tail else fuori

    def _oggetti_compressi(self):
        """{numero: (inizio del contenitore, dati decompressi, posizione)} per gli oggetti dentro i flussi /ObjStm."""
        if self._compressi is not None:
            return self._compressi
        self._compressi = c = {}
        if b'/ObjStm' not in self.b:
            return c
        totale = 0
        for inizio, _num, corpo in self.oggetti:
            if b'/ObjStm' not in self.b[corpo:corpo + 400]:
                continue
            try:
                d, j = _leggi(self.b, corpo)
                if not isinstance(d, dict) or d.get('Type') != 'ObjStm':
                    continue
                grezzo = self._grezzo(d, j, MAX_FLUSSO_COMPRESSO)
                dati = self._inflate(d, grezzo) if grezzo is not None else None
                quanti, primo = self.risolvi(d.get('N')), self.risolvi(d.get('First'))
                if dati is None or not isinstance(quanti, int) or not isinstance(primo, int):
                    continue
                totale += len(dati)
                if totale > 2 * MAX_FLUSSO_COMPRESSO:
                    break
                numeri = [int(x) for x in re.findall(rb'\d+', dati[:primo])[:2 * quanti]]
                for k in range(0, len(numeri) - 1, 2):
                    c[numeri[k]] = (inizio, dati, primo + numeri[k + 1])
            except Exception:                            # un contenitore rotto non ferma gli altri
                continue
        return c

    # --- albero delle pagine
    def _radice_pagine(self):
        """Riferimento all'oggetto /Pages: dal /Root del trailer (o della xref stream, l'ultimo vince); se non c'e', dal
        catalogo piu' recente fra gli oggetti."""
        root = None
        for m in _ROOT.finditer(self.b):
            root = int(m.group(1))
        cat = self.valore(root) if root is not None else None
        if not (isinstance(cat, dict) and isinstance(cat.get('Pages'), _Rif)):
            cat = None
            for _inizio, num, corpo in reversed(self.oggetti):
                if b'/Catalog' in self.b[corpo:corpo + 400]:
                    v = self.valore(num)
                    if isinstance(v, dict) and v.get('Type') == 'Catalog' and isinstance(v.get('Pages'), _Rif):
                        cat = v
                        break
        return cat.get('Pages') if cat else None

    def _risorse_delle_pagine(self, rif, risorse=None, visti=None, prof=0):
        """Le /Resources di ogni pagina, nell'ordine del documento (quelle non scritte nella pagina si ereditano dai padri)."""
        visti = set() if visti is None else visti
        if not isinstance(rif, _Rif) or int(rif) in visti or prof > 30:
            return
        visti.add(int(rif))
        nodo = self.valore(int(rif))
        if not isinstance(nodo, dict):
            return
        risorse = nodo.get('Resources', risorse)
        figli = self.risolvi(nodo.get('Kids'))
        if isinstance(figli, list):
            for f in figli:
                yield from self._risorse_delle_pagine(f, risorse, visti, prof + 1)
        else:
            yield risorse

    def _e_scansione(self, d):
        return self._filtri(d) in (['DCTDecode'], ['DCT']) and self.risolvi(d.get('ImageMask')) is not True

    def _candidate(self, risorse, prof=0):
        """[(area, numero)] delle immagini JPEG di una pagina, maschere escluse. Guarda anche dentro i moduli (/Form)."""
        res = self.risolvi(risorse)
        xo = self.risolvi(res.get('XObject')) if isinstance(res, dict) else None
        if not isinstance(xo, dict):
            return []
        trovate, maschere = [], set()
        for rif in xo.values():
            d = self.valore(int(rif)) if isinstance(rif, _Rif) else None
            if not isinstance(d, dict):
                continue
            tipo = d.get('Subtype')
            if tipo == 'Form' and prof < 3:
                trovate += self._candidate(d.get('Resources'), prof + 1)
            elif tipo == 'Image':
                for k in ('SMask', 'Mask'):
                    if isinstance(d.get(k), _Rif):
                        maschere.add(int(d[k]))
                if self._e_scansione(d):
                    larg, alt = self.risolvi(d.get('Width')), self.risolvi(d.get('Height'))
                    area = larg * alt if isinstance(larg, int) and isinstance(alt, int) else 0
                    trovate.append((area, int(rif)))
        return [t for t in trovate if t[1] not in maschere]

    def _jpeg(self, num):
        """I byte del JPEG dell'oggetto `num` se e' una pagina leggibile (non oltre 15 MB e 25 megapixel, lati di almeno 200 px);
        se no None."""
        corpo = self.pos.get(num)
        if corpo is None:
            return None
        try:
            d, j = _leggi(self.b, corpo)
        except ValueError:
            return None
        if not isinstance(d, dict):
            return None
        dati = self._grezzo(d, j, MAX_IMMAGINE_PDF)
        dim = _dimensioni_jpeg(dati)
        return dati if dim and min(dim) >= MIN_LATO_IMMAGINE and dim[0] * dim[1] <= MAX_PIXEL else None

    def _per_pagina(self, massimo):
        """Una scansione per pagina (la piu' grande), nell'ordine del documento. None se l'albero delle pagine non si legge."""
        radice = self._radice_pagine()
        if radice is None:
            return None
        trovate, usate, pagine = [], set(), 0
        for risorse in self._risorse_delle_pagine(radice):
            pagine += 1
            if pagine > MAX_PAGINE_ALBERO:
                break
            for _area, num in sorted(self._candidate(risorse), key=lambda t: -t[0]):
                if num in usate:
                    continue
                jpg = self._jpeg(num)
                if jpg:
                    usate.add(num)
                    trovate.append(jpg)
                    break
            if len(trovate) >= massimo:
                break
        return trovate if pagine else None

    def _nel_file(self, massimo):
        """Ripiego se l'albero delle pagine non si legge: i JPEG nell'ordine in cui compaiono nel file."""
        candidate, maschere = [], set()
        for _inizio, num, corpo in self.oggetti:
            if self.pos.get(num) != corpo or b'/Image' not in self.b[corpo:corpo + 1000]:
                continue                                 # versione superata di un oggetto, o niente che somigli a un'immagine
            try:
                d = _leggi(self.b, corpo)[0]
            except ValueError:
                continue
            if not isinstance(d, dict) or d.get('Subtype') != 'Image':
                continue
            for k in ('SMask', 'Mask'):
                if isinstance(d.get(k), _Rif):
                    maschere.add(int(d[k]))
            if self._e_scansione(d):
                candidate.append(num)
        trovate = []
        for num in candidate:
            jpg = None if num in maschere else self._jpeg(num)
            if jpg:
                trovate.append(jpg)
                if len(trovate) >= massimo:
                    break
        return trovate


def jpeg_da_pdf(dati, massimo=MAX_IMMAGINI_PDF):
    """Le scansioni JPEG incorporate in un PDF, in ordine di pagina: [bytes, ...] (al massimo `massimo`). Si leggono le
    pagine dall'albero /Pages (anche con oggetti compressi in /ObjStm); se non si riesce, i JPEG come compaiono nel file.
    Salta maschere (/SMask), immagini sotto 200x200 px, sopra 15 MB o sopra 25 megapixel e tutto cio' che non e' un JPEG. Mai eccezioni:
    un PDF illeggibile (o cifrato) vale []."""
    try:
        if not isinstance(dati, (bytes, bytearray)) or not 8 <= len(dati) <= MAX_PDF or b'%PDF' not in bytes(dati[:1024]):
            return []
        pdf = _Pdf(bytes(dati))
        try:
            trovate = pdf._per_pagina(massimo)
        except Exception:                                # albero delle pagine rotto: si passa al ripiego
            trovate = None
        if trovate is None:
            trovate = pdf._nel_file(massimo)
        return trovate[:massimo]
    except Exception:
        return []


def immagini_pdf(dati, cartella, massimo=MAX_IMMAGINI_PDF):
    """Scrive in `cartella` le scansioni del PDF (scansione01.jpg, ...) e ne ritorna i percorsi: la lista che serve a Tesseract.
    [] se non ce ne sono. Mai eccezioni."""
    percorsi = []
    try:
        for k, jpg in enumerate(jpeg_da_pdf(dati, massimo), 1):
            p = os.path.join(cartella, 'scansione%02d.jpg' % k)
            with open(p, 'wb') as fh:
                fh.write(jpg)
            percorsi.append(p)
    except Exception:
        pass
    return percorsi


def ocr_pdf(dati):
    """Testo di un PDF scansionato. Con poppler le pagine si rendono col lato lungo di 2400 px (va bene qualunque codifica delle immagini);
    senza, o se non ne esce nulla, si leggono i JPEG incorporati: basta Tesseract."""
    if not shutil.which('tesseract'):
        return ''
    try:
        with tempfile.TemporaryDirectory() as d:
            immagini = []
            if shutil.which('pdftoppm'):
                f = os.path.join(d, 'doc.pdf')
                with open(f, 'wb') as fh:
                    fh.write(dati)
                # -scale-to: il lato lungo di ogni pagina esce di 2400 px qualunque sia la misura del foglio (A4 = circa 200 dpi);
                # con -r una pagina dichiarata di 5000x5000 punti diventa un'immagine da gigabyte
                resto = _tempo_che_resta()
                if resto is None or resto >= 1:
                    try:
                        subprocess.run(['pdftoppm', '-scale-to', str(LATO_PAGINA_POPPLER), '-f', '1', '-l', str(MAX_PAGINE), '-png', f,
                                        os.path.join(d, 'p')], capture_output=True,
                                       timeout=TIMEOUT_TESSERACT if resto is None else min(TIMEOUT_TESSERACT, resto))
                    except Exception:
                        _guasto()           # poppler si e' rotto o ha impiegato troppo: restano le foto incorporate, se ci sono
                immagini = sorted(glob.glob(os.path.join(d, 'p*.png')))[:MAX_PAGINE]
            if not immagini:
                immagini = immagini_pdf(dati, d)
            return '\n'.join(_tesseract_file(x) for x in immagini)
    except Exception:
        return ''


def estrai_testo(nome, dati):
    """(testo, metodo) con metodo in 'nativo' | 'ocr' | ''. Mai eccezioni."""
    n = (nome or '').lower()
    try:
        if n.endswith('.pdf') or dati[:5] == b'%PDF-':
            t = testo_pdf_nativo(dati)
            if t:
                return t, 'nativo'
            t = ocr_pdf(dati)
            return (t, 'ocr') if t.strip() else ('', '')
        if n.endswith(EXT_IMMAGINI):
            t = ocr_immagine(dati, os.path.splitext(n)[1])
            return (t, 'ocr') if t.strip() else ('', '')
    except Exception:
        pass
    return '', ''


# ------------------------------------------------------------------ mascheramento
_RE_POD = re.compile(r'\bIT\s?\d{3}\s?E\s?\d{8,9}\b|\bIT\d{3}E[0-9A-Z]{8,9}\b', re.I)
_RE_PDR = re.compile(r'(\bPDR\b[^\d]{0,25})(\d{14})\b', re.I)
_RE_IBAN = re.compile(r'\bIT\s?\d{2}\s?[A-Z]\s?(?:\d\s?){10}(?:[A-Z0-9]\s?){11}[A-Z0-9]\b', re.I)   # (senza mangiare lo spazio dopo)
# IBAN di qualunque paese: 2 lettere, 2 cifre di controllo e poi lettere e cifre, anche a gruppi (spazi o a capo ovunque), 15-34
# caratteri in tutto. L'espressione prende anche qualche parola di troppo: `_maschera_iban` ritaglia la lunghezza giusta.
_RE_IBAN_ESTERO = re.compile(r'(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?:\s?[A-Z0-9]){11,30}(?![A-Za-z0-9])', re.I)
# caratteri di un IBAN per paese (registro SWIFT): dicono dove finisce, cosi' le parole che seguono non spariscono con lui
_LUNGHEZZA_IBAN = {
    'AD': 24, 'AE': 23, 'AL': 28, 'AT': 20, 'AZ': 28, 'BA': 20, 'BE': 16, 'BG': 22, 'BH': 22, 'BR': 29, 'BY': 28, 'CH': 21,
    'CR': 22, 'CY': 28, 'CZ': 24, 'DE': 22, 'DK': 18, 'DO': 28, 'EE': 20, 'EG': 29, 'ES': 24, 'FI': 18, 'FO': 18, 'FR': 27,
    'GB': 22, 'GE': 22, 'GI': 23, 'GL': 18, 'GR': 27, 'GT': 28, 'HR': 21, 'HU': 28, 'IE': 22, 'IL': 23, 'IQ': 23, 'IS': 26,
    'IT': 27, 'JO': 30, 'KW': 30, 'KZ': 20, 'LB': 28, 'LC': 32, 'LI': 21, 'LT': 20, 'LU': 20, 'LV': 21, 'MC': 27, 'MD': 24,
    'ME': 22, 'MK': 19, 'MR': 27, 'MT': 31, 'MU': 30, 'NL': 18, 'NO': 15, 'PK': 24, 'PL': 28, 'PS': 29, 'PT': 25, 'QA': 29,
    'RO': 24, 'RS': 22, 'SA': 24, 'SC': 31, 'SE': 24, 'SI': 19, 'SK': 24, 'SM': 27, 'ST': 25, 'SV': 28, 'TL': 23, 'TN': 24,
    'TR': 26, 'UA': 29, 'VA': 22, 'VG': 24, 'XK': 20}
_RE_CARTA = re.compile(r'(?<![\w-])\d(?:[ -]?\d){12,18}(?![\w-])')     # 13-19 cifre, anche a gruppi: poi si controlla Luhn
_RE_CF = re.compile(r'\b[A-Z]{6}\d{2}[A-EHLMPR-T]\d{2}[A-Z]\d{3}[A-Z]\b', re.I)
_RE_PIVA = re.compile(r'(\b(?:p\.?\s?iva|partita\s+iva|c\.?\s?f\.?|cod(?:ice)?\.?\s?fisc(?:ale)?\.?|vat)\b[^\d\n]{0,12}?(?:IT\s?)?)(\d{11})(?!\d)', re.I)
_RE_EMAIL = re.compile(r'(?<![\w.+-])[\w.+-]+@[\w-]+\.[\w.-]+')   # (il controllo prima evita di riprovare da ogni lettera di una
                                                                     # parola lunghissima senza chiocciola: sarebbe quadratico)
_RE_TEL = re.compile(r'(?<!\d)(?:\+39\s?)?3\d{2}[\s./-]?\d{3}[\s./-]?\d{3,4}(?!\d)')
_RE_CONTRATTO = re.compile(r'((?:numero|n\.?|codice)\s*(?:cliente|contratto|fornitura|utenza)\s*:?\s*)([\w-]{6,})', re.I)


def maschera_codice(codice):
    """Tiene solo gli ultimi 4 caratteri: 'IT001E12345678' -> 'IT***5678'."""
    c = re.sub(r'\s+', '', codice or '')
    if len(c) <= 6:
        return '***'
    return c[:2] + '*' * (len(c) - 6) + c[-4:]


def _luhn(cifre):
    totale = 0
    for i, c in enumerate(reversed(cifre)):
        n = int(c)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        totale += n
    return totale % 10 == 0


def _maschera_carta(m):
    cifre = re.sub(r'\D', '', m.group(0))
    return '[carta]' if 13 <= len(cifre) <= 19 and _luhn(cifre) else m.group(0)


def _maschera_iban(m):
    """[IBAN] al posto dell'IBAN, ritagliato alla lunghezza del suo paese (se non c'e' nell'elenco vale tutto quello che e'
    stato letto, purche' sia lungo come un IBAN: 15-34 caratteri). Servono almeno 9 cifre: un codice fatto di lettere non e' un IBAN."""
    testo = m.group(0)
    posti = [i for i, c in enumerate(testo) if c.isalnum()]
    lunghezza = _LUNGHEZZA_IBAN.get(testo[:2].upper())
    if lunghezza is None:       # paese non in elenco: vale cio' che ha la forma di un IBAN, compatto o a gruppi di 4 (l'ultimo piu' corto)
        parole = testo.split()
        lunghezza = len(parole[0])
        if lunghezza == 4:
            for parola in parole[1:]:
                if len(parola) > 4:
                    break
                lunghezza += len(parola)
                if len(parola) < 4:
                    break
    if not 15 <= lunghezza <= 34 or len(posti) < lunghezza:
        return testo
    fine = posti[lunghezza - 1] + 1
    if sum(c.isdigit() for c in testo[:fine]) < 9:
        return testo
    return '[IBAN]' + testo[fine:]


def _senza_surrogati(t):
    """UTF-8 non sa scrivere i mezzi caratteri (surrogati spaiati) che certi PDF e certi lettori lasciano nel testo, e SQLite e
    le richieste web li rifiutano: le coppie valide tornano il carattere vero, ogni surrogato solo diventa U+FFFD."""
    try:
        t.encode('utf-8')
        return t
    except UnicodeEncodeError:
        return t.encode('utf-16', 'surrogatepass').decode('utf-16', 'replace')


def maschera_testo(testo):
    """Testo estratto -> versione sicura da mandare a un LLM (niente POD/PDR, IBAN di ogni paese, carte, CF, P.IVA, contatti).
    Il testo che torna si puo' sempre scrivere in UTF-8. Chi deve accorciarlo lo fa DOPO, mai prima: un taglio a meta' di un
    IBAN o di un codice fiscale lascerebbe in chiaro mezzo dato."""
    t = _senza_surrogati(testo or '')
    t = _RE_IBAN.sub('[IBAN]', t)
    t = _RE_IBAN_ESTERO.sub(_maschera_iban, t)
    t = _RE_CF.sub('[CF]', t)
    t = _RE_POD.sub(lambda m: maschera_codice(m.group(0)), t)
    t = _RE_PDR.sub(lambda m: m.group(1) + maschera_codice(m.group(2)), t)
    t = _RE_CONTRATTO.sub(lambda m: m.group(1) + maschera_codice(m.group(2)), t)
    t = _RE_PIVA.sub(lambda m: m.group(1) + ('[CF]' if m.group(1)[:1] in 'cC' else '[P.IVA]'), t)
    t = _RE_CARTA.sub(_maschera_carta, t)
    t = _RE_EMAIL.sub('[email]', t)
    t = _RE_TEL.sub('[telefono]', t)
    return t


# ------------------------------------------------------------------ campi
_MESI = {'gennaio': 1, 'febbraio': 2, 'marzo': 3, 'aprile': 4, 'maggio': 5, 'giugno': 6, 'luglio': 7,
         'agosto': 8, 'settembre': 9, 'ottobre': 10, 'novembre': 11, 'dicembre': 12,
         'gen': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'mag': 5, 'giu': 6, 'lug': 7, 'ago': 8, 'set': 9,
         'sett': 9, 'ott': 10, 'nov': 11, 'dic': 12}
_NUM = r'\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2}|\d+\.\d{2}'
_DATA = (r'(\d{1,2})\s*[/.\-]\s*(\d{1,2})\s*[/.\-]\s*(\d{2,4})'
         r'|(\d{1,2})\s+(' + '|'.join(sorted(_MESI, key=len, reverse=True)) + r')\.?\s+(\d{4})')
_FORNITORI = ['Enel Energia', 'Enel', 'Eni Plenitude', 'Plenitude', 'Edison', 'A2A', 'Hera', 'Iren', 'Acea',
              'Sorgenia', 'Engie', 'Illumia', 'E.ON', 'Iberdrola', 'Wekiwi', 'Octopus Energy', 'Pulsee', 'NeN',
              'Italgas', 'Acquedotto Pugliese', 'Gori', 'Tim', 'Vodafone', 'WindTre', 'Fastweb', 'Iliad',
              'Poste Italiane', 'Tari', 'Telecom Italia']


def _a_importo(s):
    s = s.strip()
    if ',' in s:
        s = s.replace('.', '').replace(',', '.')
    try:
        return round(float(s), 2)
    except ValueError:
        return None


def _a_data(m, base=0):
    try:
        if m.group(base + 1):
            g, me, a = int(m.group(base + 1)), int(m.group(base + 2)), int(m.group(base + 3))
        else:
            g, me, a = int(m.group(base + 4)), _MESI[m.group(base + 5).lower()], int(m.group(base + 6))
        if a < 100:
            a += 2000
        return date(a, me, g).isoformat()
    except (ValueError, KeyError):
        return None


def _importo(t):
    pref = (r'(?:totale\s+(?:bolletta|fattura|da\s+pagare|importo)|importo\s+(?:da\s+pagare|totale|dovuto)|'
            r'totale\s+da\s+pagare|da\s+pagare|totale\s+fattura|netto\s+a\s+pagare)')
    best = None
    for m in re.finditer(pref + r'[^\d\n]{0,40}?(?:€|eur\w*)?\s*(' + _NUM + r')', t, re.I):
        v = _a_importo(m.group(1))
        if v is not None and v > 0:
            best = v
            break
    if best is None:
        for m in re.finditer(r'(?:€|eur\w*)\s*(' + _NUM + r')|(' + _NUM + r')\s*(?:€|eur\b)', t, re.I):
            v = _a_importo(m.group(1) or m.group(2))
            if v is not None and (best is None or v > best):
                best = v
    return best


def _scadenza(t):
    for m in re.finditer(r'(?:scadenza|entro\s+il|da\s+pagare\s+entro(?:\s+il)?|pagabile\s+entro(?:\s+il)?|data\s+scadenza)'
                         r'[^\d\n]{0,25}(' + _DATA + ')', t, re.I):
        d = _a_data(m, 1)
        if d:
            return d
    return None


def _periodo(t):
    m = re.search(r'dal\s+(' + _DATA + r')\s+al\s+(' + _DATA + ')', t, re.I)
    if m:
        # _DATA ha 6 gruppi interni dopo il gruppo esterno
        dal = _a_data(m, 1)
        al = _a_data(m, 8)
        if dal and al:
            return dal, al
    m = re.search(r'periodo[^\n]{0,30}?(' + _DATA + r')\s*(?:-|a|al|–)\s*(' + _DATA + ')', t, re.I)
    if m:
        dal, al = _a_data(m, 1), _a_data(m, 8)
        if dal and al:
            return dal, al
    return None, None


def _fornitore(t):
    alto = t[:1500]
    for f in sorted(_FORNITORI, key=len, reverse=True):
        if re.search(r'(?<!\w)' + re.escape(f) + r'(?!\w)', alto, re.I):
            return f
    m = re.search(r'([A-Z][\w&. ]{2,40}\s(?:S\.?p\.?A\.?|S\.?r\.?l\.?))', alto)
    return m.group(1).strip() if m else None


def estrai_campi(testo):
    """Campi utili da una bolletta italiana. I codici (POD/PDR) sono gia' mascherati; None se non trovati."""
    t = re.sub(r'[ \t\xa0]+', ' ', testo or '')
    dal, al = _periodo(t)
    pod = _RE_POD.search(t)
    pdr = re.search(r'\bPDR\b[^\d]{0,25}(\d{14})\b', t, re.I)
    return {
        'fornitore': _fornitore(t),
        'importo': _importo(t),
        'scadenza': _scadenza(t),
        'periodo_dal': dal,
        'periodo_al': al,
        'pod': maschera_codice(pod.group(0)) if pod else None,
        'pdr': maschera_codice(pdr.group(1)) if pdr else None,
    }


def analizza_allegato(nome, dati):
    """{'metodo', 'campi', 'testo_mascherato'} oppure None se non si legge nulla."""
    testo, metodo = estrai_testo(nome, dati)
    if not testo.strip():
        return None
    return {'metodo': metodo, 'campi': estrai_campi(testo), 'testo_mascherato': maschera_testo(testo)}


def completa_bolletta(d, allegati):
    """Riempie SOLO i campi vuoti del dizionario bolletta d con quanto letto dagli allegati [{nome, dati}]."""
    for a in allegati or []:
        r = analizza_allegato(a.get('nome', ''), a.get('dati') or b'')
        if not r:
            continue
        for k in ('fornitore', 'importo', 'scadenza', 'periodo_dal', 'periodo_al'):
            if not d.get(k) and r['campi'].get(k):
                d[k] = r['campi'][k]
    return d
