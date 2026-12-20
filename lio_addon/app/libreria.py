"""Libreria di Lio: l'elenco di tutto cio' che Lio ha prodotto (report, bozze, analisi). Motore puro, solo file locali.

Regole ferme: Lio elenca, mostra e cancella SOLO file che ha creato lui, dentro la sua cartella (`radice`); ogni percorso
passa dal controllo realpath. I file dell'utente non si toccano mai, e un file fuori dalla cartella non si legge ne' si cancella.
L'indice sta nel kv (metadati: titolo, data, origine, thread/lavoro, tipo); il contenuto sta nei file.
"""
import base64
import json
import os
import uuid
from datetime import datetime

KV_VOCI = 'libreria_voci'
KV_RIMOSSI = 'libreria_rimossi'
TIPI = ('report', 'analisi', 'bozza', 'nota', 'esportazione', 'podcast')
MAX_VOCI = 500
MAX_ANTEPRIMA = 20000
MAX_SCARICO = 400000
ESTENSIONI = ('.md', '.txt', '.csv')
# file non di testo che Lio sa produrre (esportazioni e podcast): si scaricano in base64, non hanno anteprima di testo
BINARI = {'.pdf': 'application/pdf', '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
          '.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', '.mp3': 'audio/mpeg',
          '.wav': 'audio/wav', '.ogg': 'audio/ogg'}
MAX_BINARIO = 12 * 1024 * 1024


class Libreria:
    def __init__(self, kv_get, kv_set, radice, adesso=None):
        self._get, self._set = kv_get, kv_set
        self.radice = os.path.realpath(radice)
        self._adesso = adesso or datetime.now

    def _voci(self):
        try:
            d = json.loads(self._get(KV_VOCI) or '[]')
        except (ValueError, TypeError):
            d = []
        return [v for v in d if isinstance(v, dict) and v.get('id')]

    def _salva(self, lst):
        self._set(KV_VOCI, json.dumps(lst[-MAX_VOCI:], ensure_ascii=False))

    def _dentro(self, rel):
        """Percorso assoluto sicuro dentro la radice, o None."""
        if not rel or os.path.isabs(rel):
            return None
        p = os.path.realpath(os.path.join(self.radice, rel))
        if p != self.radice and not p.startswith(self.radice + os.sep):
            return None
        return p

    def registra(self, titolo, tipo, origine, thread, rel, chiave=None, extra=None):
        """Aggiunge una voce per un file gia' scritto da Lio. Se `chiave` esiste gia', la voce non si duplica."""
        p = self._dentro(rel)
        if not p or not os.path.isfile(p):
            return None
        tipo = tipo if tipo in TIPI else 'nota'
        with_lock = self._voci()
        for v in with_lock:
            if (chiave and v.get('chiave') == chiave) or v.get('file') == rel:
                return v
        v = {'id': 'l' + uuid.uuid4().hex[:10], 'titolo': str(titolo)[:100] or 'Senza titolo', 'tipo': tipo,
             'origine': str(origine)[:20], 'thread': str(thread or '')[:40], 'file': rel,
             'creata': self._adesso().isoformat(timespec='seconds'), 'dimensione': os.path.getsize(p)}
        if chiave:
            v['chiave'] = chiave
        if isinstance(extra, dict):         # metadati in piu' (formato, durata, origine del file): solo testo/numeri brevi
            for k, val in extra.items():
                if k in ('formato', 'durata_s', 'sorgente', 'anteprima', 'kind') and isinstance(val, (str, int, float)):
                    v[k] = val[:600] if isinstance(val, str) else val
        with_lock.append(v)
        self._salva(with_lock)
        return v

    def elenco(self, q='', tipo='', origine=''):
        q = str(q or '').strip().lower()
        out = []
        for v in reversed(self._voci()):
            if tipo and v['tipo'] != tipo:
                continue
            if origine and v['origine'] != origine:
                continue
            if q and q not in v['titolo'].lower() and q not in self._testo(v, 4000).lower():
                continue
            if not os.path.isfile(self._dentro(v['file']) or ''):
                continue                    # il file non c'e' piu': non lo mostro
            out.append({k: v.get(k) for k in ('id', 'titolo', 'tipo', 'origine', 'thread', 'creata', 'dimensione', 'formato', 'durata_s')})
        return out

    def voce(self, vid):
        for v in self._voci():
            if v['id'] == vid:
                return v
        return None

    def _testo(self, v, massimo):
        p = self._dentro(v.get('file'))
        if not p or not p.lower().endswith(ESTENSIONI):
            return ''
        try:
            with open(p, 'r', encoding='utf-8', errors='replace') as f:
                return f.read(massimo)
        except OSError:
            return ''

    def anteprima(self, vid):
        v = self.voce(vid)
        if not v:
            return None
        ext = os.path.splitext(v.get('file') or '')[1].lower()
        r = {'id': v['id'], 'titolo': v['titolo'], 'tipo': v['tipo'], 'testo': self._testo(v, MAX_ANTEPRIMA)}
        if ext in BINARI:
            r.update({'binario': True, 'mime': BINARI[ext], 'estensione': ext, 'dimensione': v.get('dimensione'),
                      'testo': v.get('anteprima') or ''})
        return r

    def scarica(self, vid):
        v = self.voce(vid)
        if not v:
            return None
        ext = os.path.splitext(v['file'])[1].lower()
        if ext in BINARI:
            p = self._dentro(v['file'])
            try:
                if not p or os.path.getsize(p) > MAX_BINARIO:
                    return None
                with open(p, 'rb') as f:
                    dati = f.read()
            except OSError:
                return None
            return {'nome': os.path.basename(v['file']), 'titolo': v['titolo'], 'mime': BINARI[ext], 'b64': base64.b64encode(dati).decode('ascii')}
        return {'nome': os.path.basename(v['file']), 'testo': self._testo(v, MAX_SCARICO), 'titolo': v['titolo']}

    def elimina(self, vid):
        """Cancella il file e la voce. Solo se il file e' davvero dentro la cartella di Lio."""
        lst = self._voci()
        v = next((x for x in lst if x['id'] == vid), None)
        if not v:
            return False
        p = self._dentro(v['file'])
        if p and os.path.isfile(p):
            os.remove(p)
        self._salva([x for x in lst if x['id'] != vid])
        if v.get('chiave'):                  # un file tolto a mano non deve rientrare da solo
            r = self.rimossi()
            r.add(v['chiave'])
            self._set(KV_RIMOSSI, json.dumps(sorted(r)[-MAX_VOCI:]))
        return True

    def rimossi(self):
        try:
            return set(json.loads(self._get(KV_RIMOSSI) or '[]'))
        except (ValueError, TypeError):
            return set()
