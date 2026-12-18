"""Archivio in rete (SMB): una cartella condivisa sul Raspberry (add-on Samba) che Lio LEGGE come archivio.

Solo lettura: Lio non crea, modifica o cancella niente nella cartella (l'unica scrittura e' la copia delle copie di sicurezza,
spenta di default, in una sottocartella sua e mai sopra un file esistente). Qui sta la logica pura e testabile: validazione
del percorso, indice leggero (nome, percorso relativo, tipo, dimensione, data), ricerca nei nomi, elenco, spazio.
Nessun segreto passa di qui: le credenziali di Samba non servono, Lio vede solo la cartella gia' montata."""
import json
import os
import re
import shutil
import threading
import time
import unicodedata

# radici consentite: la cartella scelta deve stare sotto una di queste (dopo aver risolto i collegamenti simbolici)
RADICE_SHARE, RADICE_MEDIA, RADICE_CONFIG = '/share', '/media', '/config'
RADICI = (RADICE_SHARE, RADICE_MEDIA, RADICE_CONFIG)
# sotto /config si accettano solo queste sottocartelle (il resto di /config e' la configurazione di Home Assistant)
CONFIG_APPROVATE = ('archivio', 'archivio_smb', 'smb', 'nas', 'share', 'documenti_rete')
# nomi cercati per l'autorilevamento sotto /share (in ordine di preferenza)
NOMI_AUTO = ('archivio', 'archivio_smb', 'smb', 'nas', 'documenti', 'samba')

SOTTOCARTELLA_COPIE = 'Lio_copie'
MAX_PROFONDITA = 6
MAX_FILE = 20000
MAX_SECONDI = 25.0
MAX_ELENCO = 200
MAX_RISULTATI = 50
MAX_LETTURA = 8 * 1024 * 1024        # oltre, il file non si legge (testo/OCR)
MAX_TESTO = 3000                     # caratteri restituiti al pannello
SOGLIA_SPAZIO_PERC = 10
SOGLIA_ORE_GIU = 1
TIMEOUT_ACCESSO = 5.0                # una condivisione bloccata non deve bloccare Lio

# cartelle e file di sistema o nascosti: mai indicizzati
IGNORA_NOMI = frozenset(n.lower() for n in (
    '@eaDir', '#recycle', 'lost+found', 'System Volume Information', '$RECYCLE.BIN', '.Trash', '.Trashes', '__MACOSX',
    'Thumbs.db', 'desktop.ini', 'Network Trash Folder', 'Temporary Items', '.fseventsd', '.Spotlight-V100', '.TemporaryItems'))

CATEGORIE = {
    'documento': ('pdf', 'doc', 'docx', 'odt', 'rtf', 'txt', 'md', 'xls', 'xlsx', 'ods', 'csv', 'ppt', 'pptx', 'odp', 'pages', 'numbers', 'key', 'epub'),
    'immagine': ('jpg', 'jpeg', 'png', 'gif', 'heic', 'heif', 'tif', 'tiff', 'bmp', 'webp', 'raw', 'dng'),
    'video': ('mp4', 'mov', 'mkv', 'avi', 'm4v', 'wmv', 'webm'),
    'audio': ('mp3', 'm4a', 'flac', 'wav', 'aac', 'ogg', 'opus'),
    'archivio': ('zip', 'rar', '7z', 'tar', 'gz', 'tgz', 'bz2'),
}
_PER_ESTENSIONE = {e: c for c, es in CATEGORIE.items() for e in es}
ESTENSIONI_TESTO = ('.txt', '.md', '.csv')
ESTENSIONI_OCR = ('.pdf', '.jpg', '.jpeg', '.png', '.tif', '.tiff', '.bmp', '.webp')


class ErroreArchivio(Exception):
    """Errore da mostrare a chi usa Lio (messaggio breve, senza percorsi interni)."""


def categoria(nome):
    e = os.path.splitext(str(nome))[1].lower().lstrip('.')
    return _PER_ESTENSIONE.get(e, 'altro')


def da_ignorare(nome):
    n = str(nome)
    return n.startswith('.') or n.lower() in IGNORA_NOMI or n.endswith('~')


def _normalizza(t):
    t = unicodedata.normalize('NFKD', str(t or '').lower())
    return ''.join(c for c in t if not unicodedata.combining(c))


def con_timeout(fn, secondi=TIMEOUT_ACCESSO, predefinito=None):
    """Esegue fn in un thread e aspetta al massimo `secondi`: una condivisione di rete bloccata non deve fermare Lio.
    Ritorna (esito, valore): esito False se e' scaduto il tempo o fn ha fallito; un ErroreArchivio di fn passa al chiamante."""
    ris = {}

    def corsa():
        try:
            ris['v'] = fn()
        except Exception as e:     # noqa: BLE001
            ris['e'] = e
    t = threading.Thread(target=corsa, daemon=True)
    t.start()
    t.join(secondi)
    if 'e' in ris and isinstance(ris['e'], ErroreArchivio):
        raise ris['e']
    if t.is_alive() or 'e' in ris:
        return False, predefinito
    return True, ris.get('v')


# ----- percorso ------------------------------------------------------------------------------------------------
def _dentro(figlio, padre):
    figlio, padre = os.path.normpath(figlio), os.path.normpath(padre)
    return figlio == padre or figlio.startswith(padre.rstrip(os.sep) + os.sep)


def valida_percorso(percorso, radici=RADICI, config_approvate=CONFIG_APPROVATE, config_radice=RADICE_CONFIG):
    """Percorso assoluto, senza '..', che dopo la risoluzione dei collegamenti sta sotto /share, /media o /config/<approvata>,
    esiste, e' una cartella e si puo' leggere. Ritorna il percorso reale; ErroreArchivio se non va."""
    p = str(percorso or '').strip()
    if not p or '\x00' in p or len(p) > 300:
        raise ErroreArchivio('Percorso non valido.')
    if not p.startswith('/') or '..' in p.split('/'):
        raise ErroreArchivio('Scrivi un percorso completo che parta da /share o /media, senza "..".')
    reale = os.path.realpath(p)
    ok = False
    for r in radici:
        rr = os.path.realpath(r)
        if r == config_radice:
            ok = any(_dentro(reale, os.path.join(rr, s)) for s in config_approvate)
        else:
            ok = _dentro(reale, rr)
        if ok:
            break
    if not ok:
        raise ErroreArchivio('Posso usare solo cartelle sotto /share o /media (o archivi approvati in /config).')
    if not os.path.isdir(reale):
        raise ErroreArchivio('La cartella non esiste o non e\' raggiungibile.')
    if not os.access(reale, os.R_OK | os.X_OK):
        raise ErroreArchivio('Non ho il permesso di leggere questa cartella.')
    return reale


def autorileva(radici=RADICI):
    """Cartella dell'archivio se ce n'e' una evidente, altrimenti None. Non scrive niente.
    Prima /share/<nome noto>, poi la prima sottocartella visibile di /media (punto di mount), poi /share stesso se non e' vuoto.
    `radici` e' (share, media, config) come RADICI."""
    share, media = radici[0], radici[1]
    try:
        nomi = {n.lower(): n for n in os.listdir(share) if not da_ignorare(n)}
    except OSError:
        nomi = {}
    for k in NOMI_AUTO:
        if k in nomi and os.path.isdir(os.path.join(share, nomi[k])):
            try:
                return valida_percorso(os.path.join(share, nomi[k]), radici)
            except ErroreArchivio:
                continue
    try:
        sub = sorted(n for n in os.listdir(media) if not da_ignorare(n) and os.path.isdir(os.path.join(media, n)))
    except OSError:
        sub = []
    for n in sub:
        try:
            return valida_percorso(os.path.join(media, n), radici)
        except ErroreArchivio:
            continue
    if nomi:
        try:
            return valida_percorso(share, radici)
        except ErroreArchivio:
            pass
    return None


def risolvi(base, rel):
    """Percorso reale di `rel` (relativo a `base`), garantito dentro `base`: niente assoluti, niente '..', niente collegamenti
    simbolici che escono. ErroreArchivio altrimenti."""
    rel = str(rel or '').strip()
    if rel.startswith('/') and rel.strip('/'):
        raise ErroreArchivio('Percorso non valido.')
    rel = rel.strip('/')
    if '\x00' in rel or any(s == '..' for s in rel.split('/')):
        raise ErroreArchivio('Percorso non valido.')
    if any(da_ignorare(s) for s in rel.split('/') if s):
        raise ErroreArchivio('Cartella non disponibile.')
    radice = os.path.realpath(base)
    reale = os.path.realpath(os.path.join(radice, rel)) if rel else radice
    if not _dentro(reale, radice):
        raise ErroreArchivio('Percorso non valido.')
    return reale


# ----- spazio --------------------------------------------------------------------------------------------------
def spazio(base):
    """{totale, usato, libero, libero_perc} in byte, o None se non si legge."""
    try:
        u = shutil.disk_usage(base)
    except OSError:
        return None
    if not u.total:
        return None
    return {'totale': u.total, 'usato': u.used, 'libero': u.free, 'libero_perc': round(u.free * 100.0 / u.total, 1)}


# ----- indice --------------------------------------------------------------------------------------------------
def scansiona(base, max_profondita=MAX_PROFONDITA, max_file=MAX_FILE, max_secondi=MAX_SECONDI, orologio=time.monotonic):
    """Indice leggero della cartella: {voci:[{n,p,t,s,m,c}], completo, motivo, cartelle}.
    n nome, p percorso relativo (con /), t tipo (categoria), s byte, m data (epoch), c True se e' una cartella.
    Non apre i file. Salta nascosti e sistema, non segue collegamenti simbolici, si ferma a profondita', numero o tempo massimi."""
    radice = os.path.realpath(base)
    inizio = orologio()
    voci, cartelle = [], 0
    motivo, tagliato = '', False
    coda = [(radice, '', 0)]
    while coda and not motivo:
        corrente, rel, prof = coda.pop(0)
        try:
            with os.scandir(corrente) as it:
                for e in it:
                    if orologio() - inizio > max_secondi:
                        motivo = 'tempo'
                        break
                    if da_ignorare(e.name):
                        continue
                    try:
                        if e.is_symlink():
                            continue
                        st = e.stat(follow_symlinks=False)
                        e_dir = e.is_dir(follow_symlinks=False)
                    except OSError:
                        continue
                    r = (rel + '/' + e.name) if rel else e.name
                    if len(voci) >= max_file:
                        motivo = 'numero'
                        break
                    if e_dir:
                        cartelle += 1
                        voci.append({'n': e.name, 'p': r, 't': 'cartella', 's': 0, 'm': int(st.st_mtime), 'c': True})
                        if prof + 1 < max_profondita:
                            coda.append((e.path, r, prof + 1))
                        else:
                            tagliato = True
                    else:
                        voci.append({'n': e.name, 'p': r, 't': categoria(e.name), 's': int(st.st_size), 'm': int(st.st_mtime), 'c': False})
        except OSError:
            continue
    if not motivo and tagliato:
        motivo = 'profondita'
    return {'voci': voci, 'completo': not motivo, 'motivo': motivo, 'cartelle': cartelle}


def salva_indice(percorso_file, indice, quando):
    """Scrive l'indice (nella cartella dati di Lio, MAI nella condivisione) in modo atomico."""
    dati = {'quando': int(quando), 'completo': bool(indice.get('completo')), 'motivo': indice.get('motivo') or '',
            'cartelle': int(indice.get('cartelle') or 0), 'voci': indice.get('voci') or []}
    tmp = percorso_file + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(dati, fh, ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, percorso_file)
    meta = {k: dati[k] for k in ('quando', 'completo', 'motivo', 'cartelle')}
    meta['n'] = sum(1 for v in dati['voci'] if not v.get('c'))
    return meta


def carica_indice(percorso_file):
    try:
        with open(percorso_file, encoding='utf-8') as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and isinstance(d.get('voci'), list) else None


def cerca(voci, q, limite=MAX_RISULTATI):
    """Ricerca nei nomi (senza accenti e maiuscole): ogni parola deve comparire nel nome o nel percorso.
    Prima i nomi che iniziano o contengono tutte le parole, poi quelli solo nel percorso; a parita' i piu' recenti."""
    parole = [w for w in re.split(r'\s+', _normalizza(q).strip()) if w]
    if not parole:
        return []
    out = []
    for v in voci:
        nome, perc = _normalizza(v.get('n')), _normalizza(v.get('p'))
        if not all(w in perc for w in parole):
            continue
        nel_nome = all(w in nome for w in parole)
        punti = (2 if nel_nome else 0) + (1 if nome.startswith(parole[0]) else 0)
        out.append((punti, int(v.get('m') or 0), v))
    out.sort(key=lambda x: (-x[0], -x[1], str(x[2].get('p'))))
    return [v for _p, _m, v in out[:max(1, min(int(limite or MAX_RISULTATI), 200))]]


def elenco(base, rel='', limite=MAX_ELENCO):
    """Contenuto di UNA cartella, dal vivo (non dall'indice). Prima le cartelle. Niente nascosti, niente collegamenti."""
    cartella = risolvi(base, rel)
    if not os.path.isdir(cartella):
        raise ErroreArchivio('Cartella non trovata.')
    voci, troncato = [], False
    try:
        with os.scandir(cartella) as it:
            for e in it:
                if da_ignorare(e.name):
                    continue
                try:
                    if e.is_symlink():
                        continue
                    st = e.stat(follow_symlinks=False)
                    e_dir = e.is_dir(follow_symlinks=False)
                except OSError:
                    continue
                if len(voci) >= limite:
                    troncato = True
                    break
                r = (rel.strip('/') + '/' + e.name) if rel.strip('/') else e.name
                voci.append({'n': e.name, 'p': r, 't': 'cartella' if e_dir else categoria(e.name),
                             's': 0 if e_dir else int(st.st_size), 'm': int(st.st_mtime), 'c': bool(e_dir)})
    except OSError:
        raise ErroreArchivio('Non riesco a leggere la cartella.')
    voci.sort(key=lambda v: (not v['c'], _normalizza(v['n'])))
    return {'percorso': rel.strip('/'), 'voci': voci, 'troncato': troncato}


# ----- testo di un singolo file --------------------------------------------------------------------------------
def leggi_testo(base, rel, estrai=None, maschera=None):
    """Testo di UN file (non in massa), solo per documenti piccoli. Per PDF e immagini serve `estrai(nome, dati)` (quello di ocr.py,
    tutto in locale). Il testo esce SEMPRE mascherato (`maschera`): IBAN, carte, codici fiscali e contatti non lasciano il Raspberry
    in chiaro. Ritorna {testo, metodo, troncato}."""
    reale = risolvi(base, rel)
    if not os.path.isfile(reale):
        raise ErroreArchivio('File non trovato.')
    if os.path.getsize(reale) > MAX_LETTURA:
        raise ErroreArchivio('File troppo grande da leggere (oltre %d MB).' % (MAX_LETTURA // 1048576))
    nome = os.path.basename(reale)
    est = os.path.splitext(nome)[1].lower()
    with open(reale, 'rb') as fh:
        dati = fh.read(MAX_LETTURA + 1)
    metodo = ''
    if est in ESTENSIONI_TESTO:
        testo, metodo = dati.decode('utf-8', 'replace'), 'testo'
    elif est in ESTENSIONI_OCR and estrai is not None:
        testo, metodo = estrai(nome, dati)
    else:
        raise ErroreArchivio('Di questo tipo di file leggo solo il nome.')
    testo = str(testo or '')
    if maschera is not None:
        testo = maschera(testo)
    testo = re.sub(r'[ \t]+', ' ', testo).strip()
    return {'testo': testo[:MAX_TESTO], 'metodo': metodo, 'troncato': len(testo) > MAX_TESTO}


# ----- copie di sicurezza sulla condivisione (spente di default) -------------------------------------------------
def copia_zip(cartella_copie, base):
    """Copia nella condivisione (base/Lio_copie) gli zip delle copie che li' non ci sono ancora. Mai sovrascrive, mai cancella
    niente di gia' presente (si toglie solo il proprio file temporaneo se la copia si interrompe). Ritorna quanti ne ha copiati."""
    dest = os.path.join(os.path.realpath(base), SOTTOCARTELLA_COPIE)
    os.makedirs(dest, exist_ok=True)
    n = 0
    for nome in sorted(os.listdir(cartella_copie)):
        if not re.match(r'^assistente_\d{4}-\d{2}-\d{2}\.zip$', nome):
            continue
        fin = os.path.join(dest, nome)
        if os.path.exists(fin):
            continue
        parz = fin + '.part'
        try:
            with open(os.path.join(cartella_copie, nome), 'rb') as a, open(parz, 'xb') as b:
                shutil.copyfileobj(a, b)
            if os.path.exists(fin):
                continue
            os.rename(parz, fin)
            n += 1
        except OSError:
            try:
                os.remove(parz)
            except OSError:
                pass
            raise
    return n


# ----- monitoraggio ----------------------------------------------------------------------------------------------
def valuta(raggiungibile, libero_perc, adesso, stato, soglia_perc=SOGLIA_SPAZIO_PERC, soglia_ore=SOGLIA_ORE_GIU):
    """Quando avvisare. `stato` = {'visto': epoch ultima volta raggiungibile, 'giu_dal': epoch da cui non risponde}.
    Ritorna (rilievi, nuovo_stato). Avvisa se lo spazio libero e' sotto la soglia, o se non risponde da oltre `soglia_ore` ore."""
    st = dict(stato or {})
    out = []
    if raggiungibile:
        st['visto'], st['giu_dal'] = adesso, None
        if libero_perc is not None and libero_perc < soglia_perc:
            out.append({'tipo': 'archivio_smb_spazio', 'titolo': 'Poco spazio sull\'archivio in rete', 'gravita': 3,
                        'dettaglio': 'Resta libero il %d%% (soglia %d%%). Libera spazio sulla condivisione o sposta i file piu\' vecchi.'
                                     % (round(libero_perc), soglia_perc)})
    else:
        giu = st.get('giu_dal') or adesso
        st['giu_dal'] = giu
        ore = (adesso - giu) / 3600.0
        if ore > soglia_ore:
            out.append({'tipo': 'archivio_smb_irraggiungibile', 'titolo': 'Archivio in rete non raggiungibile', 'gravita': 3,
                        'dettaglio': 'La condivisione non risponde da circa %d %s. Controlla che il Raspberry e il disco siano accesi.'
                                     % (max(1, int(ore)), 'ora' if int(ore) <= 1 else 'ore')})
    return out, st
