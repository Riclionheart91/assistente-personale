#!/usr/bin/env python3
"""Copia i dati di Lio da AppDaemon al componente Lio. Non cancella e non modifica mai l'originale.

  python3 migra_da_appdaemon.py            prova: mostra cosa copierebbe
  python3 migra_da_appdaemon.py --esegui   copia davvero (si rifiuta se la destinazione contiene gia' dati)

Cartelle copiate: mail_assistant (database, token, impostazioni) e lio_utenti (istanza del partner).
I database SQLite vengono copiati con l'API di backup (coerenti anche se AppDaemon sta scrivendo) e controllati.
Dalla shell del componente le origini stanno in /addon_configs/<hash>_appdaemon (mappa all_app_configs, sola lettura).
"""
import argparse
import glob
import os
import shutil
import sqlite3
import sys

CARTELLE = ('mail_assistant', 'lio_utenti')
SALTA = {'.lio.lock', '__pycache__'}
ESTENSIONI_DB = ('.db', '.sqlite', '.sqlite3')


def trova_origine(radice='/addon_configs'):
    c = sorted(glob.glob(os.path.join(radice, '*_appdaemon')))
    return c[0] if c else None


def elenco(origine):
    """[(percorso_relativo, dimensione)] dei file da copiare."""
    out = []
    for cart in CARTELLE:
        base = os.path.join(origine, cart)
        for r, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d not in SALTA]
            for f in files:
                if f in SALTA or f.endswith(('-wal', '-shm', '.lock')):
                    continue
                p = os.path.join(r, f)
                out.append((os.path.relpath(p, origine), os.path.getsize(p)))
    return sorted(out)


def copia_db(src, dst):
    """Copia coerente + controllo di integrita'. Alza ValueError se la copia e' rovinata."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    a = sqlite3.connect('file:%s?mode=ro' % src, uri=True)
    b = sqlite3.connect(dst)
    try:
        a.backup(b)
    finally:
        a.close()
    r = b.execute('PRAGMA integrity_check').fetchone()
    b.close()
    if not r or r[0] != 'ok':
        raise ValueError('controllo di integrita\' fallito per %s' % os.path.basename(src))


def migra(origine, destinazione, esegui=False, out=print):
    if not origine or not os.path.isdir(origine):
        out('Origine non trovata: %s' % origine)
        return 2
    files = elenco(origine)
    if not files:
        out('Niente da copiare in %s (mail_assistant/lio_utenti non trovate).' % origine)
        return 2
    out('%d file, %.1f MB, da %s a %s' % (len(files), sum(d for _, d in files) / 1e6, origine, destinazione))
    esistenti = [r for r, _ in files if os.path.exists(os.path.join(destinazione, r))]
    if esistenti and esegui:
        out('La destinazione contiene gia\' %d di questi file (es. %s): non sovrascrivo. Svuotala o spostala e riprova.'
            % (len(esistenti), esistenti[0]))
        return 3
    if not esegui:
        for r, d in files[:15]:
            out('  - %s (%d byte)' % (r, d))
        if len(files) > 15:
            out('  ... e altri %d' % (len(files) - 15))
        out('Prova finita: per copiare davvero aggiungi --esegui')
        return 0
    for r, _ in files:
        s, d = os.path.join(origine, r), os.path.join(destinazione, r)
        os.makedirs(os.path.dirname(d), exist_ok=True)
        if s.endswith(ESTENSIONI_DB):
            copia_db(s, d)
        else:
            shutil.copy2(s, d)
        if os.path.basename(r).startswith(('token', 'secret')) or r.endswith('.key'):
            os.chmod(d, 0o600)
    out('Fatto: %d file copiati. L\'originale e\' rimasto intatto.' % len(files))
    out('Ora spegni mail_assistant e lio_partner in apps.yaml di AppDaemon, poi avvia il componente.')
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--esegui', action='store_true')
    p.add_argument('--origine', default=None)
    p.add_argument('--destinazione', default='/config')
    a = p.parse_args(argv)
    return migra(a.origine or trova_origine(), a.destinazione, a.esegui)


if __name__ == '__main__':
    sys.exit(main())
