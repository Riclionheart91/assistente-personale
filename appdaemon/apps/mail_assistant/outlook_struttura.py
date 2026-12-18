"""Alberatura reale delle cartelle Outlook (sola lettura) e proposta della cartella dove spostare una mail.
Stesso ragionamento degli allegati su MEGA: si usano le cartelle che esistono, si ricorda cosa sceglie l'utente
(per mittente e fornitore) e una cartella inesistente compare solo come "nuova"."""
import json
import re
from datetime import datetime, timedelta

import mega_struttura as ms

CACHE_ORE = 56
TEMPO_MAX = 60            # secondi al massimo per leggere l'albero: oltre, si tiene quello letto fin li'
MAX_CARTELLE = 800
MAX_CANDIDATE = 4
# cartelle create dall'assistente nelle versioni precedenti: non fanno parte dell'alberatura dell'utente
DELL_ASSISTENTE = {'pratiche'}
# cartelle di sistema di Outlook (it/en): ne' loro ne' il loro contenuto sono destinazioni valide
SISTEMA = {'posta inviata', 'sent items', 'sent', 'bozze', 'drafts', 'posta eliminata', 'deleted items', 'deleted',
           'trash', 'posta indesiderata', 'junk email', 'junk', 'posta in uscita', 'outbox', 'posposto', 'snoozed',
           'cronologia conversazioni', 'cronologia delle conversazioni', 'conversation history', 'note', 'notes',
           'attivita', 'tasks', 'rss feeds', 'sync issues', 'problemi di sincronizzazione'}
# la Posta in arrivo non e' una destinazione, ma le sue sottocartelle si'
SOLO_QUESTA = {'posta in arrivo', 'inbox'}
SALTA_FIGLI = frozenset(DELL_ASSISTENTE) | frozenset(SISTEMA)


def filtra(nomi):
    """Percorsi Outlook utilizzabili: senza cartelle di sistema (a qualunque livello), ordinati, senza duplicati."""
    out = set()
    for n in nomi:
        if not isinstance(n, str) or not n.strip():
            continue
        parti = n.split('/')
        norm = [ms._norm(x).strip() for x in parti]
        if any(x in SISTEMA for x in norm) or norm[0] in DELL_ASSISTENTE or n.strip().lower() in SOLO_QUESTA:
            continue
        out.add(n)
    return sorted(out, key=lambda p: (p.count('/'), p.lower()))


def proponi(info, cartelle, memoria):
    """Fino a 4 candidate [{percorso, motivo, nuova, sicura}] tra le cartelle esistenti; vuota se nulla combacia."""
    esistono = set(cartelle)
    cand, visti = [], set()

    def aggiungi(p, motivo, sicura=False):
        if p in visti or len(cand) >= MAX_CANDIDATE:
            return
        visti.add(p)
        cand.append({'percorso': p, 'motivo': motivo, 'nuova': p not in esistono, 'sicura': bool(sicura)})

    for tipo_ch, ch in ms.chiavi_memoria(info.get('addr'), info.get('fornitore')):
        for voce in (memoria.get(ch) or [])[:2]:
            if voce and isinstance(voce[0], str) and voce[0].strip():
                aggiungi(voce[0], 'hai già spostato qui mail di questo %s' % tipo_ch, True)
    _dom, eti = ms.dominio_mittente(info.get('addr'))
    forn = set(ms._tokens(info.get('mittente'))) | set(ms._tokens(info.get('fornitore')))
    if eti:
        forn.add(eti)
    altri = set()
    for fonte in (info.get('oggetto'), info.get('pratica')):
        altri |= set(ms._tokens(fonte or ''))
    punti = []
    for p in cartelle:
        ft = ms._tokens(ms._nome_cartella(p), 3)
        score, motivo, sicura = 0, '', False
        for t in ft:
            gen = t in ms.GENERICHE
            if any(ms._simili(t, f) for f in forn):
                score += 1 if gen else 10
                if not gen and not sicura:
                    sicura, motivo = True, 'il nome coincide con il mittente'
            else:
                hit = next((a for a in altri if ms._simili(t, a)), None)
                if hit:
                    score += 1 if gen else 3
                    motivo = motivo or 'il nome richiama «%s»' % hit
        if score:
            punti.append((-score, -p.count('/'), p.lower(), p, motivo, sicura))
    for _s, _d, _l, p, motivo, sicura in sorted(punti):
        aggiungi(p, motivo, sicura)
    return cand


class OutlookStrutturaMixin:
    def struttura_outlook(self, forza=False):
        """{'cartelle': [...], 'letta': bool}: albero Outlook in cache per 56 ore; se Graph non risponde, l'ultima copia."""
        ora = self.now()
        try:
            c = json.loads(self.db.kv_get('outlook_struttura2') or 'null')
        except ValueError:
            c = None
        try:
            fresca = c and ora - datetime.fromisoformat(c['quando']) < timedelta(hours=CACHE_ORE)
        except (ValueError, KeyError, TypeError):
            fresca = False
        if c and fresca and not forza:
            return {'cartelle': filtra(c['cartelle']), 'letta': True}
        try:
            lista = filtra(f['nome'] for f in self.graph.list_folders_tree(salta=SALTA_FIGLI, tempo=TEMPO_MAX))[:MAX_CARTELLE]
            self.db.kv_set('outlook_struttura2', json.dumps({'cartelle': lista, 'quando': ora.isoformat(timespec='seconds')}))
            return {'cartelle': lista, 'letta': True}
        except Exception as ex:
            self.log('struttura Outlook errore: %s' % type(ex).__name__)
        if c and c.get('cartelle'):
            return {'cartelle': filtra(c['cartelle']), 'letta': True}
        return {'cartelle': [], 'letta': False}

    def _outlook_memoria(self):
        try:
            m = json.loads(self.db.kv_get('outlook_scelte') or '{}')
            return m if isinstance(m, dict) else {}
        except ValueError:
            return {}

    def _info_cartella_pratica(self, p):
        msg = self.db.one('SELECT mittente, mittente_addr, oggetto FROM messaggi WHERE key=?', (p['msg_key'],)) or {}
        return {'addr': msg.get('mittente_addr') or '', 'mittente': msg.get('mittente') or '',
                'oggetto': msg.get('oggetto') or '', 'fornitore': msg.get('mittente') or '', 'pratica': p['titolo'] or ''}

    def candidate_cartelle_outlook(self, p):
        """(candidate, struttura_letta) per spostare la mail di una pratica."""
        st = self.struttura_outlook()
        return proponi(self._info_cartella_pratica(p), st['cartelle'], self._outlook_memoria()), st['letta']

    def _ricorda_cartella_outlook(self, p, cartella):
        info = self._info_cartella_pratica(p)
        mem = ms.ricorda(self._outlook_memoria(), ms.chiavi_memoria(info['addr'], info['fornitore']), cartella)
        self.db.kv_set('outlook_scelte', json.dumps(mem, ensure_ascii=False))
