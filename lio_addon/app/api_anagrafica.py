"""Anagrafica comune dei fornitori collegata ai dati: comandi `anagrafica_*`.

Mixin di MailAssistant. Lega i nomi dei mittenti delle mail e le controparti dei movimenti di Wallet allo stesso soggetto.
In kv restano solo nomi, domini e id (nessun importo ne' testo di mail). Wallet e Outlook si leggono soltanto: mai scritture.
Le scritture (crea, collega, scollega, conferma suggerimento) chiedono sempre 'conferma': True."""
from datetime import timedelta

from anagrafica import Anagrafica, KV_CHIAVE
from moduli import Comando, Modulo, LETTURA, SCRITTURA

MAX_MAIL = 600
GIORNI_WALLET = 90
MAX_SUGGERIMENTI = 40
MAX_ENTITA_ELENCO = 100
TIPI = ('fornitore', 'banca', 'lavoro', 'negozio', 'altro')


def _num(v):
    try:
        if isinstance(v, dict):
            v = v.get('value')
        return float(v)
    except (TypeError, ValueError):
        return None


def _lista_str(v):
    if not isinstance(v, (list, tuple)):
        return []
    return [str(x).strip()[:120] for x in v if str(x or '').strip()][:20]


class FornitoreMixin:
    """Interfaccia unica, di sola lettura, per dire a quale fornitore dell'anagrafica appartiene un testo.
    Usata da Posta, Soldi/bollette e Documenti/pratiche per raggruppare e mostrare lo stesso nome.
    Una sola lettura del kv (nessuna rete, nessuna scrittura); l'anagrafica caricata si riusa finche' il kv non cambia."""

    def _anag_cache(self):
        try:
            raw = self.db.kv_get(KV_CHIAVE, None)
        except Exception:
            raw = None
        c = self.__dict__.get('_fornitori_cache')
        if c is not None and c[0] == raw:
            return c[1], c[2]
        ana = Anagrafica(lambda k, d=None: raw, lambda k, v: None)  # scrittura disattivata: qui si legge e basta
        memo = {}
        self.__dict__['_fornitori_cache'] = (raw, ana, memo)
        return ana, memo

    def fornitore_di(self, x, addr=None):
        """x: testo (nome mittente, controparte, fornitore), oppure dict con mittente/mittente_addr/controparte/
        fornitore/nome/addr, oppure coppia (nome, indirizzo). Restituisce {'id','nome','tipo'} o None."""
        try:
            nome = None
            if isinstance(x, dict):
                addr = addr or x.get('mittente_addr') or x.get('da_addr') or x.get('addr')
                for k in ('mittente', 'counterParty', 'controparte', 'fornitore', 'nome', 'da'):
                    if x.get(k):
                        nome = x.get(k)
                        break
            elif isinstance(x, (tuple, list)):
                nome = x[0] if x else None
                addr = addr or (x[1] if len(x) > 1 else None)
            else:
                nome = x
            nome = str(nome).strip() if nome else ''
            addr = str(addr).strip() if addr else ''
            if not nome and not addr:
                return None
            ana, memo = self._anag_cache()
            chiave = (nome.lower(), addr.lower())
            if chiave not in memo:
                if len(memo) > 2000:
                    memo.clear()
                e = ana.trova(nome=nome or None, addr=addr or None)
                memo[chiave] = {'id': e['id'], 'nome': e['nome'], 'tipo': e.get('tipo', 'altro')} if e else None
            r = memo[chiave]
            return dict(r) if r else None
        except Exception:
            return None

    def _con_fornitore(self, d, *fonti, chiave='fornitore'):
        """Aggiunge a d (dict di risposta) il nome canonico, solo se noto. Non tocca i campi che ci sono gia'."""
        for f in fonti:
            r = self.fornitore_di(f)
            if r:
                d[chiave] = r['nome']
                break
        return d


class AnagraficaMixin(FornitoreMixin):
    def _anag(self):
        return Anagrafica(self.db.kv_get, self.db.kv_set)

    def _anag_conferma(self, args):
        if (args or {}).get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        return None

    def _anag_mittenti(self):
        """[(nome, indirizzo)] distinti dalle ultime mail ricevute."""
        righe = self.db.all('SELECT mittente, mittente_addr FROM messaggi ORDER BY ricevuto DESC LIMIT ?', (MAX_MAIL,))
        visti, out = set(), []
        for r in righe:
            nome = str(r.get('mittente') or '').strip()
            if nome and nome.lower() not in visti:
                visti.add(nome.lower())
                out.append((nome, r.get('mittente_addr') or ''))
        try:
            for r in self.db.all("SELECT DISTINCT fornitore FROM bollette WHERE fornitore IS NOT NULL AND fornitore!='' LIMIT 200"):
                nome = str(r.get('fornitore') or '').strip()
                if nome and nome.lower() not in visti:
                    visti.add(nome.lower())
                    out.append((nome, ''))
        except Exception:
            pass
        return out

    def _anag_movimenti(self):
        """Movimenti Wallet degli ultimi 90 giorni (lista vuota se Wallet non e' collegato o non risponde)."""
        if not self._wallet_ok():
            return []
        oggi = self.now().date()
        try:
            return list(self.wallet.records((oggi - timedelta(days=GIORNI_WALLET)).isoformat(),
                                            (oggi + timedelta(days=1)).isoformat()) or [])
        except Exception as e:
            self.log('anagrafica wallet: %s' % e)
            return []

    def anagrafica_elenco(self, args=None):
        try:
            ana = self._anag()
            mittenti = self._anag_mittenti()
            nomi_mail = [n for n, _a in mittenti]
            visti, nomi_wallet = set(), []
            for r in self._anag_movimenti():
                cp = str(r.get('counterParty') or '').strip()
                if cp and cp.lower() not in visti:
                    visti.add(cp.lower())
                    nomi_wallet.append(cp)
            sugg = ana.suggerisci(nomi_mail, nomi_wallet)[:MAX_SUGGERIMENTI]
            entita = [{'id': e['id'], 'nome': e['nome'], 'tipo': e.get('tipo', 'altro'),
                       'alias': list(e.get('alias') or []), 'domini': list(e.get('domini') or [])}
                      for e in ana.lista()[:MAX_ENTITA_ELENCO]]
            nc_mail = sum(1 for n, a in mittenti if not ana.trova(nome=n, addr=a))
            nc_wallet = sum(1 for n in nomi_wallet if not ana.trova(nome=n))
            return self._ok({'entita': entita, 'suggerimenti': sugg,
                             'non_collegati': {'mail': nc_mail, 'wallet': nc_wallet}})
        except Exception as e:
            return self._err('Anagrafica non disponibile: %s' % e)

    def anagrafica_crea(self, args):
        args = args or {}
        no = self._anag_conferma(args)
        if no:
            return no
        nome = str(args.get('nome') or '').strip()[:120]
        if not nome:
            return self._err('Manca il nome.')
        tipo = str(args.get('tipo') or 'altro').strip().lower()
        if tipo not in TIPI:
            return self._err('Tipo non valido: scegli tra %s.' % ', '.join(TIPI))
        e = self._anag().crea(nome, tipo, alias=_lista_str(args.get('alias')), domini=_lista_str(args.get('domini')))
        if not e:
            return self._err('Non riesco a creare il soggetto.')
        return self._ok({'id': e['id'], 'nome': e['nome']})

    def anagrafica_collega(self, args):
        args = args or {}
        no = self._anag_conferma(args)
        if no:
            return no
        ana = self._anag()
        a, b = ana.get(args.get('a')), ana.get(args.get('b'))
        if not a or not b:
            return self._err('Soggetto non trovato.')
        if a is b:
            return self._ok({'id': a['id']})
        r = ana.collega(a['id'], b['id'])
        if not r:
            return self._err('Non riesco a unire i due soggetti.')
        return self._ok({'id': r['id']})

    def anagrafica_conferma_suggerimento(self, args):
        """a = nome lato mail, b = nome lato Wallet: stesso soggetto. Crea o aggiorna l'entita' con i due nomi."""
        args = args or {}
        no = self._anag_conferma(args)
        if no:
            return no
        a, b = str(args.get('a') or '').strip(), str(args.get('b') or '').strip()
        if not a or not b:
            return self._err('Servono i due nomi.')
        ana = self._anag()
        addr = ''
        riga = self.db.one('SELECT mittente_addr FROM messaggi WHERE mittente=? ORDER BY ricevuto DESC LIMIT 1', (a,))
        if riga:
            addr = riga.get('mittente_addr') or ''
        ea, eb = ana.trova(nome=a, addr=addr), ana.trova(nome=b)
        if ea and eb and ea is not eb:
            e = ana.collega(ea['id'], eb['id'])
        elif ea or eb:
            e = ea or eb
            ana.aggiungi_alias(e['id'], nome=a, addr=addr)
            ana.aggiungi_alias(e['id'], nome=b)
        else:
            e = ana.crea(a, 'altro', alias=[b])
            if e:
                ana.aggiungi_alias(e['id'], addr=addr)
        if not e:
            return self._err('Non riesco a collegare i due nomi.')
        e = ana.get(e['id']) or e
        return self._ok({'id': e['id'], 'nome': e['nome'], 'alias': list(e.get('alias') or [])})

    def anagrafica_scollega(self, args):
        args = args or {}
        no = self._anag_conferma(args)
        if no:
            return no
        ana = self._anag()
        if not ana.get(args.get('id')):
            return self._err('Soggetto non trovato.')
        if not ana.scollega(args.get('id'), str(args.get('alias') or '')):
            return self._err('Alias non trovato.')
        return self._ok({})

    def anagrafica_correla(self, args):
        try:
            ana = self._anag()
            e = ana.get((args or {}).get('id'))
            if not e:
                return self._err('Soggetto non trovato.')
            righe = self.pratiche.righe_mail_con_pratica(MAX_MAIL)
            mail = []
            for r in righe:
                t = ana.trova(nome=r.get('mittente'), addr=r.get('mittente_addr'))
                if not t or t['id'] != e['id'] or r.get('importo') is None:
                    continue
                mail.append({'titolo': r.get('titolo') or r.get('oggetto') or '', 'data': str(r.get('ricevuto') or '')[:10],
                             'importo': r['importo']})
            visti = {(round(float(m['importo']), 2), m['data']) for m in mail}
            try:
                for b in self.db.all('SELECT id, oggetto, ricevuta, scadenza, fornitore, importo, msg_key FROM bollette '
                                     'WHERE importo IS NOT NULL ORDER BY id DESC LIMIT ?', (MAX_MAIL,)):
                    addr = ''
                    if b.get('msg_key'):
                        m = self.db.one('SELECT mittente_addr FROM messaggi WHERE key=?', (b['msg_key'],))
                        addr = (m or {}).get('mittente_addr') or ''
                    t = ana.trova(nome=b.get('fornitore'), addr=addr)
                    if not t or t['id'] != e['id']:
                        continue
                    data = str(b.get('scadenza') or b.get('ricevuta') or '')[:10]
                    if (round(float(b['importo']), 2), str(b.get('ricevuta') or '')[:10]) in visti:
                        continue  # e' la stessa bolletta gia' arrivata come mail con pratica
                    mail.append({'titolo': b.get('oggetto') or 'Bolletta', 'data': data, 'importo': b['importo'],
                                 'origine': 'bolletta', 'bolletta_id': b['id']})
            except Exception as ex:
                self.log('anagrafica bollette: %s' % ex)
            movs = []
            for r in self._anag_movimenti():
                v = _num(r.get('amount'))
                if v is None:
                    continue
                movs.append({'data': str(r.get('recordDate') or '')[:10], 'importo': v, 'note': str(r.get('note') or '')[:120]})
            out = [{'mail': x['mail'], 'movimento': x['movimento'], 'giorni': x['giorni'], 'certezza': x['certezza']}
                   for x in ana.correla(e['id'], mail, movs)]
            return self._ok(out)
        except Exception as ex:
            return self._err('Correlazione non disponibile: %s' % ex)


def modulo_anagrafica(app):
    return Modulo('anagrafica', descrizione='Lo stesso fornitore con nomi diversi tra mail, Wallet e documenti', comandi=[
        Comando('anagrafica_elenco', app.anagrafica_elenco, LETTURA, lento=True,
                descrizione='Soggetti noti, suggerimenti di collegamento mail-Wallet e nomi ancora non collegati'),
        Comando('anagrafica_crea', app.anagrafica_crea, SCRITTURA, conferma=True,
                descrizione='Crea un soggetto (nome, tipo, alias, domini)'),
        Comando('anagrafica_collega', app.anagrafica_collega, SCRITTURA, conferma=True,
                descrizione='Unisce due soggetti che sono lo stesso'),
        Comando('anagrafica_conferma_suggerimento', app.anagrafica_conferma_suggerimento, SCRITTURA, conferma=True,
                descrizione='Conferma che un nome delle mail e uno di Wallet sono lo stesso soggetto'),
        Comando('anagrafica_scollega', app.anagrafica_scollega, SCRITTURA, conferma=True,
                descrizione='Toglie un alias a un soggetto e ricorda di non ricollegarlo'),
        Comando('anagrafica_correla', app.anagrafica_correla, LETTURA, lento=True,
                descrizione='Abbina le mail con importo di un soggetto ai movimenti di Wallet degli ultimi 90 giorni'),
    ])
