"""Servizio "pratiche": raggruppamento e stato di una pratica (da_fare / in_attesa / chiusa), senza AppDaemon e senza mixin.

Interfaccia (tutto passa da un oggetto `Pratiche(db, adesso=datetime.now)`; `db` espone q/all/one/kv_get/kv_set come
core_base.DB, `adesso` e' una funzione senza argomenti che torna un datetime). Nessun metodo registra eventi, scrive
log, tocca Outlook o altre tabelle (bozze, registro): chi lo usa compone il resto.

Lettura
  get(pid) / aperta(pid) / in_attesa(pid)      riga della pratica (o None; aperta = non chiusa)
  per_ids(ids)                                 {id: riga}, a blocchi
  aperte()                                     non chiuse, per scadenza poi id
  elenco(filtro, q, limit)                     filtro aperte|attesa|chiuse|tutte, testo libero; ValueError se filtro errato
  contatori()                                  {'aperte': n da_fare, 'in_attesa': n}
  da_fare_brevi() / nuove_da(giorno_iso)       sintesi per il riepilogo serale e il briefing
  senza_scadenza_con_mail_outlook(dal, n)      candidate al controllo "mail sparite"
  chiuse_outlook_dal(da_iso, ordine)           chiuse con mail Outlook (spostamenti proposti)
  da_proporre_evento(oggi, limite)             da_fare con scadenza e evento=0
  in_scadenza(entro_iso, limite) / urgenti_dal(da_iso, limite)   per le notifiche push
  con_scadenza_ids()                           id delle pratiche con scadenza
  per_chiave_like(modello) / gemella_bolletta(scadenza, importo)
  titolo_per_chiave(msg_key) / chiave_messaggio(pid)
  riaprire_per_errore(oggi) / sospette_doppie()  pulizie una tantum
  righe_mail_con_pratica(limite)               messaggi con titolo/importo della pratica collegata
Scrittura
  crea(...)                                    nuova pratica, torna l'id
  chiudi(pid) / chiudi_duplicata(pid)          stato chiusa + data
  riapri(pid, stato, priorita, azione, azzera_promemoria, azzera_chiusa)
  metti_in_attesa(pid, promemoria) / segna_promemoria(pid, giorno_iso)
  segna_evento(pid, valore)                    0 da proporre, 1 proposto, 2 aggiunto, 3 ignorato
  azzera_importo(pid) / azzera_importo_scadenza(pid)
Promemoria (kv "todo_riaperte")
  todo_summary(p) / segna_riaperta(pid) / todo_riaperte() / todo_riaperta_ok(s) / pid_da_summary(s)
Mail sparite (kv "sparite*")
  sparite_lista() / sparite_salva(lista) / sparite_ignorate() / sparite_ignora(ids) / sparite_ts() / sparite_ts_set(iso)
"""
import json
import re
from datetime import datetime

STATI_FILTRO = {'aperte': ("'da_fare'",), 'attesa': ("'in_attesa'",), 'chiuse': ("'chiusa'",),
                'tutte': ("'da_fare'", "'in_attesa'", "'chiusa'")}
_BLOCCO = 400
_INSERT = ('INSERT INTO pratiche(titolo,azione,msg_key,account,scadenza,importo,priorita,'
           'richiede_risposta,stato,creata,ultimo_promemoria,evento,ia) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)')


def todo_summary(p):
    """Testo con cui la pratica compare nella lista attivita' di casa: 'titolo (#id)'."""
    return '%s (#%d)' % (p['titolo'], p['id'])


def pid_da_summary(summary):
    """Id dell'ultima '#nn' nel testo, o None."""
    ids = re.findall(r'#(\d+)', summary or '')
    return int(ids[-1]) if ids else None


class Pratiche:
    def __init__(self, db, adesso=datetime.now):
        self.db = db
        self.adesso = adesso

    def _ora(self):
        return self.adesso().isoformat(timespec='seconds')

    def _lista_kv(self, chiave):
        try:
            v = json.loads(self.db.kv_get(chiave) or '[]')
        except ValueError:
            return []
        return v if isinstance(v, list) else []

    # ----- lettura
    def get(self, pid):
        return self.db.one('SELECT * FROM pratiche WHERE id=?', (pid,))

    def aperta(self, pid):
        return self.db.one("SELECT * FROM pratiche WHERE id=? AND stato<>'chiusa'", (pid,))

    def in_attesa(self, pid):
        return self.db.one("SELECT * FROM pratiche WHERE id=? AND stato='in_attesa'", (pid,))

    def per_ids(self, ids):
        ids = sorted(set(ids))
        out = {}
        for i in range(0, len(ids), _BLOCCO):
            blocco = ids[i:i + _BLOCCO]
            for r in self.db.all('SELECT * FROM pratiche WHERE id IN (%s)' % ','.join('?' * len(blocco)), tuple(blocco)):
                out[r['id']] = r
        return out

    def aperte(self):
        return self.db.all("SELECT * FROM pratiche WHERE stato<>'chiusa' ORDER BY scadenza IS NULL, scadenza, id")

    def elenco(self, filtro='aperte', q='', limit=50):
        if filtro not in STATI_FILTRO:
            raise ValueError('filtro non valido')
        sql = ('SELECT p.* FROM pratiche p LEFT JOIN messaggi m ON m.key=p.msg_key WHERE p.stato IN (%s)'
               % ','.join(STATI_FILTRO[filtro]))
        par = []
        q = str(q or '').strip()
        if q:
            sql += ' AND (p.titolo LIKE ? OR m.mittente LIKE ? OR m.mittente_addr LIKE ? OR m.oggetto LIKE ?)'
            par += ['%' + q + '%'] * 4
        sql += (' ORDER BY p.chiusa DESC, p.id DESC' if filtro == 'chiuse'
                else ' ORDER BY p.scadenza IS NULL, p.scadenza, p.id')
        sql += ' LIMIT ?'
        par.append(limit)
        return self.db.all(sql, tuple(par))

    def contatori(self):
        c = lambda st: (self.db.one("SELECT COUNT(*) n FROM pratiche WHERE stato='%s'" % st) or {}).get('n', 0)
        return {'aperte': c('da_fare'), 'in_attesa': c('in_attesa')}

    def da_fare_brevi(self):
        return self.db.all("SELECT id, titolo, scadenza, priorita FROM pratiche WHERE stato='da_fare'")

    def nuove_da(self, giorno_iso):
        return self.db.all("SELECT * FROM pratiche WHERE creata>=? AND stato<>'chiusa' ORDER BY id", (giorno_iso,))

    def senza_scadenza_con_mail_outlook(self, dal_iso, limite=40):
        return self.db.all(
            "SELECT p.id, p.titolo, m.meta, m.mittente FROM pratiche p JOIN messaggi m ON m.key=p.msg_key "
            "WHERE p.stato!='chiusa' AND p.scadenza IS NULL AND m.account='outlook' AND m.ricevuto>=? "
            "AND COALESCE(m.categoria,'') NOT IN ('cestinata','archiviata') ORDER BY m.ricevuto DESC LIMIT ?",
            (dal_iso, limite))

    def chiuse_outlook_dal(self, da_iso, ordine='chiusa DESC, id DESC'):
        if ordine not in ('chiusa DESC, id DESC', 'chiusa, id'):
            raise ValueError('ordine non valido')
        return self.db.all("SELECT * FROM pratiche WHERE stato='chiusa' AND account='outlook' AND chiusa>=? ORDER BY " + ordine,
                           (da_iso,))

    def da_proporre_evento(self, oggi_iso, limite=5):
        return self.db.all("SELECT id, titolo, scadenza FROM pratiche WHERE evento=0 AND stato='da_fare' "
                           "AND scadenza IS NOT NULL AND scadenza>=? ORDER BY scadenza, id LIMIT ?", (oggi_iso, limite))

    def in_scadenza(self, entro_iso, limite=5):
        return self.db.all("SELECT id, titolo, scadenza FROM pratiche WHERE stato='da_fare' AND scadenza IS NOT NULL "
                           "AND scadenza<>'' AND substr(scadenza,1,10)<=? ORDER BY scadenza DESC LIMIT ?", (entro_iso, limite))

    def urgenti_dal(self, da_iso, limite=3):
        return self.db.all("SELECT id, titolo FROM pratiche WHERE stato='da_fare' AND priorita='alta' AND richiede_risposta=1 "
                           "AND creata>=? ORDER BY creata DESC LIMIT ?", (da_iso, limite))

    def con_scadenza_ids(self):
        return {r['id'] for r in self.db.all('SELECT id FROM pratiche WHERE scadenza IS NOT NULL')}

    def aperta_per_chiave(self, msg_key):
        """Pratica non chiusa della mail con questa chiave (la piu' recente)."""
        return self.db.one("SELECT * FROM pratiche WHERE msg_key=? AND stato<>'chiusa' ORDER BY id DESC", (msg_key,))

    def aperta_per_importo_scadenza(self, importo, scadenza):
        """Pratica non chiusa con lo stesso importo e giorno di scadenza (la piu' recente)."""
        return self.db.one("SELECT * FROM pratiche WHERE importo=? AND substr(scadenza,1,10)=? AND stato<>'chiusa' ORDER BY id DESC",
                           (importo, str(scadenza)[:10]))

    def per_chiave_like(self, modello):
        """Pratica non chiusa la cui chiave messaggio corrisponde al modello LIKE."""
        return self.db.one("SELECT id FROM pratiche WHERE msg_key LIKE ? AND stato!='chiusa'", (modello,))

    def gemella_bolletta(self, scadenza_iso, importo):
        """[(id, mittente_addr)] delle pratiche aperte con stessa scadenza e importo."""
        return [(r['id'], r['mittente_addr']) for r in self.db.all(
            "SELECT p.id, m.mittente_addr FROM pratiche p JOIN messaggi m ON m.key=p.msg_key "
            "WHERE p.stato!='chiusa' AND p.scadenza=? AND p.importo=?", (scadenza_iso, importo))]

    def titolo_per_chiave(self, msg_key):
        r = self.db.one('SELECT titolo FROM pratiche WHERE msg_key=? ORDER BY id DESC', (msg_key,))
        return r['titolo'] if r else None

    def chiave_messaggio(self, pid):
        r = self.db.one('SELECT msg_key FROM pratiche WHERE id=?', (pid,))
        return r['msg_key'] if r else None

    def righe_mail_con_pratica(self, limite):
        return self.db.all('SELECT m.mittente, m.mittente_addr, m.oggetto, m.ricevuto, p.titolo, p.importo FROM messaggi m '
                           'LEFT JOIN pratiche p ON p.msg_key = m.key ORDER BY m.ricevuto DESC LIMIT ?', (limite,))

    def riaprire_per_errore(self, oggi_iso):
        return self.db.all("SELECT id, titolo FROM pratiche WHERE stato='chiusa' AND scadenza IS NOT NULL AND scadenza>=? "
                           "AND (importo IS NOT NULL OR titolo LIKE '%olletta%' OR titolo LIKE '%attura%' "
                           "OR titolo LIKE '%agamento%')", (oggi_iso,))

    def sospette_doppie(self):
        return self.db.all("SELECT id, titolo, scadenza, importo FROM pratiche WHERE stato!='chiusa' AND scadenza IS NOT NULL "
                           "AND (titolo LIKE '%olletta%' OR titolo LIKE '%attura%' OR importo IS NOT NULL) ORDER BY id DESC")

    # ----- scrittura
    def crea(self, titolo, azione, msg_key, account, scadenza=None, importo=None, priorita='media',
             richiede_risposta=0, stato='da_fare', creata=None, evento=0, ia=0, ultimo_promemoria=None):
        """Nuova pratica. scadenza: stringa iso o None. Torna l'id."""
        return self.db.q(_INSERT, (titolo, azione, msg_key, account, scadenza, importo, priorita,
                                   1 if richiede_risposta else 0, stato, creata or self._ora(), ultimo_promemoria,
                                   evento, 1 if ia else 0))

    def chiudi(self, pid):
        self.db.q("UPDATE pratiche SET stato='chiusa', chiusa=? WHERE id=?", (self._ora(), pid))

    chiudi_duplicata = chiudi

    def riapri(self, pid, stato='da_fare', priorita=None, azione=None, azzera_promemoria=False, azzera_chiusa=True):
        """Rimette la pratica in lavorazione (e toglie la data di chiusura, salvo azzera_chiusa=False). priorita/azione solo se indicate."""
        sets, par = ['stato=?'], [stato]
        if azzera_chiusa:
            sets.append('chiusa=NULL')
        if priorita is not None:
            sets.append('priorita=?')
            par.append(priorita)
        if azione is not None:
            sets.append('azione=?')
            par.append(azione)
        if azzera_promemoria:
            sets.append('ultimo_promemoria=NULL')
        self.db.q('UPDATE pratiche SET %s WHERE id=?' % ', '.join(sets), tuple(par) + (pid,))

    def metti_in_attesa(self, pid, promemoria_iso):
        self.db.q("UPDATE pratiche SET stato='in_attesa', ultimo_promemoria=? WHERE id=?", (promemoria_iso, pid))

    def segna_promemoria(self, pid, giorno_iso):
        self.db.q('UPDATE pratiche SET ultimo_promemoria=? WHERE id=?', (giorno_iso, pid))

    def segna_evento(self, pid, valore):
        self.db.q('UPDATE pratiche SET evento=? WHERE id=?', (int(valore), pid))

    def azzera_importo(self, pid, solo_aperta=False):
        self.db.q('UPDATE pratiche SET importo=NULL WHERE id=?' + (" AND stato!='chiusa'" if solo_aperta else ''), (pid,))

    def azzera_importo_scadenza(self, pid):
        self.db.q('UPDATE pratiche SET importo=NULL, scadenza=NULL WHERE id=?', (pid,))

    # ----- promemoria: pratiche riaperte da me ma ancora "completate" nella lista di casa
    todo_summary = staticmethod(todo_summary)
    pid_da_summary = staticmethod(pid_da_summary)

    def segna_riaperta(self, pid):
        p = self.db.one('SELECT id, titolo FROM pratiche WHERE id=?', (pid,))
        if not p:
            return
        lista = self._lista_kv('todo_riaperte')
        s = todo_summary(p)
        if s not in lista:
            lista.append(s)
        self.db.kv_set('todo_riaperte', json.dumps(lista[-50:], ensure_ascii=False))

    def todo_riaperte(self):
        return set(self._lista_kv('todo_riaperte'))

    def todo_riaperta_ok(self, summary):
        try:
            lista = json.loads(self.db.kv_get('todo_riaperte') or '[]')
        except ValueError:
            return
        if summary in lista:
            lista.remove(summary)
            self.db.kv_set('todo_riaperte', json.dumps(lista, ensure_ascii=False))

    # ----- mail sparite (segnalate, mai chiuse da sole)
    def sparite_lista(self):
        lista = self._lista_kv('sparite')
        if not lista:
            return []
        aperte = {r['id'] for r in self.db.all("SELECT id FROM pratiche WHERE stato!='chiusa'")}
        return [x for x in lista if x.get('id') in aperte]

    def sparite_salva(self, lista):
        self.db.kv_set('sparite', json.dumps(lista))

    def sparite_ignorate(self):
        return self._lista_kv('sparite_ignorate')

    def sparite_ignora(self, ids):
        ign = self.sparite_ignorate()
        self.db.kv_set('sparite_ignorate', json.dumps((ign + [i for i in ids if i not in ign])[-500:]))

    def sparite_ts(self):
        return self.db.kv_get('sparite_ts')

    def sparite_ts_set(self, iso):
        self.db.kv_set('sparite_ts', iso)
