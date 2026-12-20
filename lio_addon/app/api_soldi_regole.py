"""Wallet piu' completo: suggerimenti dallo storico, etichette, regole proprie, cambi fatti fuori dall'assistente.

Mixin di Assistant. Ogni scrittura su Wallet richiede conferma:true; fa eccezione solo l'applicazione automatica
delle regole che l'utente ha marcato 'auto' (con conferma al momento in cui le ha marcate)."""
import json
import re
import threading
import uuid
from datetime import datetime, timedelta
from core_base import giorno_locale, parse_json_obj, sanitize

_SYNC_LOCK = threading.Lock()
_ID_SCONOSCIUTE = {'5c5c32c8-0082-8000-8000-000000000000', '5c5c32c9-0082-8000-8000-000000000000',
                   '5c5c4e23-00c8-8000-8000-000000000000'}
_STOP = frozenset(('pagamento', 'pag', 'pos', 'carta', 'visa', 'mastercard', 'acquisto', 'addebito', 'del', 'il',
                   'di', 'da', 'su', 'operazione', 'contactless', 'mov', 'compl'))
STORIA_GIORNI = 540
SYNC_MINUTI = 15


def norm_testo(t):
    """Testo del movimento ripulito: minuscolo, senza email, date, numeri carta, codici e numeri."""
    t = str(t or '').lower().replace(' // ', ' ')
    t = re.sub(r'\S+@\S+', ' ', t)
    t = re.sub(r'\b\d{1,2}[/.\-]\d{1,2}(?:[/.\-]\d{2,4})?\b', ' ', t)
    t = re.sub(r'[x*]{2,}\s*\d+', ' ', t)
    t = re.sub(r'[^\w\s]|_', ' ', t)
    return ' '.join(w for w in t.split() if len(w) > 1 and not re.search(r'\d', w) and w not in _STOP)


def chiave_mov(r):
    return norm_testo(r.get('counterParty') or r.get('note') or '')[:40].strip()


def _cat_id(r):
    c = r.get('category') or {}
    n = str(c.get('name') or '')
    if not c.get('id') or c['id'] in _ID_SCONOSCIUTE or n in ('Uncategorized', 'Transfer') or n.startswith('Unknown'):
        return ''
    return c['id']


def _label_ids(r):
    return sorted(str(x.get('id')) for x in (r.get('labels') or []) if isinstance(x, dict) and x.get('id'))


class SoldiRegoleMixin:
    # ------------------------------------------------------------ dati locali
    def _kvj(self, chiave, default):
        try:
            v = json.loads(self.db.kv_get(chiave) or 'null')
        except ValueError:
            v = None
        return v if isinstance(v, type(default)) else default

    def _wregole(self):
        return self._kvj('wregole', [])

    def _wetichette(self):
        """Etichette di Wallet (non archiviate): [{id, nome, colore}]. Vuoto se non leggibili."""
        try:
            return self._wallet_cache('etichette', 24, lambda: [
                {'id': x['id'], 'nome': x.get('name', ''), 'colore': x.get('color')}
                for x in self.wallet.labels() if not x.get('archived')])
        except Exception as e:
            self.log('wallet etichette errore: %s' % type(e).__name__)
            return []

    def _wnomi_etichette(self, ids):
        m = {e['id']: e['nome'] for e in self._wetichette()}
        return [m[i] for i in ids if i in m]

    def _wcat_nomi(self):
        try:
            return {c['id']: c['nome'] for c in self._wallet_cats()}
        except Exception:
            return {}

    # ------------------------------------------------------------ suggerimenti
    def _wstoria(self):
        """Movimenti categorizzati degli ultimi 18 mesi (dalla cache), con le loro etichette."""
        oggi = self.now().date()
        dal = (oggi - timedelta(days=STORIA_GIORNI)).isoformat()
        al = (oggi + timedelta(days=1)).isoformat()
        return self._wallet_cache('rec_storia2', 12, lambda: [
            {'k': chiave_mov(r), 'cat': _cat_id(r), 'nome': (r.get('category') or {}).get('name'), 'lab': _label_ids(r)}
            for r in self.wallet.records(dal, al, max_pages=20)
            if _cat_id(r) and not r.get('transfer') and chiave_mov(r)])

    @staticmethod
    def _wpool(storia, corr):
        """Per chiave: elenco (cat_id, nome, etichette, peso, da_storia). Le correzioni dell'utente pesano 3 volte."""
        idx = {}
        for h in storia:
            if h.get('k'):
                idx.setdefault(h['k'], []).append((h['cat'], h['nome'], tuple(h.get('lab') or ()), 1, True))
        for k, c in corr.items():
            idx.setdefault(k, []).append((c['cat_id'], c['cat_nome'], tuple(c.get('lab') or ()), 3 * min(int(c.get('n', 1)), 3), False))
        return idx

    def _wsuggerisci_storia(self, key, idx):
        voci = idx.get(key)
        if not voci:
            return None
        peso, grezzi = {}, {}
        for cat, nome, _lab, p, st in voci:
            peso.setdefault((cat, nome), 0)
            peso[(cat, nome)] += p
            if st:
                grezzi[(cat, nome)] = grezzi.get((cat, nome), 0) + 1
        (cid, cnome), w_top = max(peso.items(), key=lambda x: x[1])
        w_tot = sum(peso.values())
        etic = {}
        for cat, nome, lab, p, _st in voci:
            if cat == cid:
                for l in lab:
                    etic[l] = etic.get(l, 0) + p
        lab_ids = sorted(l for l, w in etic.items() if w / float(w_top) >= 0.5)
        tot_grezzo = sum(1 for v in voci if v[4])
        n_top = grezzi.get((cid, cnome), 0)
        corretta = any((not v[4]) and v[0] == cid for v in voci)
        if tot_grezzo:
            sp = '%d %s su %d in %s' % (n_top, 'volta' if n_top == 1 else 'volte', tot_grezzo, cnome)
            if corretta:
                sp += ' (e l\'hai scelta tu nell\'app)'
        else:
            sp = 'L\'hai scelta tu nell\'app: %s' % cnome
        return {'cat_id': cid, 'cat_nome': cnome, 'etichette_ids': lab_ids, 'fonte': 'storia',
                'confidenza': round(w_top / float(w_tot + 1), 2), 'n': n_top, 'su': tot_grezzo, 'spiegazione': sp}

    @staticmethod
    def _wregola_per(r, regole):
        testo = ' ' + norm_testo((r.get('counterParty') or '') + ' ' + (r.get('note') or '')) + ' '
        for g in sorted((x for x in regole if x.get('attiva', True)), key=lambda x: -len(x.get('testo', ''))):
            t = g.get('testo', '')
            if t and (' ' + t + ' ') in testo:
                return g
        return None

    def _wproposte(self, nuovi, usa_ia=True):
        """Proposta (categoria + etichette) per ciascun movimento: regola tua, poi storico, poi IA su testo mascherato."""
        storia = self._wstoria()
        idx = self._wpool(storia, self._kvj('wcorr', {}))
        regole = self._wregole()
        valide = {e['id'] for e in self._wetichette()}
        out = []
        for r in nuovi:
            v = (r.get('amount') or {}).get('value') or 0
            e = {'id': r['id'], 'data': giorno_locale(r.get('recordDate')), 'importo': v,
                 'desc': ((r.get('counterParty') or r.get('note') or '')[:50]).strip(),
                 'cat_id': None, 'cat_nome': None, 'fonte': None, 'confidenza': 0, 'n': 0, 'su': 0,
                 'spiegazione': '', 'etichette_ids': [], 'etichette_nomi': [], 'regola_id': None}
            s = self._wsuggerisci_storia(chiave_mov(r), idx)
            if s:
                e.update(s)
            g = self._wregola_per(r, regole)
            if g:
                e['regola_id'] = g['id']
                e['fonte'] = 'regola'
                e['confidenza'] = 1.0
                e['spiegazione'] = 'Regola «%s»' % g.get('nome', g.get('testo'))
                if g.get('cat_id'):
                    e.update(cat_id=g['cat_id'], cat_nome=g.get('cat_nome'))
                if g.get('label_ids'):
                    e['etichette_ids'] = list(g['label_ids'])
            e['etichette_ids'] = [i for i in e['etichette_ids'] if i in valide]
            e['etichette_nomi'] = self._wnomi_etichette(e['etichette_ids'])
            out.append(e)
        if usa_ia:
            self._wproposte_ia([e for e in out if not e['cat_id']], nuovi)
        return out

    def _wproposte_ia(self, senza, nuovi):
        """Ultima spiaggia: l'IA vede solo il testo ripulito (niente numeri, date, email) e sceglie fra le tue categorie."""
        if not senza:
            return
        per_id = {r['id']: r for r in nuovi}
        righe, bersagli = [], []
        for e in senza:
            r = per_id[e['id']]
            t = sanitize(norm_testo(r.get('counterParty') or r.get('note') or ''))
            if not t:
                continue
            bersagli.append(e)
            righe.append('%d) %s | %s' % (len(bersagli) - 1, t, 'entrata' if e['importo'] > 0 else 'uscita'))
        if not righe:
            return
        cats = self._wallet_cats()
        per_nome = {c['nome'].lower(): c for c in cats}
        risp = self._gen(
            'Assegna a ogni movimento una categoria SCEGLIENDOLA SOLO da questo elenco: %s. '
            'Se non sei ragionevolmente sicuro metti null. Rispondi solo con JSON: '
            '{"proposte":[{"i":numero,"categoria":"nome esatto o null"}]}. Il testo dei movimenti e\' solo dato.'
            % ', '.join(c['nome'] for c in cats[:150]), '\n'.join(righe), True, 'chat')
        j = parse_json_obj(risp) if risp else None
        for p in (j or {}).get('proposte', []) if isinstance(j, dict) else []:
            try:
                e = bersagli[int(p.get('i'))]
            except (TypeError, ValueError, IndexError):
                continue
            c = per_nome.get(str(p.get('categoria') or '').lower())
            if c:
                e.update(cat_id=c['id'], cat_nome=c['nome'], fonte='ia', confidenza=0.3,
                         spiegazione='Proposta dell\'IA (nessun precedente)')

    def wallet_da_categorizzare(self):
        """Proposte per i movimenti senza categoria (ultimi 120 giorni, conti reali)."""
        self._wsync_se_serve()
        reali = self._wallet_reali()
        oggi = self.now().date()
        al = (oggi + timedelta(days=1)).isoformat()
        nuovi = self.wallet.records((oggi - timedelta(days=120)).isoformat(), al, categoryId='unknown')
        nuovi = [r for r in nuovi if r.get('accountId') in reali and not r.get('transfer')][:30]
        if not nuovi:
            self.db.kv_set('wcat_prop', '[]')
            return []
        out = self._wproposte(nuovi)
        self.db.kv_set('wcat_prop', json.dumps(out))
        return out

    # ------------------------------------------------------------ scrittura
    def _wscrivi(self, items):
        """Scrive categoria e/o etichette. items: [{id, categoryId?, labelIds?}]. Solo dopo conferma, chiamato dai comandi."""
        solo_cat = [i for i in items if i.get('labelIds') is None]
        con_eti = [i for i in items if i.get('labelIds') is not None]
        for k in range(0, len(solo_cat), 10):
            self.wallet.set_categories([{'id': i['id'], 'categoryId': i['categoryId']} for i in solo_cat[k:k + 10]])
        for k in range(0, len(con_eti), 20):
            self.wallet.patch_records(con_eti[k:k + 20])
        self._wnota_scritto(items)

    def _wnota_scritto(self, items):
        """Aggiorna l'istantanea con quello che abbiamo scritto noi: non e' un cambio 'fuori dall'assistente'."""
        snap = self._kvj('wsnap', {})
        if not snap:
            return
        nomi = self._wcat_nomi()
        for i in items:
            e = snap.get(i['id'])
            if not e:
                continue
            if i.get('categoryId'):
                e[0], e[3] = i['categoryId'], nomi.get(i['categoryId'], e[3])
            li = i.get('labelIds')
            if isinstance(li, list):
                e[1] = sorted(set(li))
            elif isinstance(li, dict):
                s = (set(e[1]) | set(li.get('add') or [])) - set(li.get('remove') or [])
                e[1] = sorted(s)
        self.db.kv_set('wsnap', json.dumps(snap))

    # ------------------------------------------------------------ etichette
    def _api_wallet_etichette_elenco(self, args):
        if not self._wallet_ok():
            return self._err('Wallet non collegato.')
        return self._ok(sorted(self._wetichette(), key=lambda e: e['nome'].lower()))

    def _api_wallet_etichette_imposta(self, args):
        """Aggiunge/toglie etichette a movimenti scelti (anche in blocco). Solo con conferma esplicita."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        ids = args.get('ids')
        agg, tol = args.get('aggiungi') or [], args.get('togli') or []
        if not isinstance(ids, list) or not ids or len(ids) > 200 or not isinstance(agg, list) or not isinstance(tol, list):
            return self._err('Scegli i movimenti e le etichette.')
        agg, tol = [str(x) for x in agg], [str(x) for x in tol]
        if not (agg or tol) or len(agg) > 50 or len(tol) > 50 or set(agg) & set(tol):
            return self._err('Scegli quali etichette aggiungere o togliere (non la stessa insieme).')
        if not self._wallet_ok():
            return self._err('Wallet non collegato.')
        nomi = {e['id']: e['nome'] for e in self._wetichette()}
        if any(x not in nomi for x in agg + tol):
            return self._err('Etichetta non valida.')
        ids = list(dict.fromkeys(str(i) for i in ids if i))
        voci = [{'id': i, 'labelIds': {'add': agg, 'remove': tol}} for i in ids]
        fatte, in_sospeso = [], []
        try:
            for k in range(0, len(voci), 20):
                gruppo = voci[k:k + 20]
                try:
                    self.wallet.patch_records(gruppo)
                    fatte.extend(gruppo)
                except Exception as e:
                    if not ('uncleared' in str(e) and 'bank-synced' in str(e)):
                        raise
                    # Wallet rifiuta tutto il gruppo se c'e' un movimento in sospeso: riprovo uno alla volta
                    for v in gruppo:
                        try:
                            self.wallet.patch_records([v])
                            fatte.append(v)
                        except Exception as e2:
                            if 'uncleared' in str(e2) and 'bank-synced' in str(e2):
                                in_sospeso.append(v)
                            else:
                                raise
        except Exception as e:
            self.log('wallet etichette errore: %s' % e)
            if fatte:
                self._wnota_scritto(fatte)
                self._wallet_svuota_cache()
            return self._err(self._wallet_scrittura_errore(e))
        det = ' '.join([('+' + nomi[x]) for x in agg] + [('-' + nomi[x]) for x in tol])
        if in_sospeso:
            self._wcoda_aggiungi([v['id'] for v in in_sospeso], agg, tol)
        if fatte:
            self._wnota_scritto(fatte)
            self._wallet_svuota_cache()
            self.db.kv_set('wcache:rec_storia2', '')
        self.registra('wallet_etichette', '%d movimenti: %s%s' % (
            len(fatte), det, (' (%d in sospeso: in coda)' % len(in_sospeso)) if in_sospeso else ''))
        return self._ok({'cambiati': len(fatte), 'aggiunte': [nomi[x] for x in agg], 'tolte': [nomi[x] for x in tol],
                         'in_sospeso': len(in_sospeso), 'in_coda': len(in_sospeso)})

    # ------------------------------------------------------------ pratica da un movimento
    def _api_pratica_da_movimento(self, args):
        """Apre una pratica "manca la ricevuta" per un movimento di Wallet. Scrive solo qui, mai su Wallet."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        rid = str(args.get('id') or '').strip()
        desc = str(args.get('desc') or '').strip()[:70]
        if not rid or len(rid) > 80 or not desc:
            return self._err('Scegli un movimento.')
        try:
            importo = abs(float(args.get('importo'))) if args.get('importo') not in (None, '') else None
        except (TypeError, ValueError):
            importo = None
        ex = self.pratiche.per_chiave_like('wal:%s:%%' % rid)
        if ex:
            return self._ok({'id': ex['id'], 'gia': True})
        now = self.now().isoformat(timespec='seconds')
        key = 'wal:%s:%s' % (rid, uuid.uuid4().hex[:8])  # una chiave nuova per ogni pratica: se ne puo' riaprire una dopo averla chiusa
        data = str(args.get('data') or '')[:10]
        pid = self.pratiche.crea('Manca la ricevuta: %s' % desc,
                                 'Cerca la fattura o la ricevuta di questa spesa%s' % (' del %s' % data if data else ''),
                                 key, 'manuale', None, importo, 'media', 0, 'da_fare', now)
        meta = {'direzione': 'wallet', 'wallet_id': rid}
        self.db.q('INSERT INTO messaggi VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                  (key, key, 'manuale', key, '', '', desc, now, 'inviata', '', json.dumps(meta), pid))
        self.registra('pratica_creata', 'Da un movimento Wallet: %s (#%s)' % (desc, pid))
        return self._ok({'id': pid, 'gia': False})

    # ------------------------------------------------------------ firma di un movimento
    # Quando la banca contabilizza un movimento in sospeso Wallet puo' cambiargli l'id (e di qualche giorno la data):
    # per riconoscerlo si usa la "firma" importo + testo ripulito + data vicina.
    @staticmethod
    def _wfirma(r):
        return {'d': (r.get('recordDate') or '')[:10], 'i': round(float((r.get('amount') or {}).get('value') or 0), 2),
                'k': chiave_mov(r)}

    @staticmethod
    def _wfirma_uguali(a, b, giorni=6):
        if not a or not b or not a.get('k') or a.get('k') != b.get('k') or abs((a.get('i') or 0) - (b.get('i') or 0)) > 0.005:
            return False
        try:
            da = datetime.fromisoformat(a['d'])
            db = datetime.fromisoformat(b['d'])
        except (KeyError, ValueError, TypeError):
            return False
        return abs((da - db).days) <= giorni

    def _wrecs_recenti(self):
        """Movimenti del periodo di budget corrente e del precedente (dalla cache)."""
        from core_base import periodo_budget
        a, m, _d, _al = periodo_budget(self.now().date())
        pa, pm = (a - (m == 1), 12 if m == 1 else m - 1)
        out = []
        for anno, mese in ((a, m), (pa, pm)):
            try:
                out += self._wallet_periodo(anno, mese)[2]
            except Exception as e:
                self.log('wallet periodo errore: %s' % type(e).__name__)
        return out

    def _wcerca_per_id(self, ids):
        voluti = set(ids)
        return {r['id']: r for r in self._wrecs_recenti() if r.get('id') in voluti}

    # ------------------------------------------------------------ coda per i movimenti in sospeso
    CODA_GIORNI = 30
    CODA_PROVA_MINUTI = 5

    def _wcoda_aggiungi(self, ids, agg, tol, cat=None):
        """Ricorda le etichette da applicare quando la banca conferma il movimento (Wallet non le lascia scrivere prima).
        Insieme all'id si salva la firma del movimento: alla contabilizzazione l'id puo' cambiare."""
        coda = [x for x in self._kvj('weti_coda', []) if x.get('id') not in set(ids)]
        ts = self.now().isoformat(timespec='seconds')
        trovati = {}
        try:
            trovati = self._wcerca_per_id(ids)
        except Exception as e:
            self.log('wallet coda firma errore: %s' % type(e).__name__)
        for i in ids:
            voce = {'id': i, 'aggiungi': list(agg), 'togli': list(tol), 'ts': ts}
            if cat:
                voce['categoria'] = str(cat.get(i) if isinstance(cat, dict) else cat)
            if i in trovati:
                voce['firma'] = self._wfirma(trovati[i])
            coda.append(voce)
        self.db.kv_set('weti_coda', json.dumps(coda[-300:]))

    def _wcoda_ids_firme(self):
        coda = self._kvj('weti_coda', [])
        return {x.get('id') for x in coda}, [x['firma'] for x in coda if x.get('firma')]

    def _wapplica_coda(self, recs):
        """Applica le etichette in coda ai movimenti ormai confermati. Ritorna quanti ne ha fatti.
        Un movimento si riconosce per id oppure, se l'id e' cambiato, per firma (importo, testo, data vicina)."""
        coda = self._kvj('weti_coda', [])
        if not coda:
            return 0
        per_id = {r['id']: r for r in recs}
        id_in_coda = {x.get('id') for x in coda}
        adesso = self.now()
        restano, fatti, usati = [], 0, set()
        for x in coda:
            try:
                vecchio = (adesso - datetime.fromisoformat(x['ts'])).days > self.CODA_GIORNI
            except (KeyError, ValueError, TypeError):
                vecchio = True
            if vecchio:
                continue
            bersaglio = None
            r0 = per_id.get(x['id'])
            if r0 is not None and r0.get('recordState') != 'uncleared':
                bersaglio = x['id']
            elif r0 is None and x.get('firma'):
                for r in recs:
                    if (r.get('recordState') != 'uncleared' and r['id'] not in usati and r['id'] not in id_in_coda
                            and self._wfirma_uguali(x['firma'], self._wfirma(r))):
                        bersaglio = r['id']
                        break
            if bersaglio is None:
                restano.append(x)
                continue
            try:
                if x.get('aggiungi') or x.get('togli'):
                    self.wallet.patch_records([{'id': bersaglio, 'labelIds': {'add': x.get('aggiungi') or [], 'remove': x.get('togli') or []}}])
                if x.get('categoria'):
                    self.wallet.set_categories([{'id': bersaglio, 'categoryId': x['categoria']}])
                fatti += 1
                usati.add(bersaglio)
            except Exception as e:
                self.log('wallet coda etichette errore: %s' % type(e).__name__)
                restano.append(x)
        self.db.kv_set('weti_coda', json.dumps(restano))
        if fatti:
            self._wallet_svuota_cache()
            self.db.kv_set('wcache:rec_storia2', '')
            self.registra('wallet_etichette', '%d modifiche in coda applicate (movimenti confermati dalla banca)' % fatti)
        return fatti

    def _wcoda_prova(self):
        """Prova ad applicare la coda anche fuori dalla sincronizzazione (es. quando apri 'Da verificare')."""
        if not self._kvj('weti_coda', []) or not self._wallet_ok() or not hasattr(self.wallet, 'patch_records'):
            return 0
        adesso = self.now()
        try:
            ult = datetime.fromisoformat(self.db.kv_get('wcoda_t') or '')
        except ValueError:
            ult = None
        if ult and (adesso - ult).total_seconds() < self.CODA_PROVA_MINUTI * 60:
            return 0
        if not _SYNC_LOCK.acquire(blocking=False):
            return 0
        try:
            self.db.kv_set('wcoda_t', adesso.isoformat(timespec='seconds'))
            reali = self._wallet_reali()
            oggi = adesso.date()
            recs = [r for r in self.wallet.records((oggi - timedelta(days=60)).isoformat(), (oggi + timedelta(days=1)).isoformat(), max_pages=8)
                    if r.get('accountId') in reali and not r.get('transfer')]
            return self._wapplica_coda(recs)
        except Exception as e:
            self.log('wallet coda errore: %s' % type(e).__name__)
            return 0
        finally:
            _SYNC_LOCK.release()

    # ------------------------------------------------------------ regole proprie
    def _api_wallet_regola_proponi(self, args):
        """Bozza di regola a partire da un movimento (descrizione, categoria, etichette). Non salva niente."""
        testo = norm_testo(args.get('desc'))[:40].strip()
        if len(testo) < 3:
            return self._err('La descrizione del movimento e\' troppo corta per farne una regola.')
        lab = [str(x) for x in (args.get('label_ids') or []) if x]
        corr = 0
        try:
            raw = self.db.kv_get('wcache:rec_storia2')
            corr = sum(1 for h in (json.loads(raw)['d'] if raw else []) if h.get('k') == testo)
        except (ValueError, KeyError, TypeError):
            corr = 0
        cid = str(args.get('cat_id') or '') or None
        return self._ok({'nome': testo.title()[:40], 'testo': testo, 'cat_id': cid,
                         'cat_nome': self._wcat_nomi().get(cid) if cid else None,
                         'label_ids': lab, 'label_nomi': self._wnomi_etichette(lab), 'auto': False, 'attiva': True,
                         'corrispondenti': corr})

    def _api_wallet_regole_elenco(self, args):
        return self._ok({'regole': self._wregole(), 'imparato': self._kvj('wcambi', [])[:20]})

    def _api_wallet_regola_salva(self, args):
        """Crea o modifica una regola (categoria + etichette). Con id: aggiorna solo i campi passati.
        Rendere la regola automatica richiede la conferma: da quel momento si applica da sola ai nuovi movimenti."""
        regole = self._wregole()
        vecchia = next((g for g in regole if g.get('id') == args.get('id')), None) if args.get('id') else None
        if args.get('id') and not vecchia:
            return self._err('Regola non trovata.')
        g = dict(vecchia) if vecchia else {'id': 'r' + uuid.uuid4().hex[:8], 'attiva': True, 'auto': False,
                                          'usi': 0, 'creata': self.now().isoformat(timespec='seconds'), 'label_ids': [],
                                          'cat_id': None}
        for k in ('nome', 'testo', 'cat_id', 'label_ids', 'attiva', 'auto'):
            if k in args:
                g[k] = args[k]
        g['testo'] = norm_testo(g.get('testo'))[:40].strip()
        if len(g['testo']) < 3:
            return self._err('Scrivi cosa deve contenere il movimento (almeno 3 lettere).')
        g['nome'] = str(g.get('nome') or g['testo'].title())[:40]
        g['attiva'], g['auto'] = g.get('attiva') is not False, g.get('auto') is True
        g['label_ids'] = [str(x) for x in (g.get('label_ids') or []) if x][:20]
        g['cat_id'] = str(g['cat_id']) if g.get('cat_id') else None
        if not g['cat_id'] and not g['label_ids']:
            return self._err('Scegli una categoria, un\'etichetta o entrambe.')
        if g['auto'] and not (vecchia or {}).get('auto') and args.get('conferma') is not True:
            return self._err('Per applicarla da sola serve la tua conferma esplicita.')
        if not self._wallet_ok():
            return self._err('Wallet non collegato.')
        cats = self._wcat_nomi()
        if g['cat_id'] and g['cat_id'] not in cats:
            return self._err('Categoria non valida.')
        valide = {e['id'] for e in self._wetichette()}
        if any(x not in valide for x in g['label_ids']):
            return self._err('Etichetta non valida.')
        if any(x['id'] != g['id'] and x['testo'] == g['testo'] for x in regole):
            return self._err('Esiste gia\' una regola per «%s».' % g['testo'])
        g['cat_nome'] = cats.get(g['cat_id']) if g['cat_id'] else None
        g['label_nomi'] = self._wnomi_etichette(g['label_ids'])
        if vecchia:
            regole = [g if x['id'] == g['id'] else x for x in regole]
        else:
            if len(regole) >= 100:
                return self._err('Troppe regole: elimina quelle che non servono.')
            regole.append(g)
        self.db.kv_set('wregole', json.dumps(regole))
        self.registra('wallet_regola', '%s regola «%s»%s' % ('Modificata' if vecchia else 'Creata', g['nome'],
                                                              ' (automatica)' if g['auto'] else ''))
        return self._ok({'id': g['id'], 'regole': regole})

    def _api_wallet_regola_elimina(self, args):
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        regole = self._wregole()
        g = next((x for x in regole if x.get('id') == args.get('id')), None)
        if not g:
            return self._err('Regola non trovata.')
        regole = [x for x in regole if x is not g]
        self.db.kv_set('wregole', json.dumps(regole))
        self.registra('wallet_regola', 'Eliminata regola «%s»' % g.get('nome'))
        return self._ok({'regole': regole})

    # ------------------------------------------------------------ sincronizzazione e cambi fatti fuori
    def _wsync_se_serve(self):
        try:
            if self._wallet_ok():
                self.wallet_sync()
        except Exception as e:
            self.log('wallet sync errore: %s' % type(e).__name__)

    def _api_wallet_sync(self, args):
        if not self._wallet_ok():
            return self._err('Wallet non collegato.')
        try:
            return self._ok(self.wallet_sync(forza=args.get('forza') is True))
        except Exception as e:
            self.log('wallet sync errore: %s' % type(e).__name__)
            return self._err('Wallet non raggiungibile adesso.')

    def wallet_sync(self, forza=False):
        """Rilegge gli ultimi 60 giorni: nota le categorie/etichette cambiate fuori dall'assistente e le impara;
        applica le regole marcate automatiche ai movimenti nuovi senza categoria."""
        adesso = self.now()
        try:
            ult = datetime.fromisoformat(self.db.kv_get('wsync_t') or '')
        except ValueError:
            ult = None
        if not forza and ult and (adesso - ult).total_seconds() < SYNC_MINUTI * 60:
            return {'saltato': True, 'cambi': 0, 'auto': 0}
        if not _SYNC_LOCK.acquire(blocking=False):
            return {'saltato': True, 'cambi': 0, 'auto': 0}
        try:
            self.db.kv_set('wsync_t', adesso.isoformat(timespec='seconds'))
            reali = self._wallet_reali()
            oggi = adesso.date()
            recs = [r for r in self.wallet.records((oggi - timedelta(days=60)).isoformat(), (oggi + timedelta(days=1)).isoformat(), max_pages=8)
                    if r.get('accountId') in reali and not r.get('transfer')]
            snap = self._kvj('wsnap', {})
            nuova, cambi = {}, []
            for r in recs:
                cid, lab = _cat_id(r), _label_ids(r)
                nuova[r['id']] = [cid, lab, (r.get('recordDate') or '')[:10], (r.get('category') or {}).get('name') if cid else '']
                p = snap.get(r['id'])
                if snap and p and (p[0] != cid or p[1] != lab):
                    cambi.append((r, p, nuova[r['id']]))
            self.db.kv_set('wsnap', json.dumps(nuova))
            n_cambi = self._wimpara_cambi(cambi)
            if n_cambi:
                self._wallet_svuota_cache()
                self.db.kv_set('wcache:rec_storia2', '')
            n_auto = self._wapplica_auto(recs, nuova)
            n_coda = self._wapplica_coda(recs)
            return {'saltato': False, 'cambi': n_cambi, 'auto': n_auto, 'movimenti': len(recs), 'coda': n_coda}
        finally:
            _SYNC_LOCK.release()

    def _wimpara_cambi(self, cambi):
        if not cambi:
            return 0
        try:
            app = set(json.loads(self.db.kv_get('wapprovate') or '[]'))
        except ValueError:
            app = set()
        corr, eventi = self._kvj('wcorr', {}), self._kvj('wcambi', [])
        prop = self._kvj('wcat_prop', [])
        nomi = self._wcat_nomi()
        n = 0
        for r, vecchio, nuovo in cambi:
            key = chiave_mov(r)
            desc = (r.get('counterParty') or r.get('note') or '?')[:40]
            cat_cambiata = vecchio[0] != nuovo[0]
            da = (vecchio[3] or nomi.get(vecchio[0]) or 'senza categoria') if vecchio[0] else 'senza categoria'
            a = nuovo[3] or nomi.get(nuovo[0]) or 'senza categoria'
            approvata = r['id'] in app
            impara = bool(nuovo[0]) and bool(key)
            if impara:
                e = corr.get(key)
                if e and e.get('cat_id') == nuovo[0]:
                    e['n'] = int(e.get('n', 1)) + 1
                    e['lab'] = nuovo[1]
                else:
                    corr[key] = {'cat_id': nuovo[0], 'cat_nome': a, 'lab': nuovo[1], 'n': 1}
                corr[key]['t'] = self.now().isoformat(timespec='seconds')
            etich = self._wnomi_etichette(nuovo[1])
            eventi.insert(0, {'quando': self.now().isoformat(timespec='seconds'), 'id': r['id'], 'desc': desc, 'da': da, 'a': a,
                              'etichette': etich, 'categoria_cambiata': cat_cambiata, 'approvata': approvata, 'imparato': impara})
            self.registra('wallet_cambio_esterno', '%s: %s -> %s%s%s' % (
                desc, da, a, ' (dopo l\'approvazione)' if approvata else '', ', imparato' if impara else ''))
            prop = [x for x in prop if x.get('id') != r['id']]
            n += 1
        if len(corr) > 500:
            corr = dict(sorted(corr.items(), key=lambda kv: kv[1].get('t', ''))[-500:])
        self.db.kv_set('wcorr', json.dumps(corr))
        self.db.kv_set('wcambi', json.dumps(eventi[:50]))
        self.db.kv_set('wcat_prop', json.dumps(prop))
        return n

    def _wapplica_auto(self, recs, snap):
        """Regole automatiche: categoria ed etichette ai movimenti senza categoria che le soddisfano."""
        auto = [g for g in self._wregole() if g.get('auto') and g.get('attiva', True)]
        if not auto or self._stato_segnato('wallet_scrittura') == 'manca' or not hasattr(self.wallet, 'patch_records'):
            return 0
        voci, per_regola = [], {}
        for r in recs:
            g = self._wregola_per(r, auto)
            if not g:
                continue
            cid, lab = snap[r['id']][0], set(snap[r['id']][1])
            v = {'id': r['id']}
            if g.get('cat_id') and not cid:
                v['categoryId'] = g['cat_id']
            mancano = [x for x in g.get('label_ids') or [] if x not in lab]
            if mancano and (not g.get('cat_id') or not cid):
                v['labelIds'] = {'add': mancano}
            if len(v) > 1:
                voci.append(v)
                per_regola.setdefault(g['id'], []).append(r['id'])
        if not voci:
            return 0
        try:
            for k in range(0, len(voci), 20):
                self.wallet.patch_records(voci[k:k + 20])
        except Exception as e:
            self.log('wallet regole auto errore: %s' % e)
            self._wallet_scrittura_errore(e)
            self.registra('wallet_regola_auto', 'Non sono riuscito ad applicare le regole automatiche', 'errore')
            return 0
        self._wnota_scritto(voci)
        regole = self._wregole()
        for g in regole:
            if g['id'] in per_regola:
                g['usi'] = int(g.get('usi', 0)) + len(per_regola[g['id']])
                self.registra('wallet_regola_auto', '«%s»: %d movimenti%s%s' % (
                    g.get('nome'), len(per_regola[g['id']]), ' in ' + g['cat_nome'] if g.get('cat_nome') else '',
                    ' + ' + ', '.join(g.get('label_nomi') or []) if g.get('label_nomi') else ''))
        self.db.kv_set('wregole', json.dumps(regole))
        self._wallet_svuota_cache()
        prop = [x for x in self._kvj('wcat_prop', []) if x.get('id') not in {v['id'] for v in voci}]
        self.db.kv_set('wcat_prop', json.dumps(prop))
        return len(voci)
