"""Archivio in rete (SMB) in sola lettura: stato, ricerca nei nomi, elenco, lettura di un file, indice e copie opzionali. Mixin di Assistant.
La logica sta in archivio_smb.py. Nessuna credenziale: Lio vede solo la cartella gia' montata dal Raspberry (add-on Samba)."""
import json
import os
import threading

import archivio_smb as smb
import ocr

KV_PERCORSO = 'archivio_smb_percorso'
KV_COPIE = 'archivio_smb_copie'
KV_META = 'archivio_smb_meta'
KV_MONITOR = 'archivio_smb_monitor'
KV_ULTIMO_AUTO = 'archivio_smb_ultimo_auto'
_BLOCCO = threading.Lock()          # una sola scansione per volta
_CACHE = {}                         # {file indice: (mtime, voci)}


def _json(v, d=None):
    try:
        x = json.loads(v or 'null')
    except ValueError:
        return d
    return x if x is not None else d


class ArchivioSmbMixin:
    # ----- dove sta
    def _file_indice(self):
        base = getattr(self, 'data_dir', None) or self.settings.get('data_dir')
        return os.path.join(base, 'archivio_smb_indice.json') if base else None

    def _smb_percorso(self):
        """(percorso, origine, raggiungibile). origine 'scelta' (impostata da te) | 'auto' | None.
        Una cartella scelta che non risponde resta 'scelta' con raggiungibile False (serve per avvisare).
        L'istanza personale di un'altra persona (istanza: membro) non vede mai l'archivio condiviso di Riccardo."""
        if str((getattr(self, 'settings', None) or {}).get('istanza') or '') == 'membro':
            return None, None, False
        raw = (self.db.kv_get(KV_PERCORSO) or '').strip()
        if raw:
            try:
                ok, val = smb.con_timeout(lambda: smb.valida_percorso(raw))
            except smb.ErroreArchivio:
                ok, val = False, None
            return raw, 'scelta', bool(ok and val)
        ok, val = smb.con_timeout(smb.autorileva)
        if ok and val:
            if self.db.kv_get(KV_ULTIMO_AUTO) != val:
                self.db.kv_set(KV_ULTIMO_AUTO, val)
            return val, 'auto', True
        ultimo = (self.db.kv_get(KV_ULTIMO_AUTO) or '').strip()
        if ultimo:      # c'era e adesso non si trova piu': e' un guasto, non l'assenza di una condivisione
            return ultimo, 'auto', False
        return None, None, False

    def _smb_base(self):
        """Percorso reale e leggibile, o ErroreArchivio con un messaggio per chi usa Lio."""
        p, _o, ok = self._smb_percorso()
        if not p:
            raise smb.ErroreArchivio('Nessun archivio in rete trovato: scegli la cartella in Impostazioni, Archivio.')
        if not ok:
            raise smb.ErroreArchivio('L\'archivio in rete non risponde adesso.')
        return p

    # ----- comandi
    def _api_archivio_smb_stato(self, args):
        p, orig, ok = self._smb_percorso()
        meta = _json(self.db.kv_get(KV_META), {}) or {}
        d = {'configurato': bool(p), 'percorso': p, 'origine': orig, 'raggiungibile': bool(ok),
             'spazio': None, 'indicizzati': int(meta.get('n') or 0), 'ultimo_scan': meta.get('quando'),
             'completo': meta.get('completo', True), 'motivo': meta.get('motivo') or '', 'scansione_in_corso': _BLOCCO.locked(),
             'salva_copie': self.db.kv_get(KV_COPIE) == '1', 'soglia_spazio': smb.SOGLIA_SPAZIO_PERC,
             'ocr': bool(ocr.dipendenze().get('tesseract')),
             'limiti': {'profondita': smb.MAX_PROFONDITA, 'file': smb.MAX_FILE, 'secondi': int(smb.MAX_SECONDI)}}
        if ok:
            _k, sp = smb.con_timeout(lambda: smb.spazio(p))
            d['spazio'] = sp
        return self._ok(d)

    def _voci_indice(self):
        f = self._file_indice()
        if not f or not os.path.exists(f):
            return None
        try:
            m = os.path.getmtime(f)
        except OSError:
            return None
        c = _CACHE.get(f)
        if c and c[0] == m:
            return c[1]
        d = smb.carica_indice(f)
        if d is None:
            return None
        _CACHE.clear()
        _CACHE[f] = (m, d['voci'])
        return d['voci']

    def _api_archivio_smb_cerca(self, args):
        q = str(args.get('q') or '').strip()[:100]
        if not q:
            return self._err('Scrivi cosa cercare.')
        p, _o, _ok = self._smb_percorso()
        if not p:
            return self._ok({'file': [], 'avviso': 'Nessun archivio in rete: scegli la cartella in Impostazioni, Archivio.'})
        voci = self._voci_indice()
        if voci is None:
            return self._ok({'file': [], 'avviso': 'L\'indice e\' ancora vuoto: tocca "Aggiorna indice".'})
        try:
            lim = int(args.get('limit') or smb.MAX_RISULTATI)
        except (TypeError, ValueError):
            lim = smb.MAX_RISULTATI
        return self._ok({'file': smb.cerca(voci, q, lim)})

    def _api_archivio_smb_elenco(self, args):
        try:
            base = self._smb_base()
            ok, r = smb.con_timeout(lambda: smb.elenco(base, str(args.get('percorso') or '')), 15)
        except smb.ErroreArchivio as e:
            return self._err(str(e))
        return self._ok(r) if ok else self._err('L\'archivio in rete non risponde adesso.')

    def _api_archivio_smb_leggi(self, args):
        """Testo di UN file dell'archivio (PDF, immagini con OCR locale, txt/csv): mascherato come ogni altro testo di Lio. Mai in massa."""
        try:
            base = self._smb_base()
            ok, r = smb.con_timeout(lambda: smb.leggi_testo(base, str(args.get('percorso') or ''), ocr.estrai_testo, ocr.maschera_testo), 120)
        except smb.ErroreArchivio as e:
            return self._err(str(e))
        return self._ok(r) if ok else self._err('Non sono riuscita a leggere il file.')

    def _api_archivio_smb_scansiona(self, args):
        """Aggiorna l'indice dei nomi (legge solo le cartelle, non apre i file). Serve la conferma."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        try:
            self._smb_base()
        except smb.ErroreArchivio as e:
            return self._err(str(e))
        if _BLOCCO.locked():
            return self._ok({'in_corso': True})
        threading.Thread(target=self.smb_scansione, daemon=True).start()
        self.registra('archivio_smb', 'Aggiornamento dell\'indice avviato')
        return self._ok({'avviata': True})

    def smb_scansione(self):
        """Scansione leggera (anche di notte). Mai due insieme. Ritorna i metadati o None."""
        if not _BLOCCO.acquire(blocking=False):
            return None
        try:
            f = self._file_indice()
            p, _o, ok = self._smb_percorso()
            if not (f and p and ok):
                return None
            ind = smb.scansiona(p)
            meta = smb.salva_indice(f, ind, self.now().timestamp())
            _CACHE.clear()
            self.db.kv_set(KV_META, json.dumps(meta))
            return meta
        except Exception as e:      # noqa: BLE001
            self.log('archivio smb: scansione non riuscita (%s)' % type(e).__name__)
            return None
        finally:
            _BLOCCO.release()

    def _api_archivio_smb_imposta(self, args):
        """Sceglie la cartella dell'archivio (sotto /share, /media o archivi approvati in /config). Vuoto = ricerca automatica."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        raw = str(args.get('percorso') or '').strip()
        if not raw:
            self.db.q('DELETE FROM kv WHERE k=?', (KV_PERCORSO,))
            reale = None
        else:
            try:
                ok, reale = smb.con_timeout(lambda: smb.valida_percorso(raw))
            except smb.ErroreArchivio as e:
                return self._err(str(e))
            if not ok:
                return self._err('La cartella non risponde adesso.')
            self.db.kv_set(KV_PERCORSO, reale)
        self._azzera_indice()
        self.registra('archivio_smb', 'Cartella dell\'archivio in rete %s' % ('scelta' if reale else 'automatica'))
        return self._api_archivio_smb_stato({})

    def _azzera_indice(self):
        f = self._file_indice()
        _CACHE.clear()
        self.db.q('DELETE FROM kv WHERE k IN (?,?)', (KV_META, KV_MONITOR))
        if f:
            try:
                os.remove(f)        # e' il nostro indice nella cartella dati, mai un file della condivisione
            except OSError:
                pass

    def _api_archivio_smb_copie(self, args):
        """Accende o spegne «Salva copie qui»: le copie di sicurezza di Lio vengono copiate anche nella condivisione. Serve la conferma."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        attiva = args.get('attiva') is True
        if attiva:
            try:
                base = self._smb_base()
            except smb.ErroreArchivio as e:
                return self._err(str(e))
            if not os.access(base, os.W_OK):
                return self._err('La cartella e\' in sola lettura: non posso salvare copie qui.')
        self.db.kv_set(KV_COPIE, '1' if attiva else '0')
        self.registra('archivio_smb', 'Copie sull\'archivio in rete %s' % ('accese' if attiva else 'spente'))
        return self._api_archivio_smb_stato({})

    def smb_copie_notte(self):
        """Dopo la copia notturna: se «Salva copie qui» e' acceso, copia gli zip nuovi nella condivisione (mai sovrascrive o cancella)."""
        if self.db.kv_get(KV_COPIE) != '1':
            return 0
        try:
            base = self._smb_base()
            dati = getattr(self, 'data_dir', None) or self.settings.get('data_dir')
            cart = os.path.join(dati, 'backup')
            if not os.path.isdir(cart):
                return 0
            ok, n = smb.con_timeout(lambda: smb.copia_zip(cart, base), 300)
            if ok and n:
                self.registra('archivio_smb', '%d copie salvate anche sull\'archivio in rete' % n)
            return n if ok else 0
        except Exception as e:      # noqa: BLE001
            self.log('archivio smb: copie non riuscite (%s)' % type(e).__name__)
            return 0
