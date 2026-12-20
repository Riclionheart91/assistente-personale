"""Azioni dalle notifiche e dai bottoni: archivio, invio/modifica/scarto bozze, evento (mixin di Assistant)."""
import json
import math
import os
import re
import sqlite3
import threading
import uuid
import extra
import backup
import rules
from emoji_eventi import titolo_evento
import ocr
from datetime import date, datetime, time, timedelta
from core_base import *  # noqa: F401,F403
from core_base import segnaposto  # noqa: F401
from core_base import _ASK, _body_noquote, _pdate, extract_amounts  # noqa: F401


class AzioniMixin:
    """handle_action e archiviazione."""

    def _action_archivio(self, name, n, res):
        p = self.pratiche.get(n)
        if not p:
            res['msg'] = 'Non trovo la pratica.'
            return res
        if name == 'KEEP':
            self.mark_move_proposed(n, 'lasciata')
            res.update(ok=True, msg='Resta dove si trova.')
            return res
        # il tocco sulla notifica e' la conferma esplicita
        if name == 'MOVE':
            r = self._api_sposta({'id': n, 'cartella': self.proponi_cartella(p), 'conferma': True, 'auto': True})
        else:
            r = self._api_cestina({'id': n, 'conferma': True})
        if r.get('ok'):
            self.mark_move_proposed(n, 'fatta')
            res.update(ok=True, msg=(r.get('data') or {}).get('msg', 'Fatto.'))
        else:
            res['msg'] = r.get('error') or 'Non riuscito.'
        return res

    # ----- azioni dalle notifiche
    def handle_action(self, action, reply_text=None):
        res = {'ok': False, 'msg': '', 'event': None, 'draft': None}
        name, _, sid = (action or '').partition('_')
        if not sid.isdigit():
            res['msg'] = 'Azione non riconosciuta.'
            return res
        n = int(sid)
        if name in ('MOVE', 'KEEP', 'TRASH'):
            return self._action_archivio(name, n, res)
        if name in ('SEND', 'EDIT', 'DISCARD'):
            b = self.db.one('SELECT * FROM bozze WHERE id=?', (n,))
            if not b:
                res['msg'] = 'Non trovo la bozza.'
                return res
            if b['stato'] not in ('pronta', 'notificata'):
                res['msg'] = 'Bozza gia\' %s.' % b['stato']
                return res
            if name == 'DISCARD':
                self.db.q("UPDATE bozze SET stato='scartata' WHERE id=?", (n,))
                pr_ = self.pratiche.get(b['pratica_id'])
                self.registra('bozza_scartata', '%s (bozza #%s)' % ((pr_ or {}).get('titolo', ''), n))
                res.update(ok=True, msg='Bozza scartata.')
            elif name == 'EDIT':
                if not (reply_text or '').strip():
                    res['msg'] = 'Dimmi cosa vuoi cambiare.'
                    return res
                nid = self.revise_draft(n, reply_text)
                if not nid:
                    res['msg'] = 'Non sono riuscito a rivederla, riprova piu\' tardi.'
                    return res
                nb = self.db.one('SELECT * FROM bozze WHERE id=?', (nid,))
                res.update(ok=True, msg='Ho rifatto la bozza.', draft=self._bozza_dict(nb))
            else:
                p, msg = self._pratica_msg(b['pratica_id'])
                if not p or not msg:
                    res['msg'] = 'Non trovo la mail originale.'
                    return res
                mancano = segnaposto(b['testo'])
                if mancano:  # [data], [importo]...: una mail con i buchi dentro non parte, nemmeno con un tocco
                    res['msg'] = 'La bozza ha ancora parti da completare: %s. Dimmi cosa scrivere e la sistemo.' % ', '.join(mancano)
                    return res
                meta = json.loads(msg['meta'])
                nuova = meta.get('direzione') == 'inviata'  # mail scritta da zero: il sollecito parte come mail nuova
                sender = self.senders.get(msg['account'])
                if nuova and self.graph is not None:
                    sender = lambda _m, subj_, to_, testo_: self.graph.send_new(to_, subj_, testo_)  # noqa: E731
                if sender is None:
                    res['msg'] = 'Non so come inviare dall\'account %s.' % msg['account']
                    return res
                to = meta.get('reply_to') or meta.get('from_addr') or ''
                subj = msg['oggetto'] or ''
                if not re.match(r'^\s*re\s*:', subj, re.I):
                    subj = 'Re: ' + subj
                # prenoto la bozza in modo atomico: un doppio tocco o un nuovo tentativo non manda due mail
                with self.db.lock:
                    cur = self.db.conn.execute("UPDATE bozze SET stato='invio' WHERE id=? AND stato IN ('pronta','notificata')", (n,))
                    self.db.conn.commit()
                    preso = cur.rowcount == 1
                if not preso:
                    res['msg'] = 'Questa bozza e\' gia\' in invio o inviata.'
                    return res
                try:
                    sender(meta, subj, to, b['testo'])
                except Exception as e:
                    self.db.q("UPDATE bozze SET stato=? WHERE id=? AND stato='invio'", (b['stato'], n))
                    self.log('invio fallito: %s' % e)
                    tipo_, msg_ = self._invio_errore(e)
                    if msg.get('account') == 'outlook' or nuova:
                        self._segna('outlook_invio', tipo_)
                    res['msg'] = msg_ if tipo_ != 'altro' else 'Invio fallito: %s' % e
                    self.registra('risposta_inviata', '%s (bozza #%s)' % (subj[:120], n), 'errore')
                    return res
                self.db.q("UPDATE bozze SET stato='inviata' WHERE id=?", (n,))
                self.registra('risposta_inviata', '%s (bozza #%s)' % (subj[:120], n))
                try:
                    self.ricorda_inviata(to, subj, b['testo'])
                    self.impara_dalle_modifiche(p['id'], to, b['testo'])
                except Exception as e:  # imparare non deve mai bloccare un invio
                    self.log('memoria errore: %s' % type(e).__name__)
                self.pratiche.metti_in_attesa(p['id'], self.now().date().isoformat())
                try:
                    self._registra_attesa(p['id'], to, msg['oggetto'], msg['mittente'] or '', b['testo'], n)
                except Exception as e:
                    self.log('attesa errore: %s' % type(e).__name__)
                res.update(ok=True, msg='Inviata a %s.' % to)
            return res
        p = self.pratiche.get(n)
        if not p:
            res['msg'] = 'Non trovo la pratica.'
            return res
        if name == 'CLOSE':
            self.close_pratica(n)
            res.update(ok=True, msg='Pratica chiusa.')
        elif name == 'LATER':
            r = self._api_pratica_rimanda({'id': n, 'giorni': 3})
            res.update(ok=bool(r.get('ok')), msg=r.get('msg') or 'Te lo ripropongo tra 3 giorni.')
        elif name == 'EVENT':
            if not p['scadenza']:
                res['msg'] = 'Questa pratica non ha una data.'
                return res
            self.pratiche.segna_evento(n, 2)
            res.update(ok=True, msg='Aggiungo l\'evento al calendario.',
                       event={'titolo': p['titolo'], 'scadenza': p['scadenza']})
        elif name == 'IGNORE':
            self.pratiche.segna_evento(n, 3)
            res.update(ok=True, msg='Ok, niente evento.')
        else:
            res['msg'] = 'Azione non riconosciuta.'
        return res
