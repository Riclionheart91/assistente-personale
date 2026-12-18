"""Cloud in SOLA LETTURA (MEGA e Google Drive) tramite rclone: elenca, cerca e legge testo.

Regole ferme:
- si usano solo i sottocomandi rclone di lettura (lsjson, cat, size, listremotes): qualunque altro e' rifiutato in codice;
- si legge solo dentro le cartelle che l'utente ha consentito (elenco `cloud_cartelle`, vuoto = niente letto);
- limiti: 2 MB per file, 20 file per richiesta, solo testo (txt, md, csv), PDF e docx;
- nessuna password o token qui: stanno in rclone.conf, che resta nella cartella dati.
Il testo letto e' dato non fidato: prima di mandarlo a un'IA passa da `maschera()`."""
import json
import os
import re
import subprocess
import time
import unicodedata

import backup
import ocr
import sources

REMOTI = {'mega': 'MEGA', 'gdrive': 'Google Drive'}
LEGGERE = frozenset(('lsjson', 'cat', 'size', 'listremotes'))   # unici sottocomandi rclone ammessi
MAX_BYTE = 2 * 1024 * 1024
MAX_FILE = 20
ESTENSIONI = ('.txt', '.md', '.csv', '.pdf', '.docx')
MAX_TESTO = 20000
TTL_INDICE = 600          # secondi di memoria dell'elenco file, per non interrogare il cloud di continuo
MAX_INDICE = 4000
PROFONDITA = 6


class CloudErrore(Exception):
    """Errore da mostrare all'utente (testo gia' pulito)."""


def _fold(s):
    s = unicodedata.normalize('NFD', str(s or '').lower())
    return ''.join(c for c in s if unicodedata.category(c) != 'Mn')


def parole(s):
    return [w for w in re.split(r'[^a-z0-9]+', _fold(s)) if w]


def percorso_pulito(p):
    """Percorso relativo senza '..', senza barre iniziali/finali e senza caratteri di controllo. ValueError se non valido."""
    p = str(p or '').strip().replace('\\', '/')
    if re.search(r'[\x00-\x1f]', p):
        raise ValueError('percorso non valido')
    segs = [s for s in p.split('/') if s not in ('', '.')]
    if any(s == '..' for s in segs):
        raise ValueError('percorso non valido')
    return '/'.join(segs)


def voce_cartella(v):
    """'mega:MEGA Docs/Bollette' -> ('mega', 'MEGA Docs/Bollette'). ValueError se non valida."""
    v = str(v or '').strip()
    if ':' not in v:
        raise ValueError('cartella non valida')
    r, _, p = v.partition(':')
    r = r.strip().lower()
    if r not in REMOTI:
        raise ValueError('cloud sconosciuto')
    return r, percorso_pulito(p)


def cartelle_valide(lista):
    """Normalizza l'elenco delle cartelle consentite (senza doppioni). ValueError se una voce non va."""
    out = []
    for v in (lista or []):
        r, p = voce_cartella(v)
        s = '%s:%s' % (r, p)
        if s not in out:
            out.append(s)
    return out[:30]


def maschera(testo):
    """Testo del cloud -> versione sicura da mandare a un'IA."""
    from core_base import sanitize
    return sanitize(ocr.maschera_testo(testo))


class CloudLettore:
    def __init__(self, data_dir, cartelle=None, exe=None, usa_ocr=False):
        """cartelle: funzione che ritorna l'elenco delle cartelle consentite (riletto a ogni richiesta)."""
        self.data_dir = data_dir
        self._cartelle = cartelle or (lambda: [])
        self._exe = exe
        self.usa_ocr = usa_ocr
        self._indice = None      # (quando, [file])
        self.richieste = 0       # chiamate a rclone, per i test

    # ----- rclone, solo lettura
    def _binario(self):
        return self._exe or backup._exe(self.data_dir)

    def _rclone(self, args, timeout=60, binario=False):
        if not args or args[0] not in LEGGERE:
            raise PermissionError('comando rclone non ammesso (solo lettura)')
        exe = self._binario()
        if not exe:
            raise CloudErrore('rclone non e\' installato.')
        cmd = [exe] + list(args)
        conf = os.path.join(self.data_dir, 'rclone.conf')
        if os.path.exists(conf):
            cmd += ['--config', conf]
        self.richieste += 1
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise CloudErrore('Il cloud non risponde (tempo scaduto).')
        except OSError:
            raise CloudErrore('Non riesco a eseguire rclone.')
        if r.returncode != 0:
            raise CloudErrore('rclone: %s' % (backup._coda_errore(r.stderr.decode('utf-8', 'replace')) or 'errore'))
        return r.stdout if binario else r.stdout.decode('utf-8', 'replace')

    # ----- stato
    def remoti_configurati(self):
        if not self._binario():
            return None
        try:
            out = self._rclone(['listremotes'], timeout=20)
        except CloudErrore:
            return set()
        return {x.strip().rstrip(':').lower() for x in out.splitlines() if x.strip()}

    def stato(self):
        conf = self.remoti_configurati()
        voci = []
        for k, nome in REMOTI.items():
            if conf is None:
                st = 'rclone_assente'
            else:
                st = 'collegato' if k in conf else 'da_collegare'
            voci.append({'id': k, 'nome': nome, 'stato': st})
        return voci

    # ----- cartelle consentite
    def consentite(self):
        out = []
        for v in (self._cartelle() or []):
            try:
                out.append(voce_cartella(v))
            except ValueError:
                continue
        return out

    def _ammesso(self, remoto, percorso):
        segs = percorso.split('/') if percorso else []
        for r, p in self.consentite():
            base = p.split('/') if p else []
            if r == remoto and segs[:len(base)] == base:
                return True
        return False

    # ----- elenco e ricerca
    @staticmethod
    def _lsjson(testo):
        try:
            v = json.loads(testo or '[]')
        except ValueError:
            raise CloudErrore('Risposta del cloud non leggibile.')
        return v if isinstance(v, list) else []

    def sfoglia(self, remoto, percorso=''):
        """Nomi delle sottocartelle (solo nomi, per scegliere le cartelle da consentire)."""
        if remoto not in REMOTI:
            raise CloudErrore('Cloud sconosciuto.')
        try:
            p = percorso_pulito(percorso)
        except ValueError:
            raise CloudErrore('Percorso non valido.')
        voci = self._lsjson(self._rclone(['lsjson', '--dirs-only', '--no-mimetype', '--no-modtime',
                                          '%s:%s' % (remoto, p)], timeout=60))
        return sorted(str(v.get('Name')) for v in voci if v.get('IsDir') and v.get('Name'))[:200]

    def indice(self, forza=False):
        """Tutti i file leggibili nelle cartelle consentite (memoria di 10 minuti). Lista di dict."""
        if not forza and self._indice and time.monotonic() - self._indice[0] < TTL_INDICE \
                and self._indice[2] == self.consentite():
            return self._indice[1]
        conf = self.remoti_configurati() or set()
        files, visti = [], set()
        for r, p in self.consentite():
            if r not in conf:
                continue
            try:
                voci = self._lsjson(self._rclone(['lsjson', '-R', '--files-only', '--no-mimetype',
                                                  '--max-depth', str(PROFONDITA), '%s:%s' % (r, p)], timeout=90))
            except CloudErrore:
                continue
            for v in voci:
                rel = percorso_pulito(v.get('Path') or v.get('Name') or '')
                if not rel or not rel.lower().endswith(ESTENSIONI):
                    continue
                completo = '/'.join(x for x in (p, rel) if x)
                if (r, completo) in visti:
                    continue
                visti.add((r, completo))
                size = v.get('Size')
                files.append({'remoto': r, 'percorso': completo, 'nome': os.path.basename(completo),
                              'dimensione': size if isinstance(size, int) else None,
                              'modificato': str(v.get('ModTime') or '')[:10],
                              'leggibile': isinstance(size, int) and 0 <= size <= MAX_BYTE})
                if len(files) >= MAX_INDICE:
                    break
        self._indice = (time.monotonic(), files, self.consentite())
        return files

    def cerca(self, q, limite=MAX_FILE, remoto=None):
        """File il cui percorso contiene tutte le parole di q (senza accenti, maiuscole indifferenti)."""
        toks = parole(q)
        if not toks:
            return []
        limite = max(1, min(int(limite or MAX_FILE), MAX_FILE))
        out = []
        for f in self.indice():
            if remoto and f['remoto'] != remoto:
                continue
            w = set(parole(f['percorso']))
            sep = _fold(f['percorso'])
            if all(t in w or t in sep for t in toks):
                out.append(f)
        out.sort(key=lambda f: f['modificato'], reverse=True)
        return out[:limite]

    def trova(self, nomi, chiavi=(), limite=3):
        """File collegati a un nome (fornitore, negozio, titolo): almeno una parola intera di `nomi` nel percorso.
        I file che contengono anche una delle `chiavi` (contratto, garanzia...) vengono prima."""
        cerc = {w for n in nomi for w in parole(n) if len(w) >= 3}
        if not cerc:
            return []
        pun = []
        for f in self.indice():
            w = set(parole(f['percorso']))
            hit = cerc & w
            if not hit or not f['leggibile']:
                continue
            bonus = 1 if any(k in w for k in chiavi) else 0
            pun.append((bonus, len(hit), f['modificato'], f))
        pun.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
        return [x[3] for x in pun[:limite]]

    # ----- lettura
    def leggi(self, remoto, percorso):
        """Testo di un file consentito (max 2 MB, 20000 caratteri). Ritorna {'nome','testo','troncato'}."""
        if remoto not in REMOTI:
            raise CloudErrore('Cloud sconosciuto.')
        try:
            p = percorso_pulito(percorso)
        except ValueError:
            raise CloudErrore('Percorso non valido.')
        if not p or not self._ammesso(remoto, p):
            raise CloudErrore('Questa cartella non e\' tra quelle consentite.')
        nome = os.path.basename(p)
        if not nome.lower().endswith(ESTENSIONI):
            raise CloudErrore('Leggo solo txt, md, csv, pdf e docx.')
        voce = '%s:%s' % (remoto, p)
        try:
            dim = json.loads(self._rclone(['size', '--json', voce], timeout=60) or '{}')
        except ValueError:
            raise CloudErrore('Non riesco a leggere la dimensione del file.')
        if dim.get('count') != 1:
            raise CloudErrore('File non trovato.')
        if int(dim.get('bytes') or 0) > MAX_BYTE:
            raise CloudErrore('Il file supera i 2 MB: non lo leggo.')
        dati = self._rclone(['cat', '--count', str(MAX_BYTE), voce], timeout=120, binario=True)
        testo = self._estrai(nome, dati)
        if not testo.strip():
            raise CloudErrore('Nel file non trovo testo leggibile.')
        return {'nome': nome, 'testo': testo[:MAX_TESTO], 'troncato': len(testo) > MAX_TESTO}

    def _estrai(self, nome, dati):
        n = nome.lower()
        try:
            if n.endswith('.pdf'):
                if self.usa_ocr:
                    return ocr.estrai_testo(nome, dati)[0]
                return ocr.testo_pdf_nativo(dati)
            if n.endswith(('.txt', '.md', '.csv')):
                try:
                    return dati.decode('utf-8')
                except UnicodeDecodeError:
                    return dati.decode('latin-1', 'replace')
            return sources.estrai_testo(nome, '', dati) or ''
        except Exception:
            return ''
