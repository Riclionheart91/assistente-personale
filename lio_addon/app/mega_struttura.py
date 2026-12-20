"""Struttura di MEGA Docs (sola lettura) e proposta della cartella per gli allegati delle mail.
Mai cartelle per anno, mai percorsi inventati: una cartella non esistente compare solo marcata come nuova."""
import json
import re
import threading
import unicodedata
from datetime import datetime, timedelta

import backup

RADICE = 'MEGA Docs'
CACHE_ORE = 56
RIPROVA_MIN = 10          # dopo un errore di rclone aspetto prima di riprovare
MAX_CARTELLE = 400
PROFONDITA = 3
MAX_CANDIDATE = 4
DEFAULT_CARTELLA = RADICE + '/4. Documenti'
TECNICHE = {'programs', 'mega downloads', 'modelli di office', 'documents', 'video da icloud', 'ey tools'}

_TOP = ['1. Banca e pagamenti', '2. Viaggi', '3. Documenti Lavoro', '4. Documenti',
        '5. Rapporti fiscali e previdenza sociale', '6. Anime', '7. Corso Allenatore 1 Grado', '8. Assistente']
_SOTTO = {
    '1. Banca e pagamenti': ['01. Analisi Bancaria', 'Bollette', 'Calcolo Rimborso Netflix', 'Elettrodomestici',
                             'Pagamenti pedaggi autostrada', 'Spese INTERNET GENOVA', 'Vettura'],
    '3. Documenti Lavoro': ['Asystel', 'EY'],
    '4. Documenti': ['1. cambio residenza', '2. richiesta pass sosta', 'Contratto affitto', 'Foto', 'Incidente 17.10.31',
                     'MAMMA', 'Pagamenti', 'Pagamenti UNIGE', 'Spese INTERNET', "Universita'"],
    '5. Rapporti fiscali e previdenza sociale': ['CI Digitali', 'Documenti MAMMA', 'Documenti Manuela', 'Documenti NINO',
                                                "Documenti PAPA'", 'Documenti RICCARDO', 'Documenti SIMONA'],
    '8. Assistente': ['Backup'],
}
ISTANTANEA = sorted([RADICE + '/' + t for t in _TOP] +
                    [RADICE + '/' + t + '/' + s for t, ss in _SOTTO.items() for s in ss])


# ----------------------------------------------------------------- percorsi

def tecnico(nome):
    return (nome or '').strip().lower() in TECNICHE


def filtra(percorsi):
    """Solo cartelle sotto RADICE, senza quelle tecniche (a qualunque livello) e senza duplicati."""
    out = set()
    for p in percorsi:
        parti = p.split('/')
        if parti[0] != RADICE or len(parti) < 2 or any(tecnico(x) for x in parti[1:]):
            continue
        out.add(p)
    return sorted(out, key=lambda p: (p.count('/'), p.lower()))


def valida_percorso(p):
    """Percorso normalizzato sotto 'MEGA Docs' (almeno una sottocartella), oppure None."""
    if not isinstance(p, str):
        return None
    t = re.sub(r'\s+', ' ', p).strip().strip('/')
    if not t or len(t) > 200 or re.search(r'[\\:*?"<>|\x00-\x1f]', t):
        return None
    parti = t.split('/')
    if parti[0] != RADICE or len(parti) < 2 or any(x.strip() in ('', '.', '..') for x in parti):
        return None
    return '/'.join(x.strip() for x in parti)


def padre(p):
    return p.rsplit('/', 1)[0] if '/' in p else None


# ----------------------------------------------------------------- testo e parole

def _norm(s):
    s = unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode('ascii')
    return s.lower()


STOP = {'della', 'delle', 'dello', 'degli', 'nella', 'nelle', 'sulla', 'sulle', 'questo', 'questa', 'grazie', 'buongiorno',
        'salve', 'mail', 'email', 'invio', 'allegato', 'allegati', 'noreply', 'donotreply', 'info', 'posta', 'newsletter',
        'mailer', 'service', 'servizi', 'servizio', 'team', 'italia', 'italy', 'oggetto', 'fwd', 're', 'copia', 'file',
        'scansione', 'scan', 'image', 'immagine', 'senza', 'nome', 'untitled', 'customer', 'clienti', 'cliente'}
GENERICHE = {'documenti', 'documento', 'pagamenti', 'pagamento', 'banca', 'altro', 'varie'}
DOMINI_COMUNI = {'gmail', 'googlemail', 'outlook', 'hotmail', 'live', 'libero', 'icloud', 'me', 'yahoo', 'virgilio',
                 'tiscali', 'alice', 'aruba', 'pec', 'msn', 'fastwebnet', 'tim', 'email', 'mail', 'proton', 'protonmail'}


def _tokens(s, minimo=4):
    return [t for t in re.findall(r'[a-z]{%d,}' % minimo, _norm(s)) if t not in STOP]


def _simili(a, b):
    if a == b:
        return True
    m = min(len(a), len(b))
    if m < 5:
        return False
    k = 0
    while k < m and a[k] == b[k]:
        k += 1
    return k >= max(5, m - 2)


def _nome_cartella(p):
    return re.sub(r'^\s*\d+\.\s*', '', p.rsplit('/', 1)[-1])


def _slug(s):
    return re.sub(r'[^a-z0-9]+', '', _norm(s))[:40]


def dominio_mittente(addr):
    """(dominio, etichetta): etichetta = parte significativa ('enel' da fatture.enel.it), vuota per i provider comuni."""
    a = (addr or '').strip().lower()
    if '@' not in a:
        return '', ''
    dom = a.rsplit('@', 1)[1].strip('> ')
    parti = [x for x in dom.split('.') if x]
    if len(parti) < 2:
        return dom, ''
    pref = parti[:-1]
    if len(pref) >= 2 and pref[-1] in ('co', 'com', 'org', 'gov', 'net'):
        pref = pref[:-1]
    eti = pref[-1] if pref else ''
    return dom, ('' if eti in DOMINI_COMUNI else eti)


def chiavi_memoria(addr, fornitore):
    """Chiavi con cui si ricorda dove l'utente archivia: dominio (o indirizzo intero per i provider comuni) e fornitore."""
    dom, eti = dominio_mittente(addr)
    ch = []
    if dom:
        ch.append(('mittente', 'dom:' + (dom if eti else (addr or '').strip().lower())))
    f = _slug(fornitore)
    if f:
        ch.append(('fornitore', 'forn:' + f))
    return ch


# ----------------------------------------------------------------- temi fissi

TEMI = (
    ('auto', ['1. Banca e pagamenti/Vettura'],
     (r'\bassicurazione (auto|veicolo|moto)', r'\bbollo\b', r'\brca\b', r'\btarga\b', r'\brevisione\b', r'\btagliando',
      r'\b(auto|automobile|autoveicolo|vettura)\b')),
    ('elettrodomestici', ['1. Banca e pagamenti/Elettrodomestici'],
     (r'\bgaranzia\b', r'elettrodomestic', r'\blavatrice', r'\blavastoviglie', r'\bfrigorifero', r'\basciugatrice',
      r'\bcondizionatore')),
    ('lavoro', ['3. Documenti Lavoro'],
     (r'\blavoro\b', r'\bbusta paga\b', r'\bcedolino\b', r'\btimesheet', r'\bstipendio\b', r'\bey\b', r'\basystel\b')),
    ('viaggi', ['2. Viaggi'],
     (r'\bviaggi[o]?\b', r'\bbigliett[oi]\b', r'\bprenotazion', r'\bvol[oi]\b', r'\bhotel\b', r'\balbergo\b', r'\btreno\b',
      r'\bimbarco\b', r'\bboarding\b', r'\bbooking\b', r'\bitinerario\b', r'\btrenitalia\b', r'\bitalo\b')),
    ('fiscale', ['5. Rapporti fiscali e previdenza sociale'],
     (r'\b730\b', r'\binps\b', r'agenzia delle entrate', r'agenzia entrate', r'certificazione unica', r'\bcu\b', r'\bisee\b',
      r'dichiarazione dei redditi', r'\bf24\b', r'\bcodice fiscale\b', r'tessera sanitaria', r'cassetto fiscale')),
    ('pagamenti', ['1. Banca e pagamenti'],
     (r'\bpagament', r'\bricevut[ae]\b', r'\bfattur', r'\bestratt[oi] conto\b', r'\bbonifico\b', r'\baddebito\b',
      r'\bbolletta\b', r'\bscontrino\b')),
    ('documenti', ['4. Documenti'],
     (r'\bcontratt[oi]\b', r'\bdocument[oi]\b', r"\bcarta d'?identita\b", r'\bcertificat[oi]\b', r'\bpassaporto\b',
      r'\bpatente\b', r'\bpolizza\b')),
)


# ----------------------------------------------------------------- proposta (funzione pura)

def proponi(info, cartelle, memoria, istantanea=False, base_ripiego=''):
    """info: {addr, mittente, oggetto, nomi, tipo, fornitore, pratica}. cartelle: percorsi esistenti (o dell'istantanea).
    memoria: {chiave: [[percorso, n], ...]}. Ritorna fino a 4 candidate
    [{percorso, motivo, nuova, sicura}] ordinate; la prima e' quella preselezionata."""
    esistono = set(cartelle)
    cand, visti = [], set()

    def aggiungi(p, motivo, nuova=False, sicura=False):
        if p in visti or len(cand) >= MAX_CANDIDATE:
            return
        visti.add(p)
        cand.append({'percorso': p, 'motivo': motivo, 'nuova': bool(nuova), 'sicura': bool(sicura)})

    tipo = (info.get('tipo') or '').strip()
    # bollette: restano nell'archivio bollette (come ha sempre fatto l'assistente)
    if tipo:
        arch = backup.REMOTO_ARCHIVIO
        sotto = arch + '/' + tipo.capitalize()
        aggiungi(sotto, 'è una bolletta: va nell\'archivio bollette', nuova=(not istantanea and sotto not in esistono), sicura=True)
        if arch in esistono or istantanea:
            aggiungi(arch, 'archivio bollette', sicura=True)

    # (a) memoria delle scelte passate
    for tipo_ch, ch in chiavi_memoria(info.get('addr'), info.get('fornitore')):
        for voce in (memoria.get(ch) or [])[:2]:
            p = valida_percorso(voce[0]) if voce and isinstance(voce[0], str) else None
            if p:
                aggiungi(p, "hai già archiviato qui mail di questo %s" % tipo_ch, sicura=True)

    # (b) parole in comune con i nomi delle cartelle
    _dom, eti = dominio_mittente(info.get('addr'))
    forn_tok = set(_tokens(info.get('mittente'))) | set(_tokens(info.get('fornitore')))
    if eti:
        forn_tok |= {eti}
    altri = {}
    for fonte in (info.get('oggetto'), ' '.join(info.get('nomi') or []), info.get('pratica')):
        for t in _tokens(re.sub(r'\.[A-Za-z0-9]{2,4}\b', ' ', fonte or '')):
            altri.setdefault(t, t)
    if tipo:
        altri.setdefault(_norm(tipo), _norm(tipo))
    punti = []
    for p in cartelle:
        ft = _tokens(_nome_cartella(p), 3)
        if not ft:
            continue
        score, motivo, sicura = 0, '', False
        for t in ft:
            gen = t in GENERICHE
            if any(_simili(t, f) for f in forn_tok):
                score += 1 if gen else 10
                if not gen and not sicura:
                    sicura, motivo = True, 'il nome coincide con il fornitore'
            else:
                hit = next((a for a in altri if _simili(t, a)), None)
                if hit:
                    score += 1 if gen else 3
                    if not motivo:
                        motivo = 'il nome richiama «%s»' % hit
        if score:
            punti.append((-score, -p.count('/'), p.lower(), p, motivo, sicura))
    for _s, _d, _l, p, motivo, sicura in sorted(punti):
        aggiungi(p, motivo, sicura=sicura)

    # (c) temi fissi verso cartelle esistenti
    testo = _norm(' '.join([info.get('oggetto') or '', info.get('mittente') or '', ' '.join(info.get('nomi') or []),
                            tipo, info.get('pratica') or '']))
    for nome, bersagli, regex in TEMI:
        if any(re.search(r, testo) for r in regex):
            for b in bersagli:
                p = RADICE + '/' + b
                if p in esistono:
                    aggiungi(p, 'tema: ' + nome)
                    break

    if not cand:
        aggiungi(DEFAULT_CARTELLA, 'non sono sicuro: scegli tu la cartella', nuova=(not istantanea and DEFAULT_CARTELLA not in esistono))
    if istantanea and base_ripiego:
        etic = (tipo or 'Posta').capitalize()
        p = base_ripiego.rstrip('/') + '/' + etic
        if p not in visti:
            if len(cand) >= MAX_CANDIDATE:
                cand.pop()
            visti.add(p)
            cand.append({'percorso': p, 'motivo': 'non riesco a leggere MEGA: cartella di ripiego', 'nuova': True, 'sicura': False})
    return cand


def proponi_cartella(assistente, mail, nomi_allegati):
    """proponi_cartella(mail, nomi_allegati) per le cartelle di MEGA: vedi StrutturaMixin.proponi_cartella_mega."""
    return assistente.proponi_cartella_mega(mail, nomi_allegati)


def ricorda(memoria, chiavi, percorso):
    """Aggiorna la memoria: la scelta piu' recente va in testa, conta quante volte e' stata fatta (max 3 per chiave)."""
    for _t, ch in chiavi:
        voci = [list(v) for v in (memoria.get(ch) or []) if v and v[0] != percorso]
        prima = next((v[1] for v in (memoria.get(ch) or []) if v and v[0] == percorso), 0)
        voci.insert(0, [percorso, prima + 1])
        memoria[ch] = voci[:3]
    if len(memoria) > 500:
        for k in list(memoria)[:len(memoria) - 500]:
            del memoria[k]
    return memoria


# ----------------------------------------------------------------- mixin di Assistant

class StrutturaMixin:
    def _mega_cache(self):
        try:
            return json.loads(self.db.kv_get('mega_struttura') or 'null')
        except ValueError:
            return None

    def struttura_mega(self, forza=False):
        """{'cartelle': [...], 'istantanea': bool, 'quando': iso}: albero di MEGA Docs a profondita' 3, cache di 56 ore.
        Se rclone non risponde: ultima copia letta, altrimenti l'istantanea di ripiego."""
        ora = self.now()
        c = self._mega_cache()
        def fresca(x, ore):
            try:
                return x and ora - datetime.fromisoformat(x['quando']) < timedelta(hours=ore)
            except (ValueError, KeyError, TypeError):
                return False
        if c and not forza and fresca(c, CACHE_ORE):
            return {'cartelle': c['cartelle'], 'istantanea': False, 'quando': c['quando']}
        base = self._dir_dati()
        try:
            err = json.loads(self.db.kv_get('mega_struttura_err') or 'null')
        except ValueError:
            err = None
        if base and not (err and ora - datetime.fromisoformat(err['quando']) < timedelta(minutes=RIPROVA_MIN)):
            try:
                pres, conf = backup.rclone_pronto(base)
                if pres and conf:
                    lista = filtra(backup.albero_remoto(base, RADICE, PROFONDITA))[:MAX_CARTELLE]
                    if lista:
                        nuovo = {'cartelle': lista, 'quando': ora.isoformat(timespec='seconds')}
                        self.db.kv_set('mega_struttura', json.dumps(nuovo))
                        self.db.kv_set('mega_struttura_err', 'null')
                        return {'cartelle': lista, 'istantanea': False, 'quando': nuovo['quando']}
            except Exception as ex:
                self.log('struttura MEGA errore: %s' % str(ex)[:100])
                self.db.kv_set('mega_struttura_err', json.dumps({'quando': ora.isoformat(timespec='seconds')}))
        if c and c.get('cartelle'):
            return {'cartelle': c['cartelle'], 'istantanea': False, 'quando': c['quando']}
        return {'cartelle': list(ISTANTANEA), 'istantanea': True, 'quando': None}

    def struttura_mega_veloce(self):
        """Come struttura_mega ma senza mai far aspettare: usa l'ultima copia (anche vecchia) e la rinfresca in
        sottofondo; senza copia usa l'istantanea e avvia la lettura."""
        if getattr(self, '_mega_sync', False):  # solo nei test
            return self.struttura_mega()
        c = self._mega_cache()
        try:
            vecchia = not c or self.now() - datetime.fromisoformat(c['quando']) >= timedelta(hours=CACHE_ORE)
        except (ValueError, KeyError, TypeError):
            vecchia = True
        if vecchia and not getattr(self, '_mega_thread', None) or (vecchia and not self._mega_thread.is_alive()):
            self._mega_thread = threading.Thread(target=self._mega_rinfresca, daemon=True)
            self._mega_thread.start()
        if c and c.get('cartelle'):
            return {'cartelle': c['cartelle'], 'istantanea': False, 'quando': c.get('quando')}
        return {'cartelle': list(ISTANTANEA), 'istantanea': True, 'quando': None}

    def _mega_rinfresca(self):
        try:
            self.struttura_mega(forza=True)
        except Exception as ex:
            self.log('struttura MEGA sottofondo errore: %s' % type(ex).__name__)

    def _mega_memoria(self):
        try:
            m = json.loads(self.db.kv_get('mega_scelte') or '{}')
            return m if isinstance(m, dict) else {}
        except ValueError:
            return {}

    def _mail_info_cartella(self, m, nomi_allegati):
        """Dati della mail utili a scegliere la cartella (bolletta e pratica collegate comprese)."""
        b = self.db.one('SELECT tipo,fornitore FROM bollette WHERE msg_key=?', (m['key'],))
        titolo_pratica = self.pratiche.titolo_per_chiave(m['key'])
        tipo = (b['tipo'] if b and b['tipo'] else '') or ''
        forn = (b['fornitore'] if b and b['fornitore'] else '') or m['mittente'] or ''
        return {'addr': m['mittente_addr'] or '', 'mittente': m['mittente'] or '', 'oggetto': m['oggetto'] or '',
                'nomi': list(nomi_allegati or []), 'tipo': tipo, 'fornitore': forn, 'pratica': titolo_pratica or ''}

    def proponi_cartella_info(self, m, nomi_allegati):
        """(candidate, struttura_letta): fino a 4 cartelle ordinate, con motivo; la prima e' la proposta."""
        st = self.struttura_mega_veloce()
        info = self._mail_info_cartella(m, nomi_allegati)
        cand = proponi(info, st['cartelle'], self._mega_memoria(), st['istantanea'], self.setting('mega_allegati_base'))
        return cand, not st['istantanea']

    def proponi_cartella_mega(self, m, nomi_allegati):
        """Fino a 4 candidate di cartella su MEGA per gli allegati di una mail (il nome proponi_cartella e' gia' usato
        dallo spostamento delle mail in cartelle Outlook)."""
        return self.proponi_cartella_info(m, nomi_allegati)[0]

    def _ricorda_scelta_cartella(self, m, percorso):
        info = self._mail_info_cartella(m, [])
        mem = ricorda(self._mega_memoria(), chiavi_memoria(info['addr'], info['fornitore']), percorso)
        self.db.kv_set('mega_scelte', json.dumps(mem, ensure_ascii=False))

    # ----- comando di sola lettura per sfogliare MEGA
    def _api_mega_cartelle(self, args):
        """Figli diretti di una cartella sotto 'MEGA Docs' (solo lettura)."""
        grezzo = args.get('percorso')
        perc = RADICE if grezzo in (None, '') else (RADICE if str(grezzo).strip().strip('/') == RADICE else valida_percorso(grezzo))
        if not perc:
            return self._err('Percorso non valido.')
        nomi, letta = None, False
        base = self._dir_dati()
        if base:
            try:
                pres, conf = backup.rclone_pronto(base)
                if pres and conf:
                    nomi, letta = backup.figli_remoto(base, perc), True
            except Exception as ex:
                self.log('mega_cartelle errore: %s' % str(ex)[:100])
        if nomi is None:
            st = self.struttura_mega()
            pre = perc + '/'
            nomi = sorted({p[len(pre):].split('/')[0] for p in st['cartelle'] if p.startswith(pre)})
            letta = not st['istantanea']
        nomi = [n for n in nomi if not tecnico(n)][:200]
        return self._ok({'percorso': perc, 'padre': padre(perc), 'letta': letta,
                         'figli': [{'nome': n, 'percorso': perc + '/' + n} for n in nomi]})
