"""Allegati delle mail: elenco, anteprima immagini, archiviazione su MEGA (mixin di Assistant)."""
import json
import os
import re
import tempfile
import threading

import backup
import extra
import mega_struttura as ms
from core_base import in_corso_scaduto

TIPI_IMMAGINE = ('image/png', 'image/jpeg', 'image/gif', 'image/webp')
MAX_ANTEPRIMA = 2_000_000       # byte: oltre, niente anteprima
MAX_FILE_ARCHIVIO = 8_000_000   # byte per file
MAX_FILE_N = 4                  # file per archiviazione
MIN_INLINE = 20_000             # immagini incorporate piu' piccole (firme, loghi) escluse di default


def _immagine(a):
    t = (a.get('tipo') or '').lower()
    return t in TIPI_IMMAGINE or (t == 'image/jpg')


class AllegatiMixin(ms.StrutturaMixin):
    def _lista_allegati(self, gid):
        """Allegati letti da Graph senza contenuto, arricchiti con i flag usati dal pannello."""
        out = []
        for a in self.graph.allegati_elenco(gid):
            img = _immagine(a)
            troppo = a['dimensione'] > MAX_FILE_ARCHIVIO
            piccola_inline = a['inline'] and a['dimensione'] < MIN_INLINE
            out.append({'id': a['id'], 'nome': a['nome'], 'tipo': a['tipo'], 'dimensione': a['dimensione'],
                        'immagine': img, 'inline': a['inline'],
                        'anteprima': bool(img and a['dimensione'] <= MAX_ANTEPRIMA),
                        'troppo_grande': troppo,
                        'proposto': not troppo and not piccola_inline})
        n = 0
        for a in out:  # al massimo MAX_FILE_N file preselezionati
            if a['proposto']:
                n += 1
                a['proposto'] = n <= MAX_FILE_N
        return out

    def _info_mail_allegati(self, m, gid):
        """(allegati, immagini_esterne) per il dettaglio; errori di rete non rompono il dettaglio."""
        if not gid:
            return [], 0
        try:
            allegati = self._lista_allegati(gid)
        except Exception as ex:
            self.log('allegati errore: %s %s' % (type(ex).__name__, str(ex)[:160]))
            allegati = []
        try:
            ext = self.graph.immagini_esterne(gid) if hasattr(self.graph, 'immagini_esterne') else 0
        except Exception as ex:
            self.log('immagini esterne errore: %s %s' % (type(ex).__name__, str(ex)[:160]))
            ext = 0
        return allegati, ext

    # ----- anteprima di UNA immagine (sola lettura)
    def _api_mail_allegato(self, args):
        import base64
        m = self.db.one('SELECT * FROM messaggi WHERE key=?', (str(args.get('key') or ''),))
        gid = self._msg_graph(m) if m else None
        if not gid:
            return self._err('Non posso leggere gli allegati di questa mail.')
        aid = str(args.get('id') or '')
        if not aid:
            return self._err('Allegato non valido.')
        try:
            a = self.graph.allegato_dati_uno(gid, aid)
        except Exception as ex:
            self.log('anteprima errore: %s' % type(ex).__name__)
            return self._err('Non riesco a scaricare l\'immagine adesso.')
        tipo = 'image/jpeg' if a['tipo'] == 'image/jpg' else a['tipo']
        if tipo not in TIPI_IMMAGINE:
            return self._err('Questo allegato non e\' un\'immagine che posso mostrare.')
        if len(a['dati']) > MAX_ANTEPRIMA:
            return self._err('L\'immagine pesa troppo per l\'anteprima (oltre 2 MB).')
        return self._ok({'nome': a['nome'], 'tipo': tipo, 'inline': a['inline'],
                         'data_url': 'data:%s;base64,%s' % (tipo, base64.b64encode(a['dati']).decode('ascii'))})

    # ----- archiviazione su MEGA
    def _arch_stato(self, key):
        try:
            st = json.loads(self.db.kv_get('allegati_arch:' + key) or 'null')
        except ValueError:
            return None
        return None if in_corso_scaduto(st, self.now(), 20) else st  # interrotta da un riavvio: si puo' ripartire

    def _argomento_fornitore(self, m):
        """(argomento, fornitore, data) per la regola di cartella: argomento = tipo bolletta oppure 'Posta'."""
        b = self.db.one('SELECT tipo,fornitore,ricevuta FROM bollette WHERE msg_key=?', (m['key'],))
        if b and b['tipo']:
            return b['tipo'].capitalize(), b['fornitore'] or m['mittente'] or '', b['ricevuta'] or m['ricevuto']
        return 'Posta', m['mittente'] or '', m['ricevuto']

    def _candidate_archivio(self, m, nomi=None):
        """Candidate di cartella per gli allegati di una mail: (candidate, struttura_letta)."""
        if nomi is None:
            gid = self._msg_graph(m)
            try:
                nomi = [a['nome'] for a in self._lista_allegati(gid)] if gid else []
            except Exception:
                nomi = []
        return self.proponi_cartella_info(m, nomi)

    def _info_archivio(self, m, allegati):
        """Blocco 'archivio' del dettaglio mail: cartella proposta, candidate, stato. Mai errori verso il dettaglio."""
        if not allegati:
            return {'cartella': '', 'candidate': [], 'struttura_letta': True, 'stato': self._arch_stato(m['key'])}
        try:
            cand, letta = self._candidate_archivio(m, [a['nome'] for a in allegati])
        except Exception as ex:
            self.log('candidate cartella errore: %s' % type(ex).__name__)
            cand, letta = [{'percorso': ms.DEFAULT_CARTELLA, 'motivo': 'non sono sicuro: scegli tu la cartella',
                            'nuova': False, 'sicura': False}], False
        return {'cartella': cand[0]['percorso'],
                'candidate': [{'percorso': c['percorso'], 'motivo': c['motivo'], 'nuova': c['nuova']} for c in cand],
                'struttura_letta': letta, 'stato': self._arch_stato(m['key'])}

    def _cartella_allegati(self, m):
        """Cartella proposta su MEGA (la prima candidata)."""
        return self._candidate_archivio(m)[0][0]['percorso']

    def _archivia_allegati_ora(self, m, gid, ids, cartella):
        """Scarica e carica su MEGA, in `cartella`, gli allegati scelti. Sincrono: ritorna la lista dei percorsi remoti."""
        base_dati = self._dir_dati()
        arg, forn, data = self._argomento_fornitore(m)
        elenco = {a['id']: a for a in self._lista_allegati(gid)}
        scelti = [elenco[i] for i in ids if i in elenco and not elenco[i]['troppo_grande']][:MAX_FILE_N]
        if not scelti:
            raise RuntimeError('nessun allegato valido')
        fatti = []
        presenti = set(backup.elenca_remoto(base_dati, cartella))
        tmpdir = tempfile.mkdtemp(prefix='alleg_', dir=base_dati)
        try:
            for a in scelti:
                d = self.graph.allegato_dati_uno(gid, a['id'])
                if len(d['dati']) > MAX_FILE_ARCHIVIO:
                    continue
                nome = extra.nome_file_archivio(arg, forn, data, d['nome']).split('/', 1)[1]  # AAAA-MM_fornitore_nome.ext
                nome = extra.nome_libero(nome, presenti)
                presenti.add(nome)
                locale = os.path.join(tmpdir, 'f%d' % len(fatti))
                with open(locale, 'wb') as fh:
                    fh.write(d['dati'])
                backup.copia_file(base_dati, locale, cartella + '/' + nome)
                os.remove(locale)
                if nome not in backup.elenca_remoto(base_dati, cartella):
                    raise RuntimeError('il file non risulta su MEGA dopo il caricamento (%s)' % nome)
                fatti.append(cartella + '/' + nome)
        finally:
            for f in os.listdir(tmpdir):
                try:
                    os.remove(os.path.join(tmpdir, f))
                except OSError:
                    pass
            os.rmdir(tmpdir)
        if not fatti:
            raise RuntimeError('nessun file caricato (troppo grandi o vuoti)')
        return fatti

    def _archivia_allegati_task(self, key, gid, ids, cartella):
        m = self.db.one('SELECT * FROM messaggi WHERE key=?', (key,))
        try:
            fatti = self._archivia_allegati_ora(m, gid, ids, cartella)
            self.db.kv_set('allegati_arch:' + key, json.dumps(
                {'stato': 'fatto', 'cartella': cartella, 'file': fatti, 'quando': self.now().isoformat(timespec='seconds')}))
            try:
                self._ricorda_scelta_cartella(m, cartella)
                self._da_scegliere_togli(key)
            except Exception as ex:
                self.log('memoria cartella errore: %s' % type(ex).__name__)
            self.registra('allegati_archiviati', 'Allegati archiviati: %d file (%s)' % (len(fatti), (m['oggetto'] or '')[:60]))
        except Exception as ex:
            self.log('archivio allegati errore: %s' % str(ex)[:100])
            self.db.kv_set('allegati_arch:' + key, json.dumps({'stato': 'errore', 'testo': str(ex)[:100]}))
            self.registra('allegati_archiviati', 'Archiviazione allegati non riuscita (%s)' % (m['oggetto'] or '')[:60], 'errore')

    def _api_allegati_stato(self, args):
        """Stato leggero dell'ultima archiviazione di una mail (niente Graph, niente MEGA): per seguirne l'esito."""
        return self._ok({'stato': self._arch_stato(str(args.get('key') or ''))})

    def _avvia_archivio(self, key, gid, ids, cartella):
        self.db.kv_set('allegati_arch:' + key, json.dumps({'stato': 'in_corso', 'cartella': cartella, 'inizio': self.now().isoformat(timespec='seconds')}))
        t = threading.Thread(target=self._archivia_allegati_task, args=(key, gid, ids, cartella), daemon=True)
        self._thr_allegati = t
        t.start()

    def _api_allegati_archivia(self, args):
        """Carica su MEGA gli allegati scelti di UNA mail (copyto, mai delete/sync). Serve la conferma esplicita."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        key = str(args.get('key') or '')
        m = self.db.one('SELECT * FROM messaggi WHERE key=?', (key,))
        gid = self._msg_graph(m) if m else None
        if not gid:
            return self._err('Non posso leggere gli allegati di questa mail.')
        ids = args.get('ids')
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
            return self._err('Scegli almeno un allegato.')
        if len(ids) > MAX_FILE_N:
            return self._err('Al massimo %d file alla volta.' % MAX_FILE_N)
        cartella = ms.valida_percorso(args.get('cartella'))
        if not cartella:
            return self._err('Scegli una cartella di MEGA Docs.')
        base = self._dir_dati()
        pres, conf = backup.rclone_pronto(base) if base else (False, False)
        if not pres:
            return self._err('rclone non e\' installato sul Raspberry.')
        if not conf:
            return self._err('MEGA non e\' ancora configurato in rclone.')
        st = self._arch_stato(key)
        if st and st.get('stato') == 'in_corso':
            return self._err('Sto gia\' archiviando gli allegati di questa mail.')
        self._avvia_archivio(key, gid, ids, cartella)
        return self._ok({'msg': 'Archiviazione avviata.', 'cartella': cartella})

    # ----- mail con allegati che aspettano la scelta della cartella
    def _da_scegliere(self):
        try:
            v = json.loads(self.db.kv_get('allegati_da_scegliere') or '[]')
            return v if isinstance(v, list) else []
        except ValueError:
            return []

    def _da_scegliere_aggiungi(self, m):
        v = [x for x in self._da_scegliere() if x.get('key') != m['key']]
        v.append({'key': m['key'], 'oggetto': (m['oggetto'] or '')[:80]})
        self.db.kv_set('allegati_da_scegliere', json.dumps(v[-30:], ensure_ascii=False))

    def _da_scegliere_togli(self, key):
        v = self._da_scegliere()
        n = [x for x in v if x.get('key') != key]
        if len(n) != len(v):
            self.db.kv_set('allegati_da_scegliere', json.dumps(n, ensure_ascii=False))

    def allegati_riga_brief(self):
        v = self._da_scegliere()
        if not v:
            return None
        return 'Allegati da archiviare: scegli la cartella (%s).' % (
            '1 mail' if len(v) == 1 else '%d mail' % len(v))

    def _archivia_auto_pratica(self, pid):
        """Opzione automatica (spenta di default): alla chiusura di una pratica archivia da sola gli allegati proposti,
        ma solo in una cartella ricordata o con un motivo sicuro; altrimenti lascia l'avviso e non carica nulla."""
        try:
            if not self.setting('archivia_allegati_auto') or self.graph is None:
                return
            chiave = self.pratiche.chiave_messaggio(pid)
            m = self.db.one('SELECT * FROM messaggi WHERE key=?', (chiave,)) if chiave else None
            gid = self._msg_graph(m) if m else None
            base = self._dir_dati()
            if not gid or not base or not all(backup.rclone_pronto(base)):
                return
            st = self._arch_stato(m['key'])
            if st and st.get('stato') in ('in_corso', 'fatto'):
                return
            lista = self._lista_allegati(gid)
            ids = [a['id'] for a in lista if a['proposto']]
            if not ids:
                return
            cand, _letta = self._candidate_archivio(m, [a['nome'] for a in lista])
            sicura = next((c for c in cand if c['sicura']), None)
            if sicura is None:
                self._da_scegliere_aggiungi(m)
                self.registra('allegati_da_archiviare', 'Allegati da archiviare: scegli la cartella (%s)' % (m['oggetto'] or '')[:60], 'avviso')
                return
            self._avvia_archivio(m['key'], gid, ids, sicura['percorso'])
        except Exception as ex:
            self.log('archivio automatico errore: %s' % type(ex).__name__)
