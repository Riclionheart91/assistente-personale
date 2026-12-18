#!/usr/bin/env python3
"""Costruisce l'app Lio per GitHub Pages dal pannello in homeassistant/www/assistente.

Uso: python3 tools/build_lio_app.py <cartella_di_uscita>
Poi copia il contenuto nella cartella del repo Lio_Assistant (stesso nome file), commit e push.
- lio.html -> index.html (manifest relativo), lio-manifest.json -> manifest.webmanifest (percorsi relativi)
- versione.json = impronta dei file: il pannello mostra «Nuova versione» quando cambia.
Solo codice: niente dati, niente segreti."""
import hashlib
import json
import os
import shutil
import sys

QUI = os.path.dirname(os.path.abspath(__file__))
SORGENTE = os.path.join(QUI, '..', 'homeassistant', 'www', 'assistente')
SALTA = {'panel.js', 'lio.html', 'lio-manifest.json', 'versione.json', '_backup_deploy'}


def costruisci(out, sorgente=SORGENTE):
    os.makedirs(out, exist_ok=True)
    h = hashlib.sha256()
    for nome in sorted(os.listdir(sorgente)):
        src = os.path.join(sorgente, nome)
        if nome in SALTA or not os.path.isfile(src):
            continue
        shutil.copyfile(src, os.path.join(out, nome))
        h.update(nome.encode())
        h.update(open(src, 'rb').read())
    html = open(os.path.join(sorgente, 'lio.html'), encoding='utf-8').read()
    html = html.replace('href="lio-manifest.json"', 'href="manifest.webmanifest"')
    open(os.path.join(out, 'index.html'), 'w', encoding='utf-8').write(html)
    h.update(html.encode())
    man = json.load(open(os.path.join(sorgente, 'lio-manifest.json'), encoding='utf-8'))
    man.update({'start_url': './', 'scope': './', 'id': './'})
    open(os.path.join(out, 'manifest.webmanifest'), 'w', encoding='utf-8').write(json.dumps(man, indent=2, ensure_ascii=False))
    versione = h.hexdigest()[:12]
    open(os.path.join(out, 'versione.json'), 'w').write(json.dumps({'versione': versione}))
    return versione


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    print(costruisci(sys.argv[1]))
