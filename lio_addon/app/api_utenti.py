"""Persone di Lio: la seconda utenza (partner) che entra con un CODICE PERSONALE, senza account di Home Assistant.

Tutto cio' che sa di «un solo utente» e' passato per costruzione (vedi `Persone`): il database (`db`), l'id del profilo
(`profilo_id`) e il prefisso delle chiavi kv. Una seconda istanza di mail_assistant con dati propri usa lo stesso codice
con un `Persone` costruito sul SUO db: niente percorsi, kv o chiavi globali qui dentro.

Regole ferme:
- il codice (24 caratteri XXXX-XXXX-XXXX-XXXX-XXXX-XXXX) si mostra UNA volta sola al momento della creazione; nel database
  restano solo sale e SHA-256 (confronto a tempo costante); mai nei log, nel registro, nelle risposte;
- ruolo 'partner': solo Casa (letture + comandi sulle sole entita' consentite, mai quelle delicate), automazioni in sola lettura,
  le proprie notifiche. Ruolo 'membro': stessa base, riservato alla fase 2 (istanza con dati propri: PERMESSI['membro']);
- ogni comando fuori dall'elenco e' rifiutato qui (403) PRIMA di arrivare al motore; il ruolo si legge dal server, mai dal client;
- 5 codici sbagliati in 10 minuti da uno stesso indirizzo bloccano quell'indirizzo per 10 minuti (e un tetto globale piu' alto);
- ogni scrittura e ogni accesso finiscono nel registro `persone_audit`."""
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from datetime import datetime

import casa
import push
import istanza as _ist
from moduli import Comando, Modulo, LETTURA, SCRITTURA, oscura_args

# senza 0/O/1/I/L/U: si legge e si detta senza equivoci (30 simboli, 24 posti = circa 117 bit)
ALFABETO = 'ABCDEFGHJKMNPQRSTVWXYZ23456789'
GRUPPI, LUNG_GRUPPO = 6, 4
LUNG_CODICE = GRUPPI * LUNG_GRUPPO
RUOLI = ('partner', 'membro')
CATEGORIE = ('casa', 'clima', 'elettrodomestici', 'sicurezza', 'gatto', 'personale')
CATEGORIE_DEFAULT = ('clima', 'elettrodomestici', 'casa')       # «sicurezza» solo se la sceglie Riccardo
ETICHETTE_CAT = {'casa': 'Casa', 'clima': 'Clima', 'elettrodomestici': 'Elettrodomestici', 'sicurezza': 'Sicurezza', 'gatto': 'Gatto',
                 'personale': 'Le mie cose (posta, scadenze, agenda)'}
CATEGORIE_MEMBRO = CATEGORIE_DEFAULT + ('personale',)
MAX_SUB = 3
MAX_TENTATIVI, FINESTRA_S, BLOCCO_S = 5, 600, 600
MAX_TENTATIVI_GLOBALI = 30
MAX_AUDIT = 1000

# domini che la partner puo' comandare: mai lock, alarm_control_panel, camera, valve, siren, script, automation, scene
DOMINI_COMANDABILI = ('light', 'switch', 'cover', 'climate', 'media_player', 'fan', 'vacuum', 'water_heater')
ROBOT_VALORI = ('start', 'stop', 'pause', 'base')
_RE_ID = re.compile(r'^[a-z_]+\.[a-z0-9_]{1,100}$')
_RE_CMD = re.compile(r'^[a-z_]{1,40}$')
_RE_VIETATE = re.compile(r'(frigate|camera|alarm|lock|siren|valve|garage|gate|cancell|serratur|allarm|telecamer)')

LETTURE_CASA = frozenset({'casa_home', 'casa_vista', 'automazioni_motori', 'automazioni_motore'})
PROPRI = frozenset({'persona_me', 'persona_prefs_set', 'push_registra', 'push_rimuovi'})
PERMESSI = {
    'partner': LETTURE_CASA | PROPRI | {'casa_comando'},
    # fase 2: il 'membro' ha in piu' il SUO Lio (istanza con dati propri): ogni comando fuori da questo elenco viene inoltrato a quella
    # istanza, che a sua volta rifiuta Casa/regole/persone/archivio condiviso (istanza.comando_consentito)
    'membro': LETTURE_CASA | PROPRI | {'casa_comando'},
}
ADMIN = frozenset({'persone_elenco', 'persone_aggiungi', 'persone_rigenera', 'persone_revoca', 'persone_imposta', 'persone_audit'})


def _ora():
    return datetime.now().isoformat(timespec='seconds')


def genera_codice(rng=secrets.choice):
    return '-'.join(''.join(rng(ALFABETO) for _ in range(LUNG_GRUPPO)) for _ in range(GRUPPI))


def normalizza_codice(c):
    c = re.sub(r'[\s-]+', '', str(c or '')).upper()
    return c if len(c) == LUNG_CODICE and all(x in ALFABETO for x in c) else ''


def impronta(sale, codice):
    return hashlib.sha256(bytes.fromhex(sale) + codice.encode()).hexdigest()


class Limitatore:
    """Tentativi sbagliati per chiave (indirizzo): troppi in FINESTRA_S bloccano la chiave per BLOCCO_S."""

    def __init__(self, massimo=MAX_TENTATIVI, finestra=FINESTRA_S, blocco=BLOCCO_S, clock=time.monotonic):
        self.massimo, self.finestra, self.blocco, self.clock = massimo, finestra, blocco, clock
        self._err, self._blocchi = {}, {}
        self._lock = threading.Lock()

    def bloccato(self, chiave):
        with self._lock:
            fine = self._blocchi.get(chiave)
            if fine is None:
                return False
            if self.clock() >= fine:
                self._blocchi.pop(chiave, None)
                self._err.pop(chiave, None)
                return False
            return True

    def errore(self, chiave):
        with self._lock:
            t = self.clock()
            v = [x for x in self._err.get(chiave, []) if t - x < self.finestra] + [t]
            self._err[chiave] = v
            if len(v) >= self.massimo:
                self._blocchi[chiave] = t + self.blocco
            if len(self._err) > 2000:                       # niente crescita senza fine
                self._err = {k: [x for x in w if t - x < self.finestra] for k, w in self._err.items()}
                self._err = {k: w for k, w in self._err.items() if w}

    def ok(self, chiave):
        with self._lock:
            self._err.pop(chiave, None)


class Persone:
    """Archivio delle persone + autenticazione + permessi. `db` e' il database dell'ISTANZA (core_base.DB)."""

    def __init__(self, db, profilo_id='principale', clock=_ora, limitatore=None, globale=None):
        self.db, self.profilo, self.ora = db, str(profilo_id), clock
        self.lim = limitatore or Limitatore()
        self.glob = globale or Limitatore(MAX_TENTATIVI_GLOBALI, FINESTRA_S, BLOCCO_S)
        self._ult = {}
        with db.lock:
            db.conn.executescript("""
            CREATE TABLE IF NOT EXISTS persone(
                id TEXT PRIMARY KEY, profilo TEXT, nome TEXT, ruolo TEXT, sale TEXT, hash TEXT, creata TEXT,
                ultimo_accesso TEXT, revocata TEXT, categorie TEXT, attive TEXT, subs TEXT DEFAULT '[]', telecomando INTEGER DEFAULT 1);
            CREATE TABLE IF NOT EXISTS persone_audit(
                id INTEGER PRIMARY KEY AUTOINCREMENT, quando TEXT, profilo TEXT, persona TEXT, nome TEXT, evento TEXT, dettaglio TEXT, esito TEXT);
            """)
            db.conn.commit()

    # ---------------------------------------------------------------- registro
    def audit(self, persona, evento, dettaglio='', esito='ok'):
        p = persona or {}
        det = json.dumps(oscura_args(dettaglio), ensure_ascii=False) if isinstance(dettaglio, (dict, list)) else str(dettaglio)
        self.db.q('INSERT INTO persone_audit(quando,profilo,persona,nome,evento,dettaglio,esito) VALUES(?,?,?,?,?,?,?)',
                  (self.ora(), self.profilo, p.get('id') or '', p.get('nome') or '', evento, det[:300], esito))
        self.db.q('DELETE FROM persone_audit WHERE id <= (SELECT MAX(id) FROM persone_audit) - ?', (MAX_AUDIT,))

    def registro(self, persona_id=None, limite=30):
        limite = max(1, min(200, int(limite or 30)))
        if persona_id:
            return self.db.all('SELECT quando,nome,evento,dettaglio,esito FROM persone_audit WHERE persona=? ORDER BY id DESC LIMIT ?', (persona_id, limite))
        return self.db.all('SELECT quando,nome,evento,dettaglio,esito FROM persone_audit ORDER BY id DESC LIMIT ?', (limite,))

    # ---------------------------------------------------------------- archivio (Riccardo)
    @staticmethod
    def _cat(v, default=CATEGORIE_DEFAULT):
        if not isinstance(v, (list, tuple)):
            return list(default)
        out = [c for c in CATEGORIE if c in [str(x) for x in v]]
        return out

    def _riga(self, pid):
        return self.db.one('SELECT * FROM persone WHERE id=? AND profilo=?', (str(pid), self.profilo))

    def pubblica(self, r):
        subs = json.loads(r['subs'] or '[]')
        return {'id': r['id'], 'nome': r['nome'], 'ruolo': r['ruolo'], 'creata': r['creata'], 'ultimo_accesso': r['ultimo_accesso'],
                'revocata': r['revocata'], 'categorie': json.loads(r['categorie'] or '[]'), 'attive': json.loads(r['attive'] or '[]'),
                'telecomando': bool(r['telecomando']), 'dispositivi': len(subs)}

    def elenco(self):
        out = []
        for r in self.db.all('SELECT * FROM persone WHERE profilo=? ORDER BY creata', (self.profilo,)):
            p = self.pubblica(r)
            p['ultimi_comandi'] = [dict(x) for x in self.db.all(
                "SELECT quando,evento,dettaglio,esito FROM persone_audit WHERE persona=? AND evento IN ('comando','rifiutato') ORDER BY id DESC LIMIT 3", (r['id'],))]
            out.append(p)
        return out

    def _nuovo_codice(self):
        codice = genera_codice()
        sale = secrets.token_hex(16)
        return codice, sale, impronta(sale, normalizza_codice(codice))

    def aggiungi(self, nome, categorie=None, telecomando=True, ruolo='partner'):
        nome = ' '.join(str(nome or '').split())[:40]
        if not nome:
            raise ValueError('Scrivi il nome.')
        if ruolo not in RUOLI:
            raise ValueError('Ruolo non valido.')
        cat = self._cat(categorie, CATEGORIE_MEMBRO if ruolo == 'membro' else CATEGORIE_DEFAULT)
        codice, sale, h = self._nuovo_codice()
        pid = secrets.token_hex(4)
        self.db.q('INSERT INTO persone(id,profilo,nome,ruolo,sale,hash,creata,categorie,attive,subs,telecomando) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                  (pid, self.profilo, nome, ruolo, sale, h, self.ora(), json.dumps(cat), json.dumps(cat), '[]', 1 if telecomando else 0))
        self.audit({'id': pid, 'nome': nome}, 'creata', 'ruolo %s' % ruolo)
        return self.pubblica(self._riga(pid)), codice

    def rigenera(self, pid):
        r = self._riga(pid)
        if not r or r['revocata']:
            raise ValueError('Persona non trovata.')
        codice, sale, h = self._nuovo_codice()
        self.db.q('UPDATE persone SET sale=?, hash=? WHERE id=?', (sale, h, r['id']))
        self.audit(r, 'codice_rigenerato')
        return self.pubblica(self._riga(pid)), codice

    def revoca(self, pid):
        r = self._riga(pid)
        if not r:
            raise ValueError('Persona non trovata.')
        sale = secrets.token_hex(16)           # il codice vecchio non torna valido nemmeno per errore
        self.db.q("UPDATE persone SET revocata=?, hash=?, sale=?, subs='[]' WHERE id=?", (self.ora(), secrets.token_hex(32), sale, r['id']))
        self.audit(r, 'revocata')
        return self.pubblica(self._riga(pid))

    def imposta(self, pid, nome=None, categorie=None, telecomando=None, ruolo=None):
        r = self._riga(pid)
        if not r or r['revocata']:
            raise ValueError('Persona non trovata.')
        if ruolo is not None:
            if ruolo not in RUOLI:
                raise ValueError('Ruolo non valido.')
            self.db.q('UPDATE persone SET ruolo=? WHERE id=?', (ruolo, r['id']))
            if ruolo == 'membro':           # le notifiche personali partono accese
                cat = [c for c in json.loads(r['categorie'] or '[]')]
                att = [c for c in json.loads(r['attive'] or '[]')]
                if 'personale' not in cat:
                    cat.append('personale')
                    att.append('personale')
                    self.db.q('UPDATE persone SET categorie=?, attive=? WHERE id=?', (json.dumps(cat), json.dumps(att), r['id']))
            r = self._riga(pid)
        if nome is not None:
            nome = ' '.join(str(nome).split())[:40]
            if nome:
                self.db.q('UPDATE persone SET nome=? WHERE id=?', (nome, r['id']))
        if categorie is not None:
            cat = self._cat(categorie)
            att = [c for c in json.loads(r['attive'] or '[]') if c in cat]
            att += [c for c in cat if c not in json.loads(r['categorie'] or '[]') and c not in att]   # le nuove partono accese
            self.db.q('UPDATE persone SET categorie=?, attive=? WHERE id=?', (json.dumps(cat), json.dumps(att), r['id']))
        if telecomando is not None:
            self.db.q('UPDATE persone SET telecomando=? WHERE id=?', (1 if telecomando else 0, r['id']))
        self.audit(r, 'impostata', {'nome': nome, 'categorie': categorie, 'telecomando': telecomando, 'ruolo': ruolo})
        return self.pubblica(self._riga(pid))

    # ---------------------------------------------------------------- accesso con il codice
    def autentica(self, codice, ip=''):
        """Ritorna (persona|None, stato HTTP, messaggio). Stesso messaggio per codice sbagliato, ignoto o revocato."""
        chiave = 'ip:' + str(ip or '-')
        if self.lim.bloccato(chiave) or self.glob.bloccato('tutti'):
            return None, 429, 'Troppi tentativi. Riprova tra qualche minuto.'
        norm = normalizza_codice(codice)
        trovata = None
        for r in self.db.all('SELECT * FROM persone WHERE profilo=?', (self.profilo,)):    # tutte, sempre: stesso tempo
            ok = hmac.compare_digest(impronta(r['sale'], norm or '0' * LUNG_CODICE), r['hash']) and bool(norm) and not r['revocata']
            if ok:
                trovata = r
        if trovata is None:
            self.lim.errore(chiave)
            self.glob.errore('tutti')
            self.audit(None, 'accesso_negato', 'indirizzo %s' % str(ip)[:45], 'no')
            return None, 401, 'Accesso negato.'
        self.lim.ok(chiave)
        t = time.monotonic()
        if t - self._ult.get(trovata['id'], -999) > 60:
            self._ult[trovata['id']] = t
            self.db.q('UPDATE persone SET ultimo_accesso=? WHERE id=?', (self.ora(), trovata['id']))
        return trovata, 200, ''

    # ---------------------------------------------------------------- permessi
    def consentito(self, persona, cmd):
        if cmd in PERMESSI.get(persona['ruolo'], frozenset()):
            return True
        return persona['ruolo'] == 'membro' and _ist.comando_consentito(cmd)

    # ---------------------------------------------------------------- notifiche della partner
    def _salva_subs(self, pid, subs):
        self.db.q('UPDATE persone SET subs=? WHERE id=?', (json.dumps(subs), pid))

    def registra_push(self, persona, sub, ua='', app=''):
        if not isinstance(sub, dict):
            return False
        sub = dict(sub)
        tmp = {}
        # validazione identica a quella di Lio (endpoint dei servizi push noti, chiavi della lunghezza giusta)
        class _Fin:
            def __init__(s):
                s.kv = {}
            def kv_get(s, k, d=None):
                return s.kv.get(k, d)
            def kv_set(s, k, v):
                s.kv[k] = v
        fin = _Fin()
        if not push.salva_iscrizione(fin, sub, ua, app=app):
            return False
        tmp = list(json.loads(fin.kv[push.K_SUBS]).values())[0]
        subs = [s for s in json.loads(persona['subs'] or '[]') if s.get('endpoint') != tmp['endpoint']] + [tmp]
        self._salva_subs(persona['id'], subs[-MAX_SUB:])
        self.audit(persona, 'push_registrato')
        return True

    def rimuovi_push(self, persona, endpoint=None):
        subs = [s for s in json.loads(persona['subs'] or '[]') if endpoint and s.get('endpoint') != endpoint]
        self._salva_subs(persona['id'], subs)
        return len(subs)

    def imposta_attive(self, persona, attive):
        consentite = json.loads(persona['categorie'] or '[]')
        att = [c for c in consentite if c in (attive if isinstance(attive, (list, tuple)) else [])]
        self.db.q('UPDATE persone SET attive=? WHERE id=?', (json.dumps(att), persona['id']))
        self.audit(persona, 'preferenze', att)
        return att

    def notifica_membro(self, categoria, titolo, testo, tag='lio', vai='oggi', urgente=False, adesso=None, invia=None):
        """Notifica PERSONALE (posta, scadenze, agenda) dell'istanza della persona: solo a chi ha il ruolo 'membro'."""
        return self.notifica('personale', titolo, testo, tag=tag, urgente=urgente, adesso=adesso, invia=invia, vai=vai, solo_ruolo='membro')

    def notifica(self, categoria, titolo, testo, tag='casa', urgente=False, adesso=None, invia=None, vai='casa', solo_ruolo=None):
        """Copia di una notifica della casa alle partner attive che hanno quella categoria. Ritorna quante ne ha raggiunte."""
        if categoria not in CATEGORIE:
            return 0
        adesso = adesso or datetime.now()
        inviata = invia or push._invia_a
        silenzio = (not urgente) and push.in_silenzio({'silenzio': dict(push.SILENZIO_DEFAULT)}, adesso)
        n = 0
        for r in self.db.all("SELECT * FROM persone WHERE profilo=? AND revocata IS NULL", (self.profilo,)):
            if categoria not in json.loads(r['attive'] or '[]') or silenzio or (solo_ruolo and r['ruolo'] != solo_ruolo):
                continue
            tenute = []
            for s in json.loads(r['subs'] or '[]'):
                av = {'titolo': titolo, 'testo': testo, 'tag': tag, 'categoria': 'casa' if categoria != 'personale' else 'scadenze', 'vai': vai}
                ok, codice, _d = inviata(self.db, s, av, adesso, 'high' if urgente else 'normal')
                if ok:
                    n += 1
                if codice in (404, 410):
                    continue            # iscrizione scaduta: la tolgo dalla sua lista
                tenute.append(s)
            if len(tenute) != len(json.loads(r['subs'] or '[]')):
                self._salva_subs(r['id'], tenute)
        return n


# -------------------------------------------------------------------- l'accesso dalla rete (endpoint)
def _args_casa_comando(a, persona, info_entita):
    """Argomenti validati per un comando sulla casa della partner, oppure (None, errore). Nessun 'conferma' passa mai."""
    if not persona['telecomando']:
        return None, 'Il telecomando non e\' attivo per te.'
    eid = str(a.get('id') or '')
    com = casa.comando_valido(a.get('comando'))
    if not _RE_ID.match(eid) or not com:
        return None, 'Comando non valido.'
    dom = eid.split('.', 1)[0]
    if dom not in DOMINI_COMANDABILI or _RE_VIETATE.search(eid) or casa._RE_FRIGATE.match(eid):
        return None, 'Solo Riccardo puo\' farlo.'
    e = info_entita(eid)
    if e is not None and (e.get('classe') != 'normale' or e.get('dominio') not in DOMINI_COMANDABILI):
        return None, 'Solo Riccardo puo\' farlo.'
    valore = a.get('valore')
    if dom == 'vacuum' and not (com in ('accendi', 'spegni') or (com == 'imposta' and str(valore) in ROBOT_VALORI)):
        return None, 'Comando non valido.'
    if valore is not None and (isinstance(valore, bool) or not isinstance(valore, (str, int, float))):
        return None, 'Comando non valido.'
    if isinstance(valore, str) and len(valore) > 60:
        return None, 'Comando non valido.'
    return {'id': eid, 'comando': com, 'valore': valore}, ''


def _args_semplici(a, chiavi):
    """Solo le chiavi note, solo valori semplici (niente oggetti annidati): per le letture."""
    out = {}
    for k in chiavi:
        v = (a or {}).get(k)
        if isinstance(v, (str, int, float, bool)) and (not isinstance(v, str) or len(v) <= 80):
            out[k] = v
    return out


def gestisci(persone, run, data, ip='', info_entita=lambda eid: None, vapid=lambda: None, inoltra=None):
    """Una richiesta della partner: {codice, cmd, args}. `run(cmd, args)` esegue sul motore. Ritorna ({ok,data,error}, stato)."""
    def no(stato, msg):
        return {'ok': False, 'data': None, 'error': msg}, stato
    data = data if isinstance(data, dict) else {}
    cmd = str(data.get('cmd') or '')
    args = data.get('args') if isinstance(data.get('args'), dict) else {}
    p, stato, msg = persone.autentica(data.get('codice'), ip)
    if p is None:
        return no(stato, msg)
    if not _RE_CMD.match(cmd):
        return no(400, 'Comando non valido.')
    if not persone.consentito(p, cmd):
        persone.audit(p, 'rifiutato', cmd, 'no')
        return no(403, 'Solo Riccardo puo\' farlo.')
    try:
        if cmd == 'persona_me':
            return {'ok': True, 'error': None, 'data': {
                'nome': p['nome'], 'ruolo': p['ruolo'], 'telecomando': bool(p['telecomando']),
                'categorie': [{'id': c, 'nome': ETICHETTE_CAT[c]} for c in json.loads(p['categorie'] or '[]')],
                'attive': json.loads(p['attive'] or '[]'), 'dispositivi': len(json.loads(p['subs'] or '[]')),
                'chiave_push': vapid(), 'push_pronto': push.cripto_disponibile(),
                'istanza': bool(inoltra) if p['ruolo'] == 'membro' else False}}, 200
        if cmd == 'persona_prefs_set':
            att = persone.imposta_attive(p, args.get('attive'))
            return {'ok': True, 'error': None, 'data': {'attive': att}}, 200
        if cmd == 'push_registra':
            ok = persone.registra_push(p, args.get('sub'), args.get('ua') or '', args.get('app') or '')
            return ({'ok': True, 'error': None, 'data': {'dispositivi': len(json.loads(persone._riga(p['id'])['subs']))}}, 200) if ok \
                else no(400, 'Iscrizione non valida.')
        if cmd == 'push_rimuovi':
            return {'ok': True, 'error': None, 'data': {'dispositivi': persone.rimuovi_push(p, args.get('endpoint'))}}, 200
        if cmd == 'casa_comando':
            ok_args, err = _args_casa_comando(args, p, info_entita)
            if ok_args is None:
                persone.audit(p, 'rifiutato', 'casa_comando %s' % str(args.get('id'))[:60], 'no')
                return no(403, err)
            res = run('casa_comando', ok_args)
            persone.audit(p, 'comando', '%s %s %s' % (ok_args['comando'], ok_args['id'], ok_args['valore'] if ok_args['valore'] is not None else ''),
                          'ok' if isinstance(res, dict) and res.get('ok') else 'no')
            return res, 200
        if p['ruolo'] == 'membro' and cmd not in PERMESSI['membro']:
            # il SUO Lio: l'istanza personale ha i suoi dati; qui non si leggono ne' si scrivono
            if inoltra is None:
                return no(503, 'Il tuo Lio personale non e\' ancora attivo: chiedi a Riccardo di attivarlo.')
            res, st = inoltra(cmd, args)
            if st >= 500:
                persone.audit(p, 'errore', 'istanza %s %s' % (cmd, st), 'no')
            return res, st
        # letture della casa e delle automazioni (sola lettura): argomenti filtrati
        res = run(cmd, _args_semplici(args, ('id', 'motore', 'tutti')))
        return res, 200
    except Exception as e:  # noqa: BLE001  mai dettagli interni a chi sta fuori
        persone.audit(p, 'errore', '%s %s' % (cmd, type(e).__name__), 'no')
        return no(500, 'Errore interno.')


# -------------------------------------------------------------------- comandi di Riccardo (registro)
def _conferma(a):
    return isinstance(a, dict) and a.get('conferma') is True


def modulo_persone(app, persone, istanza_stato=None, istanza_azione=None):
    """`persone`: l'archivio, oppure una funzione che lo crea quando serve (il registro si costruisce prima del database)."""
    originale = persone
    quale = originale if callable(originale) else (lambda: originale)

    class _Lazy:
        def __getattr__(self, n):
            return getattr(quale(), n)
    persone = _Lazy()

    def risp(f):
        def w(args):
            try:
                return {'ok': True, 'error': None, 'data': f(args if isinstance(args, dict) else {})}
            except ValueError as e:
                return {'ok': False, 'data': None, 'error': str(e)}
        return w

    def elenco(_a):
        return {'persone': persone.elenco(), 'categorie': [{'id': c, 'nome': ETICHETTE_CAT[c]} for c in CATEGORIE],
                'predefinite': list(CATEGORIE_DEFAULT)}

    def aggiungi(a):
        p, codice = persone.aggiungi(a.get('nome'), a.get('categorie'), a.get('telecomando', True) is not False,
                                     'membro' if a.get('ruolo') == 'membro' else 'partner')
        return {'persona': p, 'codice': codice}

    def rigenera(a):
        if not _conferma(a):
            raise ValueError('Serve la tua conferma: il codice vecchio smette di funzionare.')
        p, codice = persone.rigenera(a.get('id'))
        return {'persona': p, 'codice': codice}

    def revoca(a):
        if not _conferma(a):
            raise ValueError('Serve la tua conferma per togliere l\'accesso.')
        return {'persona': persone.revoca(a.get('id'))}

    def imposta(a):
        return {'persona': persone.imposta(a.get('id'), a.get('nome'), a.get('categorie'), a.get('telecomando'), a.get('ruolo'))}

    def audit(a):
        return {'registro': persone.registro(a.get('id'), a.get('limite'))}

    def stato_ist(_a):
        return istanza_stato() if istanza_stato else {'configurata': False, 'attiva': False}

    def azione_ist(a):
        if istanza_azione is None:
            raise ValueError('L\'istanza personale non e\' configurata.')
        if not _conferma(a):
            raise ValueError('Serve la tua conferma.')
        return istanza_azione(str(a.get('azione') or ''))

    extra = [
        Comando('istanza_stato', risp(stato_ist), LETTURA, descrizione='Stato del Lio personale della persona (istanza con dati propri)'),
        Comando('istanza_azione', risp(azione_ist), SCRITTURA, conferma=True,
                descrizione='Scollega mail/cloud o riparte da zero il Lio personale (azione: scollega_mail, scollega_cloud, reset)'),
    ]
    return Modulo('persone', extra + [
        Comando('persone_elenco', risp(elenco), LETTURA, descrizione='Persone con accesso a Lio con un codice personale'),
        Comando('persone_aggiungi', risp(aggiungi), SCRITTURA, descrizione='Crea una persona e mostra il suo codice (una volta sola)'),
        Comando('persone_rigenera', risp(rigenera), SCRITTURA, conferma=True, descrizione='Nuovo codice: quello vecchio smette di funzionare'),
        Comando('persone_revoca', risp(revoca), SCRITTURA, conferma=True, descrizione='Toglie l\'accesso a una persona'),
        Comando('persone_imposta', risp(imposta), SCRITTURA, descrizione='Nome, categorie di notifica e telecomando di una persona'),
        Comando('persone_audit', risp(audit), LETTURA, descrizione='Ultimi accessi e comandi delle persone'),
    ], 'Seconda utenza con codice personale')
