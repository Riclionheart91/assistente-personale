"""Copie di sicurezza locali (con rotazione) e invio a MEGA tramite rclone, se e' installato e configurato.
Nessun segreto nella copia: i token di accesso (Outlook ecc.) non vengono inclusi."""
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import zipfile
from datetime import date, datetime, timedelta

PREFISSO = 'assistente_'
GIORNALIERE, SETTIMANALI, MENSILI = 7, 4, 6
LIMITE_MB = 200            # oltre, la copia non viene inviata (per non pesare)
REMOTO_BACKUP = 'MEGA Docs/8. Assistente/Backup'
REMOTO_ARCHIVIO = 'MEGA Docs/1. Banca e pagamenti/Bollette'


def _data_da_nome(n):
    m = re.match(r'^%s(\d{4})-(\d{2})-(\d{2})\.zip$' % PREFISSO, n)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def da_tenere(date_presenti, oggi):
    """Quali date tenere: ultime GIORNALIERE, 1 per ognuna delle ultime SETTIMANALI settimane (la piu' recente),
    1 per ognuno degli ultimi MENSILI mesi (la piu' recente). Le altre si possono cancellare."""
    ds = sorted(set(date_presenti), reverse=True)
    tieni = set(ds[:GIORNALIERE])
    sett, mesi = {}, {}
    for d in ds:
        sett.setdefault(d.isocalendar()[:2], d)
        mesi.setdefault((d.year, d.month), d)
    for k in sorted(sett, reverse=True)[:SETTIMANALI]:
        tieni.add(sett[k])
    for k in sorted(mesi, reverse=True)[:MENSILI]:
        tieni.add(mesi[k])
    return tieni


def ruota(cartella, oggi):
    """Cancella le copie non piu' necessarie (solo file con il nostro nome). Ritorna i nomi tolti."""
    nomi = {n: _data_da_nome(n) for n in os.listdir(cartella)}
    nomi = {n: d for n, d in nomi.items() if d}
    tieni = da_tenere(nomi.values(), oggi)
    tolti = []
    for n, d in nomi.items():
        if d not in tieni:
            os.remove(os.path.join(cartella, n))
            tolti.append(n)
    return sorted(tolti)


def crea(data_dir, oggi, cartella=None):
    """Crea data_dir/backup/assistente_AAAA-MM-GG.zip con una copia coerente del database. Ritorna il percorso."""
    cartella = cartella or os.path.join(data_dir, 'backup')
    os.makedirs(cartella, exist_ok=True)
    dest = os.path.join(cartella, '%s%s.zip' % (PREFISSO, oggi.isoformat()))
    src = os.path.join(data_dir, 'assistente.db')
    tmpdir = tempfile.mkdtemp(prefix='bk_', dir=data_dir)
    try:
        copia = os.path.join(tmpdir, 'assistente.db')
        a = sqlite3.connect(src, timeout=10)
        b = sqlite3.connect(copia)
        try:
            a.backup(b)
        finally:
            b.close()
            a.close()
        tmp_zip = dest + '.tmp'
        with zipfile.ZipFile(tmp_zip, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            z.write(copia, 'assistente.db')
        os.replace(tmp_zip, dest)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    return dest


def _exe(data_dir):
    """rclone da usare: se esiste data_dir/bin/rclone (versione ufficiale, con il supporto MEGA che il pacchetto Debian non ha)
    lo uso, copiandolo in /tmp con il permesso di esecuzione; altrimenti quello di sistema."""
    mio = os.path.join(data_dir, 'bin', 'rclone')
    if os.path.isfile(mio):
        dest = os.path.join(tempfile.gettempdir(), 'rclone_assistente')
        try:
            if not os.path.isfile(dest) or os.path.getmtime(dest) < os.path.getmtime(mio):
                shutil.copyfile(mio, dest)
                os.chmod(dest, 0o755)
            return dest
        except OSError:
            pass
    return shutil.which('rclone')


def rclone_pronto(data_dir):
    """(rclone_presente, configurato). Il file di configurazione e' data_dir/rclone.conf (o quello di sistema)."""
    exe = _exe(data_dir)
    if not exe:
        return False, False
    conf = os.path.join(data_dir, 'rclone.conf')
    if os.path.exists(conf):
        return True, True
    try:
        out = subprocess.run([exe, 'listremotes'], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return True, False
    return True, 'mega:' in out


def _coda_errore(stderr, n=80):
    """Ultima riga di stderr senza data/livello, tenendo la FINE (li' sta il motivo); il messaggio viene poi troncato a 100."""
    righe = [x.strip() for x in (stderr or '').splitlines() if x.strip()]
    if not righe:
        return ''
    riga = re.sub(r'^\d{4}/\d\d/\d\d \d\d:\d\d:\d\d\s+', '', righe[-1])
    riga = re.sub(r'^(ERROR|CRITICAL|NOTICE)\s*:\s*', '', riga)
    return riga[-n:]


def _rclone(data_dir, args, timeout=900):
    cmd = [_exe(data_dir) or 'rclone'] + args
    conf = os.path.join(data_dir, 'rclone.conf')
    if os.path.exists(conf):
        cmd += ['--config', conf]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError('rclone codice %s: %s' % (r.returncode, _coda_errore(r.stderr)))
    return r.stdout


def invia_backup(data_dir, cartella=None):
    """Specchia la cartella delle copie su MEGA (cosi' la rotazione vale anche li'). Solo se la cartella non e' enorme."""
    cartella = cartella or os.path.join(data_dir, 'backup')
    peso = sum(os.path.getsize(os.path.join(cartella, n)) for n in os.listdir(cartella)) / 1e6
    if peso > LIMITE_MB:
        raise RuntimeError('le copie pesano %.0f MB (oltre %d): non le invio' % (peso, LIMITE_MB))
    _rclone(data_dir, ['sync', cartella, 'mega:' + REMOTO_BACKUP, '--include', PREFISSO + '*.zip'])
    return round(peso, 1)


def invia_archivio(data_dir):
    """Copia (mai cancella su MEGA) l'archivio delle bollette."""
    base = os.path.join(data_dir, 'archivio')
    if not os.path.isdir(base):
        return 0
    _rclone(data_dir, ['copy', base, 'mega:' + REMOTO_ARCHIVIO])
    return sum(len(f) for _r, _d, f in os.walk(base))


def elenca_remoto(data_dir, remoto):
    """Nomi dei file gia' presenti in una cartella di MEGA (vuoto se la cartella non esiste ancora)."""
    try:
        out = _rclone(data_dir, ['lsf', '--files-only', 'mega:' + remoto], timeout=120)
    except RuntimeError as e:
        if 'codice 3' in str(e) or 'not found' in str(e).lower():
            return set()
        raise
    return {r.strip() for r in out.splitlines() if r.strip()}


def albero_remoto(data_dir, radice='MEGA Docs', profondita=3):
    """Solo lettura: percorsi (completi, da radice) delle cartelle di MEGA fino alla profondita' indicata."""
    out = _rclone(data_dir, ['lsjson', '--dirs-only', '-R', '--max-depth', str(int(profondita)), 'mega:' + radice], timeout=90)
    res = []
    for r in json.loads(out or '[]'):
        if r.get('IsDir', True) and r.get('Path'):
            res.append(radice + '/' + r['Path'].strip('/'))
    return sorted(set(res))


def figli_remoto(data_dir, remoto):
    """Solo lettura: nomi delle sottocartelle dirette di una cartella di MEGA."""
    out = _rclone(data_dir, ['lsjson', '--dirs-only', 'mega:' + remoto], timeout=45)
    return sorted({r['Name'] for r in json.loads(out or '[]') if r.get('Name') and r.get('IsDir', True)})


def copia_file(data_dir, locale, remoto):
    """Carica UN file su MEGA con copyto (mai sync/delete); se esiste gia' non lo tocca."""
    _rclone(data_dir, ['copyto', locale, 'mega:' + remoto, '--ignore-existing'], timeout=600)


def stato(data_dir):
    cartella = os.path.join(data_dir, 'backup')
    copie = []
    if os.path.isdir(cartella):
        for n in os.listdir(cartella):
            d = _data_da_nome(n)
            if d:
                copie.append((d, os.path.getsize(os.path.join(cartella, n))))
    copie.sort(reverse=True)
    pres, conf = rclone_pronto(data_dir)
    return {'n': len(copie), 'ultima': copie[0][0].isoformat() if copie else None,
            'peso_mb': round(sum(s for _d, s in copie) / 1e6, 1), 'rclone': pres, 'mega_configurato': conf}
