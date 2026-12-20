"""Pratiche, registro delle azioni, mail sparite e decisioni: mixin di Assistant."""
import json
import sources
import re
import extra
from datetime import datetime, timedelta
from pratiche import Pratiche, STATI_FILTRO


class PraticheMixin:
    # ----- pratiche: tutto lo stato passa dal servizio pratiche.Pratiche (vedi l'interfaccia in testa a quel modulo)
    @property
    def pratiche(self):
        s = self.__dict__.get('_pratiche_srv')
        if s is None or s.db is not self.db:
            s = self.__dict__['_pratiche_srv'] = Pratiche(self.db, lambda: self.now())
        return s

    def open_pratiche(self):
        return self.pratiche.aperte()

    def registra(self, tipo, dettaglio, esito='ok'):
        """Annuncia un'azione: il registro e' solo uno degli iscritti all'evento."""
        self.bus.emit('azione', tipo=tipo, dettaglio=dettaglio, esito=esito)

    def _scrivi_registro(self, tipo, dettaglio, esito='ok'):
        """Una sola scrittura per evento; la potatura (ultime REGISTRO_MAX righe) ogni 50 inserimenti."""
        self.__dict__['_dati_ver'] = self.__dict__.get('_dati_ver', 0) + 1  # i dati sono cambiati: il briefing in cache non vale piu'
        ultimo = self.db.q('INSERT INTO registro(quando,tipo,dettaglio,esito) VALUES(?,?,?,?)',
                           (self.now().isoformat(timespec='seconds'), str(tipo)[:40], str(dettaglio or '')[:300], str(esito or 'ok')[:20]))
        if ultimo and ultimo % 50 == 0:
            self.db.q('DELETE FROM registro WHERE id <= ?', (ultimo - self.REGISTRO_MAX,))

    def _api_registro(self, args):
        """Sola lettura: ultime azioni, dalla piu' recente. Filtro per tipo, limit (max 100) e offset."""
        try:
            limit = max(1, min(100, int(args.get('limit') or 100)))
            offset = max(0, int(args.get('offset') or 0))
        except (TypeError, ValueError):
            return self._err('Parametri non validi.')
        tipo = str(args.get('tipo') or '').strip()
        dove, par = ('WHERE tipo=?', (tipo,)) if tipo else ('', ())
        tot = self.db.one('SELECT COUNT(*) n FROM registro ' + dove, par)['n']
        righe = self.db.all('SELECT id,quando,tipo,dettaglio,esito FROM registro %s ORDER BY id DESC LIMIT ? OFFSET ?' % dove,
                            par + (limit, offset))
        tipi = [r['tipo'] for r in self.db.all('SELECT DISTINCT tipo FROM registro ORDER BY tipo')]
        return self._ok({'righe': righe, 'totale': tot, 'tipi': tipi, 'offset': offset, 'limit': limit,
                         'altre': offset + len(righe) < tot})

    def close_pratica(self, pid, reg=True):
        if reg:
            p = self.pratiche.get(pid)
            self.registra('pratica_chiusa', '%s (#%s)' % ((p or {}).get('titolo', ''), pid))
        self.pratiche.chiudi(pid)
        self.db.q("UPDATE bozze SET stato='scartata' WHERE pratica_id=? AND stato IN ('pronta','notificata')", (pid,))
        self._archivia_auto_pratica(pid)

    def todo_summary(self, p):
        return self.pratiche.todo_summary(p)

    def segna_riaperta(self, pid):
        """Ricorda che la pratica e' stata riaperta da me: nella lista attivita' di casa la voce puo' ancora risultare
        completata, e sync_todo non deve richiuderla per quello."""
        self.pratiche.segna_riaperta(pid)

    def todo_riaperte(self):
        return self.pratiche.todo_riaperte()

    def todo_riaperta_ok(self, summary):
        """Tolgo la voce dall'elenco delle riaperte (la voce completata e' stata rimossa dalla lista)."""
        self.pratiche.todo_riaperta_ok(summary)

    def close_by_summary(self, summary):
        pid = self.pratiche.pid_da_summary(summary)
        if pid is None or not self.pratiche.aperta(pid):
            return False
        self.close_pratica(pid)
        return True

    # ----- mail tolte da Outlook a mano: le segnalo, le chiudi tu
    def controlla_sparite(self, forza=False):
        """Ogni ora controlla le pratiche aperte con mail Outlook recenti: se la mail non e' piu' nella Posta in arrivo
        la segnala (non chiude niente da sola). Se Outlook non risponde, non segnala nulla."""
        if self.graph is None:
            return []
        ora = self.now()
        try:
            ultimo = self.pratiche.sparite_ts()
            if not forza and ultimo and (ora - datetime.fromisoformat(ultimo)).total_seconds() < 3600:
                return self._sparite_lista()
        except ValueError:
            pass
        dal = (ora - timedelta(days=30)).isoformat(timespec='seconds')
        righe = self.pratiche.senza_scadenza_con_mail_outlook(dal, 40)
        ign = set(self.pratiche.sparite_ignorate())
        trovate = []
        try:
            for r in righe:
                try:
                    gid = json.loads(r['meta'] or '{}').get('graph_id')
                except ValueError:
                    gid = None
                if not gid or r['id'] in ign:
                    continue
                dove = self.graph.dove_e(gid)
                if dove != 'inbox':
                    trovate.append({'id': r['id'], 'titolo': r['titolo'], 'mittente': r['mittente'], 'dove': dove})
        except Exception as e:
            self.log('controllo sparite: %s' % type(e).__name__)
            return self._sparite_lista()
        self.pratiche.sparite_salva(trovate)
        self.pratiche.sparite_ts_set(ora.isoformat(timespec='seconds'))
        return trovate

    def controlla_fuori_posta(self, forza=False):
        """Ogni ora: le mail senza pratica (notifiche, informazioni) che non sono piu' nella Posta in arrivo di Outlook
        (cancellate o spostate li') escono dall'elenco. Non tocco Outlook: cambio solo il database di casa.
        Se Outlook non risponde o la lista e' incompleta, non cambio niente."""
        if self.graph is None or not hasattr(self.graph, 'ids_in_cartella'):
            return 0
        ora = self.now()
        try:
            ultimo = self.db.kv_get('fuori_ts')
            if not forza and ultimo and (ora - datetime.fromisoformat(ultimo)).total_seconds() < 3600:
                return 0
        except ValueError:
            pass
        dal = (ora - timedelta(days=30)).isoformat(timespec='seconds')
        try:
            ids, completo = self.graph.ids_in_cartella(dal)
        except Exception as e:
            self.log('controllo fuori posta: %s' % type(e).__name__)
            return 0
        self.db.kv_set('fuori_ts', ora.isoformat(timespec='seconds'))
        if not completo:
            return 0
        n = 0
        for m in self.db.all("SELECT key, meta FROM messaggi WHERE account='outlook' AND pratica_id IS NULL "
                             "AND categoria IN ('newsletter','info') AND ricevuto>=?", (dal,)):
            try:
                gid = json.loads(m['meta'] or '{}').get('graph_id')
            except ValueError:
                gid = None
            if gid and gid not in ids:
                self.db.q("UPDATE messaggi SET categoria='cestinata' WHERE key=?", (m['key'],))
                n += 1
        if n:
            self.registra('mail_sparite', '%d mail non sono piu\' nella Posta in arrivo: tolte dall\'elenco' % n)
        return n

    def _sparite_lista(self):
        return self.pratiche.sparite_lista()

    def _api_sparite(self, args):
        return self._ok(self._sparite_lista())

    def _api_sparite_chiudi(self, args):
        """Chiude le pratiche delle mail tolte da Outlook (o le lascia, con ignora). Solo con conferma."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        scelte = args.get('ids')
        lista = self._sparite_lista()
        con_scad = self.pratiche.con_scadenza_ids()
        validi = {x['id'] for x in lista} - con_scad  # una pratica con scadenza si chiude solo quando e' fatta
        ids = [i for i in (scelte if isinstance(scelte, list) else [x['id'] for x in lista]) if i in validi]
        if not ids:
            return self._err('Nessuna pratica da chiudere.')
        if args.get('ignora') is True:
            self.pratiche.sparite_ignora(ids)
            self.registra('sparite_ignorate', '%d pratiche lasciate aperte' % len(ids))
        else:
            for i in ids:
                self.close_pratica(i, reg=False)
                self._annota(i, 'chiusa', 'mail tolta da Outlook')
            self.registra('sparite_chiuse', '%d pratiche chiuse: mail tolte da Outlook' % len(ids))
        self.pratiche.sparite_salva([x for x in lista if x['id'] not in ids])
        return self._ok({'n': len(ids)})

    def _api_decisioni(self, args):
        """Tutto cio' che aspetta una tua decisione, in un posto solo (schermata Oggi)."""
        out = {'bozze': [], 'spese': {'n': 0, 'prime': []}, 'bollette': [], 'rimbalzi': [], 'sparite': self._sparite_lista()[:20]}
        for b in self.pending_drafts(5):
            d = self._bozza_dict(b) if 'pratica_id' in b and 'to' not in b else dict(b)
            out['bozze'].append({'id': d['id'], 'pratica_id': d.get('pratica_id'), 'titolo': d.get('titolo', ''),
                                 'to': d.get('to', ''), 'anteprima': re.sub(r'\s+', ' ', d.get('testo') or '')[:160],
                                 'tipo': d.get('tipo', '')})
        if self._wallet_ok():
            try:
                v = self.wallet_da_verificare()
                out['spese'] = {'n': len(v), 'prime': [{'desc': x['desc'], 'importo': x['importo'], 'cat_nome': x['cat_nome']}
                                                       for x in v[:2]]}
            except Exception as e:
                self.log('decisioni wallet: %s' % type(e).__name__)
        try:
            righe = self._bollette_righe()
            oggi = self.now().date()
            for r in righe:
                if r['stato'] == 'ignorata' or (r.get('ricevuta') or '')[:10] < (oggi - timedelta(days=45)).isoformat():
                    continue
                for a in extra.anomalie_bolletta(r, righe):
                    if a['gravita'] != 'info':
                        out['bollette'].append({'id': r['id'], 'titolo': '%s %s' % (r['fornitore'], r['tipo']), 'testo': a['titolo']})
                        break
        except Exception as e:
            self.log('decisioni bollette: %s' % type(e).__name__)
        for m in self.db.all("SELECT key, meta FROM messaggi WHERE categoria='rimbalzo' ORDER BY ricevuto DESC LIMIT 10"):
            try:
                mt = json.loads(m['meta'])
            except ValueError:
                continue
            if mt.get('citato') and mt.get('visto'):
                continue
            rb = mt.get('rimbalzo') or {}
            out['rimbalzi'].append({'key': m['key'], 'destinatario': rb.get('destinatario') or '', 'motivo': rb.get('motivo') or ''})
            if len(out['rimbalzi']) >= 3:
                break
        try:
            out['offerte'] = self.offerte_fiducia()
        except Exception as e:
            self.log('decisioni offerte: %s' % type(e).__name__)
            out['offerte'] = []
        out['totale'] = len(out['offerte']) + len(out['bozze']) + (1 if out['spese']['n'] else 0) + len(out['bollette']) + len(out['rimbalzi']) + (1 if out['sparite'] else 0)
        return self._ok(out)

    def _api_pratiche(self, args):
        filtro = args.get('filtro', 'aperte')
        if filtro not in STATI_FILTRO:
            return self._err('Filtro non valido.')
        try:
            limit = max(1, min(int(args.get('limit', 50)), 200))
        except (TypeError, ValueError):
            return self._err('Limite non valido.')
        try:
            righe = self.pratiche.elenco(filtro, args.get('q'), limit)
        except ValueError:
            return self._err('Filtro non valido.')
        return self._ok([self._card(p) for p in righe])

    def _api_pratica(self, args):
        p, err = self._pid(args)
        if err:
            return err
        msg = self.db.one('SELECT * FROM messaggi WHERE key=?', (p['msg_key'],)) or {}
        bozze = [{'id': b['id'], 'testo': b['testo'], 'stato': b['stato'], 'tipo': b.get('tipo') or ''}
                 for b in self.db.all('SELECT * FROM bozze WHERE pratica_id=? ORDER BY id DESC', (p['id'],))]
        ult = self.db.kv_get('azione:%d' % p['id'])
        try:
            ult = json.loads(ult) if ult else None
        except ValueError:
            ult = None
        return self._ok({'card': self._card(p),
                         'messaggio': {'da': msg.get('mittente') or '', 'da_addr': msg.get('mittente_addr') or '',
                                       'oggetto': msg.get('oggetto') or '', 'ricevuto': msg.get('ricevuto') or '',
                                       'corpo': (sources.corpo_leggibile(msg.get('corpo') or '') or '(Il contenuto di questa mail non si legge qui: aprila in Outlook.)')[:4000], 'key': msg.get('key') or ''},
                         'bozze': bozze, 'evento': p['evento'], 'cartella_proposta': self.proponi_cartella(p),
                         'ultima_azione': ult})

    def _api_bozza(self, args):
        azione = args.get('azione')
        nome = {'send': 'SEND', 'discard': 'DISCARD', 'edit': 'EDIT'}.get(azione)
        if not nome:
            return self._err('Azione non valida.')
        try:
            bid = int(args.get('id'))
        except (TypeError, ValueError):
            return self._err('Identificativo non valido.')
        if nome == 'SEND' and args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita per inviare.')
        res = self.handle_action('%s_%d' % (nome, bid), args.get('istruzione'))
        if not res['ok']:
            return self._err(res['msg'])
        return self._ok({'msg': res['msg'], 'draft': res['draft']})

    def _api_riassunto(self, args):
        p, err = self._pid(args)
        if err:
            return err
        r = self.riassumi(p['id'], forza=bool(args.get('forza')))
        return self._ok(r) if r else self._err('Mail non disponibile.')

    def _api_chiudi(self, args):
        p, err = self._pid(args)
        if err:
            return err
        self.close_pratica(p['id'])
        return self._ok({'msg': 'Pratica chiusa.'})

    def _api_non_attinente(self, args):
        """Toglie dall'elenco una pratica che non c'entra (una mail promozionale letta come scadenza o importo): chiude la
        pratica, ne azzera importo e scadenza e nasconde la mail dalle liste. Non sposta e non cancella niente in Outlook."""
        p, err = self._pid(args)
        if err:
            return err
        self.close_pratica(p['id'], reg=False)
        self.pratiche.azzera_importo_scadenza(p['id'])
        self.db.q("UPDATE messaggi SET categoria='non_attinente' WHERE key=?", (p['msg_key'],))
        self.registra('pratica_non_attinente', '%s (#%s)' % (p['titolo'], p['id']))
        return self._ok({'msg': 'Tolta: non attinente.'})

    def _api_evento(self, args):
        p, err = self._pid(args)
        if err:
            return err
        nome = {'add': 'EVENT', 'ignore': 'IGNORE'}.get(args.get('azione'))
        if not nome:
            return self._err('Azione non valida.')
        res = self.handle_action('%s_%d' % (nome, p['id']))
        if not res['ok']:
            return self._err(res['msg'])
        return self._ok({'msg': res['msg'], 'event': res['event']})
