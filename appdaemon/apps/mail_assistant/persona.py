"""Piu' assistente che programma: memoria di cio' che so di te, cose da tenere d'occhio, fiducia a gradini e rendiconto.
Mixin di Assistant. Tutto resta nel database di casa; i fatti vanno ai prompt solo mascherati."""
import json
import re
import uuid
from datetime import datetime, timedelta

from core_base import sanitize, variazione_costo, clean_title, AZIONE_VARIAZIONE_COSTO

MAX_FATTI = 60
MAX_OSSERVATORI = 20
OSSERVA_GIORNI = 30
SOGLIA_FIDUCIA = 8  # spostamenti proposti e approvati a mano prima di offrire di farli da sola
GIORNI = ['lunedi', 'martedi', 'mercoledi', 'giovedi', 'venerdi', 'sabato', 'domenica']


def _senza_accenti(t):
    return (t or '').lower().translate(str.maketrans('àèéìòù', 'aeeiou'))


def entro_data(testo, oggi):
    """'domani', 'venerdi', '3 giorni' -> data ISO; None se non la capisco."""
    t = _senza_accenti(testo or '').strip()
    if not t:
        return None
    if t.startswith('oggi'):
        return oggi.isoformat()
    if t.startswith('dopodomani'):
        return (oggi + timedelta(days=2)).isoformat()
    if t.startswith('domani'):
        return (oggi + timedelta(days=1)).isoformat()
    m = re.match(r'(\d{1,2})\s+giorn', t)
    if m:
        return (oggi + timedelta(days=min(int(m.group(1)), 60))).isoformat()
    for i, g in enumerate(GIORNI):
        if t.startswith(g):
            d = (i - oggi.weekday()) % 7 or 7
            return (oggi + timedelta(days=d)).isoformat()
    return None


class PersonaMixin:
    # ---------------------------------------------------------------- memoria
    def _kvl(self, chiave):
        try:
            v = json.loads(self.db.kv_get(chiave) or '[]')
            return v if isinstance(v, list) else []
        except ValueError:
            return []

    def _mem(self):
        m = self.__dict__.get('_mem_obj')
        if m is None:
            import memoria as MEM
            try:
                from anonimizza import classifica
            except Exception:      # noqa: BLE001
                classifica = None
            radice = (getattr(self, 'data_dir', None) or (getattr(self, 'settings', None) or {}).get('data_dir') or '')

            def ripulisci(frasi):
                """Toglie dalle cronologie derivate (chat) le righe che contengono cio' che e' stato dimenticato."""
                try:
                    h = json.loads(self.db.kv_get('chat_hist') or '[]')
                except ValueError:
                    return
                n = [_senza_accenti(f) for f in frasi if f]
                resto = [x for x in h if not any(f and (f in _senza_accenti(' '.join(str(y) for y in x[:2]))) for f in n)]
                if len(resto) != len(h):
                    self.db.kv_set('chat_hist', json.dumps(resto, ensure_ascii=False))
            m = MEM.Memoria(self.db.kv_get, self.db.kv_set, radice, self.now, classifica, ripulisci)
            self.__dict__['_mem_obj'] = m
        return m

    def fatti(self):
        return [{'id': v['id'], 'testo': v['testo'], 'creato': v.get('creato', ''), 'cat': v.get('cat', 'altro')} for v in self._mem().voci()]

    def memoria_aggiungi(self, testo):
        voce, _ = self._mem().aggiungi(testo)
        return voce

    def memoria_testo(self):
        """Fatti per i prompt: mascherati come ogni altro testo che va a un modello; quelli esclusi non partono mai."""
        return '\n'.join('- ' + sanitize(t) for t in self._mem().testo_prompt(25))

    def _api_appunti_elenco(self, args):
        return self._ok({'fatti': self.fatti(), 'osservatori': self._osservatori_attivi()})

    def _api_appunti_aggiungi(self, args):
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        f = self.memoria_aggiungi(args.get('testo'))
        if not f:
            v = self._mem().valuta(args.get('testo'))
            return self._err(v.get('messaggio') or 'Scrivi una frase un po\' piu\' lunga.')
        self.registra('memoria', f['testo'][:100])
        return self._ok({'fatto': f, 'fatti': self.fatti()})

    def _api_appunti_elimina(self, args):
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        if not self._mem().dimentica(str(args.get('id') or '')):
            return self._err('Non trovo questo appunto.')
        return self._ok({'fatti': self.fatti()})

    # ---------------------------------------------------------------- cose da tenere d'occhio
    def _osservatori(self):
        return self._kvl('osservatori')

    def _osservatori_attivi(self):
        return [o for o in self._osservatori() if o.get('stato') == 'attivo']

    def osservatore_aggiungi(self, chi, entro=None):
        chi = re.sub(r'\s+', ' ', str(chi or '')).strip()[:60]
        if len(chi) < 2:
            return None
        att = self._osservatori_attivi()
        if len(att) >= MAX_OSSERVATORI:
            return None
        oggi = self.now().date()
        o = {'id': uuid.uuid4().hex[:8], 'chi': chi, 'entro': entro_data(entro, oggi) if entro else None,
             'solo_se_manca': False, 'creato': self.now().isoformat(timespec='seconds'),
             'scade': (oggi + timedelta(days=OSSERVA_GIORNI)).isoformat(), 'stato': 'attivo'}
        self.db.kv_set('osservatori', json.dumps((self._osservatori() + [o])[-60:], ensure_ascii=False))
        return o

    def _api_osservatore_aggiungi(self, args):
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        o = self.osservatore_aggiungi(args.get('chi'), args.get('entro'))
        if not o:
            return self._err('Dimmi di chi aspetti la risposta (o ne tieni già troppi d\'occhio).')
        self.registra('osservatore', 'Tengo d\'occhio la risposta di %s' % o['chi'])
        return self._ok({'osservatori': self._osservatori_attivi()})

    def _api_osservatore_elimina(self, args):
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        oid = str(args.get('id') or '')
        tutti = self._osservatori()
        n = 0
        for o in tutti:
            if o['id'] == oid and o.get('stato') == 'attivo':
                o['stato'] = 'annullato'
                n += 1
        if not n:
            return self._err('Non trovo questa cosa da tenere d\'occhio.')
        self.db.kv_set('osservatori', json.dumps(tutti, ensure_ascii=False))
        return self._ok({'osservatori': self._osservatori_attivi()})

    def controlla_osservatori(self):
        """Ritorna le notifiche da mandare: [(titolo, testo)]. Chi ha risposto -> chiuso; chi non ha risposto entro la data -> promemoria."""
        tutti = self._osservatori()
        if not any(o.get('stato') == 'attivo' for o in tutti):
            return []
        oggi = self.now().date().isoformat()
        out, cambiato = [], False
        for o in tutti:
            if o.get('stato') != 'attivo':
                continue
            like = '%' + o['chi'] + '%'
            m = self.db.one("SELECT oggetto, mittente FROM messaggi WHERE ricevuto>? AND categoria NOT IN ('inviata','cestinata','archiviata','duplicato','non_attinente') "
                            "AND (mittente LIKE ? OR mittente_addr LIKE ?) ORDER BY ricevuto DESC LIMIT 1",
                            (o['creato'], like, like))
            if m:
                o['stato'] = 'fatto'
                cambiato = True
                out.append(('%s ha risposto' % o['chi'], (m.get('oggetto') or 'Nuova mail')[:120]))
            elif o.get('entro') and oggi >= o['entro'] and not o.get('avvisato'):
                o['avvisato'] = True
                cambiato = True
                out.append(('%s non ha ancora risposto' % o['chi'], 'Aspettavi una risposta entro %s. Vuoi che gli scriva un sollecito?' % o['entro']))
            elif oggi > o.get('scade', '9999'):
                o['stato'] = 'scaduto'
                cambiato = True
        if cambiato:
            self.db.kv_set('osservatori', json.dumps(tutti, ensure_ascii=False))
        return out

    # ---------------------------------------------------------------- proposte pronte
    def _api_proposte_pronte(self, args):
        """Cose gia' preparate che aspettano solo un tuo si': spostamenti di pratiche chiuse e scadenze da mettere in calendario."""
        oggi = self.now().date().isoformat()
        da = (self.now() - timedelta(days=14)).isoformat(timespec='seconds')
        mosse = []
        for p in self.pratiche.chiuse_outlook_dal(da):
            if (self.db.kv_get('move:%d' % p['id']) or '') not in ('', 'proposta'):
                continue
            gid, e = self._graph_msg(p)
            if e:
                continue
            cartella = self.proponi_cartella(p)
            if cartella:
                mosse.append({'id': p['id'], 'titolo': p['titolo'], 'cartella': cartella})
            if len(mosse) >= 5:
                break
        eventi = self.pratiche.da_proporre_evento(oggi, 5)
        return self._ok({'spostamenti': mosse, 'eventi': [dict(x) for x in eventi]})

    # ---------------------------------------------------------------- aumenti di prezzo gia' arrivati
    def recupera_variazioni_costo(self, giorni=90):
        """Una volta sola: le mail su aumenti o cambi di prezzo finite tra notifiche e informazioni diventano
        pratiche ad alta priorita'. Tocca solo il database di casa, non la posta."""
        if self.db.kv_get('costi_recuperati_v1'):
            return 0
        self.db.kv_set('costi_recuperati_v1', self.now().isoformat(timespec='seconds'))
        da = (self.now() - timedelta(days=giorni)).isoformat(timespec='seconds')
        n = 0
        for m in self.db.all("SELECT * FROM messaggi WHERE categoria IN ('newsletter','info') AND pratica_id IS NULL "
                             "AND ricevuto>=? ORDER BY ricevuto", (da,)):
            if not variazione_costo(m['oggetto'], m['corpo']):
                continue
            pid = self.pratiche.crea(clean_title(m['oggetto'] or 'Variazione di prezzo')[:90], AZIONE_VARIAZIONE_COSTO,
                                     m['key'], m['account'], None, None, 'alta', 0, 'da_fare')
            self.db.q("UPDATE messaggi SET categoria='pratica', pratica_id=? WHERE key=?", (pid, m['key']))
            self.registra('pratica_creata', 'Variazione di prezzo: %s' % (m['oggetto'] or '')[:80])
            n += 1
        return n

    def riapri_scadenze_chiuse(self):
        """Una volta sola: le pratiche con scadenza futura chiuse solo perche' la mail e' stata spostata (non da te)
        tornano aperte. Tocca solo il database di casa."""
        if self.db.kv_get('riaperte_v2'):
            return 0
        self.db.kv_set('riaperte_v1', self.now().isoformat(timespec='seconds'))
        self.db.kv_set('riaperte_v2', self.now().isoformat(timespec='seconds'))  # v2: erano state chiuse anche dal controllo "mail sparite"
        oggi = self.now().date().isoformat()
        n = 0
        for p in self.pratiche.riaprire_per_errore(oggi):
            tag = '%%(#%d)%%' % p['id']
            mossa = self.db.one("SELECT 1 x FROM registro WHERE tipo='mail_spostata' AND dettaglio LIKE ?", (tag,))
            da_te = self.db.one("SELECT 1 x FROM registro WHERE tipo='pratica_chiusa' AND dettaglio LIKE ?", (tag,))
            if not mossa or da_te:
                continue
            self.pratiche.riapri(p['id'])
            self.segna_riaperta(p['id'])
            self.registra('pratica_riaperta', '%s (#%d): chiusa per errore quando la mail e\' stata spostata' % (p['titolo'], p['id']))
            n += 1
        return n

    def pulisci_pratiche_doppie(self):
        """Una volta sola: importi assurdi (>= 1 milione) tolti; bollette aperte duplicate (stessa scadenza, stesso importo
        o uno dei due assurdo) unite: resta la piu' recente, l'altra si chiude come duplicata. Solo database di casa."""
        if self.db.kv_get('doppie_v1'):
            return 0
        self.db.kv_set('doppie_v1', self.now().isoformat(timespec='seconds'))
        ps = self.pratiche.sospette_doppie()
        pazzi = {p['id'] for p in ps if p['importo'] is not None and p['importo'] >= 1000000}
        n = 0
        tenute = []
        for p in ps:
            doppia = next((k for k in tenute if k['scadenza'] == p['scadenza'] and
                           (p['id'] in pazzi or k['importo'] == p['importo'])), None)
            if doppia:
                self.pratiche.chiudi_duplicata(p['id'])
                self.registra('pratica_duplicata', '%s (#%d): doppione di #%d, unita' % (p['titolo'][:60], p['id'], doppia['id']))
                n += 1
            else:
                tenute.append(p)
        for i in pazzi:
            self.pratiche.azzera_importo(i, solo_aperta=True)
        return n

    # ---------------------------------------------------------------- Lio proattivo: schede di suggerimento
    LIO_MAX_SCHEDE = 3
    LIO_TAB = ('oggi', 'posta', 'wallet', 'agenda', 'casa')
    # Oggi vede tutto; ogni altra schermata vede SOLO le proposte del proprio tema (ordine = importanza)
    LIO_ORDINE = {'oggi': ('scadenza', 'casa', 'risposta', 'prova', 'ferma', 'spese', 'promo', 'agenda'),
                  'posta': ('risposta', 'prova', 'promo'),
                  'wallet': ('spese', 'scadenza'),
                  'agenda': ('agenda',),
                  'casa': ('casa',)}

    def _lio_snoozati(self):
        """id scheda -> data (ISO) fino a cui non la riproporre. Le scadute si buttano via."""
        try:
            d = json.loads(self.db.kv_get('lio_snooze') or '{}')
        except ValueError:
            d = {}
        if not isinstance(d, dict):
            return {}
        oggi = self.now().isoformat(timespec='seconds')
        return {k: v for k, v in d.items() if isinstance(v, str) and v > oggi}

    def _api_lio_snooze(self, args):
        """Posticipa (o scarta per oggi) una scheda: non la riproporro' per `giorni` giorni (default 1, massimo 30)."""
        sid = str(args.get('id') or '').strip()
        if not re.match(r'^[a-z]{2,10}:[A-Za-z0-9_.-]{1,60}$', sid):
            return self._err('Scheda non valida.')
        try:
            giorni = max(1, min(int(args.get('giorni', 1)), 30))
        except (TypeError, ValueError):
            return self._err('Giorni non validi.')
        d = self._lio_snoozati()
        d[sid] = (self.now() + timedelta(days=giorni)).isoformat(timespec='seconds')
        if len(d) > 300:  # piu' vecchie via
            for k in sorted(d, key=d.get)[:len(d) - 300]:
                d.pop(k, None)
        self.db.kv_set('lio_snooze', json.dumps(d))
        return self._ok({'id': sid, 'fino': d[sid][:10]})

    @staticmethod
    def _lio_azione(etichetta, cmd, args=None, conferma=False):
        return {'etichetta': etichetta, 'cmd': cmd, 'args': dict(args or {}), 'conferma_richiesta': bool(conferma)}

    def _lio_scheda(self, sid, tipo, titolo, testo, azioni, pratica_id=None):
        # ogni scheda si puo' rimandare: "Dopo". `pratica_id` serve a non mostrare due volte la stessa pratica.
        azioni = list(azioni) + [self._lio_azione('Dopo', 'lio_snooze', {'id': sid, 'giorni': 1})]
        sc = {'id': sid, 'tipo': tipo, 'titolo': titolo, 'testo': testo, 'azioni': azioni}
        if pratica_id is not None:
            sc['pratica_id'] = pratica_id
        return sc

    @staticmethod
    def _lio_e_ricevuta(p):
        """La pratica e' la ricevuta di un pagamento gia' fatto: non e' una cosa da fare (si chiude con la prova)."""
        import vita_pratiche as VP
        return VP.e_ricevuta_pagamento(p['titolo'])

    def _lio_schede_scadenze(self, oggi):
        out = []
        for p in self.open_pratiche():
            if not p['scadenza'] or p['stato'] != 'da_fare' or self._lio_e_ricevuta(p):
                continue
            try:
                d = datetime.strptime(str(p['scadenza'])[:10], '%Y-%m-%d').date()
            except ValueError:
                continue
            giorni = (d - oggi).days
            if giorni > 14:
                continue
            when = ('e\' scaduta il %s' % d.strftime('%d/%m')) if giorni < 0 else ('scade oggi' if giorni == 0 else
                    'scade domani' if giorni == 1 else 'scade tra %d giorni (%s)' % (giorni, d.strftime('%d/%m')))
            imp = (' Importo: %s \u20AC.' % ('%.2f' % p['importo']).replace('.', ',')) if p['importo'] else ''
            titolo = clean_title(p['titolo'])
            sid = 'scad:%d' % p['id']
            out.append((giorni, self._lio_scheda(sid, 'scadenza', titolo, ('%s %s.%s' % (titolo, when, imp)).strip(),
                [self._lio_azione('Apri', 'pratica', {'id': p['id']}),
                 self._lio_azione('Fatto', 'chiudi', {'id': p['id']}, True)], pratica_id=p['id'])))
        out.sort(key=lambda x: x[0])
        import vita_pratiche as VP
        return [dict(x[1], urgenza=VP.urgenza('scadenza', x[0])) for x in out]

    def _lio_schede_prove(self):
        """«Chiudo?»: pratiche gia' fatte secondo una prova indiretta (ricevuta, Wallet, risposta inviata, scadenza passata)."""
        if not self.setting('pratiche_proattive'):
            return []
        out = []
        for p, pr in self.vita_prove():
            if pr['livello'] != 'media':
                continue
            titolo = clean_title(p['titolo'])
            az = [self._lio_azione('Chiudi', 'chiudi', {'id': p['id']}, True),
                  self._lio_azione('Rimanda', 'pratica_rimanda', {'id': p['id'], 'giorni': 3})]
            out.append(self._lio_scheda('prova:%d' % p['id'], 'prova', 'Chiudo «%s»?' % titolo[:60], pr['motivo'], az, pratica_id=p['id']))
        return out

    def _lio_schede_ferme(self):
        """Pratiche ferme da giorni: si chiudono, si rimandano o si delegano con un tocco. Sempre con la prossima azione scritta."""
        if not self.setting('pratiche_proattive'):
            return []
        import vita_pratiche as VP
        oggi = self.now().date()
        out = []
        for p in self.open_pratiche():
            if self._lio_e_ricevuta(p):
                continue
            giorni = self.vita_giorni_fermi(p)
            sc = VP._d(p['scadenza'])
            if giorni < 7 or (sc is not None and sc >= oggi):
                continue
            titolo = clean_title(p['titolo'])
            testo = VP.prossima_azione(p, oggi, ha_bozza=False, giorni=giorni)
            az = [self._lio_azione('Chiudi', 'chiudi', {'id': p['id']}, True),
                  self._lio_azione('Rimanda', 'pratica_rimanda', {'id': p['id'], 'giorni': 7})]
            if callable(getattr(self, 'delega_fn', None)):
                az.append(self._lio_azione('Delega', 'pratica_delega', {'id': p['id']}, True))
            out.append((giorni, self._lio_scheda('ferma:%d' % p['id'], 'ferma', '%s \u00B7 ferma da %d giorni' % (titolo[:50], giorni), testo, az, pratica_id=p['id'])))
        out.sort(key=lambda x: -x[0])
        return [x[1] for x in out]

    def _lio_schede_risposte(self):
        out = []
        for p in self.open_pratiche():
            if p['stato'] != 'da_fare' or not p['richiede_risposta'] or self._lio_e_ricevuta(p):
                continue
            b = self.db.one("SELECT id FROM bozze WHERE pratica_id=? AND stato IN ('pronta','notificata') ORDER BY id DESC", (p['id'],))
            if not b:
                continue
            titolo = clean_title(p['titolo'])
            out.append(self._lio_scheda('risp:%d' % p['id'], 'risposta', titolo,
                'Ho preparato una bozza di risposta. Non parte finche\' non la confermi.',
                [self._lio_azione('Leggi bozza', 'pratica', {'id': p['id']}),
                 self._lio_azione('Invia', 'bozza', {'azione': 'send', 'id': b['id']}, True)], pratica_id=p['id']))
        return out

    def _lio_schede_promo(self):
        try:
            r = self.api('mail', {'filtro': 'scartare', 'limit': 100})
        except Exception:
            return []
        el = (r.get('data') or {}).get('mail') or [] if r.get('ok') else []
        keys = [m['key'] for m in el if m.get('key') and not m.get('pratica_id')]
        if len(keys) < 3:
            return []
        n = len(keys)
        return [self._lio_scheda('promo:lotto', 'promo', 'Mail da scartare',
                '%d mail tra pubblicit\u00E0 e notifiche automatiche. Vanno nel cestino, si recuperano da Outlook.' % n,
                [self._lio_azione('Rivedi', 'mail', {'filtro': 'scartare'}),
                 self._lio_azione('Cestina %d' % n, 'mail_cestina', {'keys': keys[:100]}, True)])]

    def _lio_schede_spese(self):
        if not getattr(self, 'wallet', None) or not hasattr(self, 'wallet_da_verificare'):
            return []
        try:
            el = self.wallet_da_verificare()
        except Exception:
            return []
        if not el:
            return []
        n = len(el)
        voci = [{'id': x['id']} for x in el[:100]]
        return [self._lio_scheda('spese:lotto', 'spese', 'Spese da verificare',
                ('%d spese nuove. Se le categorie ti sembrano giuste le approvo tutte in un tocco.' % n) if n != 1 else '1 spesa nuova da verificare.',
                [self._lio_azione('Rivedi', 'wallet_verifica'),
                 self._lio_azione('Approva %d' % len(voci), 'wallet_approva', {'items': voci}, True)])]

    def _lio_schede_agenda(self, oggi):
        """Scadenze che cadono nello stesso giorno di impegni in agenda (serve il calendario: lo inietta l'app come eventi_agenda)."""
        fn = getattr(self, 'eventi_agenda', None)
        if not callable(fn):
            return []
        try:
            eventi = fn(7) or []
        except Exception:
            return []
        per_giorno = {}
        for inizio, titolo in eventi:
            per_giorno.setdefault(str(inizio)[:10], []).append(titolo)
        out = []
        for p in self.open_pratiche():
            if not p['scadenza'] or p['stato'] != 'da_fare':
                continue
            gg = str(p['scadenza'])[:10]
            if gg in per_giorno and len(per_giorno[gg]) >= 2:
                titolo = clean_title(p['titolo'])
                out.append(self._lio_scheda('agen:%d' % p['id'], 'agenda', 'Giornata piena',
                    '%s scade lo stesso giorno di %d impegni. Conviene farla prima.' % (titolo, len(per_giorno[gg])),
                    [self._lio_azione('Apri', 'pratica', {'id': p['id']})]))
        return out

    def _lio_schede_casa(self, adesso):
        """Schede dallo stato reale della casa (solo entita' consentite, solo lettura). Lo stato lo da' l'app (casa_entita)."""
        fn = getattr(self, 'casa_entita', None)
        if not callable(fn):
            return []
        try:
            ents = fn() or []
        except Exception:
            return []
        import casa
        out = []
        for c in casa.schede_casa(ents, adesso):
            azioni = list(c['azioni'])
            out.append(self._lio_scheda(c['id'], c['tipo'], c['titolo'], c['testo'], azioni))
            out[-1]['sensibile'] = bool(c.get('sensibile'))
        return out

    def _api_lio_suggerimenti(self, args):
        """Al massimo 3 schede per la schermata `tab`: cosa fare adesso, con le azioni. Nessuna azione parte da sola:
        quelle che scrivono hanno conferma_richiesta=True e il client deve chiedere conferma e passare conferma:true."""
        tab = str(args.get('tab') or 'oggi')
        if tab not in self.LIO_TAB:
            return self._err('Schermata non valida.')
        oggi = self.now().date()
        gruppi = {'scadenza': lambda: self._lio_schede_scadenze(oggi), 'risposta': self._lio_schede_risposte,
                  'prova': self._lio_schede_prove, 'ferma': self._lio_schede_ferme,
                  'promo': self._lio_schede_promo, 'spese': self._lio_schede_spese,
                  'agenda': lambda: self._lio_schede_agenda(oggi), 'casa': lambda: self._lio_schede_casa(self.now())}
        snooze = self._lio_snoozati()
        per_cat = []
        for nome in self.LIO_ORDINE[tab]:
            if nome == 'spese' and tab not in ('oggi', 'wallet'):
                continue  # costa una chiamata a Wallet: solo dove serve
            try:
                trovate = [sc for sc in gruppi[nome]() if sc['id'] not in snooze]
            except Exception as e:
                self.log('lio schede %s errore: %s' % (nome, type(e).__name__))
                continue
            if trovate:
                per_cat.append(trovate)
        # «Cosa farei ora»: tutte le schede ordinate per urgenza (scadute e di oggi prima, poi risposte, casa, pratiche gia' fatte...),
        # le prime tre. A parita' di urgenza vince l'ordine di importanza della schermata. Una per categoria prima di ripeterne una.
        import vita_pratiche as VP
        for g in per_cat:
            for sc in g:
                sc.setdefault('urgenza', VP.urgenza(sc.get('tipo')))
        # una pratica compare UNA volta sola (la scheda piu' urgente; a parita' vince la categoria piu' importante) e mai se la
        # schermata la mostra gia' altrove («Adesso»): il pannello passa `escludi_pratiche`
        escl = set()
        for x in (args.get('escludi_pratiche') or []) if isinstance(args.get('escludi_pratiche'), list) else []:
            try:
                escl.add(int(x))
            except (TypeError, ValueError):
                pass
        migliore = {}
        for g in per_cat:
            for sc in g:
                pid = sc.get('pratica_id')
                if pid is not None and (pid not in migliore or sc['urgenza'] > migliore[pid]['urgenza']):
                    migliore[pid] = sc
        per_cat = [[sc for sc in g if sc.get('pratica_id') is None or (migliore.get(sc['pratica_id']) is sc and sc['pratica_id'] not in escl)]
                   for g in per_cat]
        per_cat = [g for g in per_cat if g]
        if tab == 'oggi':
            prime = sorted((g[0] for g in per_cat), key=lambda sc: -sc['urgenza'])
            resto = sorted((sc for g in per_cat for sc in g[1:]), key=lambda sc: -sc['urgenza'])
            schede = (prime + resto)[:self.LIO_MAX_SCHEDE]
            schede.sort(key=lambda sc: -sc['urgenza'])
        else:   # le altre schermate tengono il loro ordine di importanza (LIO_ORDINE)
            schede = [g[0] for g in per_cat][:self.LIO_MAX_SCHEDE]
            for g in per_cat:
                for sc in g[1:]:
                    if len(schede) >= self.LIO_MAX_SCHEDE:
                        break
                    schede.append(sc)
        from core_base import in_quiet_hours
        # silenzio 22:00-07:30: le schede ci sono se apri l'app, ma Lio non le spinge (notifiche) e la UI non le evidenzia
        return self._ok({'tab': tab, 'schede': schede, 'silenzio': bool(in_quiet_hours(self.now()))})

    # ---------------------------------------------------------------- fiducia a gradini
    def fiducia_conta(self, tipo):
        c = self._kvd('fiducia')
        c[tipo] = int(c.get(tipo, 0)) + 1
        self.db.kv_set('fiducia', json.dumps(c))

    def _kvd(self, chiave):
        try:
            v = json.loads(self.db.kv_get(chiave) or '{}')
            return v if isinstance(v, dict) else {}
        except ValueError:
            return {}

    def offerte_fiducia(self):
        """Quando hai approvato tante volte lo stesso tipo di azione, offro di farla da sola (sempre con Annulla)."""
        c, no = self._kvd('fiducia'), self._kvd('fiducia_no')
        out = []
        if not self.setting('auto_move') and c.get('sposta', 0) >= SOGLIA_FIDUCIA and not no.get('sposta'):
            out.append({'tipo': 'sposta', 'n': c['sposta'],
                        'testo': 'Hai approvato %d spostamenti di fila. Vuoi che sposti da sola le pratiche chiuse? Puoi sempre annullare.' % c['sposta']})
        return out

    def _api_fiducia_rifiuta(self, args):
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        tipo = str(args.get('tipo') or '')
        if tipo not in ('sposta',):
            return self._err('Tipo non valido.')
        no = self._kvd('fiducia_no')
        no[tipo] = self.now().date().isoformat()
        self.db.kv_set('fiducia_no', json.dumps(no))
        return self._ok({})

    # ---------------------------------------------------------------- rendiconto serale
    def rendiconto_sera(self, now):
        """Cosa ho fatto oggi, cosa aspetto, cosa scade domani. None se non c'e' niente da dire."""
        giorno = now.date().isoformat()
        reg = self.db.all("SELECT tipo FROM registro WHERE quando>=? AND esito='ok'", (giorno,))
        n = {}
        for r in reg:
            n[r['tipo']] = n.get(r['tipo'], 0) + 1
        fatto = []
        for tipo, sing, plur in (('mail_spostata', 'mail spostata', 'mail spostate'), ('mail_cestinata', 'mail nel cestino', 'mail nel cestino'),
                                 ('pratica_chiusa', 'pratica chiusa', 'pratiche chiuse'), ('risposta_inviata', 'risposta inviata', 'risposte inviate'),
                                 ('wallet_etichette', 'etichetta in Wallet', 'etichette in Wallet')):
            if n.get(tipo):
                fatto.append('%d %s' % (n[tipo], sing if n[tipo] == 1 else plur))
        att = self._osservatori_attivi()
        in_attesa = {'n': self.pratiche.contatori()['in_attesa']}
        righe = []
        if fatto:
            righe.append('Oggi: ' + ', '.join(fatto) + '.')
        if att or in_attesa.get('n'):
            parti = []
            if att:
                parti.append('la risposta di ' + ', '.join(o['chi'] for o in att[:3]))
            if in_attesa.get('n'):
                parti.append('%d %s' % (in_attesa['n'], 'pratica' if in_attesa['n'] == 1 else 'pratiche'))
            righe.append('Aspetto: ' + ' e '.join(parti) + '.')
        return righe
