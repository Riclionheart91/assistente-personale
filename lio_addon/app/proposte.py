"""Proposte di Lio con livelli di autonomia.

Registro delle proposte fatte dai motori o dall'orchestratore. Livelli: 1 osserva, 2 propone (serve il tocco
dell'utente), 3 agisce e avvisa (con annulla), 4 agisce in silenzio. La modalita' di default e' 'prudente':
il livello effettivo e' SEMPRE 2, a prescindere dai contatori. Il chiamante esegue le azioni: qui si decide solo
se e' permesso e si tiene il registro.

Persistenza in kv come JSON (chiave 'proposte'). Mai corpi di mail o dati sensibili: solo titoli, importi, id."""
import json
import uuid
from datetime import datetime, timedelta

KV = 'proposte'
MAX_VOCI = 200
MAX_AUTO_GIORNO = 5
SOGLIA_SALITA = 10
FINESTRA_ANNULLA_MIN = 30
CERTEZZE = ('certo', 'probabile', 'incerto')
MODALITA_PRUDENTE = 'prudente'

# Tipi di cui si puo' chiedere all'utente di alzare l'autonomia (tutto annullabile).
REVERSIBILI = ('etichetta_mail', 'archivia_mail', 'categoria_wallet', 'etichetta_wallet', 'promemoria',
               'evento_calendario')
# Restano SEMPRE a livello 2: soldi, invii, cancellazioni definitive, accessi fisici, impostazioni.
SEMPRE_CONFERMA = ('pagamento', 'bonifico', 'giroconto', 'accantonamento', 'movimento_denaro', 'invio_mail',
                   'invio_messaggio', 'cancella_definitivo', 'cloud_cestina', 'cloud_sposta', 'serratura', 'allarme', 'garage', 'impostazione')

_CHIAVI_VIETATE = ('corpo', 'body', 'testo', 'text', 'html', 'password', 'token', 'segreto', 'secret', 'iban')


def _pulisci_args(args):
    """Tiene solo valori semplici (id, importi, brevi stringhe); scarta corpi e dati sensibili."""
    out = {}
    for k, v in (args or {}).items():
        if any(x in str(k).lower() for x in _CHIAVI_VIETATE):
            continue
        if isinstance(v, bool) or isinstance(v, (int, float)):
            out[str(k)] = v
        elif isinstance(v, str):
            out[str(k)] = v[:120]
    return out


class Proposte:
    def __init__(self, kv_get, kv_set, adesso, modalita=MODALITA_PRUDENTE, max_auto_giorno=MAX_AUTO_GIORNO):
        self._get = kv_get
        self._set = kv_set
        self.adesso = adesso
        self.modalita = modalita
        self.max_auto_giorno = max_auto_giorno

    # ---- persistenza ----
    def _carica(self):
        try:
            d = json.loads(self._get(KV) or '{}')
        except (ValueError, TypeError):
            d = {}
        if not isinstance(d, dict):
            d = {}
        if not isinstance(d.get('voci'), list):
            d['voci'] = []
        if not isinstance(d.get('livelli'), dict):
            d['livelli'] = {}
        if not isinstance(d.get('auto'), dict):
            d['auto'] = {}
        return d

    def _salva(self, d):
        voci = d['voci']
        if len(voci) > MAX_VOCI:
            # prima si buttano le chiuse piu' vecchie, le aperte restano
            chiuse = [v for v in voci if v.get('stato') != 'aperta']
            extra = len(voci) - MAX_VOCI
            via = {v['id'] for v in chiuse[:extra]}
            d['voci'] = [v for v in voci if v['id'] not in via][-MAX_VOCI:]
        self._set(KV, json.dumps(d, ensure_ascii=False))

    @staticmethod
    def _chiave(dominio, tipo):
        return '%s|%s' % (dominio, tipo)

    @staticmethod
    def _trova(d, pid):
        for v in d['voci']:
            if v.get('id') == pid:
                return v
        return None

    def _iso(self):
        return self.adesso().isoformat()

    # ---- livelli ----
    def _liv(self, d, dominio, tipo):
        return d['livelli'].setdefault(self._chiave(dominio, tipo), {'livello': 2, 'consecutive': 0})

    def livello_per(self, dominio, tipo):
        """In 'prudente' ritorna sempre 2. Altrimenti il livello impostato (mai oltre 2 per i tipi sempre-conferma)."""
        if self.modalita == MODALITA_PRUDENTE or tipo in SEMPRE_CONFERMA or tipo not in REVERSIBILI:
            return 2
        return int(self._liv(self._carica(), dominio, tipo).get('livello', 2))

    def puo_salire(self, dominio, tipo):
        """Solo un suggerimento da chiedere all'utente: >=10 approvazioni consecutive su un tipo reversibile."""
        if tipo in SEMPRE_CONFERMA or tipo not in REVERSIBILI:
            return False
        liv = self._carica()['livelli'].get(self._chiave(dominio, tipo), {})
        return int(liv.get('consecutive', 0)) >= SOGLIA_SALITA and int(liv.get('livello', 2)) < 4

    def imposta_livello(self, dominio, tipo, livello):
        """Livelli 3 e 4 solo per i tipi REVERSIBILI e mai per SEMPRE_CONFERMA. Ritorna True se accettato."""
        if livello not in (1, 2, 3, 4):
            return False
        if livello >= 3 and (tipo in SEMPRE_CONFERMA or tipo not in REVERSIBILI):
            return False
        d = self._carica()
        self._liv(d, dominio, tipo)['livello'] = livello
        self._salva(d)
        return True

    def _riporta_a_2(self, d, dominio, tipo):
        liv = self._liv(d, dominio, tipo)
        liv['livello'] = 2
        liv['consecutive'] = 0

    # ---- ciclo di vita ----
    def crea(self, dominio, tipo, titolo, motivo, fonte, certezza, azione, scade_ore=48):
        """Crea una proposta aperta; se ce n'e' gia' una aperta per (dominio,tipo,titolo) ritorna quella."""
        if certezza not in CERTEZZE:
            certezza = 'incerto'
        titolo = str(titolo or '')[:120]
        d = self._carica()
        now = self.adesso()
        for v in d['voci']:
            if (v['stato'] == 'aperta' and v['dominio'] == dominio and v['tipo'] == tipo and v['titolo'] == titolo
                    and datetime.fromisoformat(v['scade']) > now):
                return v['id']
        # una proposta gia' decisa non ricompare subito: scartata 30 giorni, approvata 14 (senza comando, e' solo "presa in carico")
        for v in d['voci']:
            if v['dominio'] == dominio and v['tipo'] == tipo and v['titolo'] == titolo and v.get('decisa') and v['stato'] in ('rifiutata', 'approvata'):
                try:
                    giorni = 30 if v['stato'] == 'rifiutata' else 14
                    if datetime.fromisoformat(v['decisa']) > now - timedelta(days=giorni):
                        return v['id']
                except (ValueError, TypeError):
                    pass
        azione = azione or {}
        pid = uuid.uuid4().hex[:10]
        d['voci'].append({
            'id': pid, 'dominio': dominio, 'tipo': tipo, 'titolo': titolo, 'motivo': str(motivo or '')[:200],
            'fonte': str(fonte or '')[:60], 'certezza': certezza,
            'azione': {'comando': str(azione.get('comando') or ''), 'args': _pulisci_args(azione.get('args'))},
            'livello': self.livello_per(dominio, tipo), 'stato': 'aperta',
            'creata': now.isoformat(), 'scade': (now + timedelta(hours=scade_ore)).isoformat(),
        })
        self._salva(d)
        return pid

    def _scadi(self, d):
        now = self.adesso()
        cambiato = False
        for v in d['voci']:
            if v['stato'] == 'aperta' and datetime.fromisoformat(v['scade']) <= now:
                v['stato'] = 'scaduta'
                cambiato = True
        return cambiato

    def aperte(self):
        """Proposte ancora aperte, le piu' vecchie per prime; quelle oltre scadenza diventano 'scaduta'."""
        d = self._carica()
        if self._scadi(d):
            self._salva(d)
        ap = [v for v in d['voci'] if v['stato'] == 'aperta']
        ap.sort(key=lambda v: (v['creata'], v['id']))
        return ap

    def get(self, pid):
        return self._trova(self._carica(), pid)

    def approva(self, pid):
        """Registra l'approvazione e ritorna l'azione {comando,args} da eseguire (None se non approvabile)."""
        d = self._carica()
        self._scadi(d)
        v = self._trova(d, pid)
        if not v or v['stato'] != 'aperta':
            self._salva(d)
            return None
        v['stato'] = 'approvata'
        v['decisa'] = self._iso()
        self._liv(d, v['dominio'], v['tipo'])['consecutive'] += 1
        self._salva(d)
        return v['azione']

    def rifiuta(self, pid, motivo=''):
        d = self._carica()
        v = self._trova(d, pid)
        if not v or v['stato'] != 'aperta':
            return False
        v['stato'] = 'rifiutata'
        v['decisa'] = self._iso()
        v['motivo_rifiuto'] = str(motivo or '')[:200]
        self._riporta_a_2(d, v['dominio'], v['tipo'])
        self._salva(d)
        return True

    # ---- azioni automatiche (livello 3/4) ----
    def _auto_oggi(self, d):
        oggi = self.adesso().date().isoformat()
        if d['auto'].get('giorno') != oggi:
            d['auto'] = {'giorno': oggi, 'n': 0}
        return d['auto']

    def puo_agire_da_solo(self, dominio, tipo):
        """True se il livello effettivo e' >=3 e il limite giornaliero non e' esaurito."""
        if self.livello_per(dominio, tipo) < 3:
            return False
        return self._auto_oggi(self._carica())['n'] < self.max_auto_giorno

    def esegui_auto(self, pid):
        """Segna una proposta come eseguita in automatico e ritorna l'azione; None se non permesso."""
        d = self._carica()
        self._scadi(d)
        v = self._trova(d, pid)
        if not v or v['stato'] != 'aperta':
            return None
        if self.livello_per(v['dominio'], v['tipo']) < 3:
            return None
        auto = self._auto_oggi(d)
        if auto['n'] >= self.max_auto_giorno:
            return None
        auto['n'] += 1
        v['livello'] = self.livello_per(v['dominio'], v['tipo'])
        v['stato'] = 'eseguita'
        v['eseguita'] = self._iso()
        self._salva(d)
        return v['azione']

    def annulla(self, pid):
        """Annulla un'azione automatica (livello >=3) entro 30 minuti; riporta il tipo a livello 2."""
        d = self._carica()
        v = self._trova(d, pid)
        if not v or v['stato'] != 'eseguita' or int(v.get('livello', 2)) < 3:
            return False
        if self.adesso() - datetime.fromisoformat(v['eseguita']) > timedelta(minutes=FINESTRA_ANNULLA_MIN):
            return False
        v['stato'] = 'annullata'
        v['annullata'] = self._iso()
        self._riporta_a_2(d, v['dominio'], v['tipo'])
        self._salva(d)
        return True
