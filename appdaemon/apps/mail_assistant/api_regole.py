"""Regole dell'utente (rules.py): proposta, applicazione e API del pannello: mixin di Assistant."""
import json
import re
import rules
from core_base import clean_title, parse_json_obj


class RegoleMixin:
    # ----- regole dell'utente (rules.py): propongono; spostano solo con auto=true, mai inviano o cancellano
    def _regole_lista(self, solo_attive=False):
        out = []
        for r in self.db.all('SELECT * FROM regole ORDER BY id'):
            if solo_attive and not r['attiva']:
                continue
            try:
                st = json.loads(r['struttura'])
            except ValueError:
                st = None
            out.append({'id': r['id'], 'testo': r['testo'], 'struttura': st,
                        'descrizione': rules.descrivi(st) if st else '',
                        'puo_spostare': bool(st and 'sposta_in' in (st.get('azione') or {})),
                        'attiva': bool(r['attiva']), 'auto': bool(r['auto']), 'creata': r['creata']})
        return out

    def _regole_applica(self, m, cl, today):
        try:
            return rules.applica(self._regole_lista(True), cl, m, today)
        except Exception as e:  # una regola rotta non ferma mai la posta
            self.log('regole errore: %s' % type(e).__name__)
            out = dict(cl)
            out.update(etichette=[], regole_ids=[], sposta_in=None, sposta_auto=False, ignora=False)
            return out

    def _regola_dopo(self, cl, key, account, meta, pid):
        cart = cl.get('sposta_in')
        if not cart:
            return
        self.db.kv_set('regola_cartella:' + key, cart)  # proposta per il flusso 'sposta_proponi'
        if not (cl.get('sposta_auto') and account == 'outlook' and self.graph is not None and meta.get('graph_id')):
            return
        try:
            nuovo = self.graph.move_message(meta['graph_id'], self.graph.ensure_folder(cart))
            self._salva_nuovo_gid(key, nuovo)
            self.db.kv_set('regola_mossa:' + key, cart)
            if pid:
                self._annota(pid, 'spostata', cart)
        except Exception as e:
            self.log('regola sposta errore: %s' % type(e).__name__)

    # ----- regole dell'utente: API
    def _api_regole(self, args):
        return self._ok(self._regole_lista())

    def _regola_interpreta(self, testo):
        """Frase -> struttura validata (via IA, con dati sensibili mascherati da _gen) oppure (None, errore)."""
        testo = re.sub(r'\s+', ' ', str(testo or '')).strip()
        if len(testo) < 6 or len(testo) > 300:
            return None, 'Scrivimi la regola in una frase, tra 6 e 300 caratteri.'
        out = self._gen(self._REGOLA_SISTEMA, 'Frase: ' + testo, True, 'regole')
        if out is None:
            return None, 'Per capire la regola serve l\'IA attiva (Impostazioni, Privacy).'
        st = rules.valida(parse_json_obj(out))
        if not st:
            return None, 'Non ho capito la regola: dimmi chi la riguarda e cosa devo fare.'
        return st, None

    def _regola_conta(self, st, esempi=3):
        n, ex = 0, []
        for m in self.db.all("SELECT * FROM messaggi WHERE categoria NOT IN ('duplicato','cestinata','archiviata','non_attinente')"):
            if rules.corrisponde(st, {'mittente': m['mittente'], 'mittente_addr': m['mittente_addr'],
                                      'oggetto': m['oggetto'], 'testo': m['corpo']}):
                n += 1
                if len(ex) < esempi:
                    ex.append(clean_title(m['oggetto']) or '(senza oggetto)')
        return n, ex

    def _api_regola_proponi(self, args):
        """Anteprima: non salva niente."""
        testo = re.sub(r'\s+', ' ', str(args.get('testo') or '')).strip()
        st, err = self._regola_interpreta(testo)
        if err:
            return self._err(err)
        n, ex = self._regola_conta(st)
        return self._ok({'testo': testo, 'struttura': st, 'descrizione': rules.descrivi(st),
                         'corrispondenti': n, 'esempi': ex, 'puo_spostare': 'sposta_in' in st['azione']})

    def _api_regola_salva(self, args):
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        st = rules.valida(args.get('struttura'))
        testo = re.sub(r'\s+', ' ', str(args.get('testo') or '')).strip()[:300]
        if not st or not testo:
            return self._err('Regola non valida.')
        if self.db.one('SELECT COUNT(*) n FROM regole')['n'] >= rules.MAX_REGOLE:
            return self._err('Hai gia\' troppe regole: eliminane qualcuna.')
        rid = self.db.q('INSERT INTO regole(testo,struttura,attiva,auto,creata) VALUES(?,?,1,0,?)',
                        (testo, json.dumps(st, ensure_ascii=False), self.now().isoformat(timespec='seconds')))
        return self._ok({'id': rid, 'regole': self._regole_lista(),
                         'msg': 'Regola salvata. Propone soltanto: non sposta niente da sola.'})

    def _regola_id(self, args):
        try:
            r = self.db.one('SELECT * FROM regole WHERE id=?', (int(args.get('id')),))
        except (TypeError, ValueError):
            r = None
        return r

    def _api_regola_attiva(self, args):
        """Accende/spegne la regola ('attiva') e/o lo spostamento automatico ('auto'). Serve conferma:true."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        r = self._regola_id(args)
        if not r:
            return self._err('Non trovo la regola.')
        for k in ('attiva', 'auto'):
            if k in args and not isinstance(args[k], bool):
                return self._err('Valore non valido.')
        if not any(k in args for k in ('attiva', 'auto')):
            return self._err('Niente da cambiare.')
        if args.get('auto') is True:
            try:
                ha_cartella = 'sposta_in' in json.loads(r['struttura'])['azione']
            except (ValueError, KeyError, TypeError):
                ha_cartella = False
            if not ha_cartella:
                return self._err('Questa regola non sposta in nessuna cartella: non c\'e\' niente da automatizzare.')
        if 'attiva' in args:
            self.db.q('UPDATE regole SET attiva=? WHERE id=?', (1 if args['attiva'] else 0, r['id']))
        if 'auto' in args:
            self.db.q('UPDATE regole SET auto=? WHERE id=?', (1 if args['auto'] else 0, r['id']))
        return self._ok({'regole': self._regole_lista()})

    def _api_regola_elimina(self, args):
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        r = self._regola_id(args)
        if not r:
            return self._err('Non trovo la regola.')
        self.db.q('DELETE FROM regole WHERE id=?', (r['id'],))  # solo la regola, mai le mail
        return self._ok({'regole': self._regole_lista(), 'msg': 'Regola eliminata.'})
