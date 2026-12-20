"""Briefing, riepilogo serale, notifiche e proposte in coda (mixin di Assistant)."""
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
from core_base import _ASK, _body_noquote, _pdate, extract_amounts  # noqa: F401


class BriefingMixin:
    """Briefing del mattino e della sera, eventi e spostamenti proposti."""

    # ----- briefing
    def build_sera(self, now):
        """Riepilogo delle 21: cosa resta aperto e cosa scade entro domani. None se non c'e' niente da dire."""
        domani = (now.date() + timedelta(days=1)).isoformat()
        aperte = self.pratiche.da_fare_brevi()
        bozze = self.db.one("SELECT COUNT(*) n FROM bozze WHERE stato IN ('pronta','notificata')") or {}
        righe = []
        scad = sorted([p for p in aperte if p.get('scadenza') and p['scadenza'][:10] <= domani], key=lambda p: p['scadenza'])
        for p in scad[:3]:
            quando = 'scaduta' if p['scadenza'][:10] < now.date().isoformat() else ('scade oggi' if p['scadenza'][:10] == now.date().isoformat() else 'scade domani')
            righe.append('%s: %s' % (clean_title(p['titolo'])[:60], quando))
        if len(scad) > 3:
            righe.append('e altre %d in scadenza' % (len(scad) - 3))
        if bozze.get('n'):
            righe.append('%d %s da rivedere' % (bozze['n'], 'bozza' if bozze['n'] == 1 else 'bozze'))
        pids = []
        try:
            if self.setting('pratiche_proattive'):
                extra, pids = self.vita_checkin_sera(2)
                righe.extend(extra)
        except Exception as e:
            self.log('check-in sera errore: %s' % type(e).__name__)
        self._sera_pids = pids
        urg = len([p for p in aperte if p.get('priorita') == 'alta'])
        if aperte:
            righe.append('%d %s aperte%s' % (len(aperte), 'pratica' if len(aperte) == 1 else 'pratiche',
                                              (' (%d urgenti)' % urg) if urg else ''))
        try:
            righe = self.rendiconto_sera(now) + righe
        except Exception as e:
            self.log('rendiconto errore: %s' % type(e).__name__)
        if not righe:
            return None
        return {'title': 'Per domani', 'text': '\n'.join(righe)}

    def build_brief(self, now):
        today = now.date()
        righe = []
        due_ids = []
        try:
            self.prepara_solleciti()
        except Exception as e:  # il follow-up non deve mai bloccare il briefing
            self.log('solleciti errore: %s' % type(e).__name__)
        # mail non consegnate (una sola volta) e chi non ha risposto
        rimb_keys = []
        for m in self.db.all("SELECT key, meta FROM messaggi WHERE categoria='rimbalzo' ORDER BY ricevuto DESC LIMIT 20"):
            try:
                mt = json.loads(m['meta'])
            except ValueError:
                continue
            if mt.get('citato'):
                continue
            rb = mt.get('rimbalzo') or {}
            rimb_keys.append(m['key'])
            if len(rimb_keys) <= 3:
                if len(rimb_keys) == 1:
                    righe.append('Mail non consegnate:')
                righe.append('- A %s: %s' % (rb.get('destinatario') or 'un destinatario', rb.get('motivo') or 'non consegnata'))
        soll_pids = []
        senza = []
        for pid, a in self._attese():
            if a.get('da_citare') and not a.get('fallito'):
                soll_pids.append(pid)
                b = self.db.one("SELECT 1 x FROM bozze WHERE pratica_id=? AND stato IN ('pronta','notificata')", (pid,))
                senza.append('- %s non ha risposto da %d giorni%s (#%d)' % (
                    a.get('nome') or (a.get('to') or ['?'])[0], a.get('giorni_attesa') or 0,
                    ': ho preparato un sollecito da approvare' if b else '', pid))
        if senza:
            righe.append('Senza risposta:')
            righe.extend(senza)
        for p in (self.open_pratiche() if self.setting('promemoria') else []):
            opened = _pdate(p['creata']) or today
            if reminder_due(opened, _pdate(p['scadenza']), _pdate(p['ultimo_promemoria']), today):
                due_ids.append(p['id'])
        if due_ids:
            righe.append('Da fare:')
            for pid in due_ids:
                p = self.pratiche.get(pid)
                righe.append('- ' + self.todo_summary(p) + (' [in attesa]' if p['stato'] == 'in_attesa' else ''))
        la = today + timedelta(days=self.settings['lookahead_days'])
        scad = []
        for p in self.open_pratiche():
            d = _pdate(p['scadenza'])
            if d is None:
                continue
            if d < today:
                scad.append('- %s: scaduta il %s' % (self.todo_summary(p), d.strftime('%d/%m')))
            elif d <= la:
                quando = 'oggi' if d == today else 'domani' if (d - today).days == 1 else 'il %s' % d.strftime('%d/%m')
                scad.append('- %s: scade %s' % (self.todo_summary(p), quando))
        if scad:
            righe.append('In scadenza:')
            righe.extend(scad)
        nb = self.db.one("SELECT COUNT(*) n FROM bozze WHERE stato IN ('pronta','notificata')")['n']
        if nb:
            righe.append('Hai %d bozz%s da confermare.' % (nb, 'a' if nb == 1 else 'e'))
        ieri = (today - timedelta(days=1)).isoformat()
        nuove = self.pratiche.nuove_da(ieri)
        if nuove:
            righe.append('Nuove da ieri:')
            for p in nuove[:5]:
                righe.append('- ' + self.todo_summary(p))
            if len(nuove) > 5:
                righe.append('- e altre %d' % (len(nuove) - 5))
        avviso, avvisi_keys = None, []
        try:
            avviso, avvisi_keys = self._avvisi_bollette(today)
        except Exception as e:
            self.log('briefing bollette errore: %s' % type(e).__name__)
        if avviso:
            righe.append(avviso)
        try:
            riga_inv = self.inventario_riga_brief()
        except Exception as e:  # l'inventario non deve mai bloccare il briefing
            riga_inv = None
            self.log('briefing inventario errore: %s' % type(e).__name__)
        if riga_inv:
            righe.append(riga_inv)
        try:
            riga_all = self.allegati_riga_brief()
        except Exception as e:
            riga_all = None
            self.log('briefing allegati errore: %s' % type(e).__name__)
        if riga_all:
            righe.append(riga_all)
        coda = self.db.all('SELECT * FROM coda ORDER BY id')
        if coda:
            righe.append('Arrivato nella notte:')
            for c in coda:
                righe.append('- %s%s' % (c['titolo'], (': ' + c['testo']) if c['testo'] else ''))
        text = '\n'.join(righe) if righe else 'Niente di urgente oggi.'
        self.db.kv_set('brief_citati', json.dumps({'rimbalzi': rimb_keys[:3], 'solleciti': soll_pids}))
        return {'title': 'Buongiorno %s' % self._nome(), 'text': text, 'due_ids': due_ids, 'avvisi_keys': avvisi_keys,
                'rimbalzi': rimb_keys, 'solleciti': soll_pids}

    def mark_brief_sent(self, now, due_ids, avvisi_keys=None):
        if avvisi_keys:
            try:
                viste = json.loads(self.db.kv_get('bollette_avvisi') or '[]')
            except ValueError:
                viste = []
            self.db.kv_set('bollette_avvisi', json.dumps((viste + list(avvisi_keys))[-300:]))
        brief = {}
        try:
            brief = json.loads(self.db.kv_get('brief_citati') or '{}')
        except ValueError:
            pass
        for k in brief.get('rimbalzi', []):
            m = self.db.one('SELECT meta FROM messaggi WHERE key=?', (k,))
            try:
                mt = json.loads(m['meta']) if m else None
            except ValueError:
                mt = None
            if mt is not None:
                mt['citato'] = True
                self.db.q('UPDATE messaggi SET meta=? WHERE key=?', (json.dumps(mt, ensure_ascii=False), k))
        for pid in brief.get('solleciti', []):
            a = self._attesa_get(pid)
            if a:
                a['da_citare'] = False
                self._attesa_set(pid, a)
        self.db.kv_set('ultimo_briefing', now.isoformat(timespec='seconds'))
        self.db.kv_set('last_brief_date', now.date().isoformat())
        for pid in due_ids or []:
            self.pratiche.segna_promemoria(pid, now.date().isoformat())
        self.db.q('DELETE FROM coda')

    def queue_notification(self, titolo, testo):
        self.db.q('INSERT INTO coda(titolo,testo,creata) VALUES(?,?,?)',
                  (titolo, testo, self.now().isoformat(timespec='seconds')))

    # ----- eventi
    def pending_events(self, limit=3):
        today = self.now().date().isoformat()
        rows = self.pratiche.da_proporre_evento(today, limit)
        return [{'pratica_id': r['id'], 'titolo': r['titolo'], 'scadenza': r['scadenza']} for r in rows]

    titolo_evento = staticmethod(titolo_evento)

    def mark_event_proposed(self, pid):
        self.pratiche.segna_evento(pid, 1)

    # ----- analisi dello storico: cerca cio' che e' rimasto in sospeso
    CARTELLE_ESCLUSE = {'posta inviata', 'sent items', 'posta eliminata', 'deleted items',
                        'posta indesiderata', 'junk email', 'bozze', 'drafts',
                        'posta in uscita', 'outbox'}


    # ----- archiviazione pratiche chiuse (sempre con conferma, salvo flag auto_move)
    def pending_moves(self, limit=3):
        da = (self.now() - timedelta(days=14)).isoformat(timespec='seconds')
        out = []
        rows = self.pratiche.chiuse_outlook_dal(da, 'chiusa, id')
        for p in rows:
            if self.db.kv_get('move:%d' % p['id']):
                continue
            gid, e = self._graph_msg(p)
            if e:
                continue
            cartella = self.proponi_cartella(p)
            if not cartella:
                continue
            out.append({'pratica_id': p['id'], 'titolo': p['titolo'], 'cartella': cartella})
            if len(out) >= limit:
                break
        return out

    def mark_move_proposed(self, pid, stato='proposta'):
        self.db.kv_set('move:%d' % pid, stato)

    def auto_move_pending(self):
        """Con il flag attivo sposta da sola le pratiche chiuse. Ritorna quante."""
        if not self.auto_move_enabled():
            return 0
        n = 0
        for m in self.pending_moves(5):
            r = self._api_sposta({'id': m['pratica_id'], 'cartella': m['cartella'], 'conferma': True, 'auto': True})
            self.mark_move_proposed(m['pratica_id'], 'spostata' if r.get('ok') else 'errore')
            n += 1 if r.get('ok') else 0
        return n
