"""Esportazione dei risultati di Lio in PDF, XLSX, DOCX e Markdown. Solo libreria standard, nessuna rete.

Il testo di partenza e' Markdown semplice (titoli #, elenchi, tabelle `| a | b |`, grassetto). Si trasforma in "blocchi"
e da li' si scrive il formato scelto. Niente reportlab/openpyxl/python-docx: i file si costruiscono a mano (PDF testuale,
XLSX e DOCX come zip di XML), cosi' funzionano anche sull'immagine minima dell'add-on.

Regole ferme:
- Le celle dell'XLSX sono SEMPRE testo o numero: un testo che comincia con = + - @ non diventa mai una formula
  (si scrive come stringa). Le uniche formule sono i totali SUM scritti da Lio.
- Nessun link attivo e nessun contenuto che si esegue: solo testo e tabelle.
- Limiti di dimensione: il testo e' tagliato a MAX_CARATTERI, le tabelle a MAX_RIGHE / MAX_COLONNE.
"""
import io
import re
import zipfile
from xml.sax.saxutils import escape

MAX_CARATTERI = 200000
MAX_RIGHE = 2000
MAX_COLONNE = 20
FORMATI = {
    'md': {'ext': '.md', 'mime': 'text/markdown', 'nome': 'Markdown'},
    'pdf': {'ext': '.pdf', 'mime': 'application/pdf', 'nome': 'PDF'},
    'xlsx': {'ext': '.xlsx', 'mime': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'nome': 'Excel (XLSX)'},
    'docx': {'ext': '.docx', 'mime': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'nome': 'Word (DOCX)'},
}
_CTRL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]')


# ----------------------------------------------------------------------------- testo -> blocchi
def _pulisci(s):
    s = _CTRL.sub('', str(s or ''))
    s = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'\1 (\2)', s)       # [testo](url) -> testo (url), mai link attivo
    s = re.sub(r'(\*\*|__)(.+?)\1', r'\2', s)
    s = re.sub(r'(?<!\w)[*_](.+?)[*_](?!\w)', r'\1', s)
    s = s.replace('`', '')
    return ' '.join(s.split())


def _riga_tabella(r):
    r = r.strip()
    if not (r.startswith('|') and r.endswith('|') and r.count('|') >= 2):
        return None
    return [_pulisci(c) for c in r.strip('|').split('|')][:MAX_COLONNE]


def _e_separatore(celle):
    return bool(celle) and all(re.fullmatch(r':?-{2,}:?', c.replace(' ', '')) for c in celle)


def md_a_blocchi(testo):
    """[{'t':'h','livello':1..3,'testo'} | {'t':'p','testo'} | {'t':'li','testo','num'} | {'t':'tab','righe':[[...]]}]."""
    testo = str(testo or '')[:MAX_CARATTERI]
    righe = testo.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    out, par, i = [], [], 0

    def chiudi():
        if par:
            out.append({'t': 'p', 'testo': _pulisci(' '.join(par))})
            par.clear()

    while i < len(righe):
        r = righe[i]
        s = r.strip()
        if not s:
            chiudi()
            i += 1
            continue
        m = re.match(r'^(#{1,6})\s+(.*)$', s)
        if m:
            chiudi()
            out.append({'t': 'h', 'livello': min(len(m.group(1)), 3), 'testo': _pulisci(m.group(2))})
            i += 1
            continue
        cel = _riga_tabella(s)
        if cel is not None:
            chiudi()
            tab = []
            while i < len(righe):
                c = _riga_tabella(righe[i])
                if c is None:
                    break
                if not _e_separatore(c):
                    tab.append(c)
                i += 1
            if tab:
                larg = max(len(x) for x in tab)
                out.append({'t': 'tab', 'righe': [x + [''] * (larg - len(x)) for x in tab[:MAX_RIGHE]]})
            continue
        m = re.match(r'^([-*+•]|\d{1,3}[.)])\s+(.*)$', s)
        if m:
            chiudi()
            out.append({'t': 'li', 'testo': _pulisci(m.group(2)), 'num': m.group(1) if m.group(1)[0].isdigit() else ''})
            i += 1
            continue
        par.append(s)
        i += 1
    chiudi()
    return [b for b in out if b.get('testo') or b.get('righe')]


def a_markdown(titolo, blocchi):
    r = ['# %s' % _pulisci(titolo), '']
    for b in blocchi:
        if b['t'] == 'h':
            r += ['#' * (b['livello'] + 1) + ' ' + b['testo'], '']
        elif b['t'] == 'p':
            r += [b['testo'], '']
        elif b['t'] == 'li':
            r.append('%s %s' % (b['num'] or '-', b['testo']))
        elif b['t'] == 'tab':
            t = b['righe']
            r.append('| ' + ' | '.join(t[0]) + ' |')
            r.append('|' + '---|' * len(t[0]))
            r += ['| ' + ' | '.join(x) + ' |' for x in t[1:]]
            r.append('')
    return ('\n'.join(r).rstrip() + '\n').encode('utf-8')


# ----------------------------------------------------------------------------- numeri (formato italiano)
_NUM = re.compile(r'^[-+]?\s*(?:€\s*)?\d{1,3}(?:\.\d{3})*(?:,\d+)?\s*(?:€|%|eur|euro)?$|^[-+]?\s*(?:€\s*)?\d+(?:[.,]\d+)?\s*(?:€|%|eur|euro)?$', re.I)


def numero(cella):
    """Valore float se la cella e' un numero (anche '1.234,56 €', '12%'), altrimenti None. '12%' vale 12, non 0,12."""
    s = str(cella or '').strip()
    if not s or not _NUM.match(s):
        return None
    t = re.sub(r'(€|%|eur|euro)', '', s, flags=re.I).replace(' ', '')
    if ',' in t:
        t = t.replace('.', '').replace(',', '.')
    elif t.count('.') > 1 or re.fullmatch(r'[-+]?\d{1,3}\.\d{3}', t):
        t = t.replace('.', '')
    try:
        v = float(t)
    except ValueError:
        return None
    return v if abs(v) < 1e15 else None


# ----------------------------------------------------------------------------- PDF
_LARG = {  # larghezze Helvetica (per mille di em) per i caratteri comuni; il resto vale 556
    ' ': 278, '!': 278, '"': 355, '#': 556, '$': 556, '%': 889, '&': 667, "'": 191, '(': 333, ')': 333, '*': 389, '+': 584,
    ',': 278, '-': 333, '.': 278, '/': 278, ':': 278, ';': 278, '<': 584, '=': 584, '>': 584, '?': 556, '@': 1015,
    'A': 667, 'B': 667, 'C': 722, 'D': 722, 'E': 667, 'F': 611, 'G': 778, 'H': 722, 'I': 278, 'J': 500, 'K': 667, 'L': 556,
    'M': 833, 'N': 722, 'O': 778, 'P': 667, 'Q': 778, 'R': 722, 'S': 667, 'T': 611, 'U': 722, 'V': 667, 'W': 944, 'X': 667,
    'Y': 667, 'Z': 611, '[': 278, ']': 278, '_': 556, 'a': 556, 'b': 556, 'c': 500, 'd': 556, 'e': 556, 'f': 278, 'g': 556,
    'h': 556, 'i': 222, 'j': 222, 'k': 500, 'l': 222, 'm': 833, 'n': 556, 'o': 556, 'p': 556, 'q': 556, 'r': 333, 's': 500,
    't': 278, 'u': 556, 'v': 500, 'w': 722, 'x': 500, 'y': 500, 'z': 500, '|': 260, '€': 556,
}
_PAG_L, _PAG_A, _MARG = 595, 842, 56


def _lw(testo, corpo, grassetto=False):
    f = 1.06 if grassetto else 1.0
    return sum(_LARG.get(c, 556) for c in testo) * corpo / 1000.0 * f


def _a_latin(s):
    """Testo in cp1252 (WinAnsi, come il font standard); cio' che non c'e' diventa '?'. Mai errori."""
    return _CTRL.sub('', str(s)).replace('\u2019', "'").replace('\u2018', "'").replace('\u201c', '"').replace('\u201d', '"') \
        .replace('\u2013', '-').replace('\u2014', '-').replace('\u2026', '...').encode('cp1252', 'replace')


def _pdf_str(b):
    return b.replace(b'\\', b'\\\\').replace(b'(', b'\\(').replace(b')', b'\\)')


def _spezza(testo, larghezza, corpo, grassetto=False):
    righe = []
    for par in str(testo).split('\n'):
        cur = ''
        for parola in par.split(' '):
            prova = (cur + ' ' + parola).strip() if cur else parola
            if _lw(prova, corpo, grassetto) <= larghezza or not cur:
                cur = prova
                while _lw(cur, corpo, grassetto) > larghezza and len(cur) > 1:      # parola piu' lunga della riga
                    k = len(cur)
                    while k > 1 and _lw(cur[:k], corpo, grassetto) > larghezza:
                        k -= 1
                    righe.append(cur[:k])
                    cur = cur[k:]
            else:
                righe.append(cur)
                cur = parola
        righe.append(cur)
    return righe or ['']


def a_pdf(titolo, blocchi):
    """PDF A4 con font standard (Helvetica/Bold). Testo, titoli, elenchi e tabelle con righe a capo; piu' pagine."""
    pagine, cmd = [], []
    stato = {'y': _PAG_A - _MARG}

    def nuova():
        if cmd:
            pagine.append(list(cmd))
            cmd.clear()
        stato['y'] = _PAG_A - _MARG

    def testo(x, y, s, corpo, grassetto=False):
        cmd.append(b'BT /%s %s Tf %.1f %.1f Td (%s) Tj ET' % (b'F2' if grassetto else b'F1', ('%g' % corpo).encode(), x, y,
                                                               _pdf_str(_a_latin(s))))

    def riga(s, corpo, x=_MARG, grassetto=False, interlinea=1.35, larg=None):
        larg = larg or (_PAG_L - 2 * _MARG - (x - _MARG))
        for r in _spezza(s, larg, corpo, grassetto):
            if stato['y'] - corpo < _MARG:
                nuova()
            stato['y'] -= corpo * interlinea
            testo(x, stato['y'], r, corpo, grassetto)

    riga(titolo, 20, grassetto=True)
    stato['y'] -= 8
    for b in blocchi:
        if b['t'] == 'h':
            stato['y'] -= 6
            riga(b['testo'], {1: 16, 2: 13, 3: 11.5}[b['livello']], grassetto=True)
            stato['y'] -= 2
        elif b['t'] == 'p':
            riga(b['testo'], 10.5)
            stato['y'] -= 5
        elif b['t'] == 'li':
            marca = b['num'] or '-'
            if stato['y'] - 10.5 < _MARG:
                nuova()
            testo(_MARG + 4, stato['y'] - 10.5 * 1.35, marca, 10.5)
            riga(b['testo'], 10.5, x=_MARG + 22)
            stato['y'] -= 2
        elif b['t'] == 'tab':
            t = b['righe']
            n = len(t[0])
            larg = (_PAG_L - 2 * _MARG) / float(n)
            stato['y'] -= 4
            for k, rg in enumerate(t):
                celle = [_spezza(c, larg - 8, 9.5, k == 0) for c in rg]
                alt = max(len(c) for c in celle) * 9.5 * 1.3 + 4
                if stato['y'] - alt < _MARG:
                    nuova()
                y0 = stato['y']
                for j, cl in enumerate(celle):
                    for q, r in enumerate(cl):
                        testo(_MARG + j * larg + 3, y0 - 9.5 * 1.3 * (q + 1), r, 9.5, k == 0)
                stato['y'] = y0 - alt
                cmd.append(b'0.8 G %.1f %.1f m %.1f %.1f l S' % (_MARG, stato['y'], _PAG_L - _MARG, stato['y']))
            stato['y'] -= 8
    nuova()
    if not pagine:
        pagine.append([])
    # oggetti: 1 catalogo, 2 pagine, 3 F1, 4 F2, 5 info, poi per ogni pagina (pagina, contenuto)
    ogg = {}
    figli = []
    for i, c in enumerate(pagine):
        n_pag, n_con = 6 + 2 * i, 7 + 2 * i
        figli.append(n_pag)
        flusso = b'\n'.join(c)
        ogg[n_pag] = (b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> '
                      b'/Contents %d 0 R >>' % (_PAG_L, _PAG_A, n_con))
        ogg[n_con] = b'<< /Length %d >>\nstream\n' % len(flusso) + flusso + b'\nendstream'
    ogg[1] = b'<< /Type /Catalog /Pages 2 0 R >>'
    ogg[2] = b'<< /Type /Pages /Kids [%s] /Count %d >>' % (b' '.join(b'%d 0 R' % n for n in figli), len(figli))
    ogg[3] = b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>'
    ogg[4] = b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>'
    tit = _CTRL.sub('', str(titolo))[:120]
    ogg[5] = b'<< /Title <FEFF%s> /Producer (Lio) >>' % tit.encode('utf-16-be').hex().upper().encode()
    buf = io.BytesIO()
    buf.write(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
    pos = {}
    for n in sorted(ogg):
        pos[n] = buf.tell()
        buf.write(b'%d 0 obj\n' % n + ogg[n] + b'\nendobj\n')
    xref = buf.tell()
    tot = max(ogg) + 1
    buf.write(b'xref\n0 %d\n0000000000 65535 f \n' % tot)
    for n in range(1, tot):
        buf.write(b'%010d 00000 n \n' % pos[n])
    buf.write(b'trailer\n<< /Size %d /Root 1 0 R /Info 5 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (tot, xref))
    return buf.getvalue()


# ----------------------------------------------------------------------------- XLSX
def _col(n):
    s = ''
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _nome_foglio(s, usati):
    n = re.sub(r'[\[\]\*\?/\\:]', ' ', _CTRL.sub('', str(s))).strip()[:28] or 'Foglio'
    base, k = n, 2
    while n.lower() in usati:
        n = '%s %d' % (base[:25], k)
        k += 1
    usati.add(n.lower())
    return n


def _xs(s):
    return escape(_CTRL.sub('', str(s)))


def _foglio_xml(righe, totali=True):
    """righe: lista di liste di testo. La prima riga e' l'intestazione (grassetto). Totali SUM per le colonne tutte numeriche."""
    n = max(len(r) for r in righe) if righe else 1
    dati = righe[1:]
    num = [bool(dati) and all(numero(r[j] if j < len(r) else '') is not None for r in dati) for j in range(n)]
    celle_rig = []
    for i, r in enumerate(righe):
        cs = []
        for j in range(n):
            v = r[j] if j < len(r) else ''
            rif = '%s%d' % (_col(j), i + 1)
            if i == 0:
                cs.append('<c r="%s" s="1" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (rif, _xs(v)))
            elif num[j]:
                cs.append('<c r="%s" s="2"><v>%s</v></c>' % (rif, repr(numero(v))))
            elif v != '':
                cs.append('<c r="%s" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (rif, _xs(v)))
        celle_rig.append('<row r="%d">%s</row>' % (i + 1, ''.join(cs)))
    if totali and len(dati) >= 2 and any(num):
        i = len(righe)
        cs = ['<c r="A%d" s="1" t="inlineStr"><is><t>Totale</t></is></c>' % (i + 1)]
        for j in range(1, n):
            if num[j]:
                tot = sum(numero(r[j]) for r in dati)
                cs.append('<c r="%s%d" s="3"><f>SUM(%s2:%s%d)</f><v>%s</v></c>' % (_col(j), i + 1, _col(j), _col(j), i, repr(tot)))
        celle_rig.append('<row r="%d">%s</row>' % (i + 1, ''.join(cs)))
    larg = ''.join('<col min="%d" max="%d" width="%d" customWidth="1"/>' % (j + 1, j + 1, 22 if j == 0 else 16) for j in range(n))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
            '<cols>%s</cols><sheetData>%s</sheetData></worksheet>' % (larg, ''.join(celle_rig)))


def a_xlsx(titolo, blocchi):
    """Un foglio per ogni tabella (con totali SUM sulle colonne numeriche); il testo libero sta nel foglio 'Testo'."""
    fogli, usati = [], set()
    ultimo_titolo = ''
    for b in blocchi:
        if b['t'] == 'h':
            ultimo_titolo = b['testo']
        elif b['t'] == 'tab':
            fogli.append((_nome_foglio(ultimo_titolo or 'Tabella', usati), b['righe']))
    testo_righe = [[_pulisci(titolo)]]
    for b in blocchi:
        if b['t'] in ('h', 'p', 'li'):
            testo_righe.append([('%s ' % (b.get('num') or '-') if b['t'] == 'li' else '') + b['testo']])
    if not fogli or len(testo_righe) > 1:
        fogli.append((_nome_foglio('Testo', usati), [['Testo']] + testo_righe[0:1] + testo_righe[1:]))
    zi = io.BytesIO()
    with zipfile.ZipFile(zi, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + ''.join('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % (i + 1)
                             for i in range(len(fogli))) + '</Types>')
        z.writestr('_rels/.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr('xl/workbook.xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + ''.join('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (_xs(n), i + 1, i + 1) for i, (n, _r) in enumerate(fogli))
                   + '</sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + ''.join('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%d.xml"/>' % (i + 1, i + 1)
                             for i in range(len(fogli)))
                   + '<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>' % (len(fogli) + 1))
        z.writestr('xl/styles.xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<numFmts count="1"><numFmt numFmtId="164" formatCode="#,##0.00"/></numFmts>'
                   '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
                   '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
                   '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
                   '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
                   '<cellXfs count="4"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
                   '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
                   '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
                   '<xf numFmtId="164" fontId="1" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyFont="1"/></cellXfs></styleSheet>')
        for i, (_n, righe) in enumerate(fogli):
            z.writestr('xl/worksheets/sheet%d.xml' % (i + 1), _foglio_xml(righe, totali=_n != 'Testo'))
    return zi.getvalue()


# ----------------------------------------------------------------------------- DOCX
def _par(testo, grassetto=False, corpo=None, rientro=0, spazio_dopo=120):
    rpr = ('<w:rPr>%s%s</w:rPr>' % ('<w:b/>' if grassetto else '', '<w:sz w:val="%d"/>' % (corpo * 2) if corpo else '')) if (grassetto or corpo) else ''
    ppr = '<w:pPr><w:spacing w:after="%d"/>%s</w:pPr>' % (spazio_dopo, '<w:ind w:left="%d"/>' % rientro if rientro else '')
    return '<w:p>%s<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r></w:p>' % (ppr, rpr, _xs(testo))


def a_docx(titolo, blocchi):
    corpo = [_par(_pulisci(titolo), True, 20, spazio_dopo=200)]
    for b in blocchi:
        if b['t'] == 'h':
            corpo.append(_par(b['testo'], True, {1: 16, 2: 14, 3: 12}[b['livello']], spazio_dopo=100))
        elif b['t'] == 'p':
            corpo.append(_par(b['testo']))
        elif b['t'] == 'li':
            corpo.append(_par('%s %s' % (b['num'] or '\u2022', b['testo']), rientro=360, spazio_dopo=60))
        elif b['t'] == 'tab':
            n = len(b['righe'][0])
            w = int(9000 / n)
            righe = []
            for k, r in enumerate(b['righe']):
                righe.append('<w:tr>%s</w:tr>' % ''.join(
                    '<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/></w:tcPr>%s</w:tc>' % (w, _par(c, k == 0, 10, spazio_dopo=20)) for c in r))
            corpo.append('<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/><w:tblBorders>'
                         + ''.join('<w:%s w:val="single" w:sz="4" w:space="0" w:color="999999"/>' % x for x in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'))
                         + '</w:tblBorders></w:tblPr><w:tblGrid>%s</w:tblGrid>%s</w:tbl>' % (''.join('<w:gridCol w:w="%d"/>' % w for _ in range(n)), ''.join(righe)))
            corpo.append(_par('', spazio_dopo=60))
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>%s'
           '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="709" w:footer="709" w:gutter="0"/></w:sectPr>'
           '</w:body></w:document>' % ''.join(corpo))
    zi = io.BytesIO()
    with zipfile.ZipFile(zi, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                   '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>')
        z.writestr('_rels/.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr('word/_rels/document.xml.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
        z.writestr('word/styles.xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<w:styles xmlns="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
                   'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:docDefaults><w:rPrDefault><w:rPr>'
                   '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/><w:sz w:val="22"/></w:rPr></w:rPrDefault></w:docDefaults>'
                   '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style></w:styles>')
        z.writestr('word/document.xml', doc)
    return zi.getvalue()


# ----------------------------------------------------------------------------- ingresso
def crea(formato, titolo, testo):
    """(byte, estensione, mime) del documento. Solleva ValueError per formato non valido o testo vuoto."""
    if formato not in FORMATI:
        raise ValueError('Formato non supportato.')
    blocchi = md_a_blocchi(testo)
    if not blocchi:
        raise ValueError('Non c\'è niente da esportare.')
    if blocchi[0]['t'] == 'h' and blocchi[0]['testo'].strip().lower() == _pulisci(titolo).lower() and len(blocchi) > 1:
        blocchi = blocchi[1:]            # il titolo del documento c'e' gia': non lo ripeto come primo titolo
    f = {'md': a_markdown, 'pdf': a_pdf, 'xlsx': a_xlsx, 'docx': a_docx}[formato]
    return f(titolo, blocchi), FORMATI[formato]['ext'], FORMATI[formato]['mime']


def nome_file(titolo, ext, suffisso=''):
    base = re.sub(r'[^a-z0-9]+', '-', str(titolo or '').lower().replace('à', 'a').replace('è', 'e').replace('é', 'e')
                  .replace('ì', 'i').replace('ò', 'o').replace('ù', 'u')).strip('-')[:40] or 'documento'
    return base + (('-' + suffisso) if suffisso else '') + ext
