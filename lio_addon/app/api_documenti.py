"""Documenti fotografati: dalla foto di un foglio al PDF archiviato, con l'evento in calendario (mixin di Assistant).

Come funziona, in breve:
1. il pannello rimpicciolisce le foto e le manda a pezzi (documento_foto) in una cartella temporanea del Raspberry;
2. documento_proponi suggerisce titolo e cartella di MEGA (e, solo se sul Raspberry c'e' un lettore di testo, anche la data:
   le foto e i PDF scansionati si leggono con il solo Tesseract, i PDF con testo con un lettore di PDF);
3. documento_crea, con la conferma esplicita, scrive il PDF, lo registra, lo copia su MEGA (copyto, mai delete) e
   restituisce l'evento che l'app crea nel calendario personale.

Solo libreria standard: il PDF si scrive a mano, perche' le foto sono gia' JPEG e si incorporano cosi' come sono.
Niente lascia casa se non la copia su MEGA nella cartella scelta. Le foto temporanee si cancellano a fine lavoro e dopo 3 ore.
Il testo eventualmente letto e' sensibile: si tiene mascherato e non va mai a un'IA.
"""
import base64
import hashlib
import json
import os
import re
import shutil
import struct
import threading
import time
import uuid
from datetime import date, datetime, timedelta

import backup
import extra
import mega_struttura as ms
import ocr
from core_base import extract_dates

MAX_PAGINE = 12
MAX_PAGINE_LETTE = 3             # il testo si legge solo dalle prime pagine: titolo, data e luogo stanno li'
BUDGET_LETTURA = 150             # secondi di lettura (Tesseract) concessi a un documento, in tutto: pagine e tentativi insieme
MAX_GUASTI = 3                   # letture fallite di fila su una pagina: poi si scrive il testo vuoto e si smette di riprovare
MAX_TESTO_PAGINA = 6000          # caratteri di testo (gia' mascherato) tenuti per pagina
MAX_TESTO_GREZZO = 100_000       # tetto di sicurezza PRIMA di mascherare: una pagina vera ne ha qualche migliaio
MAX_TESTO_ARCHIVIO = 8000        # caratteri di testo mascherato che entrano nell'archivio con il documento
MAX_PEZZO_B64 = 400_000          # caratteri base64 per pezzo
MAX_PARTI = 40
MAX_PAGINA = 3_000_000           # byte per una foto gia' rimpicciolita
MAX_PDF_CARICATO = 6_000_000     # byte per un PDF scelto dal telefono (scansione di iPhone)
MAX_SESSIONE = 14_000_000        # byte per tutto il documento in preparazione
MAX_SESSIONI = 6                 # documenti in preparazione contemporaneamente
SESSIONE_ORE = 3
PULIZIA_OGNI = 600               # secondi fra due controlli delle cartelle temporanee
MEGA_IN_CORSO_MIN = 20           # oltre, un caricamento "in corso" senza thread vivo e' considerato interrotto
CARTELLA_IN = 'documenti_in'
CARTELLA_DOC = 'documenti'
SID_RE = re.compile(r'^[a-z0-9]{8,32}$')
CATEGORIE = ('Condominio', 'Contratto', 'Banca', 'Fiscale', 'Salute', 'Auto', 'Casa', 'Lavoro', 'Altro')
A4 = (595.28, 841.89)
_SOF_OK = (0xC0, 0xC1, 0xC2)                       # baseline, esteso, progressivo: li leggono tutti i lettori PDF
_SOF_TUTTI = _SOF_OK + (0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF)


# ----------------------------------------------------------------- funzioni pure

def pulisci(testo, massimo=80):
    """Testo su una riga, senza caratteri di controllo, al massimo `massimo` caratteri."""
    t = re.sub(r'[\x00-\x1f\x7f]+', ' ', str(testo if testo is not None else ''))
    return re.sub(r'\s+', ' ', t).strip()[:massimo]


def categoria_valida(v):
    c = pulisci(v, 30)
    return next((x for x in CATEGORIE if x.lower() == c.lower()), '')


def giorno(v):
    try:
        return date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None


def ora_valida(v):
    m = re.match(r'^([01]?\d|2[0-3]):([0-5]\d)$', str(v or '').strip())
    return '%02d:%02d' % (int(m.group(1)), int(m.group(2))) if m else None


def valida_evento(ev, oggi, titolo):
    """(evento, errore): l'evento normalizzato (None se non richiesto) oppure un errore in italiano."""
    if not ev:
        return None, None
    if not isinstance(ev, dict):
        return None, 'Evento non valido.'
    g = giorno(ev.get('data'))
    if g is None:
        return None, 'Scegli la data dell\'evento.'
    if g < oggi:
        return None, 'La data dell\'evento è già passata: controllala.'
    if g > oggi + timedelta(days=1100):
        return None, 'La data dell\'evento è troppo lontana: controllala.'
    ora = None
    if ev.get('ora') not in (None, ''):
        ora = ora_valida(ev.get('ora'))
        if ora is None:
            return None, 'L\'ora dell\'evento non è valida (esempio: 18:30).'
    try:
        durata = int(ev.get('durata') or 60)
    except (TypeError, ValueError):
        return None, 'La durata dell\'evento non è valida.'
    return {'titolo': pulisci(ev.get('titolo'), 80) or titolo, 'data': g.isoformat(), 'ora': ora,
            'durata': max(15, min(durata, 600)), 'luogo': pulisci(ev.get('luogo'), 120)}, None


def nome_documento(data_doc, titolo, presenti=()):
    """AAAA-MM-GG_titolo.pdf, senza sovrascrivere nulla (se esiste aggiunge _2, _3...)."""
    s = re.sub(r'[^\w]+', '_', titolo or '', flags=re.U).strip('_')[:50] or 'documento'
    return extra.nome_libero('%s_%s.pdf' % (data_doc, s), presenti)


def jpeg_info(dati):
    """(larghezza, altezza, componenti) di un JPEG leggibile da qualunque lettore PDF; ValueError altrimenti."""
    if len(dati) < 4 or dati[:2] != b'\xff\xd8':
        raise ValueError('non e\' una foto JPEG')
    i, n = 2, len(dati)
    while i + 4 <= n:
        if dati[i] != 0xFF:
            i += 1
            continue
        m = dati[i + 1]
        if m == 0xFF:
            i += 1
            continue
        if m == 0x01 or m == 0xD8 or 0xD0 <= m <= 0xD7:
            i += 2
            continue
        if m == 0xD9:
            break
        lung = struct.unpack('>H', dati[i + 2:i + 4])[0]
        if m in _SOF_TUTTI:
            if m not in _SOF_OK or i + 10 > n:
                raise ValueError('formato JPEG non supportato')
            prec, alt, lar, comp = dati[i + 4], struct.unpack('>H', dati[i + 5:i + 7])[0], \
                struct.unpack('>H', dati[i + 7:i + 9])[0], dati[i + 9]
            if prec != 8 or lar < 1 or alt < 1 or comp not in (1, 3):
                raise ValueError('formato JPEG non supportato')
            if b'\xff\xd9' not in dati[-64:]:
                raise ValueError('foto incompleta')
            return lar, alt, comp
        i += 2 + lung
    raise ValueError('foto illeggibile')


def _stringa_pdf(testo):
    return '<FEFF%s>' % (testo or '').encode('utf-16-be').hex().upper()


def pdf_da_jpeg(pagine, titolo='', quando=None):
    """PDF con una pagina A4 (verticale o orizzontale, come la foto) per ogni JPEG: l'immagine entra intera e centrata."""
    if not pagine:
        raise ValueError('nessuna pagina')
    quando = quando or datetime.now()
    n = len(pagine)
    out = bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
    offset = {}

    def scrivi(num, corpo):
        offset[num] = len(out)
        out.extend(b'%d 0 obj\n' % num)
        out.extend(corpo)
        out.extend(b'\nendobj\n')

    def flusso(dizionario, dati):
        return dizionario.encode('ascii')[:-2] + b'/Length %d >>\nstream\n' % len(dati) + dati + b'\nendstream'

    scrivi(1, b'<< /Type /Catalog /Pages 2 0 R >>')
    kids = ' '.join('%d 0 R' % (6 + 3 * k) for k in range(n))
    scrivi(2, ('<< /Type /Pages /Kids [%s] /Count %d >>' % (kids, n)).encode('ascii'))
    scrivi(3, ('<< /Title %s /Producer %s /CreationDate (D:%s) >>' % (
        _stringa_pdf(titolo[:120]), _stringa_pdf('Lio'), quando.strftime('%Y%m%d%H%M%S'))).encode('ascii'))
    for k, dati in enumerate(pagine):
        lar, alt, comp = jpeg_info(dati)
        pw, ph = A4 if alt >= lar else (A4[1], A4[0])
        s = min(pw / lar, ph / alt)
        iw, ih = lar * s, alt * s
        x, y = (pw - iw) / 2, (ph - ih) / 2
        immagine, contenuto, pagina = 4 + 3 * k, 5 + 3 * k, 6 + 3 * k
        scrivi(immagine, flusso('<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /%s '
                                '/BitsPerComponent 8 /Filter /DCTDecode >>' % (
                                    lar, alt, 'DeviceRGB' if comp == 3 else 'DeviceGray'), dati))
        scrivi(contenuto, flusso('<< >>', ('q %.2f 0 0 %.2f %.2f %.2f cm /Im0 Do Q' % (iw, ih, x, y)).encode('ascii')))
        scrivi(pagina, ('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Resources << /XObject << /Im0 %d 0 R >> >> '
                        '/Contents %d 0 R >>' % (pw, ph, immagine, contenuto)).encode('ascii'))
    tot = 3 + 3 * n
    inizio = len(out)
    out.extend(b'xref\n0 %d\n0000000000 65535 f \n' % (tot + 1))
    for num in range(1, tot + 1):
        out.extend(b'%010d 00000 n \n' % offset[num])
    out.extend(b'trailer\n<< /Size %d /Root 1 0 R /Info 3 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (tot + 1, inizio))
    return bytes(out)


def pdf_pagine(dati):
    """Numero di pagine di un PDF (stima per ricerca del tipo /Page: basta per mostrarlo)."""
    return max(1, len(re.findall(rb'/Type\s*/Page(?![\w])', dati)))


_RE_ORA = re.compile(r'\b(?:ore|alle(?:\s+ore)?|h)\s*(\d{1,2})(?:\s*[:.h]\s*(\d{2}))?(?![\d/])', re.I)
_RE_ORA2 = re.compile(r'(?<![\d:.])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])')
_RE_LUOGO = re.compile(r'\b(?:presso|nei(?=\s+locali\s+(?:di|del|della)\b)|nella(?=\s+sala\b)|in(?=\s+(?:via|viale|piazza|corso|largo)\b))\s+'
                       r'([^\n;]{3,80})', re.I)
# il luogo finisce dove comincia un'altra proposizione: ", per discutere...", " e, occorrendo, in seconda convocazione..."
_FINE_LUOGO = re.compile(r',?\s+(?:per\s+(?:discutere|deliberare|trattare|esaminare|approvare)|dove)\b'
                         r'|\s+e,?\s+(?:occorrendo|in\s+seconda)\b|,\s+(?:per|con|alle|al\s+fine)\b', re.I)
# ...e dove finisce la frase: una parola, un punto e una maiuscola ("presso lo studio. Codice pratica 7781"). Non la chiudono
# l'iniziale ("via G. Garibaldi": una lettera sola), il titolo e l'abbreviazione ("dott. Rossi", "fraz. Monte Alto").
_FINE_FRASE = re.compile(r'(\w+)\.\s+(?=[A-ZÀ-Ý])')
_ABBREVIAZIONI = frozenset(('sig', 'sigg', 'dott', 'dr', 'dssa', 'prof', 'ing', 'avv', 'geom', 'arch', 'rag', 'mons', 'cav',
                            'spett', 'egr', 'gent', 'fraz', 'loc', 'str', 'cond', 'pal', 'ang'))
_TITOLI = (
    (r'assemblea', 'Assemblea condominiale', r'condomin|amministrator'),
    (r'assemblea', 'Assemblea', None),
    (r'sollecit', 'Sollecito di pagamento', None),
    (r'rendiconto|consuntivo|preventivo', 'Rendiconto', None),
    (r'verbale', 'Verbale', None),
    (r'convocazion', 'Convocazione', None),
    (r'avviso', 'Avviso', None),
)


def ora_da_testo(testo):
    for m in _RE_ORA.finditer(testo or ''):
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        if 0 <= h <= 23 and 0 <= mi <= 59:
            return '%02d:%02d' % (h, mi)
    m = _RE_ORA2.search(testo or '')
    return '%02d:%02d' % (int(m.group(1)), int(m.group(2))) if m else None


def _taglia_alla_frase(s):
    """«lo studio. Codice pratica 7781» -> «lo studio». La parola prima del punto deve avere almeno tre lettere e non essere
    un titolo o un'abbreviazione (_ABBREVIAZIONI); un numero la chiude sempre («via Roma 5. Gli interessati»)."""
    for m in _FINE_FRASE.finditer(s):
        parola = m.group(1)
        if parola.isdigit() or (len(parola) >= 3 and parola.lower() not in _ABBREVIAZIONI):
            return s[:m.end(1)]
    return s


def luogo_da_testo(testo):
    t = re.sub(r'[ \t]*\n(?![ \t]*\n)[ \t]*', ' ', testo or '')   # una frase puo' andare a capo (il luogo spesso comincia sulla riga dopo "presso")
    m = _RE_LUOGO.search(t)
    if not m:
        return ''
    return pulisci(_FINE_LUOGO.split(_taglia_alla_frase(m.group(1)), maxsplit=1)[0].strip(' ,.;:'), 80)


def titolo_da_testo(testo):
    t = (testo or '').lower()
    for rx, titolo, serve in _TITOLI:
        if re.search(rx, t) and (serve is None or re.search(serve, t)):
            return titolo
    return ''


def suggerisci_da_testo(testo, oggi):
    """Suggerimenti da un testo letto: {'titolo', 'data_doc', 'evento'}. Solo proposte: le conferma l'utente."""
    t = testo or ''
    trovate = extract_dates(t, oggi)
    future = sorted(g for g in trovate if oggi <= g <= oggi + timedelta(days=730))
    passate = sorted((g for g in trovate if g < oggi), reverse=True)
    ev = None
    if future:
        ev = {'data': future[0].isoformat(), 'ora': ora_da_testo(t), 'luogo': luogo_da_testo(t),
              'alternative': [g.isoformat() for g in future[1:4]]}
    return {'titolo': titolo_da_testo(t), 'data_doc': passate[0].isoformat() if passate else None, 'evento': ev}


# ----------------------------------------------------------------- mixin

class DocumentiMixin:
    # --- cartelle e sessioni temporanee
    def _doc_lock(self):
        return self.__dict__.setdefault('_doc_lk', threading.Lock())

    def _doc_sessione(self, args):
        """(cartella_temporanea, errore) per l'argomento 'sid'."""
        sid = args.get('sid')
        base = self._dir_dati()
        if not base:
            return None, self._err('La cartella dei dati non è configurata.')
        if not isinstance(sid, str) or not SID_RE.match(sid):
            return None, self._err('Documento non valido.')
        d = os.path.join(base, CARTELLA_IN, sid)
        if not os.path.isdir(d):
            return None, self._err('Questo documento non è più in preparazione: ricomincia dalla foto.')
        return d, None

    @staticmethod
    def _doc_pagine(d):
        """[(numero, 'jpg'|'pdf', percorso)] delle pagine complete, in ordine."""
        out = []
        for nome in os.listdir(d):
            m = re.match(r'^p(\d{2})\.(jpg|pdf)$', nome)
            if m:
                out.append((int(m.group(1)), m.group(2), os.path.join(d, nome)))
        return sorted(out)

    @staticmethod
    def _doc_peso(d):
        return sum(os.path.getsize(os.path.join(d, x)) for x in os.listdir(d) if os.path.isfile(os.path.join(d, x)))

    def documenti_pulisci(self, forza=False):
        """Cancella le cartelle temporanee dimenticate (piu' di 3 ore). Al massimo ogni 10 minuti, salvo `forza`."""
        base = self._dir_dati()
        if not base:
            return 0
        ora = time.monotonic()
        ultimo = self.__dict__.get('_doc_pulizia_t')
        if not forza and ultimo is not None and ora - ultimo < PULIZIA_OGNI:
            return 0
        self.__dict__['_doc_pulizia_t'] = ora
        radice = os.path.join(base, CARTELLA_IN)
        if not os.path.isdir(radice):
            return 0
        n = 0
        limite = time.time() - SESSIONE_ORE * 3600
        for nome in os.listdir(radice):
            p = os.path.join(radice, nome)
            try:
                recente = max([os.path.getmtime(p)] + [os.path.getmtime(os.path.join(p, x)) for x in os.listdir(p)])
                if recente < limite:
                    shutil.rmtree(p, ignore_errors=True)
                    n += 1
            except OSError:
                continue
        return n

    # --- caricamento delle foto
    def _api_documento_foto(self, args):
        """Riceve un pezzo (base64) di una pagina. Quando i pezzi sono tutti la pagina viene controllata e diventa un file."""
        sid = args.get('sid')
        if not isinstance(sid, str) or not SID_RE.match(sid):
            return self._err('Documento non valido.')
        try:
            n, parte, parti = int(args.get('pagina')), int(args.get('parte')), int(args.get('parti'))
        except (TypeError, ValueError):
            return self._err('Dati della foto non validi.')
        tipo = args.get('tipo')
        if tipo not in ('jpg', 'pdf') or not 0 <= n < MAX_PAGINE or not 1 <= parti <= MAX_PARTI or not 0 <= parte < parti:
            return self._err('Dati della foto non validi.')
        dati = args.get('dati')
        if not isinstance(dati, str) or not dati:
            return self._err('La foto è vuota.')
        if len(dati) > MAX_PEZZO_B64:
            return self._err('Il pezzo di foto è troppo grande.')
        try:
            pezzo = base64.b64decode(dati, validate=True)
        except (ValueError, TypeError):
            return self._err('La foto non è arrivata bene: riprova.')
        base = self._dir_dati()
        if not base:
            return self._err('La cartella dei dati non è configurata.')
        self.documenti_pulisci()
        radice = os.path.join(base, CARTELLA_IN)
        os.makedirs(radice, exist_ok=True)
        d = os.path.join(radice, sid)
        esiste = os.path.isdir(d)
        if not esiste and len(os.listdir(radice)) >= MAX_SESSIONI:
            return self._err('Ci sono troppi documenti in preparazione: finiscine o annullane uno.')
        if (self._doc_peso(d) if esiste else 0) + len(pezzo) > MAX_SESSIONE:
            return self._err('Il documento è troppo pesante: togli qualche pagina.')
        os.makedirs(d, exist_ok=True)
        res = self._doc_scrivi_pezzo(d, n, tipo, parte, parti, pezzo)
        if not res['ok'] and not os.listdir(d):  # un documento rifiutato alla prima pagina non deve restare "in preparazione"
            os.rmdir(d)
        elif res['ok'] and res['data'].get('completa'):
            try:
                self._doc_ocr_accoda(d)
            except Exception as ex:  # leggere il testo e' un di piu': non deve mai impedire di caricare la pagina
                self.log('documento: lettura in sottofondo non avviata: %s' % type(ex).__name__)
        return res

    def _doc_scrivi_pezzo(self, d, n, tipo, parte, parti, pezzo):
        prefisso = 'p%02d.%s.part' % (n, tipo)
        if parte == 0:  # si ricomincia questa pagina: via i pezzi di un tentativo precedente
            for x in os.listdir(d):
                if x.startswith('p%02d.' % n) and '.part' in x:
                    os.remove(os.path.join(d, x))
        with open(os.path.join(d, '%s%03d' % (prefisso, parte)), 'wb') as fh:
            fh.write(pezzo)
        with self._doc_lock():
            presenti = sorted(x for x in os.listdir(d) if x.startswith(prefisso))
            if len(presenti) < parti:
                return self._ok({'pagina': n, 'completa': False, 'ricevuti': len(presenti), 'parti': parti})
            return self._doc_assembla(d, n, tipo, presenti, parti)

    def _doc_assembla(self, d, n, tipo, presenti, parti):
        def pulisci_pezzi():
            for x in presenti:
                try:
                    os.remove(os.path.join(d, x))
                except OSError:
                    pass
        if [int(x.rsplit('.part', 1)[1]) for x in presenti] != list(range(parti)):
            pulisci_pezzi()
            return self._err('Alla foto mancano dei pezzi: riprova.')
        dati = b''
        for x in presenti:
            with open(os.path.join(d, x), 'rb') as fh:
                dati += fh.read()
        pulisci_pezzi()
        altre = [(k, t) for k, t, _p in self._doc_pagine(d) if k != n]
        if tipo == 'pdf':
            if altre:
                return self._err('Non posso unire un PDF e delle foto: scegli solo l\'uno o solo l\'altro.')
            if len(dati) > MAX_PDF_CARICATO:
                return self._err('Il PDF pesa troppo (oltre 6 MB): scattane una foto.')
            if dati[:5] != b'%PDF-' or b'%%EOF' not in dati[-1100:]:
                return self._err('Il PDF non è arrivato intero: riprova.')
            lar = alt = 0
        else:
            if any(t == 'pdf' for _k, t in altre):
                return self._err('Non posso unire un PDF e delle foto: scegli solo l\'uno o solo l\'altro.')
            if len(dati) > MAX_PAGINA:
                return self._err('La foto pesa troppo: riprova con una risoluzione più bassa.')
            try:
                lar, alt, _c = jpeg_info(dati)
            except ValueError as e:
                return self._err('La foto non è valida (%s): riprova.' % e)
            if lar * alt > ocr.MAX_PIXEL:   # la memoria che serve per leggerla dipende dai pixel, non dai byte: un JPEG da 1 MB puo' averne 80 milioni
                return self._err('La foto è troppo grande (%d×%d pixel, circa %d megapixel): riprova con una risoluzione più bassa '
                                 '(al massimo %d megapixel).' % (lar, alt, round(lar * alt / 1e6), ocr.MAX_PIXEL // 1_000_000))
        self._doc_togli_pagina(d, n)  # la pagina rifatta sostituisce quella vecchia, e il testo letto da quella vecchia non vale piu'
        tmp = os.path.join(d, 'p%02d.tmp' % n)
        with open(tmp, 'wb') as fh:
            fh.write(dati)
        os.replace(tmp, os.path.join(d, 'p%02d.%s' % (n, tipo)))
        return self._ok({'pagina': n, 'completa': True, 'pagine': len(self._doc_pagine(d)), 'tipo': tipo,
                         'larghezza': lar, 'altezza': alt})

    def _doc_togli_pagina(self, d, n, anche_pezzi=False):
        """Toglie dalla cartella la pagina `n` e tutto cio' che ne deriva: il testo letto (t<NN>.txt, e il file temporaneo di
        una scrittura interrotta) e il testo unito di tutto il documento (testo.txt), che con questa pagina non vale piu'.
        Si chiama con `_doc_lock` in mano, la stessa serratura con cui il lettore scrive il suo testo: cosi' un testo letto
        dalla pagina vecchia non puo' arrivare dopo. Riparte da zero anche il conto dei guasti e del tempo di lettura."""
        for x in os.listdir(d):
            if (re.match(r'^p%02d\.(jpg|pdf|tmp)$' % n, x) or (anche_pezzi and x.startswith('p%02d.' % n))
                    or re.match(r'^t%02d\.(txt|tmp)$' % n, x) or x == 'testo.txt'):
                try:
                    os.remove(os.path.join(d, x))
                except OSError:
                    pass                # gia' tolto (documento annullato o archiviato nel frattempo)
        for nome in ('_doc_ocr_guasti', '_doc_ocr_usato'):
            self.__dict__.setdefault(nome, {}).pop((d, n), None)

    def _api_documento_pagina_togli(self, args):
        d, err = self._doc_sessione(args)
        if err:
            return err
        try:
            n = int(args.get('pagina'))
        except (TypeError, ValueError):
            return self._err('Pagina non valida.')
        with self._doc_lock():
            self._doc_togli_pagina(d, n, anche_pezzi=True)
            return self._ok({'pagine': len(self._doc_pagine(d))})

    def _api_documento_annulla(self, args):
        sid = args.get('sid')
        base = self._dir_dati()
        if base and isinstance(sid, str) and SID_RE.match(sid):
            shutil.rmtree(os.path.join(base, CARTELLA_IN, sid), ignore_errors=True)
        return self._ok({'annullato': True})

    # --- lettura del testo in sottofondo
    # Leggere una foto con Tesseract sul Raspberry richiede alcuni secondi per pagina: non si fa dentro la richiesta del pannello.
    # Ogni pagina completa va in una coda; un solo lettore alla volta (priorita' minima) scrive il testo mascherato in
    # t<NN>.txt. `documento_proponi` legge solo cio' che e' gia' pronto e dice se c'e' ancora qualcosa da leggere.
    # Le regole che tengono il lavoro onesto:
    # - un testo letto da una pagina che nel frattempo e' stata rifatta o tolta non si scrive mai: il controllo e la scrittura
    #   stanno sotto `_doc_lock`, la stessa serratura con cui si assembla una pagina; la pagina rifatta si rimette in coda;
    # - se il lettore si rompe (errore, tempo scaduto, lingua non ancora installata) il file NON si scrive: la pagina resta da
    #   leggere e la richiesta dopo riprova; dopo MAX_GUASTI guasti di fila si scrive il testo vuoto e si smette;
    # - a un documento si concedono BUDGET_LETTURA secondi di lettura in tutto (pagine e tentativi insieme): finiti, si tiene
    #   il meglio avuto fin li' e si va avanti, le pagine non ancora lette si chiudono col testo vuoto.
    def _doc_ocr_lock(self):
        return self.__dict__.setdefault('_doc_ocr_lk', threading.Lock())

    @staticmethod
    def _doc_lettore(tipo, st=None):
        """True se sul Raspberry c'e' un lettore per questo tipo di pagina. Foto: basta Tesseract con l'italiano. PDF: un lettore
        del testo incorporato, oppure Tesseract, che legge le scansioni (le foto JPEG dentro il PDF si estraggono da sole,
        senza poppler)."""
        st = st or ocr.stato()
        if tipo == 'jpg':
            return bool(st.get('ocr_foto', st.get('ocr_pronto')))
        return bool(st.get('ocr_pronto') or st.get('pdf_scansionati') or st.get('testo_pdf'))

    @staticmethod
    def _doc_file_testo(d, n):
        return os.path.join(d, 't%02d.txt' % n)

    def _doc_scrivi_testo(self, d, n, testo):
        """Scrive t<NN>.txt tutto o niente, con qualunque testo: nessun file temporaneo resta a meta' (un t00.tmp orfano e
        niente t00.txt vorrebbe dire rileggere la pagina a ogni richiesta). Se la cartella non c'e' piu' alza OSError."""
        tmp = os.path.join(d, 't%02d.tmp' % n)
        try:
            with open(tmp, 'w', encoding='utf-8', errors='replace') as fh:
                fh.write(testo)
            os.replace(tmp, self._doc_file_testo(d, n))
        except Exception:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise

    def _doc_pagina_ora(self, d, n):
        """(tipo, percorso) della pagina `n` come e' adesso nella cartella; None se non c'e' piu' (tolta o documento chiuso)."""
        try:
            return next(((t, q) for k, t, q in self._doc_pagine(d) if k == n), None)
        except OSError:
            return None

    def _doc_ocr_tempo_usato(self, d):
        """Secondi di lettura gia' spesi sulle pagine di questo documento (come sono adesso: una pagina rifatta riparte da zero)."""
        return sum(v for k, v in list(self.__dict__.get('_doc_ocr_usato', {}).items()) if k[0] == d)

    def _doc_ocr_chiudi(self, d, n):
        """Con `_doc_lock` in mano: se per questa pagina non si prova piu' (il tempo concesso al documento e' finito, o i
        tentativi sono falliti tutti) la chiude col testo vuoto, cosi' il pannello smette di aspettare e restano i testi delle
        altre pagine. True se la pagina e' chiusa (adesso o da prima)."""
        if (self._doc_ocr_tempo_usato(d) < BUDGET_LETTURA
                and self.__dict__.get('_doc_ocr_guasti', {}).get((d, n), 0) < MAX_GUASTI):
            return False
        if self._doc_pagina_ora(d, n) is None:
            return False
        if not os.path.exists(self._doc_file_testo(d, n)):
            try:
                self._doc_scrivi_testo(d, n, '')
            except OSError:
                return False            # documento annullato o archiviato nel frattempo
        return True

    def _doc_ocr_finita(self, d, n):
        with self._doc_lock():          # sotto serratura: se la pagina e' stata rifatta nel frattempo il conto e' ripartito
            return self._doc_ocr_chiudi(d, n)

    def _doc_ocr_dimentica(self):
        """Toglie il conto del tempo e dei guasti dei documenti che non ci sono piu' (archiviati, annullati, scaduti)."""
        for nome in ('_doc_ocr_usato', '_doc_ocr_guasti'):
            conti = self.__dict__.get(nome)
            for k in list(conti or ()):
                if not os.path.isdir(k[0] if isinstance(k, tuple) else k):
                    conti.pop(k, None)

    def _doc_ocr_accoda(self, d):
        """Mette in coda la lettura delle prime pagine senza testo (se un lettore c'e'). Ritorna quante ne restano da leggere."""
        self._doc_ocr_dimentica()
        da_fare = []
        st = ocr.stato()
        for n, tipo, p in self._doc_pagine(d)[:MAX_PAGINE_LETTE]:
            if os.path.exists(self._doc_file_testo(d, n)) or not self._doc_lettore(tipo, st) or self._doc_ocr_finita(d, n):
                continue
            da_fare.append((d, n, tipo, p))
        if not da_fare:
            return 0
        with self._doc_ocr_lock():
            coda = self.__dict__.setdefault('_doc_ocr_coda', [])
            th = self.__dict__.get('_doc_ocr_th')
            vivo = th is not None and th.is_alive()
            if not vivo:
                self.__dict__['_doc_ocr_attivo'] = None     # un lettore morto non sta leggendo niente
            attivo = self.__dict__.get('_doc_ocr_attivo')
            for job in da_fare:
                if job[:2] != attivo and not any(j[:2] == job[:2] for j in coda):
                    coda.append(job)
            if coda and not vivo:
                t = threading.Thread(target=self._doc_ocr_lavora, daemon=True, name='documento-ocr')
                t.start()           # prima parte, poi si registra: se non riesce a partire non resta un lettore finto
                self.__dict__['_doc_ocr_th'] = t
        return len(da_fare)

    def _doc_ocr_lavora(self):
        while True:
            with self._doc_ocr_lock():
                coda = self.__dict__.get('_doc_ocr_coda') or []
                if not coda:
                    self.__dict__['_doc_ocr_attivo'] = None
                    self.__dict__['_doc_ocr_th'] = None
                    return
                job = coda.pop(0)
                self.__dict__['_doc_ocr_attivo'] = job[:2]
            riprova = False
            try:
                riprova = self._doc_ocr_pagina(*job)
            except Exception as ex:
                self.log('documento: lettura della pagina %d non riuscita: %s' % (job[1], type(ex).__name__))
            with self._doc_ocr_lock():
                self.__dict__['_doc_ocr_attivo'] = None
                if riprova:         # la pagina e' stata rifatta mentre la leggevo: si rilegge subito quella nuova
                    coda = self.__dict__.setdefault('_doc_ocr_coda', [])
                    if not any(j[:2] == job[:2] for j in coda):
                        coda.append(job)

    def _doc_ocr_pagina(self, d, n, tipo, p):
        """Legge la pagina `n` e scrive il suo t<NN>.txt. Ritorna True se la pagina va rimessa in coda subito (rifatta mentre
        la leggevo). Se il lettore si rompe non scrive niente e conta il guasto: ci pensa la richiesta dopo a riprovare."""
        pagina = self._doc_pagina_ora(d, n)
        if pagina is None:
            return False                # la pagina e' stata tolta o il documento annullato nel frattempo
        tipo, p = pagina                # quella di adesso: puo' essere stata rifatta dopo che il lavoro e' entrato in coda
        try:
            with open(p, 'rb') as fh:
                dati = fh.read()
        except OSError:
            return False
        resto = BUDGET_LETTURA - self._doc_ocr_tempo_usato(d)
        if resto <= 0 or self.__dict__.get('_doc_ocr_guasti', {}).get((d, n), 0) >= MAX_GUASTI:
            self._doc_ocr_finita(d, n)  # tempo o tentativi finiti: la pagina si chiude col testo vuoto
            return False
        inizio = time.monotonic()
        lettura = ocr.Lettura(inizio + resto)
        testo, rotto = '', False
        try:
            with lettura:
                testo, _metodo = ocr.estrai_testo('p.' + tipo, dati)
            # prima si maschera tutto, poi si taglia: un taglio a meta' di un IBAN lascerebbe in chiaro mezzo IBAN
            testo = ocr.maschera_testo((testo if isinstance(testo, str) else '')[:MAX_TESTO_GREZZO])[:MAX_TESTO_PAGINA]
        except Exception as ex:         # un lettore che si rompe non vale "niente testo": si riprova
            rotto = True
            self.log('documento: lettore in errore sulla pagina %d: %s' % (n, type(ex).__name__))
        speso = time.monotonic() - inizio
        guasto = rotto or (not testo.strip() and lettura.guasti > 0)
        with self._doc_lock():          # la stessa serratura di _doc_assembla: la pagina non cambia fra il controllo e la scrittura
            ora = self._doc_pagina_ora(d, n)
            if ora is None:
                return False
            try:
                with open(ora[1], 'rb') as fh:
                    attuale = fh.read()
            except OSError:
                return False            # tolta proprio adesso
            if ora != (tipo, p) or attuale != dati:
                return True             # rifatta mentre la leggevo: il testo della vecchia non serve, si rilegge la nuova
            usato = self.__dict__.setdefault('_doc_ocr_usato', {})
            usato[(d, n)] = usato.get((d, n), 0.0) + speso      # (il tempo speso su una pagina rifatta o tolta non conta)
            guasti = self.__dict__.setdefault('_doc_ocr_guasti', {})
            if guasto:
                guasti[(d, n)] = guasti.get((d, n), 0) + 1
                self._doc_ocr_chiudi(d, n)      # (se era l'ultimo tentativo concesso: testo vuoto e basta)
                return False
            guasti.pop((d, n), None)
            try:
                self._doc_scrivi_testo(d, n, testo)
            except OSError:
                pass                    # documento annullato o archiviato mentre leggevo
            return False

    # --- proposte
    def _doc_testo(self, pagine, d):
        """Testo (gia' mascherato) delle prime pagine gia' lette. Non legge nulla: se una pagina non e' ancora pronta salta.
        Tiene il risultato in testo.txt, che finisce nell'archivio insieme al documento."""
        pezzi = []
        for n, _tipo, _p in pagine[:MAX_PAGINE_LETTE]:
            try:
                with open(self._doc_file_testo(d, n), encoding='utf-8', errors='replace') as fh:
                    t = fh.read()
            except OSError:
                continue
            if t.strip():
                pezzi.append(t)
        testo = '\n'.join(pezzi)[:12000]
        percorso = os.path.join(d, 'testo.txt')
        try:
            if testo:
                with open(percorso, 'w', encoding='utf-8', errors='replace') as fh:
                    fh.write(testo)
            elif os.path.exists(percorso):
                os.remove(percorso)
        except OSError:
            pass
        return testo

    def _doc_cartelle(self, titolo, categoria):
        """Fino a 4 cartelle di MEGA proposte: parole in comune, scelte passate per questo tipo, tema."""
        st = self.struttura_mega_veloce()
        info = {'addr': '', 'mittente': categoria or '', 'oggetto': titolo or '', 'nomi': [titolo] if titolo else [],
                'tipo': '', 'fornitore': categoria or '', 'pratica': ''}
        cand = ms.proponi(info, st['cartelle'], self._mega_memoria(), st['istantanea'], self.setting('mega_allegati_base'))
        return [{'percorso': c['percorso'], 'nuova': c['nuova'],
                 'motivo': re.sub(r'mail di questo \w+', 'documenti dello stesso tipo', c['motivo'])} for c in cand], \
            not st['istantanea']

    def _api_documento_proponi(self, args):
        """Sola lettura: titolo, data e cartelle di MEGA suggeriti per il documento in preparazione."""
        d, err = self._doc_sessione(args)
        if err:
            return err
        pagine = self._doc_pagine(d)
        if not pagine:
            return self._err('Non ho ancora ricevuto nessuna pagina.')
        titolo = pulisci(args.get('titolo'), 80)
        categoria = categoria_valida(args.get('categoria'))
        oggi = self.now().date()
        testo, restano = '', 0
        try:
            restano = self._doc_ocr_accoda(d)       # riaccoda anche cio' che un riavvio avesse interrotto
            testo = self._doc_testo(pagine, d)
        except Exception as ex:  # leggere il testo e' un di piu': non deve mai impedire l'archiviazione
            self.log('documento: lettura del testo non riuscita: %s' % type(ex).__name__)
        s = suggerisci_da_testo(testo, oggi) if testo else {'titolo': '', 'data_doc': None, 'evento': None}
        cartelle, letta = self._doc_cartelle(titolo or s['titolo'], categoria)
        base = self._dir_dati()
        pres, conf = backup.rclone_pronto(base) if base else (False, False)
        st = ocr.stato()
        return self._ok({'pagine': len(pagine), 'tipo': 'pdf' if pagine[0][1] == 'pdf' else 'foto',
                         'letto': bool(testo), 'leggendo': restano > 0, 'lettore': self._doc_lettore(pagine[0][1], st),
                         'installazione': st.get('installazione', ''),
                         'titolo': s['titolo'], 'data_doc': s['data_doc'], 'evento': s['evento'],
                         'cartelle': cartelle, 'struttura_letta': letta, 'mega_pronto': bool(pres and conf),
                         'categorie': list(CATEGORIE)})

    # --- creazione
    def _api_documento_crea(self, args):
        """Con la conferma esplicita: PDF -> archivio del Raspberry -> (se scelta) copia su MEGA -> pratica e evento."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        d, err = self._doc_sessione(args)
        if err:
            return err
        pagine = self._doc_pagine(d)
        if not pagine:
            return self._err('Non ho nessuna pagina da archiviare.')
        titolo = pulisci(args.get('titolo'), 80)
        if not titolo:
            return self._err('Dai un titolo al documento.')
        oggi = self.now().date()
        data_doc = giorno(args.get('data_doc')) if args.get('data_doc') not in (None, '') else oggi
        if data_doc is None:
            return self._err('La data del documento non è valida.')
        if data_doc > oggi:
            return self._err('La data del documento è nel futuro: controllala.')
        ev, err_ev = valida_evento(args.get('evento'), oggi, titolo)
        if err_ev:
            return self._err(err_ev)
        base = self._dir_dati()
        cartella = None
        if args.get('cartella') not in (None, ''):
            cartella = ms.valida_percorso(args.get('cartella'))
            if not cartella:
                return self._err('Scegli una cartella di MEGA Docs.')
            pres, conf = backup.rclone_pronto(base)
            if not pres:
                return self._err('rclone non è installato sul Raspberry.')
            if not conf:
                return self._err('MEGA non è ancora configurato in rclone.')
        categoria = categoria_valida(args.get('categoria'))
        con_pratica = args.get('pratica') is True or (args.get('pratica') is None and ev is not None)
        adesso = self.now()
        try:
            if pagine[0][1] == 'pdf':
                with open(pagine[0][2], 'rb') as fh:
                    pdf = fh.read()
                n_pag = pdf_pagine(pdf)
            else:
                foto = []
                for _n, _t, p in pagine:
                    with open(p, 'rb') as fh:
                        foto.append(fh.read())
                pdf = pdf_da_jpeg(foto, titolo, adesso)
                n_pag = len(pagine)
        except ValueError as e:
            return self._err('Non riesco a creare il PDF (%s).' % e)
        arrivo = os.path.join(base, CARTELLA_DOC)
        os.makedirs(arrivo, exist_ok=True)
        nome = nome_documento(data_doc.isoformat(), titolo, set(os.listdir(arrivo)))
        locale = os.path.join(arrivo, nome)
        tmp = os.path.join(arrivo, '.%s.tmp' % uuid.uuid4().hex[:8])
        with open(tmp, 'wb') as fh:
            fh.write(pdf)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, locale)
        testo = ''
        try:    # dalle pagine che restano, non da un testo.txt che puo' essere di una pagina tolta o rifatta; mascherato e poi tagliato
            testo = ocr.maschera_testo(self._doc_testo(pagine, d))[:MAX_TESTO_ARCHIVIO]
        except Exception as ex:
            self.log('documento: testo non archiviato: %s' % type(ex).__name__)
        ev_db = dict(ev, creato=None, descrizione='Documento archiviato: %s' % nome) if ev else None
        ora_iso = adesso.isoformat(timespec='seconds')
        pid = None
        with self.db.transazione():
            did = self.db.q(
                'INSERT INTO documenti(titolo,categoria,data_doc,nome,pagine,bytes,sha,mega,mega_stato,evento,pratica_id,testo,creato) '
                'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (titolo, categoria, data_doc.isoformat(), nome, n_pag, len(pdf), hashlib.sha256(pdf).hexdigest(),
                 None, 'in_corso' if cartella else None, json.dumps(ev_db, ensure_ascii=False) if ev_db else None,
                 None, testo, ora_iso))
            if con_pratica:
                pid = self._doc_pratica(did, titolo, ev, ora_iso)
                self.db.q('UPDATE documenti SET pratica_id=? WHERE id=?', (pid, did))
        self.registra('documento_archiviato', '%s (%d %s)' % (titolo, n_pag, 'pagina' if n_pag == 1 else 'pagine'))
        shutil.rmtree(d, ignore_errors=True)
        if cartella:
            self._doc_avvia_mega(did, locale, cartella, nome, categoria)
        return self._ok({'id': did, 'nome': nome, 'pagine': n_pag, 'bytes': len(pdf), 'cartella': cartella,
                         'mega_stato': 'in_corso' if cartella else None, 'pratica': pid,
                         'evento': dict(ev, descrizione='Documento archiviato: %s' % nome) if ev else None})

    def _doc_pratica(self, did, titolo, ev, ora_iso):
        """Pratica aperta fino a quando la chiudi tu: il documento resta sotto gli occhi finche' serve."""
        key = 'doc:%d:%s' % (did, uuid.uuid4().hex[:8])
        if ev:
            quando = date.fromisoformat(ev['data'])
            azione = 'Appuntamento il %s%s' % (quando.strftime('%d/%m/%Y'), (' alle ' + ev['ora']) if ev['ora'] else '')
        else:
            azione = 'Documento da tenere d\'occhio'
        pid = self.pratiche.crea(titolo[:90], azione, key, 'manuale', ev['data'] if ev else None, None, 'media', 0,
                                 'da_fare', ora_iso, evento=2 if ev else 0)
        self.db.q('INSERT INTO messaggi VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                  (key, key, 'manuale', key, 'Documento fotografato', '', titolo, ora_iso, 'inviata', '',
                   json.dumps({'direzione': 'documento', 'documento': did}), pid))
        return pid

    def documento_evento_esito(self, did, ok):
        """Chiamata dall'app dopo aver provato a creare l'evento: se non e' riuscito la pratica puo' riproporlo."""
        r = self.db.one('SELECT evento, pratica_id FROM documenti WHERE id=?', (did,))
        if not r or not r['evento']:
            return
        try:
            ev = json.loads(r['evento'])
        except ValueError:
            return
        ev['creato'] = bool(ok)
        self.db.q('UPDATE documenti SET evento=? WHERE id=?', (json.dumps(ev, ensure_ascii=False), did))
        if not ok and r['pratica_id']:
            self.pratiche.segna_evento(r['pratica_id'], 0)
            self.registra('documento_evento', 'Evento non creato in calendario (%s)' % (ev.get('titolo') or '')[:60], 'errore')
        elif ok:
            self.registra('documento_evento', 'Evento in calendario: %s il %s' % ((ev.get('titolo') or '')[:60], ev.get('data')))

    # --- copia su MEGA
    def _doc_avvia_mega(self, did, locale, cartella, nome, categoria):
        t = threading.Thread(target=self._doc_mega_task, args=(did, locale, cartella, nome, categoria), daemon=True)
        self.__dict__.setdefault('_doc_thr', {})[did] = t
        t.start()

    def _doc_mega_task(self, did, locale, cartella, nome, categoria):
        base = self._dir_dati()
        try:
            nome_r = extra.nome_libero(nome, backup.elenca_remoto(base, cartella))
            backup.copia_file(base, locale, cartella + '/' + nome_r)
            if nome_r not in backup.elenca_remoto(base, cartella):
                raise RuntimeError('il file non risulta su MEGA dopo il caricamento')
            if categoria:
                try:
                    mem = ms.ricorda(self._mega_memoria(), ms.chiavi_memoria('', categoria), cartella)
                    self.db.kv_set('mega_scelte', json.dumps(mem, ensure_ascii=False))
                except Exception as ex:
                    self.log('memoria cartella documento: %s' % type(ex).__name__)
            self.registra('documento_mega', 'Documento su MEGA: %s' % (cartella + '/' + nome_r)[:120])
            # lo stato si scrive per ultimo: chi lo controlla trova gia' tutto il resto fatto
            self.db.q("UPDATE documenti SET mega=?, mega_stato='fatto', mega_errore=NULL WHERE id=?",
                      (cartella + '/' + nome_r, did))
        except Exception as ex:
            self.log('documento su MEGA non riuscito: %s' % str(ex)[:100])
            self.registra('documento_mega', 'Copia su MEGA non riuscita (%s)' % nome[:60], 'errore')
            self.db.q("UPDATE documenti SET mega_stato='errore', mega_errore=? WHERE id=?", (str(ex)[:100], did))

    def _api_documento_carica_mega(self, args):
        """Copia su MEGA un documento gia' archiviato (per riprovare dopo un errore o per chi lo aveva tenuto solo qui)."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        try:
            did = int(args.get('id'))
        except (TypeError, ValueError):
            return self._err('Documento non valido.')
        r = self.db.one('SELECT * FROM documenti WHERE id=?', (did,))
        if not r:
            return self._err('Non trovo il documento.')
        cartella = ms.valida_percorso(args.get('cartella'))
        if not cartella:
            return self._err('Scegli una cartella di MEGA Docs.')
        base = self._dir_dati()
        pres, conf = backup.rclone_pronto(base) if base else (False, False)
        if not pres:
            return self._err('rclone non è installato sul Raspberry.')
        if not conf:
            return self._err('MEGA non è ancora configurato in rclone.')
        locale = os.path.join(base, CARTELLA_DOC, r['nome'])
        if not os.path.isfile(locale):
            return self._err('Il file non è più sul Raspberry.')
        if self._doc_stato_mega(r) == 'in_corso':
            return self._err('Sto già caricando questo documento su MEGA.')
        self.db.q("UPDATE documenti SET mega_stato='in_corso', mega_errore=NULL WHERE id=?", (did,))
        self._doc_avvia_mega(did, locale, cartella, r['nome'], r['categoria'] or '')
        return self._ok({'msg': 'Caricamento avviato.', 'cartella': cartella})

    def _doc_stato_mega(self, r):
        """Stato della copia su MEGA; un 'in_corso' senza thread vivo (riavvio) diventa 'errore'."""
        if r['mega_stato'] != 'in_corso':
            return r['mega_stato']
        t = self.__dict__.get('_doc_thr', {}).get(r['id'])
        if t is not None and t.is_alive():
            return 'in_corso'
        try:
            recente = self.now() - datetime.fromisoformat(r['creato']) < timedelta(seconds=15)
        except (TypeError, ValueError):
            recente = False
        if recente:  # appena creato: il thread potrebbe non essere ancora registrato
            return 'in_corso'
        self.db.q("UPDATE documenti SET mega_stato='errore', mega_errore=? WHERE id=?", ('interrotta da un riavvio', r['id']))
        r['mega_stato'], r['mega_errore'] = 'errore', 'interrotta da un riavvio'
        return 'errore'

    # --- elenco e stato
    def _doc_scheda(self, r):
        r = dict(r)
        try:
            ev = json.loads(r['evento']) if r.get('evento') else None
        except ValueError:
            ev = None
        scheda = {'id': r['id'], 'titolo': r['titolo'], 'categoria': r['categoria'] or '', 'data_doc': r['data_doc'],
                  'nome': r['nome'], 'pagine': r['pagine'], 'bytes': r['bytes'], 'mega': r['mega'],
                  'mega_stato': self._doc_stato_mega(r), 'mega_errore': r.get('mega_errore'),
                  'evento': ev, 'pratica_id': r['pratica_id'], 'creato': r['creato']}
        fonti = []
        if r.get('pratica_id'):  # il mittente della mail della pratica e' la fonte piu' affidabile
            pr = self.pratiche.get(r['pratica_id'])
            m = self.db.one('SELECT mittente, mittente_addr FROM messaggi WHERE key=?', (pr['msg_key'],)) if pr else None
            if m:
                fonti.append(m)
        fonti.append(r['titolo'])
        return self._con_fornitore(scheda, *fonti)  # opzionale: 'fornitore' dall'anagrafica, solo se noto

    def _api_documento_stato(self, args):
        try:
            did = int(args.get('id'))
        except (TypeError, ValueError):
            return self._err('Documento non valido.')
        r = self.db.one('SELECT * FROM documenti WHERE id=?', (did,))
        if not r:
            return self._err('Non trovo il documento.')
        return self._ok(self._doc_scheda(r))

    def _api_documento_elimina(self, args):
        """Toglie un documento dall'archivio del Raspberry (il PDF e la riga). Con la tua conferma.
        Non tocca mai la copia su MEGA, la cosa da seguire e l'evento in calendario: le chiudi o le togli tu."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        try:
            did = int(args.get('id'))
        except (TypeError, ValueError):
            return self._err('Documento non valido.')
        r = self.db.one('SELECT * FROM documenti WHERE id=?', (did,))
        if not r:
            return self._err('Non trovo il documento.')
        if self._doc_stato_mega(r) == 'in_corso':
            return self._err('Sto copiando il documento su MEGA: aspetta che finisca e riprova.')
        base = self._dir_dati()
        tolto = False
        if base:
            cartella = os.path.realpath(os.path.join(base, CARTELLA_DOC))
            percorso = os.path.realpath(os.path.join(cartella, os.path.basename(r['nome'] or '')))
            if os.path.dirname(percorso) == cartella and os.path.isfile(percorso):
                try:
                    os.remove(percorso)
                    tolto = True
                except OSError as e:
                    return self._err('Non riesco a togliere il file (%s).' % e.__class__.__name__)
        self.db.q('DELETE FROM documenti WHERE id=?', (did,))
        self.registra('documento_eliminato', (r['titolo'] or 'documento')[:80])
        return self._ok({'id': did, 'file_tolto': tolto, 'mega': r['mega']})

    def _api_documenti_elenco(self, args):
        try:
            limite = max(1, min(int(args.get('limite', 20)), 100))
        except (TypeError, ValueError):
            return self._err('Limite non valido.')
        q = pulisci(args.get('q'), 60)
        sql, par = 'SELECT * FROM documenti', []
        if q:
            sql += ' WHERE titolo LIKE ? OR nome LIKE ? OR testo LIKE ?'
            par = ['%' + q + '%'] * 3
        righe = self.db.all(sql + ' ORDER BY id DESC LIMIT ?', tuple(par + [limite]))
        return self._ok({'documenti': [self._doc_scheda(r) for r in righe],
                         'totale': (self.db.one('SELECT COUNT(*) n FROM documenti') or {'n': 0})['n']})
