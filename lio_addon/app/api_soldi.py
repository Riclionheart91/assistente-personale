"""Wallet (sola lettura, categorie su conferma) e Splitwise: mixin di Assistant."""
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from regole_salvadanai import costruisci
from core_base import giorno_locale, inizio_periodo, parse_json_obj, periodo_budget, sanitize


class SoldiMixin:
    SCHEDA_FRESCA_S = 60      # entro un minuto la scheda e' fresca: nessun rinfresco
    SCHEDA_MAX_ORE = 12       # oltre, il dato e' troppo vecchio e si ricalcola subito
    SCHEDA_RISCALDA_MIN = 5   # ogni quanto il tick la tiene calda

    def _wtl(self):
        tl = self.__dict__.get('_wtl_obj')
        if tl is None:
            tl = self.__dict__.setdefault('_wtl_obj', threading.local())
        return tl

    @property
    def _wtroncato(self):
        return bool(getattr(self._wtl(), 'v', False))

    @_wtroncato.setter
    def _wtroncato(self, v):
        self._wtl().v = bool(v)

    def _wallet_ok(self):
        return getattr(self, 'wallet', None) is not None

    def _wallet_scrittura_errore(self, e):
        """Messaggio per il pannello quando la scrittura su Wallet fallisce; ricorda se manca il permesso."""
        if getattr(e, 'sola_lettura', False):
            self._segna('wallet_scrittura', 'manca')
            return str(e)
        if 'uncleared' in str(e) and 'bank-synced' in str(e):
            return ("Wallet non lascia modificare i movimenti ancora in sospeso dei conti collegati alla banca: "
                    "riprova quando la banca li ha confermati.")
        return 'Non riesco a scrivere su Wallet (%s).' % str(e)[:200]

    def _segna(self, chiave, stato):
        try:
            self.db.kv_set(chiave, json.dumps({'stato': stato, 'quando': self.now().isoformat(timespec='seconds')}))
        except Exception:
            pass

    def _stato_segnato(self, chiave):
        try:
            return (json.loads(self.db.kv_get(chiave) or 'null') or {}).get('stato')
        except ValueError:
            return None

    def _api_wallet_scrittura_verifica(self, args):
        """Controllo non distruttivo del permesso di scrittura su Wallet (non modifica nulla)."""
        if not self._wallet_ok():
            return self._err('Wallet non collegato.')
        try:
            r = self.wallet.verifica_scrittura()
        except Exception:
            r = 'incerto'
        self._segna('wallet_scrittura', r)
        msg = {'ok': 'Wallet accetta la scrittura: le categorie si possono assegnare.',
               'manca': 'Wallet rifiuta la scrittura: il token ha solo la lettura. Serve un token con permesso di scrittura sui movimenti.',
               'incerto': 'Non sono riuscito a stabilirlo (Wallet non ha risposto in modo chiaro). Riprova piu\' tardi.'}[r]
        return self._ok({'stato': r, 'msg': msg})

    def _api_outlook_invio_verifica(self, args):
        """Controllo senza inviare nulla: guarda i permessi concessi al token Outlook."""
        if self.graph is None:
            return self._err('Outlook non collegato.')
        try:
            ok = self.graph.puo_inviare()
        except Exception:
            ok = None
        stato = {True: 'ok', False: 'manca', None: 'incerto'}[ok]
        if ok is not None:
            self._segna('outlook_invio', 'ok' if ok else 'permesso')
        msg = {'ok': 'Il collegamento Outlook ha il permesso di inviare (Mail.Send).',
               'manca': 'Al collegamento Outlook manca il permesso Mail.Send: aggiungilo all\'app su Azure e rifai il collegamento.',
               'incerto': 'Non so quali permessi ha il collegamento (accesso fatto prima di questa versione): rifai il collegamento una volta.'}[stato]
        return self._ok({'stato': stato, 'msg': msg})

    def _wallet_cache(self, chiave, ore, fn):
        raw = self.db.kv_get('wcache:' + chiave)
        c = None
        if raw:
            try:
                c = json.loads(raw)
                if (self.now() - datetime.fromisoformat(c['t'])).total_seconds() < ore * 3600:
                    return c['d']
            except (ValueError, KeyError, TypeError):
                c = None
        try:
            d = fn()
        except Exception as e:
            if c is None:
                raise
            # Wallet non risponde (429, rete): meglio l'ultimo dato noto che una scheda rotta
            self.log('wallet cache %s: uso il dato vecchio (%s)' % (chiave.split(':')[0][:20], type(e).__name__))
            d = c['d']
            if isinstance(d, dict):
                d = dict(d, vecchio=True)
            return d
        self.db.kv_set('wcache:' + chiave, json.dumps({'t': self.now().isoformat(timespec='seconds'), 'd': d}))
        return d

    def _wallet_conti(self):
        return self._wallet_cache('conti', 3, lambda: [
            {'id': a['id'], 'nome': a.get('name', ''), 'stat': not a.get('excludeFromStats'),
             'arch': bool(a.get('archived')), 'saldo': (a.get('balance') or {}).get('currentBalance')}
            for a in self.wallet.accounts()])

    def wallet_saldo(self):
        """Quanto hai adesso: saldo dei conti reali piu' i salvadanai (niente conti archiviati). Aggiornato ogni 15 minuti."""
        conti = self._wallet_cache('saldi', 0.25, lambda: [
            {'id': a['id'], 'nome': a.get('name', ''), 'stat': not a.get('excludeFromStats'),
             'arch': bool(a.get('archived')), 'saldo': (a.get('balance') or {}).get('currentBalance')}
            for a in self.wallet.accounts()])
        righe = [{'nome': c['nome'], 'saldo': round(float(c['saldo']), 2),
                  'salvadanaio': c['nome'].lower() in self.WALLET_SALVADANAI} for c in conti
                 if not c['arch'] and (c['stat'] or c['nome'].lower() in self.WALLET_SALVADANAI)
                 and isinstance(c['saldo'], (int, float))]
        righe.sort(key=lambda x: -abs(x['saldo']))
        return {'totale': round(sum(x['saldo'] for x in righe), 2), 'conti': righe,
                'di_cui_salvadanai': round(sum(x['saldo'] for x in righe if x['salvadanaio']), 2)}

    def _wallet_reali(self):
        return {c['id'] for c in self._wallet_conti()
                if c['stat'] and not c['arch'] and c['nome'].lower() not in self.WALLET_SALVADANAI}

    def _wallet_periodo(self, anno, mese):
        """Movimenti del periodo di budget che inizia il 27 (o lunedi' dopo) del mese indicato."""
        dal = inizio_periodo(anno, mese)
        al = inizio_periodo(anno + (mese == 12), mese % 12 + 1)
        ore = 1 if dal <= self.now().date() < al else 24

        def carica():
            # Wallet filtra in UTC: prendo un giorno in piu' per lato e tengo i movimenti il cui giorno a Roma e' nel periodo
            r = self.wallet.records((dal - timedelta(days=1)).isoformat(), (al + timedelta(days=1)).isoformat())

            def fuori(x):  # solo i movimenti di confine (a un giorno dal periodo) vengono scartati
                g = giorno_locale(x.get('recordDate'))
                try:
                    gd = date.fromisoformat(g)
                except ValueError:
                    return False
                return (gd < dal and (dal - gd).days <= 1) or (gd >= al and (gd - al).days <= 1)
            r = [x for x in r if not fuori(x)]
            return {'r': r, 'troncato': bool(getattr(self.wallet, 'troncato', False))}
        d = self._wallet_cache('per%04d%02d' % (anno, mese), ore, carica)
        if isinstance(d, dict):  # vecchi dati in cache: solo l'elenco
            recs, self._wtroncato = d.get('r') or [], bool(d.get('troncato'))
        else:
            recs, self._wtroncato = d, False
        return dal, al, recs

    def wallet_spese(self, anno, mese, fino=None):
        """Spese del periodo di budget per categoria, solo conti reali (niente salvadanai, giroconti, conti esclusi).
        fino: considera solo i movimenti prima di quella data (per confrontare alla stessa data)."""
        reali = self._wallet_reali()
        dal, al, recs = self._wallet_periodo(anno, mese)
        cat, rimb, n, sosp, n_sosp, ident = {}, {}, 0, 0.0, 0, {}
        for r in recs:
            v = (r.get('amount') or {}).get('value') or 0
            if r.get('accountId') not in reali or r.get('transfer') or v == 0:
                continue
            if fino and giorno_locale(r.get('recordDate')) >= fino.isoformat():
                continue
            nome = (r.get('category') or {}).get('name') or 'Senza categoria'
            if r.get('category'):
                ident[nome] = ((r['category'].get('id') or ''), (r['category'].get('parentId') or ''))
            if v > 0:
                rimb[nome] = rimb.get(nome, 0.0) + v  # rimborso o storno: conta solo se la categoria ha spese
                continue
            cat[nome] = cat.get(nome, 0.0) + (-v)
            n += 1
            if r.get('recordState') == 'uncleared':  # ancora da confermare: conta, ma lo segnalo a parte
                sosp += -v
                n_sosp += 1
        for nome, v in rimb.items():
            if nome in cat:
                cat[nome] -= v
        cat = {k: v for k, v in cat.items() if v > 0.004}
        tot = sum(cat.values())
        top = sorted(cat.items(), key=lambda x: -x[1])
        return {'mese': '%04d-%02d' % (anno, mese), 'dal': dal.isoformat(), 'al': (al - timedelta(days=1)).isoformat(),
                'totale': round(tot, 2), 'n': n, 'in_sospeso': round(sosp, 2), 'n_in_sospeso': n_sosp,
                'troncato': bool(getattr(self, '_wtroncato', False)),
                'categorie': [dict({'nome': k, 'importo': round(v, 2)},
                                   **({'id': ident[k][0], 'parent': ident[k][1]} if ident.get(k, ('', ''))[0] else {}))
                              for k, v in top]}

    @staticmethod
    def _limite_budget(b, oggi):
        """Limite del budget in vigore oggi: l'ultimo cambio con inizio gia' passato, altrimenti il limite di base."""
        lim = b.get('limit')
        best = ''
        for o in b.get('limitOverrides') or []:
            ini = str(o.get('periodStart') or '')[:10]
            v = o.get('limit')
            if ini and ini <= oggi.isoformat() and ini >= best and isinstance(v, (int, float)) and not isinstance(v, bool):
                best, lim = ini, v
        return float(lim) if isinstance(lim, (int, float)) and not isinstance(lim, bool) and lim > 0 else None

    def wallet_budget_mensile(self):
        """Budget di un mese: somma dei limiti dei budget aperti riportati a 12 mesi (anno / 12, settimana x 52 / 12, mese cosi'
        com'e'). I budget su periodi personalizzati non c'entrano con un mese e non contano. None se Wallet non ne ha."""
        def leggi():
            return [{'name': b.get('name') or '', 'type': b.get('type') or '', 'limit': b.get('limit'),
                     'limitOverrides': b.get('limitOverrides') or [], 'closed': bool(b.get('closed')),
                     'categoryIds': [c for c in (b.get('categoryIds') or []) if isinstance(c, str)]}
                    for b in self.wallet.budgets()]
        budgets = self._wallet_cache('budgets2', 6, leggi)
        oggi = self.now().date()
        tot, n, voci = 0.0, 0, []
        for b in budgets:
            if b.get('closed'):
                continue
            lim = self._limite_budget(b, oggi)
            if lim is None:
                continue
            if b['type'] == 'BUDGET_INTERVAL_YEAR':
                m = lim / 12.0
            elif b['type'] == 'BUDGET_INTERVAL_MONTH':
                m = lim
            elif b['type'] == 'BUDGET_INTERVAL_WEEK':
                m = lim * 52.0 / 12.0
            else:
                continue
            tot += m
            n += 1
            voci.append({'nome': b.get('name') or '', 'mensile': round(m, 2), 'cat': list(b.get('categoryIds') or [])})
        return {'mensile': round(tot, 2), 'n': n, 'voci': voci} if n else None

    def wallet_confronto(self, anno, mese):
        """Una riga per voce di spesa: quanto in questo periodo, quanto nel precedente, quanto a budget al mese. Le categorie dentro
        un budget si raggruppano sotto il budget (con il dettaglio); le altre stanno da sole. Restano anche le voci a zero se c'era
        la spesa nel periodo prima o un budget previsto."""
        pa, pm = (anno - (mese == 1), 12 if mese == 1 else mese - 1)
        cur = self.wallet_spese(anno, mese)
        prec = self.wallet_spese(pa, pm)
        try:
            bud = (self.wallet_budget_mensile() or {}).get('voci') or []
        except Exception as e:
            self.log('wallet confronto budget: %s' % type(e).__name__)
            bud = []
        return self._confronta(cur, prec, bud, 1)

    def _confronta(self, cur, prec, bud, fattore=1):
        """Righe per voce da due periodi di spese e dai budget mensili (fattore = quanti mesi di budget)."""
        voci = {}  # nome categoria -> {'cur', 'prec', 'id', 'parent'}
        for chiave, per in (('cur', cur), ('prec', prec)):
            for c in per.get('categorie') or []:
                v = voci.setdefault(c['nome'], {'cur': 0.0, 'prec': 0.0, 'id': '', 'parent': ''})
                v[chiave] = c['importo']
                v['id'] = v['id'] or c.get('id') or ''
                v['parent'] = v['parent'] or c.get('parent') or ''
        assegnate = {}
        for i, b in enumerate(bud):
            ids = set(b['cat'])
            for nome, v in voci.items():
                if nome not in assegnate and (v['id'] in ids or (v['parent'] and v['parent'] in ids)):
                    assegnate[nome] = i
        righe = []
        for i, b in enumerate(bud):
            membri = sorted(((n, voci[n]) for n, k in assegnate.items() if k == i), key=lambda x: -max(x[1]['cur'], x[1]['prec']))
            figli = [{'nome': n, 'cur': round(v['cur'], 2), 'prec': round(v['prec'], 2)} for n, v in membri] if len(membri) > 1 else []
            righe.append({'nome': b['nome'] or (membri[0][0] if membri else 'Budget'), 'budget': round(b['mensile'] * fattore, 2),
                          'cur': round(sum(v['cur'] for _n, v in membri), 2), 'prec': round(sum(v['prec'] for _n, v in membri), 2),
                          'figli': figli})
        for nome, v in voci.items():
            if nome not in assegnate:
                righe.append({'nome': nome, 'budget': None, 'cur': round(v['cur'], 2), 'prec': round(v['prec'], 2), 'figli': []})
        righe.sort(key=lambda r: (-max(r['cur'], r['prec']), -(r['budget'] or 0), r['nome']))
        return {'righe': righe,
                'totale': {'cur': cur.get('totale') or 0, 'prec': prec.get('totale') or 0,
                           'budget': round(sum(b['mensile'] for b in bud) * fattore, 2) if bud else None},
                'cur': {'dal': cur.get('dal'), 'al': cur.get('al')}, 'prec': {'dal': prec.get('dal'), 'al': prec.get('al')}}


    def _wallet_mese_recs(self, anno, mese):
        """Tutti i movimenti di un mese di calendario (con un giorno di margine per lato: il filtro di Wallet e' in UTC)."""
        dal = date(anno, mese, 1)
        al = date(anno + (mese == 12), mese % 12 + 1, 1)
        oggi = self.now().date()
        ore = 1 if dal <= oggi < al else 24
        return self._wallet_cache('rm%04d%02d' % (anno, mese), ore,
                                  lambda: self.wallet.records((dal - timedelta(days=1)).isoformat(), (al + timedelta(days=1)).isoformat()))

    def _aggrega_categorie(self, recs, dal, al):
        """Spese nette per categoria tra dal (incluso) e al (escluso), con le stesse regole di wallet_spese."""
        reali = self._wallet_reali()
        cat, rimb, ident, visti = {}, {}, {}, set()
        for r in recs:
            rid = r.get('id')
            if rid is not None:
                if rid in visti:
                    continue
                visti.add(rid)
            v = (r.get('amount') or {}).get('value') or 0
            if r.get('accountId') not in reali or r.get('transfer') or v == 0:
                continue
            g = giorno_locale(r.get('recordDate'))
            if not (dal.isoformat() <= g < al.isoformat()):
                continue
            nome = (r.get('category') or {}).get('name') or 'Senza categoria'
            if r.get('category'):
                ident[nome] = ((r['category'].get('id') or ''), (r['category'].get('parentId') or ''))
            if v > 0:
                rimb[nome] = rimb.get(nome, 0.0) + v
                continue
            cat[nome] = cat.get(nome, 0.0) + (-v)
        for nome, v in rimb.items():
            if nome in cat:
                cat[nome] -= v
        cat = {k: v for k, v in cat.items() if v > 0.004}
        return {'totale': round(sum(cat.values()), 2),
                'categorie': [dict({'nome': k, 'importo': round(v, 2)}, **({'id': ident[k][0], 'parent': ident[k][1]} if ident.get(k, ('', ''))[0] else {}))
                              for k, v in sorted(cat.items(), key=lambda x: -x[1])]}

    def wallet_confronto_ytd(self):
        """Dall'inizio dell'anno a oggi, contro lo stesso tratto dell'anno scorso; il budget e' quello mensile per i mesi trascorsi (mese corrente compreso)."""
        oggi = self.now().date()
        try:
            stesso = date(oggi.year - 1, oggi.month, oggi.day)
        except ValueError:  # 29 febbraio
            stesso = date(oggi.year - 1, oggi.month, 28)
        fine = oggi + timedelta(days=1)
        fine_prec = stesso + timedelta(days=1)

        def anno(a, dal, al):
            recs = []
            for m in range(1, (al - timedelta(days=1)).month + 1):
                recs.extend(self._wallet_mese_recs(a, m))
            return self._aggrega_categorie(recs, dal, al)
        cur = anno(oggi.year, date(oggi.year, 1, 1), fine)
        prec = anno(oggi.year - 1, date(oggi.year - 1, 1, 1), fine_prec)
        try:
            bud = (self.wallet_budget_mensile() or {}).get('voci') or []
        except Exception as e:
            self.log('wallet ytd budget: %s' % type(e).__name__)
            bud = []
        out = self._confronta(cur, prec, bud, oggi.month)
        out['cur'] = {'dal': date(oggi.year, 1, 1).isoformat(), 'al': oggi.isoformat()}
        out['prec'] = {'dal': date(oggi.year - 1, 1, 1).isoformat(), 'al': stesso.isoformat()}
        out['mesi'] = oggi.month
        return out

    def wallet_da_verificare(self):
        """Spese non ancora confermate (stato 'uncleared') del periodo corrente e del precedente, non ancora approvate qui."""
        oggi = self.now().date()
        a, m, _d, _al = periodo_budget(oggi)
        pa, pm = (a - (m == 1), 12 if m == 1 else m - 1)
        reali = self._wallet_reali()
        try:
            app = set(json.loads(self.db.kv_get('wapprovate') or '[]'))
        except ValueError:
            app = set()
        firme_app = self._kvj('wapprovate_f', [])  # approvate: se la banca cambia l'id restano approvate
        coda_ids, coda_firme = self._wcoda_ids_firme()  # etichette gia' decise e in attesa della contabilizzazione
        regole = [g for g in self._wregole() if g.get('attiva', True)]
        valide = {e['id']: e['nome'] for e in self._wetichette()}
        nomi_cat = self._wcat_nomi() if regole else {}
        out = []
        for anno, mese in ((a, m), (pa, pm)):
            for r in self._wallet_periodo(anno, mese)[2]:
                v = (r.get('amount') or {}).get('value') or 0
                if (r.get('recordState') != 'uncleared' or r.get('accountId') not in reali or r.get('transfer')
                        or r.get('id') in app or r.get('id') in coda_ids):
                    continue
                firma = self._wfirma(r)
                if any(self._wfirma_uguali(f, firma) for f in firme_app) or any(self._wfirma_uguali(f, firma) for f in coda_firme):
                    continue
                voce = {'id': r['id'], 'data': giorno_locale(r.get('recordDate')), 'importo': v,
                            'desc': ((r.get('counterParty') or r.get('note') or '').replace(' // ', ' · ')[:70]).strip(),
                            'conto': r.get('accountName', ''), 'cat_nome': (r.get('category') or {}).get('name'),
                            'cat_id': (r.get('category') or {}).get('id'), 'sospeso': True,
                            'etichette': [{'id': l.get('id'), 'nome': l.get('name')} for l in (r.get('labels') or []) if isinstance(l, dict)]}
                g = self._wregola_per(r, regole) if regole else None
                if g:
                    # una tua regola (anche non automatica) vale come proposta: categoria ed etichette gia' pronte
                    voce['fonte'] = 'regola'
                    voce['regola_id'] = g['id']
                    voce['regola_nome'] = g.get('nome') or g.get('testo')
                    voce['spiegazione'] = 'Regola «%s»' % voce['regola_nome']
                    if g.get('cat_id'):
                        voce['cat_id'] = g['cat_id']
                        voce['cat_nome'] = g.get('cat_nome') or nomi_cat.get(g['cat_id']) or voce['cat_nome']
                    gia = {x['id'] for x in voce['etichette'] if x.get('id')}
                    for lid in g.get('label_ids') or []:
                        if lid in valide and lid not in gia:
                            voce['etichette'].append({'id': lid, 'nome': valide[lid]})
                out.append(voce)
        visti, unici = set(), []
        for x in sorted(out, key=lambda x: x['data'], reverse=True):
            if x['id'] not in visti:
                visti.add(x['id'])
                unici.append(x)
        return unici[:60]

    def _api_wallet_verifica(self, args):
        """Spese da verificare, con la categoria che Wallet ha assegnato."""
        if not self._wallet_ok():
            return self._err('Wallet non collegato.')
        self._wsync_se_serve()
        try:
            self._wcoda_prova()  # etichette gia' decise: si applicano appena la banca contabilizza
        except Exception as e:
            self.log('wallet coda errore: %s' % type(e).__name__)
        try:
            return self._ok(self.wallet_da_verificare())
        except Exception as e:
            self.log('wallet verifica errore: %s' % type(e).__name__)
            return self._err('Wallet non raggiungibile adesso.')

    def _wscrivi_categorie(self, cambi):
        """Scrive le categorie su Wallet a gruppi. Se un movimento non e' ancora confermato dalla banca (Wallet rifiuta),
        la categoria scelta va in coda e si scrive da sola appena il movimento e' disponibile. Ritorna (scritti, in_coda)."""
        scritti, in_coda = [], []
        try:
            for i in range(0, len(cambi), 10):
                gruppo = cambi[i:i + 10]
                try:
                    self.wallet.set_categories(gruppo)
                    scritti.extend(gruppo)
                except Exception as e:
                    if not ('uncleared' in str(e) and 'bank-synced' in str(e)):
                        raise
                    for c in gruppo:
                        try:
                            self.wallet.set_categories([c])
                            scritti.append(c)
                        except Exception as e2:
                            if 'uncleared' in str(e2) and 'bank-synced' in str(e2):
                                in_coda.append(c)
                            else:
                                raise
        except Exception:
            if scritti:
                self._wnota_scritto(scritti)
                self._wallet_svuota_cache()
            raise
        if in_coda:
            self._wcoda_aggiungi([c['id'] for c in in_coda], [], [], {c['id']: c['categoryId'] for c in in_coda})
            self.registra('wallet_categorie', '%d categorie in coda: movimenti non ancora confermati dalla banca' % len(in_coda))
        if scritti:
            self._wnota_scritto(scritti)
        self._wallet_svuota_cache()
        return scritti, in_coda

    def _api_wallet_approva(self, args):
        """Segna come approvate le spese scelte (solo con conferma). Wallet non permette di cambiare lo stato ai movimenti
        sincronizzati dalla banca: l'approvazione resta qui; se scegli anche una categoria, quella viene scritta su Wallet."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        voci = args.get('items')
        if not isinstance(voci, list) or not voci or len(voci) > 100:
            return self._err('Nessuna spesa da approvare.')
        ids = [str(x.get('id')) for x in voci if isinstance(x, dict) and x.get('id')]
        cambi = [{'id': str(x['id']), 'categoryId': str(x['categoryId'])} for x in voci
                 if isinstance(x, dict) and x.get('id') and x.get('categoryId')]
        # la proposta di una tua regola si applica quando approvi (la scelta esplicita dell'app ha la precedenza)
        regole_usate = {}
        if self._wallet_ok() and hasattr(self.wallet, 'patch_records'):
            try:
                rc, etich = self._wapplica_regole_approvate([i for i in ids if i not in {c['id'] for c in cambi}], regole_usate)
                cambi += rc
            except Exception as e:
                self.log('wallet regole approva errore: %s' % type(e).__name__)
                etich = []
        else:
            etich = []
        if cambi:
            if not self._wallet_ok():
                return self._err('Wallet non collegato.')
            try:
                scritti, in_coda = self._wscrivi_categorie(cambi)
            except Exception as e:
                self.log('wallet approva errore: %s' % e)
                return self._err(self._wallet_scrittura_errore(e))
        try:
            app = json.loads(self.db.kv_get('wapprovate') or '[]')
        except ValueError:
            app = []
        app = (app + [i for i in ids if i not in app])[-1500:]
        self.db.kv_set('wapprovate', json.dumps(app))
        try:
            trovati = self._wcerca_per_id(ids)
            firme = self._kvj('wapprovate_f', []) + [self._wfirma(r) for r in trovati.values()]
            self.db.kv_set('wapprovate_f', json.dumps(firme[-800:]))
        except Exception as e:
            self.log('wallet firme approvate errore: %s' % type(e).__name__)
        if regole_usate:
            regole = self._wregole()
            for g in regole:
                if g.get('id') in regole_usate:
                    g['usi'] = int(g.get('usi', 0)) + regole_usate[g['id']]
            self.db.kv_set('wregole', json.dumps(regole))
        self.registra('wallet_approvate', '%d spese approvate, %d categorie scritte%s' % (
            len(ids), len(cambi), (', %d con la regola' % sum(regole_usate.values())) if regole_usate else ''))
        return self._ok({'approvate': len(ids), 'categorie_cambiate': len(cambi) - (len(in_coda) if cambi else 0), 'categorie_in_coda': len(in_coda) if cambi else 0, 'regole_applicate': sum(regole_usate.values())})

    def _wapplica_regole_approvate(self, ids, usate):
        """Per i movimenti approvati senza scelta esplicita: categoria ed etichette della regola che combacia.
        Le etichette dei movimenti in sospeso della banca (Wallet non le accetta) vanno in coda. Ritorna ([cambi categoria], [])."""
        regole = [g for g in self._wregole() if g.get('attiva', True)]
        if not regole or not ids:
            return [], []
        valide = {e['id'] for e in self._wetichette()}
        cambi, con_eti = [], []
        for rid, r in self._wcerca_per_id(ids).items():
            g = self._wregola_per(r, regole)
            if not g:
                continue
            usate[g['id']] = usate.get(g['id'], 0) + 1
            if g.get('cat_id') and (r.get('category') or {}).get('id') != g['cat_id']:
                cambi.append({'id': rid, 'categoryId': g['cat_id']})
            lab = {x.get('id') for x in (r.get('labels') or []) if isinstance(x, dict)}
            mancano = [x for x in g.get('label_ids') or [] if x in valide and x not in lab]
            if mancano:
                con_eti.append((rid, mancano))
        for rid, mancano in con_eti:
            try:
                self.wallet.patch_records([{'id': rid, 'labelIds': {'add': mancano, 'remove': []}}])
                self._wnota_scritto([{'id': rid, 'labelIds': {'add': mancano}}])
            except Exception as e:
                if 'uncleared' in str(e) and 'bank-synced' in str(e):
                    self._wcoda_aggiungi([rid], mancano, [])
                else:
                    self.log('wallet etichette regola errore: %s' % type(e).__name__)
        if con_eti:
            self._wallet_svuota_cache()
        return cambi, []

    def wallet_condominio(self):
        """Stato del salvadanaio condominio e rate pagate da BBVA/ISP non ancora 'rilasciate'."""
        conti = self._wallet_conti()
        salv = next((c for c in conti if c['nome'].lower() == 'home - condominio'), None)
        if not salv:
            return None
        # segno invertito: il saldo e' negativo quando nel salvadanaio c'e' denaro vero
        accantonato = round(-(salv['saldo'] or 0), 2)
        oggi = self.now().date()
        dal = (oggi - timedelta(days=200)).isoformat()
        al = (oggi + timedelta(days=1)).isoformat()
        sr = self._wallet_cache('rec_salv', 3, lambda: self.wallet.records(dal, al, accountId=salv['id']))
        def _val(r):
            v = (r.get('amount') or {}).get('value')
            return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0
        rilasci = sorted(((giorno_locale(r.get('recordDate')), _val(r), r.get('note') or '') for r in sr
                          if _val(r) > 0 and giorno_locale(r.get('recordDate'))), reverse=True)
        versamenti = [-_val(r) for r in sr if _val(r) < 0]
        mensile = sorted(versamenti)[len(versamenti) // 2] if versamenti else None
        banche = [c['id'] for c in conti if c['nome'].upper() in ('CONTO BBVA', 'ISP')]
        dal2 = (oggi - timedelta(days=45)).isoformat()
        br = self._wallet_cache('rec_banche', 3, lambda: [
            x for b in banche for x in self.wallet.records(dal2, al, accountId=b)])
        pagate = []
        for r in br:
            testo = ((r.get('counterParty') or '') + ' ' + (r.get('note') or '')).lower()
            v = _val(r)
            d = giorno_locale(r.get('recordDate'))
            if v < 0 and d and 'condomin' in testo and (r.get('category') or {}).get('name') != 'Transfer':
                gia = any(abs(rv - (-v)) < 1.0 and abs((date.fromisoformat(rd) - date.fromisoformat(d)).days) <= 10
                          for rd, rv, _n in rilasci)
                if not gia:
                    pagate.append({'data': d, 'importo': round(-v, 2), 'conto': r.get('accountName', '')})
        return {'accantonato': accantonato, 'versamento_mensile': mensile,
                'ultimo_rilascio': ({'data': rilasci[0][0], 'importo': rilasci[0][1]} if rilasci else None),
                'da_rilasciare': pagate}

    # ----- Wallet: movimenti senza categoria, proposte e applicazione (solo su conferma).
    # Il motore di proposte (storico, regole, IA) sta in api_soldi_regole.py
    def _wallet_cats(self):
        """Categorie assegnabili (niente Transfer, Uncategorized, Unknown, archiviate)."""
        return self._wallet_cache('categorie', 24, lambda: [
            {'id': c['id'], 'nome': c.get('name', '')} for c in self.wallet.categories()
            if not c.get('archived') and c.get('name') not in ('Transfer', 'Uncategorized')
            and not str(c.get('name', '')).startswith('Unknown')])

    def _wallet_svuota_cache(self):
        self._scheda_invalida()
        a_, m_, _d, _al = periodo_budget(self.now().date())
        pa, pm = (a_ - (m_ == 1), 12 if m_ == 1 else m_ - 1)
        for k in ('wcache:rec_storia', 'wcache:rec_storia2', 'wcache:per%04d%02d' % (a_, m_), 'wcache:per%04d%02d' % (pa, pm)):
            self.db.kv_set(k, '')

    def _api_wallet_categorie_elenco(self, args):
        if not self._wallet_ok():
            return self._err('Wallet non collegato.')
        try:
            return self._ok(sorted(self._wallet_cats(), key=lambda c: c['nome'].lower()))
        except Exception as e:
            self.log('wallet elenco categorie errore: %s' % type(e).__name__)
            return self._err('Wallet non raggiungibile adesso.')

    def _api_wallet_regole(self, args):
        """Salvadanai con saldo e movimenti automatici (pagamenti ricorrenti) piu' le regole di giroconto. Solo lettura, cache 6 ore."""
        if not self._wallet_ok():
            return self._err('Wallet non collegato: collegalo per vedere i salvadanai e i movimenti automatici.')
        try:
            def carica():
                try:
                    cats = {c['id']: c['nome'] for c in self._wallet_cats()}
                except Exception:
                    cats = {}
                oggi = self.now().date()
                d = costruisci(self.wallet.accounts(), self.wallet.standing_orders(), self.wallet.record_rules(),
                               cats, oggi, self.WALLET_SALVADANAI)
                d['aggiornato'] = self.now().isoformat(timespec='minutes')
                return d
            return self._ok(self._wallet_cache('regole', 6, carica))
        except Exception as e:
            self.log('wallet regole errore: %s' % type(e).__name__)
            return self._err('Wallet non raggiungibile adesso.')

    def _api_wallet_cerca(self, args):
        """Movimenti che contengono il testo cercato (esercente o nota), con la loro categoria. Solo lettura."""
        q = str(args.get('q') or '').strip().lower()
        if len(q) < 2 or len(q) > 60:
            return self._err('Scrivi almeno 2 lettere da cercare.')
        if not self._wallet_ok():
            return self._err('Wallet non collegato.')
        try:
            giorni = max(7, min(int(args.get('giorni') or 120), 400))
        except (TypeError, ValueError):
            giorni = 120
        try:
            reali = self._wallet_reali()
            oggi = self.now().date()
            recs = self.wallet.records((oggi - timedelta(days=giorni)).isoformat(), (oggi + timedelta(days=1)).isoformat(),
                                       max_pages=8)
        except Exception as e:
            self.log('wallet cerca errore: %s' % type(e).__name__)
            return self._err('Wallet non raggiungibile adesso.')
        out = []
        for r in recs:
            if r.get('accountId') not in reali or r.get('transfer'):
                continue
            testo = ((r.get('counterParty') or '') + ' ' + (r.get('note') or '')).lower()
            if q not in testo:
                continue
            c = r.get('category') or {}
            out.append({'id': r['id'], 'data': giorno_locale(r.get('recordDate')),
                        'importo': (r.get('amount') or {}).get('value') or 0,
                        'desc': ((r.get('counterParty') or r.get('note') or '').replace(' // ', ' \u00B7 ')[:70]).strip(),
                        'cat_id': c.get('id'), 'cat_nome': c.get('name'),
                        'sospeso': r.get('recordState') == 'uncleared',
                        'etichette': [{'id': l.get('id'), 'nome': l.get('name')} for l in (r.get('labels') or []) if isinstance(l, dict)]})
        out.sort(key=lambda x: x['data'], reverse=True)
        return self._ok({'n': len(out), 'movimenti': out[:150], 'giorni': giorni})

    def _api_wallet_ricategorizza(self, args):
        """Cambia la categoria a movimenti scelti (anche gia' categorizzati). Solo con conferma esplicita."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        ids = args.get('ids')
        cid = str(args.get('categoryId') or '')
        if not isinstance(ids, list) or not ids or len(ids) > 200 or not cid:
            return self._err('Scegli i movimenti e la categoria.')
        ids = [str(i) for i in ids if i]
        if not self._wallet_ok():
            return self._err('Wallet non collegato.')
        try:
            cats = {c['id']: c['nome'] for c in self._wallet_cats()}
        except Exception:
            return self._err('Wallet non raggiungibile adesso.')
        if cid not in cats:
            return self._err('Categoria non valida.')
        try:
            scritti, in_coda = self._wscrivi_categorie([{'id': x, 'categoryId': cid} for x in ids])
        except Exception as e:
            self.log('wallet ricategorizza errore: %s' % e)
            return self._err(self._wallet_scrittura_errore(e))
        self.registra('wallet_categorie', '%d movimenti in "%s"%s' % (len(scritti), cats[cid], (' (%d in coda)' % len(in_coda)) if in_coda else ''))
        return self._ok({'cambiati': len(scritti), 'in_coda': len(in_coda), 'categoria': cats[cid]})

    def _api_wallet_categorie(self, args):
        if not self._wallet_ok():
            return self._err('Wallet non collegato.')
        try:
            return self._ok(self.wallet_da_categorizzare())
        except Exception as e:
            self.log('wallet categorie errore: %s' % e)
            return self._err('Wallet non raggiungibile adesso.')

    def _api_wallet_categorie_applica(self, args):
        """Applica le proposte salvate (o quelle scelte). Serve la conferma esplicita."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        if not self._wallet_ok():
            return self._err('Wallet non collegato.')
        try:
            prop = json.loads(self.db.kv_get('wcat_prop') or '[]')
        except ValueError:
            prop = []
        scelte = args.get('items')
        if isinstance(scelte, list):
            fonte = [{'id': x['id'], 'cat_id': x['categoryId'], 'etichette_ids': x.get('etichette') or []}
                     for x in scelte if isinstance(x, dict) and x.get('id') and x.get('categoryId')]
        else:
            fonte = [e for e in prop if e.get('cat_id')]
        valide = {e['id'] for e in self._wetichette()}
        da_fare = []
        for e in fonte:
            v = {'id': str(e['id']), 'categoryId': str(e['cat_id'])}
            eti = [str(x) for x in (e.get('etichette_ids') or []) if str(x) in valide]
            if eti:
                v['labelIds'] = {'add': eti}
            da_fare.append(v)
        if not da_fare:
            return self._err('Nessuna proposta da applicare.')
        try:
            self._wscrivi(da_fare)
        except Exception as e:
            self.log('wallet applica errore: %s' % e)
            return self._err(self._wallet_scrittura_errore(e))
        self._wallet_svuota_cache()
        self.db.kv_set('wcat_prop', '[]')
        self.registra('wallet_categorie', '%d categorie scritte su Wallet' % len(da_fare))
        return self._ok({'applicate': len(da_fare)})

    def _splitwise_da_wallet(self):
        """Splitwise letto dal conto di Wallet «SPLITWISE - OTHERS» (nessuna API Splitwise, serve il Pro)."""
        try:
            conti = self._wallet_conti()
            c = next((x for x in conti if x['nome'].lower() == 'splitwise - others' and not x['arch']), None)
            if not c:
                return self._err('Non trovo il conto «SPLITWISE - OTHERS» in Wallet.')
            oggi = self.now().date()
            recs = self._wallet_cache('rec_splitwise', 3, lambda: self.wallet.records(
                (oggi - timedelta(days=60)).isoformat(), (oggi + timedelta(days=1)).isoformat(), accountId=c['id']))
        except Exception as e:
            self.log('splitwise/wallet errore: %s' % e)
            return self._err('Wallet non raggiungibile adesso.')
        ult = sorted(recs, key=lambda r: r.get('recordDate') or '', reverse=True)[:5]
        return self._ok({'fonte': 'wallet', 'saldo': c['saldo'],
                         'ultimi': [{'data': giorno_locale(r.get('recordDate')), 'importo': (r.get('amount') or {}).get('value'),
                                     'nota': (r.get('note') or r.get('counterParty') or '')[:40]} for r in ult]})

    def _api_splitwise(self, args):
        """Saldi con gli amici. Positivo = ti devono, negativo = devi tu (convenzione Splitwise)."""
        if getattr(self, 'splitwise', None) is None:
            if self._wallet_ok():
                return self._splitwise_da_wallet()
            return self._err('Splitwise non collegato.')
        try:
            amici = self._wallet_cache('splitwise_amici', 1, lambda: self.splitwise.friends())
        except Exception as e:
            self.log('splitwise errore: %s' % e)
            return self._err('Splitwise non raggiungibile adesso.')
        crediti, debiti = [], []
        for f in amici:
            nome = ('%s %s' % (f.get('first_name') or '', f.get('last_name') or '')).strip() or 'Amico'
            for b in f.get('balance') or []:
                try:
                    v = float(b.get('amount'))
                except (TypeError, ValueError):
                    continue
                if abs(v) < 0.005:
                    continue
                riga = {'nome': nome, 'importo': round(abs(v), 2), 'valuta': b.get('currency_code') or 'EUR'}
                (crediti if v > 0 else debiti).append(riga)
        crediti.sort(key=lambda x: -x['importo'])
        debiti.sort(key=lambda x: -x['importo'])
        return self._ok({'ti_devono': crediti, 'devi': debiti,
                         'totale_credito': round(sum(x['importo'] for x in crediti if x['valuta'] == 'EUR'), 2),
                         'totale_debito': round(sum(x['importo'] for x in debiti if x['valuta'] == 'EUR'), 2)})

    def _scegli_periodo(self, args):
        """(anno, mese) del periodo richiesto: vuoto = corrente, 'scorso' = precedente, YYYY-MM = quello che inizia in quel mese."""
        a, m, _d, _al = periodo_budget(self.now().date())
        v = str(args.get('mese') or '')
        if v == 'scorso':
            return (a - (m == 1), 12 if m == 1 else m - 1)
        if re.match(r'^\d{4}-\d{2}$', v) and 1 <= int(v[5:7]) <= 12:
            return int(v[:4]), int(v[5:7])
        return a, m

    def _scheda_calcola(self, anno, mese):
        """Scheda Wallet completa (spese del periodo e del precedente alla stessa data, condominio, Splitwise, saldo).
        Prima riempie in parallelo (max 3 thread) le cache che non dipendono l'una dall'altra, poi compone in serie."""
        oggi = self.now().date()
        pa, pm = (anno - (mese == 1), 12 if mese == 1 else mese - 1)
        dal = inizio_periodo(anno, mese)
        al = inizio_periodo(anno + (mese == 12), mese % 12 + 1)
        fino = None
        if dal <= oggi < al:  # periodo in corso: confronto con il precedente fermo allo stesso giorno
            fino = inizio_periodo(pa, pm) + timedelta(days=(oggi - dal).days + 1)
        out = {'mese': '%04d-%02d' % (anno, mese), 'spese': None, 'precedente': None, 'condominio': None,
               'splitwise': None, 'da_verificare': None, 'saldo': None, 'budget': None, 'confronto': None, 'errori': []}
        try:
            self._wallet_conti()  # una sola lettura, poi la usano tutti
        except Exception:
            pass
        caldi = [lambda: self.wallet_saldo(), lambda: self._wallet_periodo(anno, mese), lambda: self._wallet_periodo(pa, pm),
                 lambda: self.wallet_condominio(), lambda: self._splitwise_da_wallet()]

        def scalda(fn):
            try:
                fn()
            except Exception:
                pass  # l'errore vero lo vede il passo in serie, che lo registra
        try:
            with ThreadPoolExecutor(max_workers=3) as ex:
                list(ex.map(scalda, caldi))
        except Exception as e:
            self.log('wallet scheda riscaldamento: %s' % type(e).__name__)
        for chiave, fn in (('saldo', self.wallet_saldo),
                           ('spese', lambda: self.wallet_spese(anno, mese)),
                           ('precedente', lambda: self.wallet_spese(pa, pm, fino)),
                           ('condominio', self.wallet_condominio),
                           ('budget', self.wallet_budget_mensile),
                           ('confronto', lambda: self.wallet_confronto(anno, mese)),
                           ('da_verificare', lambda: len(self.wallet_da_verificare())),
                           ('splitwise', lambda: (self._splitwise_da_wallet().get('data') if getattr(self, 'splitwise', None) is None
                                                  else None))):
            try:
                out[chiave] = fn()
            except Exception as e:
                self.log('wallet scheda %s errore: %s' % (chiave, type(e).__name__))
                out['errori'].append(chiave)
        if out['precedente']:
            out['precedente'] = {k: out['precedente'][k] for k in ('mese', 'dal', 'al', 'totale')}
            out['precedente']['alla_stessa_data'] = bool(fino)
        if not any(out[k] for k in ('saldo', 'spese', 'condominio', 'splitwise')):
            return None
        return out

    def _scheda_mem(self):
        return self.__dict__.setdefault('_scheda_mem_d', {})

    def _scheda_leggi(self, chiave):
        """{'t': datetime, 'd': scheda} dalla memoria o dal database (resta valida dopo un riavvio), oppure None."""
        c = self._scheda_mem().get(chiave)
        if c:
            return c
        raw = self.db.kv_get('wcache:' + chiave)
        if raw:
            try:
                j = json.loads(raw)
                c = {'t': datetime.fromisoformat(j['t']), 'd': j['d']}
                self._scheda_mem()[chiave] = c
                return c
            except (ValueError, KeyError, TypeError):
                return None
        return None

    def _scheda_salva(self, chiave, out):
        t = self.now()
        self._scheda_mem()[chiave] = {'t': t, 'd': out}
        try:
            self.db.kv_set('wcache:' + chiave, json.dumps({'t': t.isoformat(timespec='seconds'), 'd': out}))
        except Exception as e:
            self.log('wallet scheda cache: %s' % type(e).__name__)

    def _scheda_invalida(self):
        """Dopo una scrittura su Wallet la scheda salvata non vale piu': il prossimo giro la ricalcola subito."""
        self.__dict__['_scheda_ep'] = self.__dict__.get('_scheda_ep', 0) + 1  # un rinfresco gia' partito non salva piu'
        self._scheda_mem().clear()
        try:
            for r in self.db.all("SELECT k FROM kv WHERE k LIKE 'wcache:scheda%'"):
                self.db.kv_set(r['k'], '')
        except Exception:
            pass

    def _scheda_rinfresca(self, anno, mese):
        """Ricalcola la scheda in un thread (uno solo alla volta: se e' gia' in corso non parte un secondo)."""
        lock = self.__dict__.setdefault('_scheda_lock', threading.Lock())
        if not lock.acquire(blocking=False):
            return False

        ep = self.__dict__.get('_scheda_ep', 0)

        def lavora():
            try:
                out = self._scheda_calcola(anno, mese)
                if out and ep == self.__dict__.get('_scheda_ep', 0):
                    self._scheda_salva('scheda%04d%02d' % (anno, mese), out)
            except Exception as e:
                self.log('wallet scheda rinfresco: %s' % type(e).__name__)
            finally:
                lock.release()
        threading.Thread(target=lavora, daemon=True, name='scheda-wallet').start()
        return True

    def scheda_riscalda(self):
        """Dal tick: tiene calda la scheda del periodo in corso (ogni ~5 minuti, mai di notte 22-07.30)."""
        if not self._wallet_ok():
            return False
        ora = self.now()
        if ora.hour >= 22 or (ora.hour, ora.minute) < (7, 30):
            return False
        a, m, _d, _al = periodo_budget(ora.date())
        c = self._scheda_leggi('scheda%04d%02d' % (a, m))
        if c and (ora - c['t']).total_seconds() < self.SCHEDA_RISCALDA_MIN * 60:
            return False
        return self._scheda_rinfresca(a, m)

    def _api_wallet_scheda(self, args):
        """Scheda Wallet in una sola richiesta. Risponde subito con l'ultima scheda salvata (con 'aggiornato') e, se e' vecchia
        di piu' di un minuto, la rinfresca in un thread; solo senza nessun dato salvato calcola subito."""
        if not self._wallet_ok():
            return self._err('Wallet non collegato.')
        anno, mese = self._scegli_periodo(args)
        chiave = 'scheda%04d%02d' % (anno, mese)
        c = self._scheda_leggi(chiave)
        if c:
            eta = (self.now() - c['t']).total_seconds()
            if eta < self.SCHEDA_MAX_ORE * 3600:
                if eta > self.SCHEDA_FRESCA_S:
                    self._scheda_rinfresca(anno, mese)
                out = dict(c['d'])
                out['aggiornato'] = c['t'].isoformat(timespec='seconds')
                out['in_aggiornamento'] = eta > self.SCHEDA_FRESCA_S
                return self._ok(out)
        ep = self.__dict__.get('_scheda_ep', 0)
        out = self._scheda_calcola(anno, mese)
        if out is None:
            return self._err('Wallet non raggiungibile adesso.')
        if ep == self.__dict__.get('_scheda_ep', 0):
            self._scheda_salva(chiave, out)
        out['aggiornato'] = self.now().isoformat(timespec='seconds')
        return self._ok(out)

    def _api_wallet_ytd(self, args):
        if not self._wallet_ok():
            return self._err('Wallet non collegato.')
        try:
            return self._ok(self.wallet_confronto_ytd())
        except Exception as e:
            self.log('wallet ytd: %s' % type(e).__name__)
            return self._err('Wallet non raggiungibile adesso.')

    def _api_wallet(self, args):
        if not self._wallet_ok():
            return self._err('Wallet non collegato.')
        try:
            if args.get('cosa') == 'condominio':
                return self._ok(self.wallet_condominio() or {})
            if args.get('mese') and args.get('mese') != 'scorso' and not re.match(r'^\d{4}-(0[1-9]|1[0-2])$', str(args['mese'])):
                return self._err('Mese non valido.')
            return self._ok(self.wallet_spese(*self._scegli_periodo(args)))
        except Exception as e:
            self.log('wallet errore: %s' % e)
            return self._err('Wallet non raggiungibile adesso.')
