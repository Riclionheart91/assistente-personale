"""«Cosa so di te»: la memoria di Lio, per categorie, che si puo' vedere, correggere, esportare e cancellare davvero.
Motore puro (senza AppDaemon): riceve kv_get/kv_set, la cartella dei dati, un orologio e il classificatore dei dati sensibili.
Regole: niente dati sensibili (salute, identita', banca, password/PIN) in chiaro; le proposte non si salvano da sole;
cio' che dici di «non ricordare mai» viene anche tolto; ogni voce e' anche in un file Markdown leggibile da te."""
import json
import os
import re
import unicodedata
import uuid

CATEGORIE = ('persone', 'luoghi', 'abitudini', 'acquisti', 'orari', 'fornitori', 'regole', 'mittenti', 'alias', 'altro')
NOMI = {'persone': 'Persone', 'luoghi': 'Luoghi', 'abitudini': 'Abitudini', 'acquisti': 'Acquisti', 'orari': 'Orari',
        'fornitori': 'Fornitori', 'regole': 'Regole', 'mittenti': 'Mittenti', 'alias': 'Alias', 'altro': 'Altro'}
MAX_VOCI = 300
MAX_TESTO = 200
MAX_PROPOSTE = 30
_RX_SEGRETO = re.compile(r'\b(password|passwd|parola\s+d.ordine|pin|cvv|cvc|otp|codice\s+(?:di\s+)?(?:sicurezza|accesso|verifica)|token|api[\s_-]?key|chiave\s+api)\b', re.I)
_RX_PERSONALE = re.compile(r'(@[\w.-]+\.\w{2,}|\+?\d[\d\s/.-]{7,}\d|\bvia\s+[A-Z]\w+|\bviale\s+[A-Z]\w+|\bpiazza\s+[A-Z]\w+)', re.I)
_GENERICA = {'salute': 'Ho una questione di salute: i dettagli non li tengo.',
             'identita': 'Ho un dato di identita\': non lo tengo.',
             'banca': 'Ho un dato bancario: non lo tengo.'}
_FILE_OK = re.compile(r'^[a-z]+$')


def _norm(t):
    t = unicodedata.normalize('NFD', str(t or '').lower())
    return ''.join(c for c in t if unicodedata.category(c) != 'Mn')


def _pulisci(t):
    return re.sub(r'\s+', ' ', str(t or '')).strip().rstrip('.')[:MAX_TESTO]


class Memoria:
    def __init__(self, kv_get, kv_set, radice, adesso, classifica=None, ripulisci=None):
        self._g, self._s = kv_get, kv_set
        self.radice = radice
        self.adesso = adesso
        self.classifica = classifica or (lambda t: set())
        self.ripulisci = ripulisci          # fn(lista_di_frasi_da_togliere) per i dati derivati (es. cronologia chat)
        self._migra()

    # ------------------------------------------------------------ archivio
    def _lista(self, k):
        try:
            v = json.loads(self._g(k) or '[]')
            return v if isinstance(v, list) else []
        except ValueError:
            return []

    def _salva(self, k, v):
        self._s(k, json.dumps(v, ensure_ascii=False))

    def voci(self):
        return self._lista('mem_voci')

    def esclusi(self):
        return [str(x) for x in self._lista('mem_esclusi')]

    def proposte(self):
        return self._lista('mem_proposte')

    def _oggi(self):
        return self.adesso().date().isoformat()

    def _migra(self):
        if self._g('mem_migrato') == '1':
            return
        vecchi = self._lista('memoria_fatti')
        voci = self.voci()
        noti = {_norm(v['testo']) for v in voci}
        for f in vecchi:
            t = _pulisci(f.get('testo') if isinstance(f, dict) else f)
            if len(t) >= 4 and _norm(t) not in noti and not _RX_SEGRETO.search(t):
                voci.append({'id': str(f.get('id') or uuid.uuid4().hex[:8]) if isinstance(f, dict) else uuid.uuid4().hex[:8],
                             'testo': t, 'cat': 'altro', 'creato': (f.get('creato') if isinstance(f, dict) else None) or self._oggi(), 'fonte': 'prima'})
        self._salva('mem_voci', voci[-MAX_VOCI:])
        self._s('mem_migrato', '1')          # il vecchio elenco resta com'e' (copia di sicurezza)
        self._specchio()

    # ------------------------------------------------------------ controlli
    def _escluso(self, testo):
        n = _norm(testo)
        return next((e for e in self.esclusi() if _norm(e) and _norm(e) in n), None)

    def valuta(self, testo, cat=None):
        """Che cosa farei con questa frase, senza salvarla. Ritorna un dizionario per l'anteprima."""
        t = _pulisci(testo)
        cat = cat if cat in CATEGORIE else 'altro'
        if len(t) < 4:
            return {'esito': 'corta', 'testo': t, 'cat': cat}
        if _RX_SEGRETO.search(t):
            return {'esito': 'segreto', 'testo': '', 'cat': cat,
                    'messaggio': 'Password, PIN e codici non li tengo mai. Usa il tuo gestore di password.'}
        cl = set(self.classifica(t) or ())
        if cl:
            c = sorted(cl)[0]
            return {'esito': 'generica', 'testo': _GENERICA[c], 'cat': cat, 'classi': sorted(cl),
                    'messaggio': 'Contiene un dato sensibile: salvo solo una nota generica, senza i dettagli.'}
        e = self._escluso(t)
        if e:
            return {'esito': 'escluso', 'testo': t, 'cat': cat, 'messaggio': 'Mi hai chiesto di non ricordare mai «%s».' % e}
        dup = next((v for v in self.voci() if _norm(v['testo']) == _norm(t)), None)
        if dup:
            return {'esito': 'esiste', 'testo': t, 'cat': dup.get('cat', cat), 'id': dup['id']}
        return {'esito': 'ok', 'testo': t, 'cat': cat, 'personale': bool(_RX_PERSONALE.search(t))}

    def aggiungi(self, testo, cat=None, fonte='tu', generica=False):
        """Salva (la conferma e' gia' stata chiesta a chi chiama). Ritorna (voce|None, valutazione)."""
        v = self.valuta(testo, cat)
        if v['esito'] == 'generica' and generica:
            pass
        elif v['esito'] == 'esiste':
            return next(x for x in self.voci() if x['id'] == v['id']), v
        elif v['esito'] != 'ok':
            return None, v
        voce = {'id': uuid.uuid4().hex[:8], 'testo': v['testo'], 'cat': v['cat'], 'creato': self._oggi(), 'fonte': fonte}
        voci = (self.voci() + [voce])[-MAX_VOCI:]
        self._salva('mem_voci', voci)
        self._specchio()
        return voce, v

    def modifica(self, vid, testo=None, cat=None):
        voci = self.voci()
        for v in voci:
            if v['id'] == vid:
                if testo is not None:
                    val = self.valuta(testo, cat or v.get('cat'))
                    if val['esito'] not in ('ok', 'esiste'):
                        return None, val
                    v['testo'] = val['testo']
                if cat in CATEGORIE:
                    v['cat'] = cat
                self._salva('mem_voci', voci)
                self._specchio()
                return v, None
        return None, {'esito': 'manca'}

    def dimentica(self, vid):
        voci = self.voci()
        resto = [v for v in voci if v['id'] != vid]
        if len(resto) == len(voci):
            return False
        gone = [v['testo'] for v in voci if v['id'] == vid]
        self._salva('mem_voci', resto)
        self._togli_derivati(gone)
        self._specchio()
        return True

    def _togli_derivati(self, frasi):
        if self.ripulisci and frasi:
            try:
                self.ripulisci(list(frasi))
            except Exception:      # noqa: BLE001
                pass

    # ------------------------------------------------------------ «non ricordare mai»
    def escludi(self, cosa):
        c = _pulisci(cosa)[:80]
        if len(c) < 3:
            return None
        if _norm(c) not in {_norm(e) for e in self.esclusi()}:
            self._salva('mem_esclusi', self.esclusi() + [c])
        voci = self.voci()
        via = [v['testo'] for v in voci if _norm(c) in _norm(v['testo'])]
        self._salva('mem_voci', [v for v in voci if _norm(c) not in _norm(v['testo'])])
        self._salva('mem_proposte', [p for p in self.proposte() if _norm(c) not in _norm(p['testo'])])
        self._togli_derivati(via + [c])
        self._specchio()
        return {'tolte': len(via), 'esclusi': self.esclusi()}

    def togli_esclusione(self, cosa):
        n = _norm(cosa)
        resto = [e for e in self.esclusi() if _norm(e) != n]
        if len(resto) == len(self.esclusi()):
            return False
        self._salva('mem_esclusi', resto)
        return True

    # ------------------------------------------------------------ proposte (mai salvate in silenzio)
    def proponi(self, testo, cat=None, motivo=''):
        v = self.valuta(testo, cat)
        if v['esito'] != 'ok' or any(_norm(p['testo']) == _norm(v['testo']) for p in self.proposte()):
            return None
        p = {'id': uuid.uuid4().hex[:8], 'testo': v['testo'], 'cat': v['cat'], 'motivo': _pulisci(motivo)[:120], 'creato': self._oggi()}
        self._salva('mem_proposte', (self.proposte() + [p])[-MAX_PROPOSTE:])
        return p

    def proposta_accetta(self, pid):
        p = next((x for x in self.proposte() if x['id'] == pid), None)
        if not p:
            return None
        voce, _ = self.aggiungi(p['testo'], p['cat'], fonte='proposta')
        self._salva('mem_proposte', [x for x in self.proposte() if x['id'] != pid])
        return voce

    def proposta_ignora(self, pid):
        resto = [x for x in self.proposte() if x['id'] != pid]
        if len(resto) == len(self.proposte()):
            return False
        self._salva('mem_proposte', resto)
        return True

    # ------------------------------------------------------------ per i prompt, esportazione, cancellazione totale
    def testo_prompt(self, n=25):
        ok = [v for v in self.voci() if not self._escluso(v['testo'])]
        return [v['testo'] for v in ok[-n:]]

    def per_categoria(self, extra=None):
        out = {c: [] for c in CATEGORIE}
        for v in self.voci():
            out.setdefault(v.get('cat') if v.get('cat') in CATEGORIE else 'altro', []).append(v)
        for v in (extra or []):
            out.setdefault(v.get('cat') if v.get('cat') in CATEGORIE else 'altro', []).append(v)
        return out

    def esporta(self):
        righe = ['# Cosa so di te', '']
        for c, lst in self.per_categoria().items():
            if lst:
                righe += ['## ' + NOMI[c], ''] + ['- ' + v['testo'] for v in lst] + ['']
        if self.esclusi():
            righe += ['## Non ricordare mai', ''] + ['- ' + e for e in self.esclusi()] + ['']
        return '\n'.join(righe)

    def dimentica_tutto(self):
        frasi = [v['testo'] for v in self.voci()]
        for k in ('mem_voci', 'mem_proposte', 'memoria_fatti'):
            self._salva(k, [])
        self._togli_derivati(frasi)
        self._specchio()
        return len(frasi)

    # ------------------------------------------------------------ specchio Markdown
    def _specchio(self):
        """Un file per categoria + indice, nella cartella dei dati del profilo. Se non si puo' scrivere, non e' un errore."""
        if not self.radice:
            return
        try:
            cart = os.path.join(self.radice, 'memoria')
            os.makedirs(cart, exist_ok=True)
            per = self.per_categoria()
            indice = ['# Cosa so di te', '']
            for c in CATEGORIE:
                p = os.path.join(cart, c + '.md')
                if per[c]:
                    with open(p, 'w', encoding='utf-8') as f:
                        f.write('# %s\n\n' % NOMI[c] + ''.join('- %s <!-- %s -->\n' % (v['testo'], v['id']) for v in per[c]))
                    indice.append('- [%s](%s.md): %d' % (NOMI[c], c, len(per[c])))
                elif os.path.exists(p):
                    os.remove(p)
            with open(os.path.join(cart, 'indice.md'), 'w', encoding='utf-8') as f:
                f.write('\n'.join(indice) + '\n')
        except OSError:
            pass
