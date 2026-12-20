"""API della posta (Outlook/Graph): lettura, spostamento, cestino: mixin di Assistant."""
import json
from datetime import datetime, timedelta
import sources
import re
from core_base import clean_title, semaforo


_RE_RICEVUTA = re.compile(r'\b(ricevuta|fattura|bolletta|scontrino|conferma (?:d.)?ordine|ordine confermato|pagamento ricevuto|'
                          r'estratto conto|receipt|invoice)\b', re.I)


class PostaMixin:
    def _graph_msg(self, p):
        """(graph_id, errore) per una pratica Outlook."""
        msg = self.db.one('SELECT * FROM messaggi WHERE key=?', (p['msg_key'],))
        if not msg or msg['account'] != 'outlook' or self.graph is None:
            return None, 'Questa mail non e\' su Outlook collegato.'
        try:
            gid = json.loads(msg['meta']).get('graph_id')
        except ValueError:
            gid = None
        if not gid:
            return None, 'Manca l\'identificativo del messaggio Outlook.'
        return gid, None

    def _api_mail(self, args):
        """Tutte le mail lette, ognuna con il suo semaforo. Filtri: tutte, vedere, leggere, scartare, spam, chiuse."""
        filtro = str(args.get('filtro', 'tutte'))
        if filtro != 'tutte' and filtro not in self.SEMAFORI_FILTRI:
            return self._err('Filtro non valido.')
        try:
            limit = max(1, min(int(args.get('limit', 80)), 200))
        except (TypeError, ValueError):
            return self._err('Limite non valido.')
        today = self.now().date()
        q = str(args.get('q') or '').strip()
        # niente corpo (pesante): serve solo cio' che disegna l'elenco; la meta solo per i rimbalzi
        sql = ("SELECT key, pratica_id, oggetto, mittente, mittente_addr, ricevuto, categoria, "
               "CASE WHEN categoria='rimbalzo' THEN meta END AS meta FROM messaggi "
               "WHERE categoria NOT IN ('duplicato','storico','cestinata','archiviata','inviata','non_attinente')")
        par = []
        if q:
            sql += ' AND (oggetto LIKE ? OR mittente LIKE ? OR mittente_addr LIKE ?)'
            par += ['%' + q + '%'] * 3
        sql += ' ORDER BY ricevuto DESC LIMIT 600'
        righe, conteggi = [], {}
        msgs = self.db.all(sql, tuple(par))
        pcache = self.pratiche.per_ids({m['pratica_id'] for m in msgs if m['pratica_id']})  # una query per blocco
        addrs = sorted({(m['mittente_addr'] or '').lower() for m in msgs if m['mittente_addr']})
        conta = {}
        for i in range(0, len(addrs), 400):
            blocco = addrs[i:i + 400]
            for r in self.db.all("SELECT lower(mittente_addr) a, COUNT(*) n FROM messaggi WHERE lower(mittente_addr) IN (%s) "
                                 "AND categoria NOT IN ('duplicato','storico','non_attinente') GROUP BY 1" % ','.join('?' * len(blocco)), tuple(blocco)):
                conta[r['a']] = r['n']
        decisi = {r['k'][5:]: r['v'] for r in self.db.all("SELECT k, v FROM kv WHERE k LIKE 'mitt:%'")}
        dopo = {r['k'][5:]: r['v'] for r in self.db.all("SELECT k, v FROM kv WHERE k LIKE 'dopo:%' AND v<>''")}
        rifiutati = {a for a, v in decisi.items() if v == 'no'}
        tenute = {r['k'][6:] for r in self.db.all("SELECT k FROM kv WHERE k LIKE 'tieni:%' AND v<>''")}
        for m in msgs:
            p = pcache.get(m['pratica_id']) if m['pratica_id'] else None
            cod, emo, eti, ordine = semaforo(m, p, today)
            if (m['mittente_addr'] or '').lower() in rifiutati and m['key'] not in tenute and cod in ('leggere', 'salvare', 'altro', 'auto'):
                cod, emo, eti, ordine = 'pub', '\U0001f4e2', 'Pubblicit\u00e0', 8  # scelta tua: questo mittente non ti interessa
            if m['key'] in tenute and cod in ('pub', 'auto', 'spam', 'altro'):
                cod, emo, eti, ordine = 'leggere', '\U0001f7e1', 'Da leggere', 4  # scelta tua: non e' pubblicita'
            conteggi[cod] = conteggi.get(cod, 0) + 1
            if filtro != 'tutte' and cod not in self.SEMAFORI_FILTRI[filtro]:
                continue
            rimb = None
            if m['categoria'] == 'rimbalzo':
                try:
                    rimb = json.loads(m['meta']).get('rimbalzo')
                except ValueError:
                    rimb = None
            righe.append({'key': m['key'], 'pratica_id': p['id'] if p else None, 'rimbalzo': rimb,
                          'titolo': clean_title(m['oggetto']) or '(senza oggetto)',
                          'mittente': m['mittente'] or m['mittente_addr'] or '', 'mittente_addr': m['mittente_addr'] or '', 'ricevuta': m['ricevuto'],
                          'semaforo': cod, 'emoji': emo, 'etichetta': eti, 'ordine': ordine,
                          'scadenza': p['scadenza'] if p else None, 'importo': p['importo'] if p else None,
                          'nuovo': bool(m['mittente_addr'] and conta.get((m['mittente_addr'] or '').lower()) == 1
                                        and (m['mittente_addr'] or '').lower() not in decisi
                                        and cod in ('rosso', 'arancio', 'leggere', 'salvare')),
                          'dopo': dopo.get(m['key']) or None,
                          'ricevuta_tipo': bool(_RE_RICEVUTA.search(m['oggetto'] or ''))})
            self._con_fornitore(righe[-1], m)  # opzionale: 'fornitore' = nome canonico dall'anagrafica
        righe.sort(key=lambda r: (r['ordine'], '' if not r['ricevuta'] else r['ricevuta']), reverse=False)
        # dentro ogni semaforo: prima le piu' recenti
        righe.sort(key=lambda r: r['ricevuta'] or '', reverse=True)
        righe.sort(key=lambda r: r['ordine'])
        return self._ok({'mail': righe[:limit], 'conteggi': conteggi, 'totale': len(righe)})

    def _msg_graph(self, m):
        if not m or m['account'] != 'outlook' or self.graph is None:
            return None
        try:
            return json.loads(m['meta']).get('graph_id')
        except ValueError:
            return None

    def _api_mail_dettaglio(self, args):
        m = self.db.one('SELECT * FROM messaggi WHERE key=?', (str(args.get('key') or ''),))
        if not m:
            return self._err('Non trovo la mail.')
        p = self.pratiche.get(m['pratica_id']) if m['pratica_id'] else None
        cod, emo, eti, _o = semaforo(m, p, self.now().date())
        corpo = m['corpo'] or ''
        gid = self._msg_graph(m)
        if not corpo and gid:
            try:
                corpo = self.graph.message_body(gid)
            except Exception as ex:
                self.log('mail_dettaglio errore: %s' % type(ex).__name__)
        rimb = None
        if m['categoria'] == 'rimbalzo':
            try:
                rimb = json.loads(m['meta']).get('rimbalzo')
            except ValueError:
                pass
        allegati, esterne = self._info_mail_allegati(m, gid)
        ris = {'key': m['key'], 'pratica_id': p['id'] if p else None, 'rimbalzo': rimb, 'da': m['mittente'] or '',
                         'allegati': allegati, 'immagini_esterne': esterne,
                         'archivio': self._info_archivio(m, allegati),
                         'message_id': self._message_id(m),
                         'da_addr': m['mittente_addr'] or '', 'oggetto': m['oggetto'] or '',
                         'ricevuta': m['ricevuto'], 'semaforo': cod, 'emoji': emo, 'etichetta': eti,
                         'corpo': (sources.corpo_leggibile(corpo) or '(Il contenuto di questa mail non si legge qui: aprila in Outlook.)')[:6000]}
        return self._ok(self._con_fornitore(ris, m))

    @staticmethod
    def _message_id(m):
        """Message-ID della mail (senza < >), serve per aprirla in Mail di Apple."""
        try:
            mid = str((json.loads(m['meta'] or '{}') or {}).get('message_id') or '').strip()
        except (ValueError, TypeError):
            return ''
        return mid.strip('<>').strip()[:300]

    def _api_pratiche_cartella_elimina(self, args):
        """Toglie da Outlook la cartella 'Pratiche' creata dall'assistente: prima rimette TUTTE le mail che contiene
        in Posta in arrivo, poi elimina la cartella (finisce in Posta eliminata). Se una mail non si sposta, non elimina."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        try:
            alberi = self.graph.list_folders_tree(max_folders=800)
        except Exception as ex:
            tipo, testo = self._graph_errore(ex, 'Lettura cartelle')
            self.log('pratiche_elimina errore: %s %s' % (type(ex).__name__, tipo))
            return self._err(testo)
        radice = next((f for f in alberi if f['nome'] == 'Pratiche'), None)
        if not radice:
            return self._ok({'msg': 'La cartella Pratiche non c\'\u00E8 pi\u00F9 in Outlook.', 'spostate': 0})
        mie = [f for f in alberi if f['nome'] == 'Pratiche' or f['nome'].startswith('Pratiche/')]
        spostate = errori = 0
        for f in mie:
            try:
                ids = self.graph.ids_messaggi_cartella(f['id'])
            except Exception as ex:
                self.log('pratiche_elimina lettura: %s' % type(ex).__name__)
                errori += 1
                continue
            for gid in ids:
                try:
                    self.graph.move_message(gid, 'inbox')
                    spostate += 1
                except Exception as ex:
                    self.log('pratiche_elimina sposta: %s' % type(ex).__name__)
                    errori += 1
        if errori:
            return self._err('Ho rimesso %d mail in Posta in arrivo ma %d non sono riuscito a spostarle: non elimino la '
                             'cartella. Riprova.' % (spostate, errori))
        try:
            self.graph.elimina_cartella(radice['id'])
        except Exception as ex:
            tipo, testo = self._graph_errore(ex, 'Eliminazione cartella')
            self.log('pratiche_elimina elimina: %s %s' % (type(ex).__name__, tipo))
            return self._err('Mail rimesse in Posta in arrivo (%d), ma la cartella non si elimina: %s' % (spostate, testo))
        self.db.kv_set('outlook_struttura2', 'null')
        self.registra('cartella_eliminata', 'Pratiche (%d mail rimesse in Posta in arrivo)' % spostate)
        return self._ok({'msg': 'Cartella Pratiche eliminata. %d mail rimesse in Posta in arrivo.' % spostate,
                         'spostate': spostate})

    def _api_mail_salva(self, args):
        """Salva un buono/coupon/codice: apre una pratica (resta aperta finche' non la chiudi tu). Idempotente."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        m = self.db.one('SELECT * FROM messaggi WHERE key=?', (str(args.get('key') or ''),))
        if not m:
            return self._err('Non trovo la mail.')
        if m['pratica_id']:
            return self._ok({'id': m['pratica_id'], 'gia': True})
        try:
            meta = json.loads(m['meta'] or '{}')
        except ValueError:
            meta = {}
        sc = None
        try:
            sc = datetime.strptime(meta.get('scadenza_buono') or '', '%Y-%m-%d').date()
        except ValueError:
            sc = None
        titolo = clean_title(m['oggetto'] or 'Buono')[:90] or 'Buono'
        now = self.now().isoformat(timespec='seconds')
        pid = self.pratiche.crea(titolo, 'Usare il buono prima che scada' if sc else 'Conservare il buono', m['key'],
                                 m['account'], sc.isoformat() if sc else None, None, 'media', 0, 'da_fare', now)
        self.db.q("UPDATE messaggi SET pratica_id=?, categoria='info' WHERE key=?", (pid, m['key']))
        self.registra('pratica_creata', 'Buono salvato: %s (#%s)' % (titolo, pid))
        return self._ok({'id': pid, 'gia': False})

    def _api_mittente_decidi(self, args):
        """Nuovo mittente: 'si' (lo conosco), 'no' (non mi interessa), 'sempre' (come 'si' + testo per proporre una regola)."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        addr = str(args.get('addr') or '').strip().lower()[:200]
        dec = str(args.get('decisione') or '')
        if not addr or '@' not in addr or dec not in ('si', 'no', 'sempre'):
            return self._err('Dati non validi.')
        self.db.kv_set('mitt:' + addr, dec)
        self.registra('mittente_deciso', '%s: %s' % (addr, dec))
        out = {'addr': addr, 'decisione': dec}
        if dec in ('no', 'sempre'):  # solo una proposta: la regola nasce se la confermi
            out['proposta_testo'] = ('Le mail di %s mettile tra quelle da scartare' % addr) if dec == 'no' \
                else ('Le mail di %s sono importanti: mettile in evidenza' % addr)
        return self._ok(out)

    def _api_mail_dopo(self, args):
        """Rimanda una mail a dopo (stasera, domani, lunedi o una data): non tocca la scadenza della pratica."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        k = str(args.get('key') or '')
        if not self.db.one('SELECT key FROM messaggi WHERE key=?', (k,)):
            return self._err('Non trovo la mail.')
        q = str(args.get('quando') or '').strip().lower()
        oggi = self.now().date()
        if q == '':
            d = ''
        elif q == 'stasera':
            d = oggi.isoformat()
        elif q == 'domani':
            d = (oggi + timedelta(days=1)).isoformat()
        elif q == 'lunedi':
            d = (oggi + timedelta(days=(7 - oggi.weekday()) % 7 or 7)).isoformat()
        else:
            try:
                d = datetime.strptime(q, '%Y-%m-%d').date().isoformat()
            except ValueError:
                return self._err('Data non valida.')
        self.db.kv_set('dopo:' + k, d)
        return self._ok({'key': k, 'dopo': d or None})

    def _api_mail_tieni(self, args):
        """«Non e' pubblicita'»: queste mail restano fuori da 'Da scartare' e tornano tra quelle da leggere. Non tocca Outlook."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        keys = args.get('keys') if isinstance(args.get('keys'), list) else [args.get('key')]
        keys = [str(k) for k in keys if k][:100]
        if not keys:
            return self._err('Nessuna mail selezionata.')
        fatte = 0
        for k in keys:
            if self.db.one('SELECT key FROM messaggi WHERE key=?', (k,)):
                self.db.kv_set('tieni:' + k, '1')
                fatte += 1
        self.registra('mail_tenute', '%d mail tenute (non sono pubblicita)' % fatte)
        return self._ok({'tenute': fatte})

    def _api_mail_cestina(self, args):
        """Sposta in Posta eliminata (recuperabile) una o piu' mail. Mai cancellazione definitiva."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        keys = args.get('keys') if isinstance(args.get('keys'), list) else [args.get('key')]
        keys = [str(k) for k in keys if k][:100]
        if not keys:
            return self._err('Nessuna mail selezionata.')
        if self.graph is None:
            return self._err('Outlook non e\' collegato.')
        fatte = errori = 0
        for k in keys:
            m = self.db.one('SELECT * FROM messaggi WHERE key=?', (k,))
            gid = self._msg_graph(m)
            if not gid:
                errori += 1
                continue
            try:
                self.graph.trash_message(gid)
            except Exception as ex:
                tipo, _t = self._graph_errore(ex, 'Cestino')
                self.log('cestina errore: %s %s %s' % (type(ex).__name__, tipo, str(ex)[:80]))
                if tipo != 'gone':  # 'gone' = gia' non in Posta in arrivo: per me e' fatta
                    errori += 1
                    if tipo in ('busy', 'auth', 'perm'):
                        break  # inutile insistere con le altre
                    continue
            self.db.q("UPDATE messaggi SET categoria='cestinata' WHERE key=?", (k,))
            self.registra('mail_cestinata', '%s' % ((m or {}).get('oggetto') or k)[:120])
            if m['pratica_id']:
                self.close_pratica(m['pratica_id'], reg=False)
                self._annota(m['pratica_id'], 'cestinata')
            fatte += 1
        if not fatte:
            return self._err('Non sono riuscito a spostare nessuna mail.')
        msg = '%d mail in Posta eliminata.' % fatte + ((' %d non riuscite.' % errori) if errori else '')
        return self._ok({'cestinate': fatte, 'errori': errori, 'msg': msg})

    def _chiavi_mail(self, args):
        keys = args.get('keys') if isinstance(args.get('keys'), list) else [args.get('key')]
        return [str(k) for k in keys if k][:100]

    def _api_mail_archivia(self, args):
        """Sposta nell'archivio di Outlook (recuperabile, non cancella): la mail esce dall'elenco e la pratica collegata si chiude."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        keys = self._chiavi_mail(args)
        if not keys:
            return self._err('Nessuna mail selezionata.')
        if self.graph is None:
            return self._err('Outlook non e\' collegato.')
        fatte = errori = 0
        for k in keys:
            m = self.db.one('SELECT * FROM messaggi WHERE key=?', (k,))
            gid = self._msg_graph(m)
            if not gid:
                errori += 1
                continue
            try:
                nuovo = self.graph.move_message(gid, 'archive')
                self._salva_nuovo_gid(k, nuovo)
            except Exception as ex:
                tipo, _t = self._graph_errore(ex, 'Archivio')
                self.log('archivia errore: %s %s %s' % (type(ex).__name__, tipo, str(ex)[:80]))
                if tipo != 'gone':
                    errori += 1
                    if tipo in ('busy', 'auth', 'perm'):
                        break
                    continue
            self.db.q("UPDATE messaggi SET categoria='archiviata' WHERE key=?", (k,))
            self.registra('mail_archiviata', '%s' % ((m or {}).get('oggetto') or k)[:120])
            if m['pratica_id']:
                self.close_pratica(m['pratica_id'], reg=False)
                self._annota(m['pratica_id'], 'archiviata')
            fatte += 1
        if not fatte:
            return self._err('Non sono riuscito ad archiviare nessuna mail.')
        return self._ok({'archiviate': fatte, 'errori': errori,
                         'msg': '%d mail nell\'archivio.' % fatte + ((' %d non riuscite.' % errori) if errori else '')})

    def _api_mail_non_interessa(self, args):
        """«Non mi interessa»: da ora le mail di questi mittenti vanno tra quelle da scartare. Non tocca Outlook."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        keys = self._chiavi_mail(args)
        if not keys:
            return self._err('Nessuna mail selezionata.')
        addrs = set()
        for k in keys:
            m = self.db.one('SELECT mittente_addr FROM messaggi WHERE key=?', (k,))
            a = ((m or {}).get('mittente_addr') or '').strip().lower()[:200] if m else ''
            if a and '@' in a:
                addrs.add(a)
        if not addrs:
            return self._err('Non riconosco il mittente.')
        for a in addrs:
            self.db.kv_set('mitt:' + a, 'no')
        self.registra('mittente_deciso', 'Non mi interessa: %d mittenti' % len(addrs))
        return self._ok({'mittenti': sorted(addrs), 'msg': 'D\'ora in poi le mail di %s vanno tra quelle da scartare.' % (
            sorted(addrs)[0] if len(addrs) == 1 else '%d mittenti' % len(addrs))})

    def _api_mittenti_rifiutati(self, args):
        return self._ok({'mittenti': sorted(r['k'][5:] for r in self.db.all("SELECT k FROM kv WHERE k LIKE 'mitt:%' AND v='no'"))})

    def _api_mittente_riprendi(self, args):
        """Annulla «Non mi interessa» per un mittente."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        addr = str(args.get('addr') or '').strip().lower()[:200]
        if not addr or self.db.kv_get('mitt:' + addr) != 'no':
            return self._err('Questo mittente non e\' tra quelli scartati.')
        self.db.kv_set('mitt:' + addr, 'si')
        return self._ok({'addr': addr})

    def _api_sposta_proponi(self, args):
        p, err = self._pid(args)
        if err:
            return err
        cand, letta = self.candidate_cartelle_outlook(p)
        proposta = self.proponi_cartella(p)
        return self._ok({'cartella': proposta, 'candidate': cand[:4], 'struttura_letta': letta})

    def _api_cartelle_outlook(self, args):
        """Cartelle Outlook esistenti (percorso completo), in sola lettura, in cache per 56 ore."""
        st = self.struttura_outlook(forza=bool(args.get('ricarica')))
        if not st['letta']:
            return self._err('Non riesco a leggere le cartelle di Outlook adesso.')
        return self._ok({'cartelle': st['cartelle']})

    @staticmethod
    def _ha_scadenza(p):
        """Pratica con una data da rispettare: va chiusa solo da te, non quando la mail cambia cartella."""
        try:
            return bool(p['scadenza'])
        except (KeyError, TypeError, IndexError):
            return False

    def _api_sposta(self, args):
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        p, err = self._pid(args)
        if err:
            return err
        cartella = str(args.get('cartella') or '').strip().strip('/')
        parti = cartella.split('/')
        if (not cartella or len(parti) > 4 or len(cartella) > 120
                or any((x.strip() in ('', '.', '..')) or re.search(r'[\\:*?"<>|]', x) for x in parti)):
            return self._err('Cartella non valida.')
        gid, e = self._graph_msg(p)
        if e:
            return self._err(e)
        nuovo = ''
        try:
            fid = self.graph.ensure_folder(cartella)
        except Exception as ex:  # cartella non trovata/creata: non e' la mail a mancare, la pratica non si tocca
            tipo, testo = self._graph_errore(ex, 'Cartella')
            self.log('sposta cartella errore: %s %s' % (type(ex).__name__, tipo))
            return self._err(testo if tipo != 'gone' else 'Non riesco a trovare o creare la cartella in Outlook. Non ho spostato niente.')
        try:
            nuovo = self.graph.move_message(gid, fid)
        except Exception as ex:
            tipo, testo = self._graph_errore(ex, 'Spostamento')
            self.log('sposta errore: %s %s' % (type(ex).__name__, tipo))
            if tipo == 'gone':  # gia' spostata o eliminata da Outlook
                if self._ha_scadenza(p):
                    self.registra('mail_spostata', '%s: la mail non c\'era piu\' in Outlook, la pratica resta aperta (#%s)' % (p['titolo'], p['id']))
                    self._annota(p['id'], 'spostata', None)
                    return self._ok({'msg': 'La mail non c\'\u00E8 pi\u00F9 in Outlook (gi\u00E0 spostata o eliminata). La pratica resta aperta perch\u00E9 ha una scadenza: chiudila tu quando \u00E8 fatta.',
                                     'cartella': None, 'gia_via': True})
                self.close_pratica(p['id'], reg=False)
                self.registra('mail_spostata', '%s: la mail non c\'era piu\' in Outlook, pratica chiusa (#%s)' % (p['titolo'], p['id']))
                self._annota(p['id'], 'spostata', None)
                return self._ok({'msg': 'La mail non c\'\u00E8 pi\u00F9 in Outlook (gi\u00E0 spostata o eliminata): ho chiuso la pratica.',
                                 'cartella': None, 'gia_via': True})
            return self._err(testo)
        annulla = False if args.get('auto') else self._prepara_annulla(p, 'spostata', nuovo)
        self._salva_nuovo_gid(p['msg_key'], nuovo)
        resta = self._ha_scadenza(p)  # una bolletta o una scadenza non e' "fatta" solo perche' la mail e' archiviata
        if not resta:
            self.close_pratica(p['id'], reg=False)
        self.registra('mail_spostata', '%s -> %s (#%s)%s' % (p['titolo'], cartella, p['id'], ', resta aperta' if resta else ''))
        self._annota(p['id'], 'spostata', cartella)
        if not args.get('auto'):
            self._ricorda_cartella_outlook(p, cartella)
            self.fiducia_conta('sposta')
        msg = 'Spostata in %s.' % cartella
        if resta:
            msg += ' La pratica resta aperta perch\u00E9 ha una scadenza: chiudila tu quando \u00E8 fatta.'
        return self._ok({'msg': msg, 'cartella': cartella, 'annulla': annulla})

    @staticmethod
    def _invio_errore(ex):
        """(tipo, testo italiano) per un invio Outlook fallito. Solo codici/stato, mai contenuti."""
        t = str(ex)
        low = t.lower()
        if 'mail.send' in low or 'erroraccessdenied' in low or 'accessdenied' in low or '403' in t or 'forbidden' in low:
            return 'permesso', ('Outlook non mi lascia inviare: manca il permesso Mail.Send. '
                                'Aggiungilo all\'app su Azure e rifai il collegamento (guida: docs/SBLOCCHI.md).')
        if '401' in t or 'invalidauthenticationtoken' in low or 'rinnovo token' in low or 'token microsoft assente' in low:
            return 'auth', 'Outlook non mi lascia inviare: accesso scaduto, ricollega l\'account.'
        if '429' in t or 'throttl' in low or 'toomanyrequests' in low:
            return 'busy', 'Outlook e\' occupato, riprova tra un minuto.'
        if 'mailboxnotenabled' in low or 'mailboxnotfound' in low or 'mailboxnotsupported' in low:
            return 'casella', 'Outlook dice che la casella non puo\' inviare da qui (account senza posta attiva).'
        if 'indirizzo non valido' in low:
            return 'indirizzo', 'L\'indirizzo del destinatario non sembra valido.'
        m = re.search(r'\b([45]\d\d)\b', t)
        return 'altro', 'Invio non riuscito%s.' % (' (Outlook ha risposto %s)' % m.group(1) if m else '')

    @staticmethod
    def _codice_http(t, codice):
        """True se `codice` (es. 404) compare come numero a se' stante, non dentro un id o un nome (AAA-404-BB, x404y)."""
        return re.search(r'(?<![\w-])%s(?![\w-])' % codice, t) is not None

    @staticmethod
    def _graph_errore(ex, azione):
        """Spiega perche' Graph ha rifiutato (solo codice/stato, mai contenuti). Un 404 conta solo se e' davvero un
        errore 'elemento non trovato', non una cifra dentro un identificativo."""
        t = str(ex)
        low = t.lower()
        if 'itemnotfound' in low or 'errormessagenotfound' in low or PostaMixin._codice_http(t, '404'):
            return 'gone', '%s non riuscito: la mail non esiste piu\' su Outlook (gia\' spostata o eliminata).' % azione
        if 'accessdenied' in low or PostaMixin._codice_http(t, '403') or 'forbidden' in low:
            return 'perm', '%s non riuscito: Outlook nega il permesso (serve Mail.ReadWrite; ricollega l\'account).' % azione
        if PostaMixin._codice_http(t, '401') or 'invalidauthenticationtoken' in low:
            return 'auth', '%s non riuscito: accesso a Outlook scaduto, ricollega l\'account.' % azione
        if PostaMixin._codice_http(t, '429') or 'throttl' in low:
            return 'busy', '%s non riuscito: Outlook e\' occupato, riprova tra un minuto.' % azione
        m = re.search(r'(?<![\w-])([45]\d\d)(?![\w-])', t)
        return 'altro', '%s non riuscito%s.' % (azione, ' (Outlook ha risposto %s)' % m.group(1) if m else '')

    def _salva_nuovo_gid(self, key, nuovo):
        """Dopo uno spostamento Graph cambia l'id della mail: lo tengo, cosi' i controlli dopo non la danno per sparita."""
        if not nuovo or not key:
            return
        m = self.db.one('SELECT meta FROM messaggi WHERE key=?', (key,))
        if not m:
            return
        try:
            meta = json.loads(m['meta'] or '{}')
        except ValueError:
            meta = {}
        meta['graph_id'] = nuovo
        self.db.q('UPDATE messaggi SET meta=? WHERE key=?', (json.dumps(meta, ensure_ascii=False), key))
        self.db.q('UPDATE bollette SET graph_id=? WHERE msg_key=?', (nuovo, key))

    def _api_cestina(self, args):
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        p, err = self._pid(args)
        if err:
            return err
        gid, e = self._graph_msg(p)
        if e:
            return self._err(e)
        nuovo = ''
        try:
            nuovo = self.graph.trash_message(gid)  # solo Posta eliminata, mai cancellazione definitiva
        except Exception as ex:
            tipo, testo = self._graph_errore(ex, 'Spostamento nel cestino')
            self.log('cestina errore: %s %s' % (type(ex).__name__, tipo))
            if tipo != 'gone':
                return self._err(testo)
            nuovo = None
        annulla = False if args.get('auto') else self._prepara_annulla(p, 'cestinata', nuovo)
        self._salva_nuovo_gid(p['msg_key'], nuovo)
        self.db.q("UPDATE messaggi SET categoria='cestinata' WHERE key=?", (p['msg_key'],))
        self.close_pratica(p['id'], reg=False)
        self.registra('mail_cestinata', '%s (#%s)' % (p['titolo'], p['id']))
        self._annota(p['id'], 'cestinata')
        return self._ok({'msg': 'Spostata in Posta eliminata.', 'annulla': annulla})

    # ------------------------------------------------------------ annulla l'ultimo spostamento
    ANNULLA_MIN = 10

    def _prepara_annulla(self, p, tipo, nuovo_gid):
        """Ricorda l'ultimo spostamento/cestino per poterlo annullare per qualche minuto. True se annullabile."""
        if not nuovo_gid:
            return False
        m = self.db.one('SELECT categoria FROM messaggi WHERE key=?', (p['msg_key'],)) or {}
        self.db.kv_set('annulla_ultimo', json.dumps({
            'pid': p['id'], 'key': p['msg_key'], 'gid': nuovo_gid, 'tipo': tipo,
            'stato': p.get('stato') or 'da_fare', 'cat': m.get('categoria') or '',
            'scelte': self.db.kv_get('outlook_scelte') or '',
            'ts': self.now().isoformat(timespec='seconds')}))
        return True

    def _api_annulla_ultimo(self, args):
        """Rimette la mail in Posta in arrivo e riapre la pratica (solo l'ultimo spostamento, entro 10 minuti)."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        try:
            a = json.loads(self.db.kv_get('annulla_ultimo') or '{}')
        except ValueError:
            a = {}
        if not a.get('gid'):
            return self._err('Non c\'\u00E8 niente da annullare.')
        try:
            eta = (self.now() - datetime.fromisoformat(a['ts'])).total_seconds()
        except (KeyError, ValueError, TypeError):
            eta = 1e9
        if eta > self.ANNULLA_MIN * 60 or self.graph is None:
            self.db.kv_set('annulla_ultimo', '')
            return self._err('Il tempo per annullare \u00E8 scaduto: se serve, rimetti la mail a posto da Outlook.')
        try:
            nuovo = self.graph.move_message(a['gid'], 'inbox')
        except Exception as ex:
            tipo, testo = self._graph_errore(ex, 'Annullamento')
            self.log('annulla errore: %s %s' % (type(ex).__name__, tipo))
            return self._err(testo)
        self.db.kv_set('annulla_ultimo', '')
        self.db.q('DELETE FROM kv WHERE k=?', ('azione:%d' % int(a['pid']),))  # non resta la nota «spostata»
        if a.get('tipo') == 'spostata':
            self.db.kv_set('outlook_scelte', a.get('scelte') or '')  # e non impara una cartella sbagliata
        m = self.db.one('SELECT meta FROM messaggi WHERE key=?', (a['key'],))
        try:
            meta = json.loads((m or {}).get('meta') or '{}')
        except ValueError:
            meta = {}
        if nuovo:
            meta['graph_id'] = nuovo
        self.db.q('UPDATE messaggi SET categoria=?, meta=? WHERE key=?', (a.get('cat') or 'altro', json.dumps(meta), a['key']))
        self.pratiche.riapri(a['pid'], a.get('stato') or 'da_fare')
        if (a.get('stato') or 'da_fare') != 'chiusa':
            self.segna_riaperta(a['pid'])
        self.registra('mail_annullata', 'Rimessa in Posta in arrivo (#%s)' % a['pid'])
        return self._ok({'msg': 'Fatto, la mail \u00E8 tornata in Posta in arrivo.', 'pratica_id': a['pid']})
