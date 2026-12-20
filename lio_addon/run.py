#!/usr/bin/env python3
"""Supervisore dell'add-on Lio: legge le istanze da istanze.yaml e tiene in vita un processo per ciascuna.

Un'istanza che cade viene riavviata con attesa crescente; se rifiuta l'avvio perche' un'altra copia di Lio
(AppDaemon) e' ancora attiva, riprova ogni 30 secondi senza fare danni.
"""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time

import yaml

CODICE_RIFIUTATO = 3
CODICE_CONFIG = 2
PORTA_SALUTE_BASE = 5057


class _Caricatore(yaml.SafeLoader):
    pass


def leggi_segreti(percorso):
    try:
        with open(percorso, encoding='utf-8') as f:
            d = yaml.safe_load(f) or {}
        return d if isinstance(d, dict) else {}
    except FileNotFoundError:
        return {}


def leggi_istanze(percorso, segreti):
    """Ritorna {nome: argomenti}. `!secret nome` viene sostituito col valore di secrets.yaml (mancante -> errore chiaro)."""
    mancanti = []

    def segreto(loader, nodo):
        k = loader.construct_scalar(nodo)
        if k not in segreti:
            mancanti.append(k)
            return ''
        return segreti[k]

    class C(_Caricatore):
        pass
    C.add_constructor('!secret', segreto)
    with open(percorso, encoding='utf-8') as f:
        grezzo = yaml.load(f, Loader=C) or {}      # noqa: S506 (SafeLoader derivato)
    if mancanti:
        raise ValueError('segreti mancanti in secrets.yaml: %s' % ', '.join(sorted(set(mancanti))))
    istanze = {}
    for nome, blocco in grezzo.items():
        if not isinstance(blocco, dict):
            raise ValueError('istanza %s: blocco non valido' % nome)
        a = {k: v for k, v in blocco.items() if k not in ('module', 'class', 'dependencies')}
        istanze[str(nome)] = a
    if not istanze:
        raise ValueError('istanze.yaml e\' vuoto')
    return istanze


def assegna_porte_salute(istanze):
    usate = {int(a['endpoint_porta']) for a in istanze.values() if a.get('endpoint_porta')}
    p = PORTA_SALUTE_BASE
    for a in istanze.values():
        if not a.get('endpoint_porta'):
            while p in usate:
                p += 1
            a['endpoint_porta'] = p
            usate.add(p)
    for a in istanze.values():
        a.setdefault('endpoint_bind', '0.0.0.0')
        a.setdefault('persone_bind', '0.0.0.0')
    return istanze


class Figlio:
    def __init__(self, nome, args, cartella, comando):
        self.nome, self.args, self.comando = nome, args, comando
        self.file_args = os.path.join(cartella, 'args_%s.json' % nome)
        fd = os.open(self.file_args, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(args, f)
        self.proc = None
        self.attesa = 2.0
        self.prossimo = 0.0
        self.partito_a = 0.0
        self.riavvii = 0

    def avvia(self):
        self.partito_a = time.time()
        self.proc = subprocess.Popen(self.comando + [self.nome, self.file_args])

    def controlla(self, ora):
        """Riavvia se e' caduto. Ritorna True se e' vivo."""
        if self.proc is not None:
            rc = self.proc.poll()
            if rc is None:
                if ora - self.partito_a > 120:
                    self.attesa = 2.0
                return True
            self.proc = None
            self.riavvii += 1
            if rc == CODICE_RIFIUTATO:
                self.prossimo = ora + 30
                log('%s: avvio rifiutato (altra copia attiva), riprovo tra 30 s' % self.nome)
            else:
                self.prossimo = ora + self.attesa
                log('%s: terminato con codice %s, riavvio tra %d s' % (self.nome, rc, self.attesa))
                self.attesa = min(self.attesa * 2, 120.0)
        if self.proc is None and ora >= self.prossimo:
            self.avvia()
            return True
        return False

    def ferma(self, attesa=15):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(attesa)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def log(m):
    sys.stdout.write('[lio-addon] %s\n' % m)
    sys.stdout.flush()


def main():
    opz = {}
    try:
        with open('/data/options.json', encoding='utf-8') as f:
            opz = json.load(f)
    except FileNotFoundError:
        pass
    base = os.environ.get('LIO_CONFIG_DIR', '/config')
    os.environ['LIO_LOG_LEVEL'] = str(opz.get('log_level', 'info')).upper()
    os.environ['LIO_HOST'] = 'addon'
    f_istanze = os.path.join(base, opz.get('istanze_file', 'istanze.yaml'))
    f_segreti = os.path.join(base, opz.get('secrets_file', 'secrets.yaml'))
    if not os.path.exists(f_istanze):
        log('manca %s: copia istanze.yaml.esempio e adattalo (vedi INSTALLA.md)' % f_istanze)
        time.sleep(5)
        return CODICE_CONFIG
    try:
        istanze = assegna_porte_salute(leggi_istanze(f_istanze, leggi_segreti(f_segreti)))
    except Exception as e:  # noqa: BLE001
        log('configurazione non valida: %s' % e)
        time.sleep(5)
        return CODICE_CONFIG
    if opz.get('forza_avvio'):
        for a in istanze.values():
            a['forza_avvio'] = True
    cartella = tempfile.mkdtemp(prefix='lio_')
    os.chmod(cartella, 0o700)
    qui = os.path.dirname(os.path.abspath(__file__))
    app = os.path.join(qui, 'app')
    comando = [sys.executable, os.path.join(app, 'lio_host.py')]
    figli = [Figlio(n, a, cartella, comando) for n, a in istanze.items()]
    stop = {'v': False}
    signal.signal(signal.SIGTERM, lambda *_: stop.__setitem__('v', True))
    signal.signal(signal.SIGINT, lambda *_: stop.__setitem__('v', True))
    log('istanze: %s' % ', '.join('%s (salute :%s)' % (f.nome, f.args['endpoint_porta']) for f in figli))
    while not stop['v']:
        ora = time.time()
        for f in figli:
            f.controlla(ora)
        time.sleep(1)
    for f in figli:
        f.ferma()
    return 0


if __name__ == '__main__':
    sys.exit(main())
