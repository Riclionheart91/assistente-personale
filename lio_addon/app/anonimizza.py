"""Anonimizzazione OBBLIGATORIA di tutto cio' che esce da Lio verso servizi esterni (modelli AI, ricerca web).

Regole che qui non si allentano:
- FAIL-CLOSED: se qualcosa va storto (eccezione, residui dopo il mascheramento, testo troppo lungo) non si invia niente:
  si alza ErroreAnonimizzazione e il chiamante tiene il lavoro in locale.
- I dati sensibili diventano segnaposto [IBAN_1], [CF_2]... La corrispondenza (mappa) resta SOLO in memoria, in locale,
  e serve a rimettere i valori veri nella risposta (`ripristina`). Mai scritta su disco, mai nei log.
- Classi di dato che non escono MAI verso un servizio esterno (salute, documenti d'identita'; in modo Rigoroso anche
  la banca): il testo che le contiene puo' andare solo a un modello locale.
- Allegati, foto e documenti interi non passano di qui: arrivano solo estratti minimizzati (`minimizza`).
- Audit: si registra cosa e' uscito come categorie e conteggi, mai come contenuti.
Modulo puro: niente rete, niente Home Assistant."""
import re
import unicodedata
from collections import Counter

RIGOROSO, EQUILIBRATO = 'rigoroso', 'equilibrato'
LIVELLI = (RIGOROSO, EQUILIBRATO)
MAX_USCITA = 12000          # caratteri massimi di un invio (oltre: si rifiuta, non si taglia di nascosto)
MAX_ESTRATTO = 1500         # caratteri massimi di un estratto di documento o pagina

# classi che non escono mai verso servizi esterni (per livello)
BLOCCATE = {RIGOROSO: ('salute', 'identita', 'banca'), EQUILIBRATO: ('salute', 'identita')}


class ErroreAnonimizzazione(Exception):
    """Non e' stato possibile anonimizzare con certezza: non si invia."""


class SoloLocale(ErroreAnonimizzazione):
    """Il testo contiene dati di una classe che non puo' uscire: solo modelli locali."""

    def __init__(self, classi):
        super().__init__('solo locale: ' + ', '.join(sorted(classi)))
        self.classi = set(classi)


def _luhn(cifre):
    tot, alt = 0, False
    for c in reversed(cifre):
        n = int(c)
        if alt:
            n *= 2
            if n > 9:
                n -= 9
        tot += n
        alt = not alt
    return tot % 10 == 0


def _solo_cifre(s):
    return re.sub(r'\D', '', s)


_RX_DATA = re.compile(r'^\s*\d{1,4}[/.\-]\d{1,2}[/.\-]\d{1,4}\s*$')


def _e_numero_sensibile(s):
    """Almeno 8 cifre e non e' una semplice data (12/12/2026)."""
    return len(_solo_cifre(s)) >= 8 and not _RX_DATA.match(s)


# (nome, regex, validatore opzionale). L'ordine conta: dal piu' specifico al piu' generico.
_RX_CHIAVE = re.compile(r'\b(?:sk|pk|rk)[-_][A-Za-z0-9_\-]{16,}\b|\bAIza[0-9A-Za-z_\-]{20,}\b|\bgh[pousr]_[A-Za-z0-9]{20,}\b|'
                        r'\bxox[abprs]-[A-Za-z0-9\-]{10,}\b|\bBearer\s+[A-Za-z0-9._\-]{16,}|\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}')
_RX_EMAIL = re.compile(r'[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}')
_RX_URL_SEGRETO = re.compile(r'https?://[^\s<>"\']*[?&](?:token|key|api_key|apikey|access_token|sig|signature|password|auth)=[^\s<>"\']+', re.I)
_RX_IBAN = re.compile(r'\b[A-Za-z]{2}\d{2}(?:[ ]?[A-Za-z0-9]){11,30}\b')
_RX_CF = re.compile(r'\b[A-Za-z]{6}\d{2}[A-EHLMPRSTa-ehlmprst]\d{2}[A-Za-z]\d{3}[A-Za-z]\b')
_RX_CARTA = re.compile(r'(?<![\d])(?:\d[ \-]?){13,19}(?![\d])')
_RX_PIVA = re.compile(r'(?<![\d\w])(?:IT\s?)?\d{11}(?!\d)')
_RX_DOC = re.compile(r'\b(?:[A-Z]{2}\d{7}[A-Z]?|C[A-Z]\d{5}[A-Z]{2}|[A-Z]{2}\d{5}[A-Z]{2})\b')
_RX_POD = re.compile(r'\bIT\d{3}E\d{8}\b', re.I)
_RX_TEL = re.compile(r'(?<![\w.])(?:\+|00)?(?:39[\s.\-]?)?(?:3\d{2}[\s.\-]?\d{6,7}|0\d{1,3}[\s.\-]?\d{5,8})(?![\w])')
_RX_INDIRIZZO = re.compile(r'\b(?:via|viale|v\.le|piazza|p\.zza|piazzale|corso|c\.so|largo|vicolo|strada|contrada|localit[aà]|loc\.|borgo|lungomare)\s+'
                           r'[A-Za-zÀ-ÿ\'’.]+(?:\s+[A-Za-zÀ-ÿ\'’.]+){0,3}(?:\s*,?\s*(?:n\.?|civico|c\.)?\s*\d+[A-Za-z]?)?'
                           r'(?:\s*,?\s*\d{5}(?:\s+[A-ZÀ-Ý][A-Za-zÀ-ÿ\']+)?(?:\s*\([A-Z]{2}\))?)?', re.I)
_RX_NOME_TITOLO = re.compile(r'\b(?:Sig\.?ra|Sig\.?|Dott\.?ssa|Dott\.?|Dr\.?|Ing\.?|Avv\.?|Prof\.?ssa|Prof\.?|Gentile|Egregio|Spett\.le)\s+'
                             r'[A-ZÀ-Ý][a-zà-ÿ\']+(?:\s+[A-ZÀ-Ý][a-zà-ÿ\']+){0,2}')
_RX_IMPORTO = re.compile(r'(?:€|EUR|euro)\s?\d[\d.,]*|\d[\d.,]*\s?(?:€|EUR\b|euro\b)', re.I)
_RX_NUMERO = re.compile(r'(?<![\w.])\d[\d .\-/]{6,}\d(?![\w])')       # codici, contratti, POD/PDR, pratiche
_RX_SEGNAPOSTO = re.compile(r'\[([A-Z]+)_(\d+)\]')

_PAROLE = {
    'salute': ('diagnosi', 'referto', 'patologia', 'terapia', 'ricetta medica', 'cartella clinica', 'esame del sangue', 'esami del sangue',
               'ospedale', 'asl ', 'tessera sanitaria', 'malattia', 'farmaco', 'visita medica', 'sintomi', 'ricovero', 'certificato medico',
               'prescrizione', 'oncolog', 'psicolog', 'psichiatr', 'hiv', 'gravidanza', 'frequenza cardiaca', 'ore di sonno',
               'qualità del sonno', 'qualita del sonno', 'healthkit', 'sonno profondo', 'battito a riposo'),
    'identita': ('carta d\'identita', 'carta d’identità', 'carta di identita', 'passaporto', 'patente di guida', 'permesso di soggiorno',
                 'documento d\'identita', 'documento di identita', 'numero documento', 'codice fiscale', 'tessera elettorale', 'spid', 'cie '),
    'banca': ('estratto conto', 'conto corrente', 'saldo del conto', 'saldo conto', 'bonifico', 'iban', 'pin della carta', 'cvv', 'cvc',
              'home banking', 'mutuo', 'prestito', 'finanziamento'),
}
_GRADI = {  # le classi si riconoscono anche dai dati, non solo dalle parole
    'IBAN': 'banca', 'CARTA': 'banca', 'CF': 'identita', 'DOC': 'identita',
}


def _norm(t):
    return unicodedata.normalize('NFC', str(t or '')).lower()


def classifica(testo):
    """Classi sensibili presenti nel testo: {'salute','identita','banca'} (insieme, anche vuoto)."""
    t = _norm(testo)
    classi = set()
    for classe, parole in _PAROLE.items():
        if any(p in t for p in parole):
            classi.add(classe)
    s = str(testo or '')
    if _RX_IBAN.search(s) and _iban_valido(_RX_IBAN.search(s).group(0)):
        classi.add('banca')
    if _RX_CF.search(s):
        classi.add('identita')
    for m in _RX_CARTA.finditer(s):
        c = _solo_cifre(m.group(0))
        if 13 <= len(c) <= 19 and _luhn(c):
            classi.add('banca')
            break
    return classi


def _iban_valido(s):
    a = re.sub(r'\s', '', s).upper()
    return 15 <= len(a) <= 34 and a[:2].isalpha() and a[2:4].isdigit()


class Anonimizzatore:
    """Una per ogni richiesta in uscita. `noti` = nomi e contatti che Lio conosce (si mascherano sempre)."""

    def __init__(self, livello=RIGOROSO, noti=()):
        if livello not in LIVELLI:
            raise ErroreAnonimizzazione('livello privacy non valido')
        self.livello = livello
        self.mappa = {}                   # segnaposto -> originale: SOLO in memoria
        self.conteggi = Counter()         # categoria -> quanti valori mascherati (per l'audit, mai i contenuti)
        self._noti = sorted({str(n).strip() for n in (noti or ()) if len(str(n).strip()) >= 3}, key=len, reverse=True)

    # ----- mascheramento
    def _segna(self, cat, orig):
        for k, v in self.mappa.items():
            if v == orig and k.startswith('[%s_' % cat):
                self.conteggi[cat] += 0
                return k
        k = '[%s_%d]' % (cat, 1 + sum(1 for x in self.mappa if x.startswith('[%s_' % cat)))
        self.mappa[k] = orig
        self.conteggi[cat] += 1
        return k

    def _rx(self, t, cat, rx, ok=None):
        def sost(m):
            orig = m.group(0)
            if ok is not None and not ok(orig):
                return orig
            return self._segna(cat, orig.strip())
        return rx.sub(sost, t)

    def maschera(self, testo):
        """Testo anonimo pronto a uscire. Alza ErroreAnonimizzazione/SoloLocale se non e' sicuro inviarlo."""
        try:
            if not isinstance(testo, str):
                raise ErroreAnonimizzazione('testo non valido')
            classi = classifica(testo) & set(BLOCCATE[self.livello])
            if classi:
                raise SoloLocale(classi)
            t = testo.replace('\x00', '')
            if len(t) > MAX_USCITA:
                raise ErroreAnonimizzazione('testo troppo lungo per uscire')
            t = self._rx(t, 'CHIAVE', _RX_CHIAVE)
            t = self._rx(t, 'URL', _RX_URL_SEGRETO)
            t = self._rx(t, 'EMAIL', _RX_EMAIL)
            for nome in self._noti:
                t = self._rx(t, 'NOME', re.compile(r'(?<!\w)' + re.escape(nome) + r'(?!\w)', re.I))
            t = self._rx(t, 'NOME', _RX_NOME_TITOLO)
            t = self._rx(t, 'IBAN', _RX_IBAN, _iban_valido)
            t = self._rx(t, 'CF', _RX_CF)
            t = self._rx(t, 'POD', _RX_POD)
            t = self._rx(t, 'CARTA', _RX_CARTA, lambda s: 13 <= len(_solo_cifre(s)) <= 19 and _luhn(_solo_cifre(s)))
            t = self._rx(t, 'PIVA', _RX_PIVA, lambda s: len(_solo_cifre(s)) == 11)
            t = self._rx(t, 'DOC', _RX_DOC)
            t = self._rx(t, 'TEL', _RX_TEL)
            t = self._rx(t, 'INDIRIZZO', _RX_INDIRIZZO)
            if self.livello == RIGOROSO:
                t = self._rx(t, 'IMPORTO', _RX_IMPORTO)
            t = self._rx(t, 'NUM', _RX_NUMERO, _e_numero_sensibile)
            self._verifica(t)
            return t
        except ErroreAnonimizzazione:
            raise
        except Exception as e:      # noqa: BLE001  qualunque imprevisto = non si invia
            raise ErroreAnonimizzazione('anonimizzazione non riuscita (%s)' % type(e).__name__)

    def _verifica(self, t):
        """Seconda passata sul testo gia' mascherato: se trova ancora qualcosa, non esce."""
        pulito = _RX_SEGNAPOSTO.sub('', t)
        for nome, rx in (('chiave', _RX_CHIAVE), ('email', _RX_EMAIL), ('cf', _RX_CF), ('pod', _RX_POD)):
            if rx.search(pulito):
                raise ErroreAnonimizzazione('residuo %s dopo il mascheramento' % nome)
        for m in _RX_IBAN.finditer(pulito):
            if _iban_valido(m.group(0)):
                raise ErroreAnonimizzazione('residuo iban dopo il mascheramento')
        for m in _RX_CARTA.finditer(pulito):
            c = _solo_cifre(m.group(0))
            if 13 <= len(c) <= 19 and _luhn(c):
                raise ErroreAnonimizzazione('residuo carta dopo il mascheramento')
        for m in _RX_NUMERO.finditer(pulito):
            if _e_numero_sensibile(m.group(0)):
                raise ErroreAnonimizzazione('residuo numero dopo il mascheramento')
        for nome in self._noti:
            if re.search(r'(?<!\w)' + re.escape(nome) + r'(?!\w)', pulito, re.I):
                raise ErroreAnonimizzazione('residuo nome noto dopo il mascheramento')

    # ----- ritorno
    def ripristina(self, testo):
        """Rimette nella risposta i valori veri al posto dei segnaposto (solo in locale)."""
        t = str(testo or '')
        for k in sorted(self.mappa, key=len, reverse=True):
            t = t.replace(k, self.mappa[k])
            t = t.replace(k.lower(), self.mappa[k])
        return t

    def audit(self):
        """Cosa e' uscito, come categorie e conteggi: nessun contenuto."""
        return {k: int(v) for k, v in sorted(self.conteggi.items()) if v}


def minimizza(testo, n=MAX_ESTRATTO):
    """Estratto breve di un documento o di una pagina: mai il documento intero. Spazi compressi, tagliato su una parola."""
    t = re.sub(r'\s+', ' ', str(testo or '')).strip()
    if len(t) <= n:
        return t
    taglio = t[:n].rsplit(' ', 1)[0]
    return taglio + ' [...]'
