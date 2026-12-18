"""Analisi dello storico: cio' che e' rimasto in sospeso: mixin di Assistant."""
import json
import re
import threading
from datetime import date, timedelta
from core_base import _ASK, _body_noquote, classify, clean_title, cross_key, in_corso_scaduto, normalize_subject, sanitize


class StoricoMixin:
    def storico_stato(self):
        try:
            st = json.loads(self.db.kv_get('storico') or '{}') or {'stato': 'mai'}
        except ValueError:
            return {'stato': 'mai'}
        return {'stato': 'mai'} if in_corso_scaduto(st, self.now(), 30) else st  # scansione interrotta da un riavvio

    def _storico_salva(self, d):
        self.db.kv_set('storico', json.dumps(d, ensure_ascii=False))

    def storico_scansiona(self, giorni=180, max_per_cartella=1500):
        """Legge Posta inviata + le altre cartelle e segnala le mail senza risposta.
        Non crea pratiche, non invia nulla, non sposta nulla."""
        g = self.graph
        today = self.now().date()
        da = (self.now() - timedelta(days=giorni)).isoformat(timespec='seconds')
        st = {'stato': 'in_corso', 'letti': 0, 'inizio': self.now().isoformat(timespec='seconds'),
              'giorni': giorni, 'candidati': []}
        self._storico_salva(st)
        try:
            inviate = g.mail_pages(da, 'sentitems', max_items=max_per_cartella)
            rif, per_oggetto = set(), {}
            for m in inviate:
                rif.update(re.findall(r'<[^>]+>', '%s %s' % (m.get('references', ''), m.get('in_reply_to', ''))))
                k = normalize_subject(m.get('subject', ''))
                per_oggetto.setdefault(k, []).append(((m.get('date') or ''), (m.get('to') or '').lower()))
            cartelle = [('inbox', 'Posta in arrivo')]
            try:
                esclusi = self.CARTELLE_ESCLUSE | {'inbox', 'posta in arrivo'}
                for f in g.list_folders_tree():
                    radice = f['nome'].split('/')[0].strip().lower()
                    if radice not in esclusi and f['nome'].strip().lower() not in esclusi:
                        cartelle.append((f['id'], f['nome']))
            except Exception as e:
                self.log('storico: elenco cartelle non riuscito: %s' % type(e).__name__)
                cartelle.append(('archive', 'Archivio'))
            cand = []
            ricevute = {}
            st['cartelle'] = 0
            for cid, cnome in cartelle:
                try:
                    mails = g.mail_pages(da, cid, max_items=max_per_cartella)
                except Exception as e:
                    self.log('storico: cartella non letta: %s' % type(e).__name__)
                    continue
                st['cartelle'] += 1
                for m in mails:
                    st['letti'] += 1
                    ricevute.setdefault(normalize_subject(m.get('subject', '')), []).append(
                        ((m.get('date') or ''), (m.get('from_addr') or '')))
                    c = self._storico_valuta(m, today, rif, per_oggetto)
                    if c:
                        cand.append(c)
                self._storico_salva(dict(st, candidati=[]))
            st['inviate'] = len(inviate)
            for m in inviate:
                c = self._storico_attesa(m, today, ricevute)
                if c:
                    cand.append(c)
            cand.sort(key=lambda c: (c['scadenza'] or '9999', c['ricevuta']), reverse=False)
            vistw = set()
            finali = []
            for c in cand:
                if c['key'] in vistw:
                    continue
                vistw.add(c['key'])
                finali.append(c)
            st.update(stato='finito', candidati=finali[:40], totale=len(finali),
                      fine=self.now().isoformat(timespec='seconds'))
        except Exception as e:
            self.log('storico errore: %s' % type(e).__name__)
            st.update(stato='errore', candidati=[])
        self._storico_salva(st)
        return st

    def _storico_valuta(self, m, today, rif, per_oggetto):
        key = 'outlook:%s' % m.get('uid')
        if self.db.one('SELECT key FROM messaggi WHERE key=?', (key,)):
            return None
        cl = classify(m, today)
        if cl['categoria'] != 'pratica':
            return None
        if not (cl['richiede_risposta'] or cl['scadenza']):
            return None
        if m.get('message_id') and m['message_id'] in rif:
            return None
        k = normalize_subject(m.get('subject', ''))
        for data, a in per_oggetto.get(k, []):
            if data >= (m.get('date') or '') and (m.get('from_addr') or '?') in a:
                return None
        motivo = []
        if cl['richiede_risposta']:
            motivo.append('sembra aspettare una tua risposta')
        if cl['scadenza']:
            motivo.append('scadenza %s' % cl['scadenza'].isoformat())
        meta = {'from_addr': m.get('from_addr', ''), 'reply_to': m.get('reply_to', ''),
                'message_id': m.get('message_id', ''), 'references': m.get('references', ''),
                'subject': m.get('subject', ''), 'graph_id': m.get('graph_id'),
                'uid': m.get('uid'), 'to': m.get('to', ''), 'account': 'outlook'}
        self.db.q('INSERT OR IGNORE INTO messaggi VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                  (key, cross_key(m), 'outlook', str(m.get('uid')), m.get('from_name', ''),
                   m.get('from_addr', ''), m.get('subject', ''), m.get('date', ''), 'storico',
                   sanitize(m.get('body', '')), json.dumps(meta, ensure_ascii=False), None))
        return {'key': key, 'titolo': clean_title(m.get('subject') or '(senza oggetto)'),
                'mittente': m.get('from_name') or m.get('from_addr') or '',
                'ricevuta': (m.get('date') or '')[:10],
                'scadenza': cl['scadenza'].isoformat() if cl['scadenza'] else None,
                'motivo': ' e '.join(motivo)}

    def _storico_attesa(self, m, today, ricevute):
        """Mail inviata da me con una domanda a cui nessuno ha ancora risposto."""
        key = 'outlook:%s' % m.get('uid')
        if self.db.one('SELECT key FROM messaggi WHERE key=?', (key,)):
            return None
        data = (m.get('date') or '')[:10]
        try:
            eta = (today - date.fromisoformat(data)).days
        except ValueError:
            return None
        if eta > 45 or eta < 0:
            return None
        corpo = _body_noquote(m.get('body', ''))
        if not ('?' in corpo or _ASK.search(corpo)):
            return None
        dest = [a.strip().lower() for a in (m.get('to') or '').split(',') if a.strip()]
        if not dest:
            return None
        for d, da in ricevute.get(normalize_subject(m.get('subject', '')), []):
            if d >= (m.get('date') or '') and da in dest:
                return None
        meta = {'direzione': 'inviata', 'from_addr': '', 'reply_to': '', 'message_id': m.get('message_id', ''),
                'references': m.get('references', ''), 'subject': m.get('subject', ''),
                'graph_id': m.get('graph_id'), 'uid': m.get('uid'), 'to': m.get('to', ''), 'account': 'outlook'}
        self.db.q('INSERT OR IGNORE INTO messaggi VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                  (key, cross_key(m), 'outlook', str(m.get('uid')), 'Io', '', m.get('subject', ''),
                   m.get('date', ''), 'storico', sanitize(m.get('body', '')),
                   json.dumps(meta, ensure_ascii=False), None))
        return {'key': key, 'titolo': clean_title(m.get('subject') or '(senza oggetto)'),
                'mittente': 'A: ' + (m.get('to') or '')[:60], 'ricevuta': data, 'scadenza': None,
                'motivo': 'hai scritto tu e non vedo risposte (%d giorni)' % eta, 'tipo': 'attesa'}

    def _api_storico_avvia(self, args):
        if self.graph is None:
            return self._err('Outlook non collegato.')
        if self.storico_stato().get('stato') == 'in_corso':
            return self._ok({'stato': 'in_corso'})
        import threading
        giorni = args.get('giorni')
        giorni = giorni if isinstance(giorni, int) and 7 <= giorni <= 730 else 180
        threading.Thread(target=self.storico_scansiona, args=(giorni,), daemon=True).start()
        return self._ok({'stato': 'in_corso'})

    def _api_storico_stato(self, args):
        return self._ok(self.storico_stato())

    def _api_storico_aggiungi(self, args):
        key = str(args.get('key') or '')
        r = self.db.one("SELECT * FROM messaggi WHERE key=? AND categoria='storico'", (key,))
        if not r:
            return self._err('Non trovo questa mail.')
        meta = json.loads(r['meta'])
        if meta.get('direzione') == 'inviata':
            pid = self.pratiche.crea(clean_title(r['oggetto'])[:90], 'Aspetto una risposta da %s' % (meta.get('to') or '')[:60],
                                     key, 'outlook', None, None, 'media', 0, 'in_attesa')
            self.db.q("UPDATE messaggi SET categoria='info', pratica_id=? WHERE key=?", (pid, key))
            self._storico_togli(key)
            return self._ok({'id': pid})
        m = {'uid': r['uid'], 'message_id': meta.get('message_id', ''), 'from_name': r['mittente'],
             'from_addr': r['mittente_addr'], 'reply_to': meta.get('reply_to', ''),
             'subject': r['oggetto'], 'date': r['ricevuto'], 'body': r['corpo'] or '',
             'list_unsubscribe': False, 'references': meta.get('references', ''),
             'in_reply_to': '', 'to': meta.get('to', ''), 'attachments': [],
             'graph_id': meta.get('graph_id')}
        self.db.q('DELETE FROM messaggi WHERE key=?', (key,))
        pid = self._ingest_one('outlook', m, self.now(), self.now().date())
        self._storico_togli(key)
        if not pid:
            return self._err('Non e\' diventata una pratica.')
        return self._ok({'id': pid})

    def _api_storico_ignora(self, args):
        key = str(args.get('key') or '')
        self.db.q("UPDATE messaggi SET categoria='info' WHERE key=? AND categoria='storico'", (key,))
        self._storico_togli(key)
        return self._ok({})

    def _storico_togli(self, key):
        st = self.storico_stato()
        st['candidati'] = [c for c in st.get('candidati', []) if c.get('key') != key]
        self._storico_salva(st)
