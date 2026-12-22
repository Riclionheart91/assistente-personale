#!/usr/bin/env python3
"""Copia il codice di Lio in lio_addon/app/ (il contesto di build dell'add-on contiene solo lio_addon/).
Uso: python tools/sync_addon.py [--controlla]   (--controlla esce con 1 se la copia e' vecchia)"""
import hashlib
import os
import shutil
import sys

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIGINE = os.path.join(RADICE, 'appdaemon', 'apps', 'mail_assistant')
DESTINAZIONE = os.path.join(RADICE, 'lio_addon', 'app')


def elenco(cartella):
    out = {}
    for nome in sorted(os.listdir(cartella)):
        p = os.path.join(cartella, nome)
        if os.path.isfile(p) and (nome.endswith(('.py', '.yaml'))):
            out[nome] = hashlib.md5(open(p, 'rb').read()).hexdigest()
    sub = os.path.join(cartella, 'connettori')      # catalogo dei connettori API (YAML dichiarativi)
    if os.path.isdir(sub):
        for nome in sorted(os.listdir(sub)):
            if nome.endswith('.yaml'):
                out['connettori/' + nome] = hashlib.md5(open(os.path.join(sub, nome), 'rb').read()).hexdigest()
    return out


def differenze():
    a = elenco(ORIGINE)
    b = elenco(DESTINAZIONE) if os.path.isdir(DESTINAZIONE) else {}
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))


def main(argv):
    if '--controlla' in argv:
        d = differenze()
        if d:
            print('lio_addon/app non allineata:', ', '.join(d))
            return 1
        return 0
    os.makedirs(DESTINAZIONE, exist_ok=True)
    for nome in os.listdir(DESTINAZIONE):
        if nome.endswith(('.py', '.yaml')):
            os.remove(os.path.join(DESTINAZIONE, nome))
    sub = os.path.join(DESTINAZIONE, 'connettori')
    if os.path.isdir(sub):
        shutil.rmtree(sub)
    for nome in elenco(ORIGINE):
        dest = os.path.join(DESTINAZIONE, nome)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copy2(os.path.join(ORIGINE, nome), dest)
    print('copiati %d file' % len(elenco(DESTINAZIONE)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
