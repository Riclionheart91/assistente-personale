"""Collega Google Drive e OneDrive dall'interfaccia di Lio (popup di autorizzazione) e guarda lo spazio: comandi `cloud_collega_*`
e `cloud_spazio_analisi`. Mixin di MailAssistant.

Regole ferme:
- Permessi LETTURA + SCRITTURA: scope `drive` (Google, serve per spostare/rinominare anche file non creati da Lio) e
  `Files.ReadWrite.All` (Microsoft). Chi ha un token vecchio (sola lettura) resta collegato in lettura e va ricollegato per scrivere.
- Ogni comando di scrittura (cloud_cartella_crea, cloud_rinomina, cloud_sposta, cloud_cestina, cloud_ripristina, cloud_carica)
  rifiuta senza `conferma: True`, rifiuta se lo scope del token e' insufficiente, e passa dal filtro `scrittura_permessa`:
  MAI eliminazione definitiva (niente `permanentDelete`, niente svuotare il cestino, nessun DELETE su Google); l'unico DELETE
  ammesso e' quello di OneDrive su un singolo elemento, che per Graph lo sposta nel cestino.
- Le scritture sono ESCLUSE dall'orchestratore: l'IA non le vede. Le proposte di ottimizzazione possono avere come azione
  `cloud_cestina` con id espliciti, ma partono solo se l'utente le approva nel Centro (e conferma il comando).
- Il flusso e' authorization code + PKCE: il `code_verifier` resta sul Raspberry (file 0600), al popup va solo la sfida.
- I token stanno SOLO nel Raspberry, in file 0600 nella cartella dati (come `token_outlook.json`); mai in kv, nei log o nelle
  risposte. Il segreto client di Google si legge solo da apps.yaml/secrets.yaml (`cloud_google_client_secret`): non passa
  dall'interfaccia (gli eventi di Home Assistant possono finire nel recorder).
- MEGA e iCloud Drive (rclone `iclouddrive`, sperimentale, rclone >= 1.69) si collegano da qui con `cloud_rclone_collega`
  (+ `cloud_rclone_2fa`, `cloud_rclone_ricollega`, `cloud_rclone_rimuovi`): la password e il codice 2FA passano SOLO nella variabile
  d'ambiente RCLONE_RESULT del processo figlio (mai argv, mai log/kv/registro/risposte/errori), si scrive solo in rclone.conf (0600) e
  gli errori sono codici generici (mai l'output grezzo di rclone). Le scritture di FILE su MEGA/iCloud restano rifiutate.
- L'analisi dello spazio propone soltanto: note di testo, e per doppioni/file vecchi proposte con azione `cloud_cestina` (un file per
  proposta, sempre con la copia da tenere indicata per i doppioni), da approvare a mano.
- Il trasporto HTTP e' iniettabile (`_cc_http_inj`) e l'ora anche (`_cc_ora_inj`): i test non usano la rete."""
import base64
import re
import hashlib
import hmac
import json
import os
import secrets
import subprocess
import threading
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

from moduli import Comando, Modulo, LETTURA, SCRITTURA, azzera_sensibili
from proposte import Proposte
import backup

PENDENTE_SEC = 600
MAX_PENDENTI = 6
MAX_FILE = 5000
MAX_PAGINE_GRAPH = 25
GRANDE = 100 * 1024 * 1024        # un file e' "grande" da 100 MB
MIN_DUP = 100 * 1024              # sotto 100 KB i duplicati non valgono la pena
MIN_VECCHIO = 1024 * 1024
GIORNI_VECCHIO = 730
MAX_ELENCO = 15
PRESSIONE = 0.85                  # oltre l'85% pieno un cloud e' "sotto pressione"
SCOPE_GOOGLE = 'https://www.googleapis.com/auth/drive'
SCOPE_GOOGLE_LETTURA = 'https://www.googleapis.com/auth/drive.readonly'
SCOPE_MS = 'offline_access Files.ReadWrite.All User.Read'
MAX_PROPOSTE_FILE = 5             # file proposti al massimo per tipo (doppioni / vecchi) e per cloud
MAX_FILE_COMANDO = 5              # id al massimo in una chiamata di cestina
MAX_SFOGLIA = 200
MAX_CARICA = 4 * 1024 * 1024      # caricamento semplice: 4 MB (oltre servirebbero sessioni di upload a pezzi)
EST_CARICA = ('pdf', 'jpg', 'jpeg', 'png', 'gif', 'txt', 'csv', 'docx', 'xlsx', 'odt', 'ods', 'pptx', 'zip')
MIME_CARICA = {'pdf': 'application/pdf', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png', 'gif': 'image/gif',
               'txt': 'text/plain', 'csv': 'text/csv', 'zip': 'application/zip'}
KV_QUOTA = 'cloud_collega_quota'
_LOCK = threading.Lock()

NOMI = {'google': 'Google Drive', 'onedrive': 'OneDrive', 'icloud': 'iCloud Drive', 'mega': 'MEGA'}
RE_MEGA = re.compile(r'^mega[a-z0-9_-]{0,20}$')   # nomi ammessi per i remoti rclone di tipo mega (provider mega, mega2, mega_lavoro...)
MAX_PERCORSO = 400
MAX_MEGA_ACCOUNT = 8
MSG_MEGA = 'MEGA e iCloud Drive qui sono solo in lettura e analisi.'
RCLONE_MEGA = frozenset(('listremotes', 'about', 'lsjson'))   # unici sottocomandi rclone usati per MEGA: niente delete/purge/move
MAX_MEGA = 4000                   # voci al massimo lette da MEGA per l'analisi
T_MEGA_QUOTA = 15                 # secondi per `rclone about`
T_MEGA_ELENCO = 60                # secondi per `rclone lsjson -R` (poi risultato parziale)
T_MEGA_REMOTI = 10
TTL_MEGA = 300                    # secondi di memoria di quota e remoti
FILE_TOKEN = {'google': 'token_gdrive.json', 'onedrive': 'token_onedrive.json'}

ISTR_GOOGLE = [
    'Apri console.cloud.google.com e crea un progetto (es. "Lio"); abilita "Google Drive API".',
    'Schermata consenso: pubblico "Esterno", nome "Lio"; aggiungi l\'ambito .../auth/drive (accesso completo: serve per spostare e rinominare anche file non creati da Lio; Lio non elimina mai in modo definitivo).',
    'Premi "Pubblica l\'app" (se resta in "Test" dovrai ricollegare ogni 7 giorni).',
    'Crea un client OAuth di tipo "Applicazione web" con URI di reindirizzamento: %s',
    'Metti l\'ID client in Lio (Cloud > Impostazioni) e il segreto client in secrets.yaml come cloud_google_client_secret; riavvia AppDaemon.',
    'Al primo collegamento Google mostra "app non verificata": Avanzate > Vai a Lio.']
NOTA_RICOLLEGA = 'Da ricollegare con permessi di scrittura: oggi Lio puo\' solo leggere.'
ISTR_MS = [
    'Apri entra.microsoft.com > Registrazioni app > Nuova registrazione, "Solo account Microsoft personali".',
    'Redirect URI: piattaforma "Mobile e desktop" (client pubblico) con: %s',
    'Autenticazione > "Consenti flussi di client pubblico" = Si.',
    'Autorizzazioni API > Microsoft Graph > delegate: Files.ReadWrite.All, offline_access, User.Read (Lio non elimina mai in modo definitivo).',
    'Copia l\'ID applicazione (client) in Lio (Cloud > Impostazioni).']


LINK_GUIDA_MEGA_2FA = 'https://rclone.org/mega/'   # unico caso non gestito in-app: MEGA con verifica in due passaggi
RCLONE_CONFIG_SOTTO = frozenset(('config', 'obscure', 'help'))   # unici sottocomandi di _cc_rclone_config (nessun reconnect: e' interattivo)
TIPI_RCLONE = ('mega', 'iclouddrive')
ID_ICLOUD = 'icloud'
T_CFG = 90                        # secondi per un passo di `rclone config`
T_CFG_BREVE = 20
MAX_TENTATIVI = 5                 # tentativi di collegamento per nome ogni FINESTRA_TENT secondi
FINESTRA_TENT = 600
MAX_PASSI = 8                     # domande al massimo nella macchina di stato di rclone
PENDENTE_2FA = 600
RE_EMAIL = re.compile(r'^[A-Za-z0-9._%+][A-Za-z0-9._%+-]{0,100}@[A-Za-z0-9.-]{1,100}\.[A-Za-z]{2,24}$')
RE_STATO_CFG = re.compile(r'^[A-Za-z0-9_.:=+/-]{1,500}$')
RE_CODICE_2FA = re.compile(r'^\d{6}$')
MSG_ERRORE = {
    'credenziali': 'Credenziali non accettate: controlla email e password.',
    'bloccato': 'Troppi tentativi o account bloccato dal servizio: aspetta un po\' e riprova.',
    'backend_assente': 'Serve rclone 1.69 o piu\' recente.',
    'rete': 'Il servizio non risponde: riprova tra poco.',
    'codice_errato': 'Codice non valido o scaduto.',
    'rclone_assente': 'rclone non e\' installato.',
    'tempo_scaduto': 'Il servizio non risponde (tempo scaduto).',
    'domanda_inattesa': 'Il servizio ha chiesto qualcosa che qui non so gestire.',
    '2fa_mega': 'MEGA con verifica in due passaggi non si puo\' collegare da qui (il codice cambia ogni 30 secondi).',
}
MSG_ERRORE_GENERICO = 'Non riesco a completare il collegamento adesso.'


class CloudErrore(Exception):
    pass


# ---------------------------------------------------------------- funzioni pure
def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b'=').decode()


def pkce():
    """(verifier, challenge S256)."""
    v = _b64(secrets.token_bytes(48))
    return v, _b64(hashlib.sha256(v.encode()).digest())


def redirect_valido(uri):
    try:
        u = urllib.parse.urlparse(str(uri or ''))
    except ValueError:
        return False
    if len(str(uri)) > 300 or u.fragment or not u.hostname:
        return False
    return u.scheme == 'https' or (u.scheme == 'http' and u.hostname in ('localhost', '127.0.0.1'))


def gb(n):
    n = float(n or 0)
    if n >= 1024 ** 3:
        return ('%.1f' % (n / 1024 ** 3)).replace('.', ',') + ' GB'
    if n >= 1024 ** 2:
        return '%d MB' % round(n / 1024 ** 2)
    return '%d KB' % round(n / 1024)


def _cartella_ms(pr):
    pth = str((pr or {}).get('path') or '') if isinstance(pr, dict) else ''
    pth = pth.split('root:', 1)[1] if 'root:' in pth else ''
    return pth or '/'


def _int(v):
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return 0


def _data(s):
    try:
        d = datetime.fromisoformat(str(s).replace('Z', '+00:00'))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def analizza_file(files, quota, ora, parziale=False):
    """files: [{id,nome,dimensione,hash,modificato,visto,mai_aperto}] gia' normalizzati. Ritorna il riepilogo (nessun effetto)."""
    quota = quota or {}
    grandi = sorted((f for f in files if f['dimensione'] >= GRANDE), key=lambda f: -f['dimensione'])
    gruppi = {}
    for f in files:
        if f['dimensione'] < MIN_DUP:
            continue
        k = ('h', f['hash']) if f.get('hash') else ('n', str(f['nome']).lower(), f['dimensione'])
        gruppi.setdefault(k, []).append(f)
    dup, in_dup = [], set()
    for k, g in gruppi.items():
        if len(g) < 2:
            continue
        in_dup.update(x['id'] for x in g)
        dup.append({'certezza': 'certo' if k[0] == 'h' else 'probabile', 'copie': len(g), 'dimensione': g[0]['dimensione'],
                    'spreco': g[0]['dimensione'] * (len(g) - 1), 'nomi': [x['nome'] for x in g][:4]})
    dup.sort(key=lambda d: -d['spreco'])
    limite = ora - timedelta(days=GIORNI_VECCHIO)
    vecchi = []
    for f in files:
        d = _data(f.get('visto') or f.get('modificato'))
        if d and d < limite and f['dimensione'] >= MIN_VECCHIO:
            vecchi.append(f)
    vecchi.sort(key=lambda f: -f['dimensione'])
    cestino = _int(quota.get('cestino'))
    sp_dup = sum(d['spreco'] for d in dup)
    sp_vecchi = sum(f['dimensione'] for f in vecchi if f['id'] not in in_dup)
    return {
        'file_letti': len(files), 'parziale': bool(parziale),
        'grandi': [{'nome': f['nome'], 'dimensione': f['dimensione']} for f in grandi[:MAX_ELENCO]],
        'grandi_totale': sum(f['dimensione'] for f in grandi), 'grandi_n': len(grandi),
        'duplicati': dup[:MAX_ELENCO], 'duplicati_n': len(dup), 'duplicati_spreco': sp_dup,
        'vecchi': {'n': len(vecchi), 'dimensione': sum(f['dimensione'] for f in vecchi),
                   'mai_aperti': sum(1 for f in vecchi if f.get('mai_aperto')),
                   'esempi': [{'nome': f['nome'], 'dimensione': f['dimensione']} for f in vecchi[:MAX_ELENCO]]},
        'cestino': cestino,
        'risparmio_potenziale': cestino + sp_dup + sp_vecchi,
    }


def confronta(quote):
    """quote: {provider: {usato, totale, ...}} -> consigli di testo (solo consigli)."""
    righe, pieni, liberi = [], [], []
    for p, q in sorted(quote.items()):
        if not q or q.get('totale') is None:
            continue
        lib = max(0, q['totale'] - q['usato'])
        pct = q['usato'] / q['totale'] if q['totale'] else 1.0
        righe.append({'provider': p, 'nome': nome_provider(p), 'libero': lib, 'percentuale': round(pct * 100)})
        (pieni if pct >= PRESSIONE else liberi).append((p, lib, pct))
    consigli = []
    for p, _lib, pct in pieni:
        dest = [x for x in liberi if x[1] >= 2 * 1024 ** 3]
        if dest:
            d = max(dest, key=lambda x: x[1])
            consigli.append('%s e\' pieno al %d%%: %s ha %s liberi. Valuta di spostare li\' i file grandi o poco usati '
                            '(dal browser di Lio > Cloud, con la tua conferma).' % (nome_provider(p), round(pct * 100), nome_provider(d[0]), gb(d[1])))
        else:
            consigli.append('%s e\' pieno al %d%% e gli altri cloud non hanno molto spazio: prima libera con i duplicati '
                            'e il cestino qui sotto.' % (nome_provider(p), round(pct * 100)))
    if righe and not pieni:
        consigli.append('Nessun cloud e\' sotto pressione: per ora non serve pagare spazio extra.')
    return {'cloud': righe, 'consigli': consigli}


# ---------------------------------------------------------------- permessi e filtro delle scritture (funzioni pure)
def permessi(p, scope):
    """'lettura_scrittura', 'sola_lettura' o '' (nessun permesso sui file) dallo scope concesso. Scope vuoto/ignoto = sola lettura."""
    toks = set(str(scope or '').lower().split())
    if not toks:
        return 'sola_lettura'
    if p == 'google':
        if SCOPE_GOOGLE in toks:
            return 'lettura_scrittura'
        return 'sola_lettura' if SCOPE_GOOGLE_LETTURA in toks else ''
    if any(t.startswith('files.readwrite') for t in toks):
        return 'lettura_scrittura'
    return 'sola_lettura' if any(t.startswith('files.read') for t in toks) else ''


_RE_G_FILE = re.compile(r'^/drive/v3/files/[^/]+$')
_RE_M_ITEM = re.compile(r'^/v1\.0/me/drive/items/[^/:]+$')
_RE_M_FIGLI = re.compile(r'^/v1\.0/me/drive/items/[^/:]+/children$')
_RE_M_UPLOAD = re.compile(r'^/v1\.0/me/drive/items/[^/:]+:/[^/:]+:/content$')


def scrittura_permessa(metodo, url):
    """Filtro unico delle richieste che MODIFICANO un cloud. Vero solo per le operazioni previste (crea cartella, rinomina,
    sposta, cestina, ripristina, carica). Mai l'eliminazione definitiva: nessun DELETE su Google, nessun permanentDelete,
    nessun svuotamento del cestino. L'unico DELETE e' quello di OneDrive su UN elemento (per Graph finisce nel cestino)."""
    m = str(metodo or '').upper()
    try:
        u = urllib.parse.urlparse(str(url or ''))
    except ValueError:
        return False
    bassa = str(url or '').lower()
    if any(x in bassa for x in ('permanentdelete', 'emptytrash', '/trash')):
        return False
    if u.scheme != 'https':
        return False
    if u.netloc == 'www.googleapis.com':
        if m == 'PATCH':
            return bool(_RE_G_FILE.match(u.path))
        if m == 'POST':
            return u.path in ('/drive/v3/files', '/upload/drive/v3/files')
        return False
    if u.netloc == 'graph.microsoft.com':
        if m in ('PATCH', 'DELETE'):
            return bool(_RE_M_ITEM.match(u.path))
        if m == 'POST':
            return bool(_RE_M_FIGLI.match(u.path))
        if m == 'PUT':
            return bool(_RE_M_UPLOAD.match(u.path))
    return False


_RE_ID = re.compile(r'^[A-Za-z0-9_!.\-]{1,200}$')


def riepilogo(quote):
    """{usato,totale,libero,percentuale} sommando solo i cloud con quota nota (totale > 0); None se nessuno."""
    u = t = 0
    n = 0
    for q in (quote or {}).values():
        if q and q.get('totale'):
            u += _int(q.get('usato'))
            t += _int(q['totale'])
            n += 1
    if not n:
        return None
    return {'usato': u, 'totale': t, 'libero': max(0, t - u), 'percentuale': round(u * 100 / t), 'cloud': n}


def classifica_errore(testo):
    """Da un testo di errore di rclone (che puo' contenere dettagli) ricava SOLO un codice generico: il testo non esce mai da qui."""
    t = str(testo or '').lower()
    if any(x in t for x in ('2fa', 'two-factor', 'two factor', 'verification code', 'security code', 'invalid code', 'incorrect code')):
        return 'codice_errato'
    if any(x in t for x in ('too many', 'rate limit', '429', 'locked', 'temporarily', 'blocked')):
        return 'bloccato'
    if any(x in t for x in ('unauthor', 'invalid', 'incorrect', 'password', 'credential', '401', '403', 'login', 'auth', 'trust', 'session', 'expired', 'access denied')):
        return 'credenziali'
    if any(x in t for x in ('couldn\'t find type', "didn't find section", 'unknown backend', 'unknown type', 'not found')):
        return 'backend_assente'
    if any(x in t for x in ('dial', 'timeout', 'no such host', 'connection', 'network', 'tls')):
        return 'rete'
    return 'errore'


def nome_remoto_valido(tipo, nome):
    """True se `nome` e' un id di remoto ammesso per `tipo` ('mega': ^mega[a-z0-9_-]{0,20}$; 'iclouddrive': solo 'icloud')."""
    if not isinstance(nome, str):
        return False
    if tipo == 'mega':
        return bool(RE_MEGA.match(nome))
    if tipo == 'iclouddrive':
        return nome == ID_ICLOUD
    return False


def config_ammesso(args):
    """Whitelist di `_cc_rclone_config`: vero SOLO per le forme esatte ammesse. Nessun segreto puo' stare qui (la password e il
    codice passano nell'ambiente del processo figlio, mai in argv: `--result` e' vietato).
      obscure -                                   (la password arriva da stdin)
      help backends                               (c'e' il backend iclouddrive?)
      config create NOME TIPO [chiave=utente] --non-interactive
      config update NOME --non-interactive --continue --state=TOKEN
      config delete NOME                          (solo remoti mega* e icloud)"""
    if not isinstance(args, (list, tuple)) or not args or not all(isinstance(x, str) for x in args):
        return False
    a = list(args)
    if any(x == '--result' or x.startswith('--result=') for x in a):
        return False
    if a == ['obscure', '-'] or a == ['help', 'backends']:
        return True
    if a[0] != 'config' or len(a) < 3:
        return False
    if a[1] == 'delete':
        return len(a) == 3 and (nome_remoto_valido('mega', a[2]) or a[2] == ID_ICLOUD)
    if a[1] == 'create':
        if len(a) < 5 or a[3] not in TIPI_RCLONE or not nome_remoto_valido(a[3], a[2]):
            return False
        chiave = 'user' if a[3] == 'mega' else 'apple_id'
        resto = a[4:]
        if resto[-1:] != ['--non-interactive']:
            return False
        extra = resto[:-1]
        if not extra:
            return True
        return len(extra) == 1 and extra[0].startswith(chiave + '=') and bool(RE_EMAIL.match(extra[0][len(chiave) + 1:]))
    if a[1] == 'update':
        return (len(a) == 6 and (nome_remoto_valido('mega', a[2]) or a[2] == ID_ICLOUD)
                and a[3:5] == ['--non-interactive', '--continue'] and a[5].startswith('--state=') and bool(RE_STATO_CFG.match(a[5][8:])))
    return False


def nome_provider(p):
    """Nome visibile: 'mega' -> 'MEGA', 'mega2' -> 'MEGA 2', 'mega_lavoro' -> 'MEGA (lavoro)'."""
    if p in NOMI:
        return NOMI[p]
    if isinstance(p, str) and RE_MEGA.match(p):
        suf = p[4:]
        if suf.isdigit():
            return 'MEGA ' + suf
        return 'MEGA (%s)' % (suf.strip('_-') or p)
    return str(p)


def percorso_mega_valido(v):
    """Percorso dentro un remoto MEGA: '' per la radice ('', 'root', '/'), None se non valido (controlli, '..', troppo lungo)."""
    if v is None:
        return ''
    if not isinstance(v, str) or len(v) > MAX_PERCORSO:
        return None
    if any(ord(c) < 32 or ord(c) == 127 for c in v):
        return None
    v = v.strip().strip('/')
    if v.lower() == 'root' or not v:
        return ''
    segs = v.split('/')
    if any(x in ('..', '.') or x == '' for x in segs) or '\\' in v:
        return None
    return v


def id_valido(v):
    v = str(v or '')
    return bool(_RE_ID.match(v)) and v not in ('.', '..')


def nome_valido(v):
    v = str(v or '').strip()
    if not v or len(v) > 255 or v in ('.', '..') or any(c in v for c in '/\\:*?"<>|') or any(ord(c) < 32 for c in v):
        return ''
    return v


def scegli_cestino(files, ora):
    """Candidati da proporre al cestino (nessun effetto): per ogni gruppo di doppioni tutte le copie tranne UNA da tenere, poi i file
    grandi non usati da anni. Al massimo MAX_PROPOSTE_FILE per tipo. [{tipo, file, tieni, certezza}]"""
    gruppi = {}
    for f in files:
        if f['dimensione'] < MIN_DUP:
            continue
        k = ('h', f['hash']) if f.get('hash') else ('n', str(f['nome']).lower(), f['dimensione'])
        gruppi.setdefault(k, []).append(f)
    doppi, in_dup = [], set()
    for k, g in sorted(gruppi.items(), key=lambda kv: -kv[1][0]['dimensione'] * (len(kv[1]) - 1)):
        if len(g) < 2:
            continue
        in_dup.update(x['id'] for x in g)
        g = sorted(g, key=lambda x: (str(x.get('modificato') or ''), x['id']))
        tieni = g[0]
        for extra in g[1:]:
            doppi.append({'tipo': 'doppione', 'file': extra, 'tieni': tieni, 'certezza': 'certo' if k[0] == 'h' else 'probabile'})
    limite = ora - timedelta(days=GIORNI_VECCHIO)
    vecchi = []
    for f in sorted(files, key=lambda f: -f['dimensione']):
        d = _data(f.get('visto') or f.get('modificato'))
        if d and d < limite and f['dimensione'] >= MIN_VECCHIO and f['id'] not in in_dup:
            vecchi.append({'tipo': 'vecchio', 'file': f, 'tieni': None, 'certezza': 'probabile'})
    return doppi[:MAX_PROPOSTE_FILE] + vecchi[:MAX_PROPOSTE_FILE]


# ---------------------------------------------------------------- mixin
class CloudCollegaMixin:
    # ----- ambiente (sovrascrivibile nei test)
    def _cc_ora(self):
        f = getattr(self, '_cc_ora_inj', None)
        return f() if f else datetime.now(timezone.utc)

    def _cc_t(self):
        f = getattr(self, '_cc_t_inj', None)
        return f() if f else time.time()

    def _cc_dir(self):
        return getattr(self, 'data_dir', None) or (getattr(self, 'settings', None) or {}).get('data_dir') or ''

    def _cc_args(self):
        a = getattr(self, 'args', None)
        if not isinstance(a, dict):
            a = getattr(self, 'settings', None)
        return a if isinstance(a, dict) else {}

    def _cc_cfg(self, chiave):
        v = self.db.kv_get('setting:cloud_' + chiave)
        if v:
            return str(v).strip()
        return str(self._cc_args().get('cloud_' + chiave) or '').strip()

    def _cc_client_id(self, p):
        if p == 'google':
            return self._cc_cfg('google_client_id')
        return self._cc_cfg('ms_client_id') or str(self._cc_args().get('outlook_client_id') or '').strip()

    def _cc_segreto(self, p):
        """Solo apps.yaml/secrets.yaml: mai impostazioni, mai l'interfaccia."""
        return str(self._cc_args().get('cloud_google_client_secret') or '').strip() if p == 'google' else ''

    @staticmethod
    def _cc_ok(d=None):
        return {'ok': True, 'data': d, 'error': None}

    @staticmethod
    def _cc_err(m):
        return {'ok': False, 'data': None, 'error': m}

    @staticmethod
    def _cc_conferma(args):
        return None if (args or {}).get('conferma') is True else CloudCollegaMixin._cc_err('Serve la tua conferma esplicita.')

    # ----- HTTP
    def _cc_chiedi(self, metodo, url, headers=None, form=None, json_body=None, data=None):
        f = getattr(self, '_cc_http_inj', None)
        if f is None:
            import sources
            f = sources._http_default
        extra = {}
        if json_body is not None:
            extra['json_body'] = json_body
        if data is not None:
            extra['data'] = data
        try:
            st, r = f(metodo, url, headers=headers, form=form, **extra)
        except Exception as e:
            raise CloudErrore('rete: %s' % type(e).__name__)
        return st, (r if isinstance(r, dict) else {})

    @staticmethod
    def _cc_codice(r, st):
        """Solo il codice dell'errore, mai il testo del messaggio."""
        e = r.get('error') if isinstance(r, dict) else None
        if isinstance(e, dict):
            return str(e.get('status') or e.get('code') or st)
        return str(e or 'http %s' % st)

    # ----- file riservati nel Raspberry (0600)
    def _cc_scrivi(self, nome, dati):
        base = self._cc_dir()
        if not base:
            raise CloudErrore('cartella dati non configurata')
        os.makedirs(base, exist_ok=True)
        percorso = os.path.join(base, nome)
        tmp = percorso + '.tmp'
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(dati, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, percorso)

    def _cc_leggi(self, nome):
        try:
            with open(os.path.join(self._cc_dir(), nome), 'r', encoding='utf-8') as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _cc_pendenti(self):
        t = self._cc_t()
        d = self._cc_leggi('cloud_pending.json')
        return {k: v for k, v in d.items() if isinstance(v, dict) and v.get('scade', 0) > t}

    def _cc_token(self, p):
        return self._cc_leggi(FILE_TOKEN[p])

    def _cc_collegato(self, p):
        return bool(p in FILE_TOKEN and self._cc_token(p).get('refresh_token'))

    # ----- token
    def _cc_url_auth(self, p, cosa):
        if p == 'google':
            return {'auth': 'https://accounts.google.com/o/oauth2/v2/auth', 'token': 'https://oauth2.googleapis.com/token'}[cosa]
        aut = self._cc_cfg('ms_authority') or 'consumers'
        base = 'https://login.microsoftonline.com/%s/oauth2/v2.0/' % urllib.parse.quote(aut, safe='')
        return base + {'auth': 'authorize', 'token': 'token', 'device': 'devicecode'}[cosa]

    def _cc_form_base(self, p):
        f = {'client_id': self._cc_client_id(p)}
        if p == 'google' and self._cc_segreto(p):
            f['client_secret'] = self._cc_segreto(p)
        return f

    def _cc_salva_token(self, p, r, vecchio=None):
        vecchio = vecchio or {}
        rt = r.get('refresh_token') or vecchio.get('refresh_token') or ''
        self._cc_scrivi(FILE_TOKEN[p], {
            'access_token': r.get('access_token', ''), 'refresh_token': rt,
            'expires_at': self._cc_t() + _int(r.get('expires_in') or 3600),
            'scope': r.get('scope') or vecchio.get('scope', '')})

    def _cc_scope_ok(self, p, r):
        if not str(r.get('scope') or '').strip():
            return True
        return bool(permessi(p, r.get('scope')))

    def _cc_access(self, p):
        t = self._cc_token(p)
        if not t.get('refresh_token'):
            raise CloudErrore('non_collegato')
        if t.get('access_token') and t.get('expires_at', 0) - self._cc_t() > 120:
            return t['access_token']
        form = self._cc_form_base(p)
        form.update({'grant_type': 'refresh_token', 'refresh_token': t['refresh_token']})
        if p == 'onedrive':
            form['scope'] = SCOPE_MS
        st, r = self._cc_chiedi('POST', self._cc_url_auth(p, 'token'), form=form)
        if st != 200 or not r.get('access_token'):
            raise CloudErrore(self._cc_codice(r, st))
        self._cc_salva_token(p, r, vecchio=t)
        return r['access_token']

    def _cc_get(self, p, url):
        st, r = self._cc_chiedi('GET', url, headers={'Authorization': 'Bearer ' + self._cc_access(p), 'Accept': 'application/json'})
        if st != 200:
            raise CloudErrore(self._cc_codice(r, st))
        return r

    # ----- quota
    def _cc_quota(self, p):
        if p == 'google':
            r = self._cc_get('google', 'https://www.googleapis.com/drive/v3/about?fields=storageQuota')
            q = r.get('storageQuota') or {}
            return {'usato': _int(q.get('usage')), 'totale': _int(q['limit']) if q.get('limit') else None,
                    'cestino': _int(q.get('usageInDriveTrash'))}
        r = self._cc_get('onedrive', 'https://graph.microsoft.com/v1.0/me/drive?$select=quota')
        q = r.get('quota') or {}
        return {'usato': _int(q.get('used')), 'totale': _int(q['total']) if q.get('total') else None,
                'cestino': _int(q.get('deleted'))}

    def _cc_cache(self):
        try:
            d = json.loads(self.db.kv_get(KV_QUOTA) or '{}')
        except (ValueError, TypeError):
            d = {}
        return d if isinstance(d, dict) else {}

    def _cc_cache_salva(self, p, q):
        d = self._cc_cache()
        d[p] = dict(q, ts=self._cc_ora().isoformat())
        self.db.kv_set(KV_QUOTA, json.dumps(d))

    # ----- elenco dei file (solo metadati)
    def _cc_file(self, p):
        """(file normalizzati, parziale). Sola lettura."""
        out, parziale = [], False
        if p == 'google':
            tok = ''
            for _ in range(MAX_FILE // 1000 + 1):
                q = {'q': "trashed=false and 'me' in owners", 'pageSize': 1000, 'orderBy': 'quotaBytesUsed desc',
                     'fields': 'nextPageToken,files(id,name,size,quotaBytesUsed,md5Checksum,mimeType,modifiedTime,viewedByMeTime,parents)'}
                if tok:
                    q['pageToken'] = tok
                r = self._cc_get('google', 'https://www.googleapis.com/drive/v3/files?' + urllib.parse.urlencode(q))
                for f in r.get('files') or []:
                    dim = _int(f.get('quotaBytesUsed') or f.get('size'))
                    if not dim or str(f.get('mimeType', '')).endswith('.folder'):
                        continue
                    out.append({'id': str(f.get('id')), 'nome': str(f.get('name') or ''), 'dimensione': dim,
                                'hash': f.get('md5Checksum') or '', 'modificato': f.get('modifiedTime') or '',
                                'visto': f.get('viewedByMeTime') or '', 'mai_aperto': not f.get('viewedByMeTime'),
                                'genitore': str((f.get('parents') or [''])[0] or '')})
                tok = r.get('nextPageToken') or ''
                if not tok or len(out) >= MAX_FILE:
                    break
            parziale = bool(tok)
        else:
            url = 'https://graph.microsoft.com/v1.0/me/drive/root/delta?$select=id,name,size,file,deleted,lastModifiedDateTime,parentReference'
            pagine = 0
            while url and pagine < MAX_PAGINE_GRAPH and len(out) < MAX_FILE:
                r = self._cc_get('onedrive', url)
                pagine += 1
                for f in r.get('value') or []:
                    if f.get('deleted') or 'file' not in f:
                        continue
                    dim = _int(f.get('size'))
                    if not dim:
                        continue
                    h = (f['file'].get('hashes') or {}) if isinstance(f.get('file'), dict) else {}
                    out.append({'id': str(f.get('id')), 'nome': str(f.get('name') or ''), 'dimensione': dim,
                                'hash': h.get('sha1Hash') or h.get('quickXorHash') or '',
                                'modificato': f.get('lastModifiedDateTime') or '', 'visto': '', 'mai_aperto': False,
                                'cartella': _cartella_ms(f.get('parentReference'))})
                url = r.get('@odata.nextLink') or ''
            parziale = bool(url)
        return out, parziale

    # ----- MEGA (rclone, SOLO lettura: listremotes / about / lsjson)
    def _cc_rclone_mega(self, args, timeout):
        """(stdout, scaduto). Iniettabile con `_cc_rclone_inj(args, timeout)`. Rifiuta ogni sottocomando non di lettura.
        Su timeout ritorna cio' che rclone ha gia' scritto. Solleva CloudErrore se rclone manca o fallisce."""
        if not args or args[0] not in RCLONE_MEGA:
            raise PermissionError('comando rclone non ammesso')
        inj = getattr(self, '_cc_rclone_inj', None)
        if inj:
            r = inj(list(args), timeout)
            return (r if isinstance(r, tuple) else (r, False))
        d = self._cc_dir()
        exe = backup._exe(d) if d else None
        if not exe:
            raise CloudErrore('rclone_assente')
        cmd = [exe, args[0]]
        conf = os.path.join(d, 'rclone.conf')
        if os.path.exists(conf):
            cmd += ['--config', conf]
        cmd += list(args[1:])   # dopo le opzioni: gli argomenti seguono '--' e il remoto validato
        try:
            pr = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError:
            raise CloudErrore('rclone_assente')
        scaduto = False
        try:
            out, err = pr.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            pr.kill()
            scaduto = True
            out, err = pr.communicate()
        if pr.returncode != 0 and not scaduto:
            raise CloudErrore(classifica_errore((err or b'').decode('utf-8', 'replace')))   # solo il codice, mai il testo
        return (out or b'').decode('utf-8', 'replace'), scaduto

    # ----- configurazione dei remoti (MEGA / iCloud): funzione SEPARATA, whitelist propria, segreti solo nell'ambiente del figlio
    def _cc_rclone_config(self, args, timeout=T_CFG, env=None, stdin=None):
        """stdout (testo) di un sottocomando AMMESSO di rclone (vedi `config_ammesso`). `env` ammette solo RCLONE_RESULT (il segreto),
        `stdin` solo per `obscure -`. Iniettabile con `_cc_rclone_cfg_inj(args, timeout, env, stdin)`. Se rclone fallisce solleva
        CloudErrore(codice generico): l'output grezzo non esce mai. PermissionError se il comando non e' ammesso."""
        if not config_ammesso(args):
            raise PermissionError('comando rclone non ammesso')
        env = dict(env or {})
        if set(env) - {'RCLONE_RESULT'} or (stdin is not None and list(args) != ['obscure', '-']):
            raise PermissionError('ambiente o stdin non ammessi')
        inj = getattr(self, '_cc_rclone_cfg_inj', None)
        if inj:
            return inj(list(args), timeout, env, stdin)
        d = self._cc_dir()
        exe = backup._exe(d) if d else None
        if not exe:
            raise CloudErrore('rclone_assente')
        cmd = [exe, args[0]]
        if args[0] == 'config':
            conf = os.path.join(d, 'rclone.conf')
            if not os.path.exists(conf):       # creato gia' 0600: i segreti non passano mai da un file leggibile da altri
                os.close(os.open(conf, os.O_WRONLY | os.O_CREAT, 0o600))
            cmd += ['--config', conf]
        cmd += list(args[1:])
        amb = dict(os.environ)
        amb.update(env)
        try:
            pr = subprocess.Popen(cmd, stdin=(subprocess.PIPE if stdin is not None else subprocess.DEVNULL), stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, env=amb)
        except OSError:
            raise CloudErrore('rclone_assente')
        try:
            out, err = pr.communicate(input=(stdin.encode('utf-8') if stdin is not None else None), timeout=timeout)
        except subprocess.TimeoutExpired:
            pr.kill()
            pr.communicate()
            raise CloudErrore('tempo_scaduto')
        finally:
            amb.clear()
        if args[0] == 'config':
            try:
                os.chmod(os.path.join(d, 'rclone.conf'), 0o600)
            except OSError:
                pass
        if pr.returncode != 0:
            raise CloudErrore(classifica_errore((err or b'').decode('utf-8', 'replace') + ' ' + (out or b'').decode('utf-8', 'replace')))
        return (out or b'').decode('utf-8', 'replace')

    def _cc_mega_info(self):
        """(stato, [id remoti mega validi]) da `rclone listremotes --long`, con memoria TTL_MEGA. Mai eccezioni.
        stato: 'collegato' (almeno un remoto mega) | 'non_collegato' | 'da_configurare' (rclone assente)."""
        c = getattr(self, '_cc_mega_rem', None)
        if c and self._cc_t() - c[0] < TTL_MEGA:
            return c[1], c[2]
        ids, icloud = [], False
        try:
            out, _ = self._cc_rclone_mega(['listremotes', '--long'], T_MEGA_REMOTI)
            for riga in out.splitlines():
                nome, sep, tipo = riga.strip().partition(':')
                nome, tipo = nome.strip(), tipo.strip()
                # con --long il tipo c'e'; senza (rclone vecchio / simulato) vale solo il remoto storico 'mega'
                if RE_MEGA.match(nome) and (tipo == 'mega' or (not tipo and nome == 'mega')) and nome not in ids:
                    ids.append(nome)
                if nome == ID_ICLOUD and tipo == 'iclouddrive':
                    icloud = True
            ids = sorted(ids, key=lambda x: (x != 'mega', x))[:MAX_MEGA_ACCOUNT]
            st = 'collegato' if ids else 'non_collegato'
        except CloudErrore as e:
            st = 'da_configurare' if str(e) == 'rclone_assente' else 'non_collegato'
        except Exception:
            st = 'non_collegato'
        self._cc_mega_rem = (self._cc_t(), st, ids, icloud)
        return st, ids

    def _cc_icloud_presente(self):
        self._cc_mega_info()
        c = getattr(self, '_cc_mega_rem', None)
        return bool(c and len(c) > 3 and c[3])

    def _cc_invalida(self):
        """Dopo una modifica ai remoti: dimentica elenco, quote e verifiche di accesso."""
        self._cc_mega_rem = None
        self._cc_mega_q = {}
        self._cc_ic_auth = None

    def _cc_mega_stato(self, rid='mega'):
        """Stato di un remoto: 'collegato' | 'non_collegato' | 'da_configurare'. Mai eccezioni."""
        st, ids = self._cc_mega_info()
        if st == 'da_configurare':
            return st
        return 'collegato' if rid in ids else 'non_collegato'

    def _cc_mega_id(self, v):
        """Id remoto validato contro la whitelist di listremotes (e la regex), altrimenti None."""
        if v == ID_ICLOUD:
            return v if self._cc_icloud_presente() else None
        if not isinstance(v, str) or not RE_MEGA.match(v):
            return None
        return v if v in self._cc_mega_info()[1] else None

    def _cc_mega_quota(self, forza=True, rid='mega'):
        """{usato,totale,cestino} da `rclone about <remoto>: --json`, con memoria breve. None se non disponibile. Mai eccezioni."""
        if not isinstance(getattr(self, '_cc_mega_q', None), dict):
            self._cc_mega_q = {}
        c = self._cc_mega_q.get(rid)
        if c and (not forza or self._cc_t() - c[0] < TTL_MEGA):
            return c[1]
        if not forza or self._cc_mega_id(rid) is None:
            return None
        q = None
        try:
            out, scaduto = self._cc_rclone_mega(['about', '--json', '--', rid + ':'], T_MEGA_QUOTA)
            if not scaduto:
                j = json.loads(out or '{}')
                usato = _int(j.get('used'))
                tot = j.get('total')
                if isinstance(j, dict) and (usato or tot):
                    q = {'usato': usato, 'totale': _int(tot) if tot else None, 'cestino': _int(j.get('trashed'))}
        except Exception:
            q = None
        self._cc_mega_q[rid] = (self._cc_t(), q)
        return q

    def _cc_mega_quote_tutte(self, ids):
        """about di tutti i remoti, in parallelo (timeout stretto per ciascuno). {id: quota|None}."""
        ids = list(ids)
        if len(ids) < 2:
            return {i: self._cc_mega_quota(True, i) for i in ids}
        ris = {}
        def uno(i):
            ris[i] = self._cc_mega_quota(True, i)
        th = [threading.Thread(target=uno, args=(i,), daemon=True) for i in ids]
        for t in th:
            t.start()
        fine = time.time() + T_MEGA_QUOTA + 5
        for t in th:
            t.join(max(0.0, fine - time.time()))
        return {i: ris.get(i) for i in ids}

    def _cc_mega_file(self, rid='mega'):
        """(file normalizzati, parziale) da `rclone lsjson -R`, al massimo MAX_MEGA voci e T_MEGA_ELENCO secondi."""
        if self._cc_mega_id(rid) is None:
            raise CloudErrore('remoto non valido')
        out, scaduto = self._cc_rclone_mega(['lsjson', '-R', '--files-only', '--no-mimetype', '--max-depth', '8', '--', rid + ':'], T_MEGA_ELENCO)
        voci, parziale = [], bool(scaduto)
        try:
            v = json.loads(out or '[]')
            voci = v if isinstance(v, list) else []
        except ValueError:
            # risposta tagliata dal timeout: recupero gli oggetti completi letti finora
            dec, i, n = json.JSONDecoder(), (out or '').find('[') + 1, len(out or '')
            while 0 < i < n:
                while i < n and out[i] in ' \r\n\t,':
                    i += 1
                if i >= n or out[i] != '{':
                    break
                try:
                    o, i = dec.raw_decode(out, i)
                except ValueError:
                    break
                voci.append(o)
            parziale = True
        files = []
        if len(voci) > MAX_MEGA:
            voci, parziale = voci[:MAX_MEGA], True
        for f in voci:
            if not isinstance(f, dict) or f.get('IsDir'):
                continue
            dim = _int(f.get('Size'))
            if dim <= 0:
                continue
            rel = str(f.get('Path') or f.get('Name') or '')
            files.append({'id': rel, 'nome': str(f.get('Name') or rel.rsplit('/', 1)[-1]), 'dimensione': dim, 'hash': '',
                          'modificato': str(f.get('ModTime') or ''), 'visto': '', 'mai_aperto': False,
                          'cartella': '/' + rel.rsplit('/', 1)[0] if '/' in rel else '/'})
        return files, parziale

    def _cc_stato_mega(self, rid, spazio, quota=None):
        d = {'id': rid, 'nome': nome_provider(rid), 'stato': self._cc_mega_stato(rid), 'nota': '', 'istruzioni': [], 'spazio': None,
             'permessi': '', 'scrittura': False, 'collegamento': 'rclone', 'tipo_rclone': 'mega'}
        if d['stato'] == 'da_configurare':
            d['nota'] = 'rclone non e\' installato sul Raspberry.'
        elif d['stato'] == 'non_collegato':
            d['nota'] = ''
        else:
            d['permessi'] = 'sola_lettura'
            d['scrittura'] = False   # i comandi cloud_* di scrittura rifiutano MEGA
            d['sola_lettura'] = True
            d['sfogliabile'] = True
            q = quota if quota is not None else self._cc_mega_quota(forza=bool(spazio), rid=rid)
            if q:
                tot = q.get('totale')
                d['spazio'] = {'usato': q['usato'], 'totale': tot, 'cestino': q.get('cestino', 0),
                               'libero': (max(0, tot - q['usato']) if tot else None),
                               'percentuale': (round(q['usato'] * 100 / tot) if tot else None), 'aggiornato': self._cc_ora().isoformat()}
        return d

    def _cc_icloud_backend(self):
        """True/False se rclone ha il backend iclouddrive (rclone >= 1.69); None se rclone manca. Memoria TTL_MEGA. Mai eccezioni."""
        c = getattr(self, '_cc_ic_backend', None)
        if c and self._cc_t() - c[0] < TTL_MEGA:
            return c[1]
        try:
            out = self._cc_rclone_config(['help', 'backends'], T_CFG_BREVE)
            v = 'iclouddrive' in out.lower() or 'icloud drive' in out.lower()
        except CloudErrore as e:
            v = None if str(e) == 'rclone_assente' else False
        except Exception:
            v = False
        self._cc_ic_backend = (self._cc_t(), v)
        return v

    def _cc_icloud_accesso(self, forza):
        """'ok' | 'da_ricollegare' | 'errore' | None (non verificato). Una lettura minima della radice; memoria TTL_MEGA."""
        c = getattr(self, '_cc_ic_auth', None)
        if c and (not forza or self._cc_t() - c[0] < TTL_MEGA):
            return c[1]
        if not forza:
            return None
        try:
            out, scaduto = self._cc_rclone_mega(['lsjson', '--max-depth', '1', '--no-mimetype', '--', ID_ICLOUD + ':'], T_MEGA_QUOTA)
            r = 'errore' if scaduto else 'ok'
        except CloudErrore as e:
            r = 'da_ricollegare' if str(e) in ('credenziali', 'codice_errato') else 'errore'
        except Exception:
            r = 'errore'
        self._cc_ic_auth = (self._cc_t(), r)
        return r

    def _cc_stato_icloud(self, spazio):
        d = {'id': ID_ICLOUD, 'nome': NOMI['icloud'], 'stato': 'non_collegato', 'nota': '', 'istruzioni': [], 'spazio': None,
             'permessi': '', 'scrittura': False, 'collegamento': 'rclone', 'tipo_rclone': 'iclouddrive'}
        st, _ids = self._cc_mega_info()
        if st == 'da_configurare':
            d.update(stato='da_configurare', nota='rclone non e\' installato sul Raspberry.')
            return d
        if not self._cc_icloud_presente():
            if self._cc_icloud_backend() is False:
                d.update(stato='da_configurare', nota='Serve rclone 1.69 o piu\' recente.')
            return d
        d.update(stato='collegato', permessi='sola_lettura', sola_lettura=True, sfogliabile=True)
        acc = self._cc_icloud_accesso(bool(spazio))
        if acc == 'da_ricollegare':
            d.update(stato='da_ricollegare', nota='L\'accesso e\' scaduto (vale 30 giorni): ricollega con la password e il codice.', sfogliabile=False)
            return d
        if acc == 'errore':
            d['nota'] = 'Non riesco a leggere iCloud Drive adesso.'
        q = self._cc_mega_quota(forza=bool(spazio) and acc == 'ok', rid=ID_ICLOUD)
        if q:
            tot = q.get('totale')
            d['spazio'] = {'usato': q['usato'], 'totale': tot, 'cestino': q.get('cestino', 0),
                           'libero': (max(0, tot - q['usato']) if tot else None),
                           'percentuale': (round(q['usato'] * 100 / tot) if tot else None), 'aggiornato': self._cc_ora().isoformat()}
        return d

    # ================================================================ comandi
    def _cc_istruzioni(self, p, redirect):
        r = redirect or 'https://TUO-INDIRIZZO/local/assistente/cloud_redirect.html'
        return [s % r if '%s' in s else s for s in (ISTR_GOOGLE if p == 'google' else ISTR_MS)]

    def _cc_stato_uno(self, p, spazio, redirect):
        d = {'id': p, 'nome': NOMI[p], 'stato': 'non_collegato', 'nota': '', 'istruzioni': [], 'spazio': None,
             'permessi': '', 'scrittura': False, 'collegamento': 'oauth'}
        mancano = []
        if not self._cc_client_id(p):
            mancano.append('ID client')
        if p == 'google' and not self._cc_segreto(p):
            mancano.append('segreto client (secrets.yaml)')
        if mancano:
            d.update(stato='da_configurare', nota='Mancano: %s.' % ', '.join(mancano),
                     istruzioni=self._cc_istruzioni(p, redirect))
            return d
        if not self._cc_collegato(p):
            return d
        d['stato'] = 'collegato'
        d['permessi'] = permessi(p, self._cc_token(p).get('scope'))
        d['scrittura'] = d['permessi'] == 'lettura_scrittura'
        if not d['scrittura']:
            d['nota'] = NOTA_RICOLLEGA
            d['ricollega_scrittura'] = True
        q = self._cc_cache().get(p)
        if spazio:
            try:
                q = self._cc_quota(p)
                self._cc_cache_salva(p, q)
            except CloudErrore as e:
                if str(e) in ('invalid_grant', 'invalid_client', 'unauthorized_client', 'AADSTS70008'):
                    d.update(stato='da_ricollegare', nota='L\'autorizzazione e\' scaduta o revocata: ricollega (con permessi di scrittura).')
                else:
                    d['nota'] = (d['nota'] + ' ' if d['nota'] else '') + 'Non riesco a leggere lo spazio adesso (%s).' % str(e)[:40]
        if q:
            tot = q.get('totale')
            d['spazio'] = {'usato': q.get('usato', 0), 'totale': tot, 'cestino': q.get('cestino', 0),
                           'libero': (max(0, tot - q.get('usato', 0)) if tot else None),
                           'percentuale': (round(q.get('usato', 0) * 100 / tot) if tot else None),
                           'aggiornato': q.get('ts', '')}
        return d

    def cloud_collega_stato(self, args=None):
        args = args or {}
        redirect = str(args.get('redirect_uri') or self._cc_cfg('redirect_uri'))[:300]
        try:
            sp = bool(args.get('spazio'))
            prov = [self._cc_stato_uno(p, sp, redirect) for p in ('google', 'onedrive')]
            _st, ids = self._cc_mega_info()
            ids = ids or ['mega']       # 'mega' compare sempre (anche non collegato) per guidare il collegamento
            quote = self._cc_mega_quote_tutte(ids) if (sp and _st == 'collegato') else {}
            for rid in ids:
                prov.append(self._cc_stato_mega(rid, sp, quote.get(rid)))
            prov.append(self._cc_stato_icloud(sp))
            dati = {'provider': prov, 'link_guida_mega_2fa': LINK_GUIDA_MEGA_2FA}
            ri = riepilogo({d['id']: d['spazio'] for d in prov if d.get('spazio')})
            if ri:
                dati['riepilogo'] = ri
            return self._cc_ok(dati)
        except Exception as e:
            return self._cc_err('Stato dei cloud non disponibile: %s' % type(e).__name__)

    def cloud_collega_config(self, args):
        """Salva gli ID client (non segreti) tra le impostazioni. Il segreto di Google NON si imposta da qui."""
        args = args or {}
        no = self._cc_conferma(args)
        if no:
            return no
        n = 0
        for k in ('google_client_id', 'ms_client_id', 'redirect_uri'):
            if k in args:
                v = str(args.get(k) or '').strip()[:300]
                if v and k == 'redirect_uri' and not redirect_valido(v):
                    return self._cc_err('Indirizzo di ritorno non valido: serve https.')
                if v and k != 'redirect_uri' and any(c in v for c in ' \n\t'):
                    return self._cc_err('ID client non valido.')
                self.db.kv_set('setting:cloud_' + k, v)
                n += 1
        return self._cc_ok({'salvati': n})

    def cloud_collega_avvia(self, args):
        args = args or {}
        no = self._cc_conferma(args)
        if no:
            return no
        p = str(args.get('provider') or '')
        if p == ID_ICLOUD or p.startswith('mega'):
            return self._cc_err('Questo cloud si collega con le credenziali nel modulo di Lio (ID Apple/email e password), non con il popup.')
        if p not in FILE_TOKEN:
            return self._cc_err('Cloud sconosciuto.')
        st = self._cc_stato_uno(p, False, str(args.get('redirect_uri') or ''))
        if st['stato'] == 'da_configurare':
            return self._cc_err('%s Passi: %s' % (st['nota'], ' '.join('%d) %s' % (i + 1, s) for i, s in enumerate(st['istruzioni']))))
        metodo = str(args.get('metodo') or 'codice')
        voce = {'provider': p, 'metodo': metodo, 'scade': self._cc_t() + PENDENTE_SEC}
        stato = secrets.token_urlsafe(24)
        try:
            if metodo == 'device':
                if p != 'onedrive':
                    return self._cc_err('Il collegamento con codice sul dispositivo e\' disponibile solo per OneDrive: Google non lo permette per Drive.')
                s, r = self._cc_chiedi('POST', self._cc_url_auth(p, 'device'), form={'client_id': self._cc_client_id(p), 'scope': SCOPE_MS})
                if s != 200 or 'device_code' not in r:
                    return self._cc_err('Microsoft non ha avviato il collegamento (%s).' % self._cc_codice(r, s))
                voce.update(device_code=r['device_code'], intervallo=_int(r.get('interval') or 5), scade=self._cc_t() + _int(r.get('expires_in') or 900))
                risposta = {'metodo': 'device', 'state': stato, 'user_code': r.get('user_code', ''),
                            'url': r.get('verification_uri') or r.get('verification_url') or 'https://microsoft.com/devicelogin',
                            'intervallo': voce['intervallo'], 'scade_tra': _int(r.get('expires_in') or 900)}
            else:
                red = str(args.get('redirect_uri') or self._cc_cfg('redirect_uri'))
                if not redirect_valido(red):
                    return self._cc_err('Serve l\'indirizzo di ritorno (https) registrato nella console del provider.')
                ver, ch = pkce()
                voce.update(verifier=ver, redirect_uri=red, metodo='codice')
                q = {'client_id': self._cc_client_id(p), 'redirect_uri': red, 'response_type': 'code', 'state': stato,
                     'code_challenge': ch, 'code_challenge_method': 'S256'}
                if p == 'google':
                    q.update(scope=SCOPE_GOOGLE, access_type='offline', prompt='consent')
                else:
                    q.update(scope=SCOPE_MS, response_mode='query')
                risposta = {'metodo': 'codice', 'state': stato, 'url': self._cc_url_auth(p, 'auth') + '?' + urllib.parse.urlencode(q),
                            'scade_tra': PENDENTE_SEC}
            with _LOCK:
                pend = self._cc_pendenti()
                pend[stato] = voce
                for k in sorted(pend, key=lambda k: pend[k]['scade'])[:-MAX_PENDENTI]:
                    del pend[k]
                self._cc_scrivi('cloud_pending.json', pend)
            return self._cc_ok(risposta)
        except CloudErrore as e:
            return self._cc_err('Non riesco ad avviare il collegamento: %s' % e)

    def cloud_collega_completa(self, args):
        args = args or {}
        no = self._cc_conferma(args)
        if no:
            return no
        p = str(args.get('provider') or '')
        stato = str(args.get('state') or '')
        if p not in FILE_TOKEN:
            return self._cc_err('Cloud sconosciuto.')
        with _LOCK:
            pend = self._cc_pendenti()
            voce = next((v for k, v in pend.items() if hmac.compare_digest(k, stato)), None) if stato else None
            if not voce or voce.get('provider') != p:
                return self._cc_err('Collegamento scaduto o non riconosciuto: ricomincia.')
            if voce.get('metodo') != 'device':   # il codice si usa una volta sola
                del pend[stato]
                self._cc_scrivi('cloud_pending.json', pend)
        try:
            if voce.get('metodo') == 'device':
                s, r = self._cc_chiedi('POST', self._cc_url_auth(p, 'token'), form={
                    'grant_type': 'urn:ietf:params:oauth:grant-type:device_code', 'client_id': self._cc_client_id(p),
                    'device_code': voce['device_code']})
                if s != 200 or not r.get('access_token'):
                    e = self._cc_codice(r, s)
                    if e in ('authorization_pending', 'slow_down'):
                        return self._cc_ok({'pronto': False, 'collegato': False})
                    with _LOCK:
                        pend = self._cc_pendenti()
                        pend.pop(stato, None)
                        self._cc_scrivi('cloud_pending.json', pend)
                    return self._cc_err('Collegamento non riuscito (%s).' % e)
                with _LOCK:
                    pend = self._cc_pendenti()
                    pend.pop(stato, None)
                    self._cc_scrivi('cloud_pending.json', pend)
            else:
                codice = str(args.get('code') or '').strip()
                if not codice or len(codice) > 2000:
                    return self._cc_err('Manca il codice di autorizzazione.')
                form = self._cc_form_base(p)
                form.update({'grant_type': 'authorization_code', 'code': codice, 'code_verifier': voce['verifier'],
                             'redirect_uri': voce['redirect_uri']})
                if p == 'onedrive':
                    form['scope'] = SCOPE_MS
                s, r = self._cc_chiedi('POST', self._cc_url_auth(p, 'token'), form=form)
                if s != 200 or not r.get('access_token'):
                    return self._cc_err('Il provider ha rifiutato il codice (%s).' % self._cc_codice(r, s))
            if not self._cc_scope_ok(p, r):
                return self._cc_err('Non hai concesso il permesso sui file: ricomincia e lascia spuntati i permessi richiesti.')
            if not r.get('refresh_token'):
                return self._cc_err('Il provider non ha dato un rinnovo del permesso: ricomincia (per Google serve consentire l\'accesso offline).')
            self._cc_salva_token(p, r)
            return self._cc_ok({'provider': p, 'collegato': True, 'pronto': True})
        except CloudErrore as e:
            return self._cc_err('Collegamento non riuscito: %s' % e)

    def cloud_scollega(self, args):
        args = args or {}
        no = self._cc_conferma(args)
        if no:
            return no
        p = str(args.get('provider') or '')
        if p not in FILE_TOKEN:
            return self._cc_err('Cloud sconosciuto.')
        t = self._cc_token(p)
        revocato = False
        if p == 'google' and t.get('refresh_token'):   # revoca lato Google (best effort): non e' una scrittura su Drive
            try:
                s, _r = self._cc_chiedi('POST', 'https://oauth2.googleapis.com/revoke', form={'token': t['refresh_token']})
                revocato = s == 200
            except CloudErrore:
                pass
        try:
            os.remove(os.path.join(self._cc_dir(), FILE_TOKEN[p]))
        except OSError:
            pass
        d = self._cc_cache()
        if d.pop(p, None) is not None:
            self.db.kv_set(KV_QUOTA, json.dumps(d))
        return self._cc_ok({'provider': p, 'scollegato': True, 'revocato': revocato})

    # ================================================================ MEGA / iCloud: collegamento dentro Lio (rclone)
    # La password e il codice 2FA vivono solo in variabili locali e nell'ambiente di UN processo rclone (RCLONE_RESULT):
    # mai in argv, log, kv, registro, risposte, errori. `config_ammesso` vieta `--result` in argv.
    @staticmethod
    def _cc_msg_err(codice):
        return MSG_ERRORE.get(str(codice), MSG_ERRORE_GENERICO)

    def _cc_tentativo(self, nome):
        """Rate limit semplice, in memoria: al massimo MAX_TENTATIVI ogni FINESTRA_TENT secondi per nome."""
        t = self._cc_t()
        d = getattr(self, '_cc_tent', None)
        if not isinstance(d, dict):
            d = self._cc_tent = {}
        v = [x for x in d.get(nome, []) if t - x < FINESTRA_TENT]
        ok = len(v) < MAX_TENTATIVI
        if ok:
            v.append(t)
        d[nome] = v
        return ok

    @staticmethod
    def _cc_risposta(tipo, opt, utente, password, codice):
        """Risposta alla domanda della macchina di stato di rclone, o None se non la so (2FA senza codice, domanda ignota)."""
        nm = str(opt.get('Name') or '').lower()
        if nm in ('user', 'apple_id'):
            return utente
        if nm in ('pass', 'password'):
            return password
        if '2fa' in nm:
            if codice:
                return codice
            return '' if tipo == 'mega' else None   # MEGA: il codice cambia ogni 30 s, non si salva nel remoto
        if nm == 'service':
            return 'drive'
        d = opt.get('Default')
        if isinstance(d, bool) or str(opt.get('Type') or '').lower() == 'bool' or nm.startswith('config_fs_advanced'):
            return 'false'
        return d if isinstance(d, str) else None

    def _cc_macchina(self, nome, tipo, args, env, utente=None, password=None, codice=None):
        """Guida la macchina di stato di `rclone config create/update --non-interactive`. Ritorna None se finita, oppure lo stato
        (token non segreto) se serve il codice 2FA. CloudErrore(codice) per ogni problema: mai testo di rclone."""
        for _ in range(MAX_PASSI):
            out = self._cc_rclone_config(args, T_CFG, env)
            try:
                j = json.loads((out or '').strip() or '{}')
            except ValueError:
                j = {}
            j = j if isinstance(j, dict) else {}
            if j.get('Error'):
                raise CloudErrore(classifica_errore(j.get('Error')))
            st = str(j.get('State') or '')
            if not st:
                return None
            opt = j.get('Option') if isinstance(j.get('Option'), dict) else {}
            risp = self._cc_risposta(tipo, opt, utente, password, codice)
            if '2fa' in str(opt.get('Name') or '').lower() and codice and risp == codice:
                codice = None        # il codice si usa una volta sola
            if risp is None:
                if '2fa' in str(opt.get('Name') or '').lower() and RE_STATO_CFG.match(st):
                    return st
                raise CloudErrore('domanda_inattesa')
            if not RE_STATO_CFG.match(st):
                raise CloudErrore('errore')
            args = ['config', 'update', nome, '--non-interactive', '--continue', '--state=' + st]
            env = {'RCLONE_RESULT': risp}
        raise CloudErrore('domanda_inattesa')

    def _cc_pulisci(self, nome):
        """Toglie dal rclone.conf il remoto (solo la voce di Lio, mai file su cloud). Best effort."""
        try:
            self._cc_rclone_config(['config', 'delete', nome], T_CFG_BREVE)
        except Exception:
            pass
        self._cc_invalida()

    def _cc_finalizza(self, nome, tipo):
        """Verifica con una lettura minima della radice; se fallisce toglie il remoto appena creato."""
        self._cc_invalida()
        try:
            self._cc_rclone_mega(['lsjson', '--max-depth', '1', '--no-mimetype', '--', nome + ':'], T_MEGA_QUOTA)
        except CloudErrore as e:
            cod = '2fa_mega' if (tipo == 'mega' and str(e) == 'codice_errato') else str(e)
            self._cc_pulisci(nome)
            return self._cc_err(self._cc_msg_err(cod))
        except Exception:
            self._cc_pulisci(nome)
            return self._cc_err(MSG_ERRORE_GENERICO)
        self._cc_invalida()
        try:
            self.registra('cloud_rclone', 'Collegato %s' % nome_provider(nome))
        except Exception:
            pass
        return self._cc_ok({'nome': nome, 'collegato': True, 'serve_2fa': False})

    def _cc_collega_comune(self, args, ricollega):
        args = args if isinstance(args, dict) else {}
        try:
            no = self._cc_conferma(args)
            if no:
                return no
            nome = str(args.get('nome') or '').strip()
            tipo = str(args.get('tipo') or '').strip()
            if ricollega:
                tipo = 'iclouddrive' if nome == ID_ICLOUD else 'mega'
            elif tipo == 'iclouddrive' and not nome:
                nome = ID_ICLOUD
            elif tipo == 'mega' and not nome:
                nome = 'mega'
            if tipo not in TIPI_RCLONE or not nome_remoto_valido(tipo, nome):
                return self._cc_err('Nome o tipo di cloud non validi.')
            utente = str(args.get('utente') or '').strip()
            password = args.get('password')
            if not RE_EMAIL.match(utente):
                return self._cc_err('Email o ID Apple non validi.')
            if not isinstance(password, str) or not 1 <= len(password) <= 200 or any(c in password for c in '\r\n\x00'):
                return self._cc_err('Password non valida.')
            self._cc_invalida()
            st, ids = self._cc_mega_info()
            if st == 'da_configurare':
                return self._cc_err(self._cc_msg_err('rclone_assente'))
            esiste = (self._cc_icloud_presente() if tipo == 'iclouddrive' else nome in ids)
            if esiste and not ricollega:
                return self._cc_err('Esiste gia\' un collegamento con questo nome: usa Ricollega o Scollega.')
            if ricollega and not esiste:
                return self._cc_err('Non e\' collegato: usa Collega.')
            if tipo == 'mega' and not esiste and len(ids) >= MAX_MEGA_ACCOUNT:
                return self._cc_err('Troppi account MEGA collegati.')
            if tipo == 'iclouddrive' and not esiste and self._cc_icloud_backend() is not True:
                return self._cc_err(self._cc_msg_err('backend_assente'))
            if not self._cc_tentativo(nome):
                return self._cc_err('Troppi tentativi: aspetta una decina di minuti prima di riprovare.')
            if ricollega:
                self._cc_pulisci(nome)       # il collegamento scaduto non serve piu': si rifa da capo
            chiave = 'user' if tipo == 'mega' else 'apple_id'
            a0 = ['config', 'create', nome, tipo, '%s=%s' % (chiave, utente), '--non-interactive']
            try:
                stato = self._cc_macchina(nome, tipo, a0, {}, utente, password, None)
            except CloudErrore as e:
                self._cc_pulisci(nome)
                return self._cc_err(self._cc_msg_err(str(e)))
            except PermissionError:
                return self._cc_err(MSG_ERRORE_GENERICO)
            if stato:
                pend = getattr(self, '_cc_2fa', None)
                if not isinstance(pend, dict):
                    pend = self._cc_2fa = {}
                with _LOCK:
                    pend[nome] = {'stato': stato, 'tipo': tipo, 'scade': self._cc_t() + PENDENTE_2FA}
                return self._cc_ok({'nome': nome, 'collegato': False, 'serve_2fa': True, 'scade_tra': PENDENTE_2FA})
            return self._cc_finalizza(nome, tipo)
        except Exception as e:
            return self._cc_err(MSG_ERRORE_GENERICO if not isinstance(e, CloudErrore) else self._cc_msg_err(str(e)))
        finally:
            azzera_sensibili(args)
            password = None

    def cloud_rclone_collega(self, args):
        """Collega MEGA (anche un secondo account: mega2...) o iCloud Drive. args: tipo ('mega'|'iclouddrive'), nome, utente, password,
        conferma:true. Risposta: {nome, collegato, serve_2fa}. Se serve_2fa e' vero, si prosegue con `cloud_rclone_2fa`."""
        return self._cc_collega_comune(args, False)

    def cloud_rclone_ricollega(self, args):
        """Rifa il collegamento scaduto (iCloud: trust token di 30 giorni; `rclone reconnect` e' interattivo, quindi si ricrea il
        remoto). args: nome, utente, password, conferma:true."""
        return self._cc_collega_comune(args, True)

    def cloud_rclone_2fa(self, args):
        """Secondo passo di iCloud: args nome ('icloud'), codice (6 cifre), conferma:true. Il codice vale una volta sola."""
        args = args if isinstance(args, dict) else {}
        try:
            no = self._cc_conferma(args)
            if no:
                return no
            nome = str(args.get('nome') or '').strip()
            if nome != ID_ICLOUD:
                return self._cc_err(self._cc_msg_err('2fa_mega') if nome_remoto_valido('mega', nome) else 'Nome non valido.')
            codice = str(args.get('codice') or '').strip()
            if not RE_CODICE_2FA.match(codice):
                return self._cc_err('Il codice sono 6 cifre.')
            pend = getattr(self, '_cc_2fa', None)
            voce = pend.get(nome) if isinstance(pend, dict) else None
            if not voce or voce.get('scade', 0) <= self._cc_t():
                return self._cc_err('Collegamento scaduto: ricomincia.')
            if not self._cc_tentativo(nome):
                return self._cc_err('Troppi tentativi: aspetta una decina di minuti prima di riprovare.')
            with _LOCK:
                pend.pop(nome, None)         # uno stato, un tentativo
            a0 = ['config', 'update', nome, '--non-interactive', '--continue', '--state=' + voce['stato']]
            try:
                ancora = self._cc_macchina(nome, 'iclouddrive', a0, {'RCLONE_RESULT': codice})
            except CloudErrore as e:
                self._cc_pulisci(nome)
                return self._cc_err(self._cc_msg_err(str(e)))
            except PermissionError:
                return self._cc_err(MSG_ERRORE_GENERICO)
            if ancora:
                self._cc_pulisci(nome)
                return self._cc_err(self._cc_msg_err('codice_errato'))
            return self._cc_finalizza(nome, 'iclouddrive')
        except Exception as e:
            return self._cc_err(MSG_ERRORE_GENERICO if not isinstance(e, CloudErrore) else self._cc_msg_err(str(e)))
        finally:
            azzera_sensibili(args)

    def cloud_rclone_rimuovi(self, args):
        """Toglie SOLO il remoto di Lio dal rclone.conf (mega*, icloud). Non tocca nessun file sul cloud. args: nome, conferma:true."""
        args = args or {}
        no = self._cc_conferma(args)
        if no:
            return no
        nome = str(args.get('nome') or '').strip()
        if not (nome_remoto_valido('mega', nome) or nome == ID_ICLOUD):
            return self._cc_err('Nome non valido.')
        self._cc_invalida()
        if self._cc_mega_id(nome) is None:
            return self._cc_err('Non e\' collegato.')
        try:
            self._cc_rclone_config(['config', 'delete', nome], T_CFG_BREVE)
        except CloudErrore as e:
            return self._cc_err(self._cc_msg_err(str(e)))
        self._cc_invalida()
        pend = getattr(self, '_cc_2fa', None)
        if isinstance(pend, dict):
            pend.pop(nome, None)
        try:
            self.registra('cloud_rclone', 'Scollegato %s' % nome_provider(nome))
        except Exception:
            pass
        return self._cc_ok({'nome': nome, 'rimosso': True})

    # ----- spazio
    def _cc_proposte(self):
        return Proposte(lambda k: self.db.kv_get(k), lambda k, v: self.db.kv_set(k, v), self._cc_ora)

    def _cc_crea(self, nome, tipo_gruppo, titolo, motivo, nota):
        return self._cc_proposte().crea('cloud', 'cloud_spazio', titolo, motivo, nome, 'probabile' if tipo_gruppo == 'dup_prob' else 'certo',
                                        {'comando': '', 'args': {'nota': nota}}, scade_ore=168)

    # ----- dettagli dei candidati e proposte di cestino
    def _cc_nome_cartella(self, p, f, cache):
        if p != 'google':
            return f.get('cartella') or '/'
        g = f.get('genitore') or ''
        if not g:
            return '/'
        if g not in cache:
            try:
                cache[g] = str(self._cc_get('google', 'https://www.googleapis.com/drive/v3/files/%s?fields=name' % urllib.parse.quote(g, safe='')).get('name') or '?')
            except CloudErrore:
                cache[g] = '?'
        return cache[g]

    def _cc_dettaglia(self, p, cand):
        cache, out = {}, []
        for c in cand:
            f, k = c['file'], c['tieni']
            voce = {'tipo': c['tipo'], 'certezza': c['certezza'], 'id': f['id'], 'nome': f['nome'], 'dimensione': f['dimensione'],
                    'cartella': self._cc_nome_cartella(p, f, cache), 'modificato': f.get('modificato') or '', 'tieni': None}
            if k:
                voce['tieni'] = {'id': k['id'], 'nome': k['nome'], 'dimensione': k['dimensione'], 'cartella': self._cc_nome_cartella(p, k, cache)}
            out.append(voce)
        return out

    def _cc_proposte_cestino(self, p, nome, voci):
        """Una proposta per file (azione `cloud_cestina` con id esplicito): parte solo se l'utente la approva nel Centro."""
        n = 0
        for v in voci[:2 * MAX_PROPOSTE_FILE]:
            k = v['tieni']
            if v['tipo'] == 'doppione':
                titolo = '%s: cestina la copia \u00ab%s\u00bb (%s)' % (nome, v['nome'], gb(v['dimensione']))
                motivo = 'Tieni \u00ab%s\u00bb in %s; cestina \u00ab%s\u00bb in %s (%s). Resta nel cestino di %s, recuperabile.' % (
                    k['nome'], k['cartella'], v['nome'], v['cartella'], gb(v['dimensione']), nome)
                nota = 'Tieni %s (%s); cestina questa in %s' % (k['nome'], k['cartella'], v['cartella'])
                args = {'provider': p, 'id': v['id'], 'tieni': k['id'], 'nota': nota}
            else:
                titolo = '%s: cestina \u00ab%s\u00bb, non aperto da anni (%s)' % (nome, v['nome'], gb(v['dimensione']))
                motivo = '\u00ab%s\u00bb in %s, %s, non usato da oltre due anni. Va nel cestino di %s, recuperabile.' % (v['nome'], v['cartella'], gb(v['dimensione']), nome)
                args = {'provider': p, 'id': v['id'], 'nota': 'Cestina %s in %s' % (v['nome'], v['cartella'])}
            self._cc_proposte().crea('cloud', 'cloud_cestina', titolo, motivo, nome, v['certezza'],
                                     {'comando': 'cloud_cestina', 'args': args}, scade_ore=168)
            n += 1
        return n

    def _cc_analisi_mega(self, risultati, quote, ora, crea, rid='mega'):
        """Analisi di MEGA: SOLO lettura e SOLO consigli di testo. Nessun cestino/cancellazione/spostamento su MEGA. Ritorna le proposte create."""
        if self._cc_mega_id(rid) is None:
            return 0
        nome = nome_provider(rid)
        q = self._cc_mega_quota(forza=True, rid=rid) or {'usato': 0, 'totale': None, 'cestino': 0}
        try:
            files, parziale = self._cc_mega_file(rid)
        except CloudErrore as e:
            risultati.append({'provider': rid, 'nome': nome, 'errore': 'Non riesco a leggere %s adesso (%s).' % (nome, str(e)[:40])})
            return 0
        except Exception:
            risultati.append({'provider': rid, 'nome': nome, 'errore': 'Non riesco a leggere %s adesso.' % nome})
            return 0
        if q.get('totale') or q.get('usato'):
            quote[rid] = q
        a = analizza_file(files, q, ora, parziale)
        cand = scegli_cestino(files, ora)
        sugg = []
        for c in cand:
            f, k = c['file'], c['tieni']
            if c['tipo'] == 'doppione':
                sugg.append('Doppione: \u00ab%s\u00bb (%s) in %s; l\'altra copia sta in %s.' % (f['nome'], gb(f['dimensione']), f['cartella'], k['cartella']))
            else:
                sugg.append('Non aperto da anni: \u00ab%s\u00bb (%s) in %s.' % (f['nome'], gb(f['dimensione']), f['cartella']))
        a['cestinabili'] = []    # su MEGA nessuna azione: solo `suggerimenti` di testo
        a['suggerimenti'] = sugg
        a['solo_testo'] = True
        a['nota_vecchi'] = '%s non dice quando apri un file: uso la data di ultima modifica.' % nome
        if parziale:
            a['nota_parziale'] = '%s e\' lento: ho letto solo una parte dei file (al massimo %d voci / %d secondi).' % (nome, MAX_MEGA, T_MEGA_ELENCO)
        a.update(provider=rid, nome=nome, quota=dict(q, libero=(max(0, q['totale'] - q['usato']) if q.get('totale') else None)))
        risultati.append(a)
        if not crea:
            return 0
        n = 0
        if a['duplicati_spreco'] >= MIN_VECCHIO:
            self._cc_crea(nome, 'dup_prob', '%s: %d gruppi di file doppi (%s)' % (nome, a['duplicati_n'], gb(a['duplicati_spreco'])),
                          'Stessi nome e dimensione piu\' volte: tenendone una copia si libera spazio.',
                          'Controlla in %s i doppi (vedi elenco in Lio > Cloud) e cancellane tu una copia: Lio non cancella su %s.' % (nome, nome))
            n += 1
        if a['vecchi']['dimensione'] >= 50 * 1024 * 1024:
            self._cc_crea(nome, 'vecchi', '%s: %d file grandi non toccati da anni (%s)' % (nome, a['vecchi']['n'], gb(a['vecchi']['dimensione'])),
                          'File grandi non modificati da oltre due anni.',
                          'Guardali su %s: se non servono, scaricali o eliminali tu. Lio non cancella nulla su %s.' % (nome, nome))
            n += 1
        return n

    def cloud_spazio_analisi(self, args=None):
        """Quota, file grandi, duplicati, file vecchi e cestino dei cloud collegati. Non cambia niente sui cloud: crea solo proposte di testo."""
        args = args or {}
        if args.get('provider'):
            voluti = [str(args['provider'])]
        else:
            voluti = ['google', 'onedrive'] + list(self._cc_mega_info()[1]) + ([ID_ICLOUD] if self._cc_icloud_presente() else [])
        crea = args.get('proposte', True) is not False
        ora = self._cc_ora()
        risultati, quote, nuove = [], {}, 0
        for p in voluti:
            if p.startswith('mega') or p == ID_ICLOUD:
                if self._cc_mega_id(p):      # solo remoti nella whitelist di rclone
                    nuove += self._cc_analisi_mega(risultati, quote, ora, crea, p)
                continue
            if p not in FILE_TOKEN or not self._cc_collegato(p):
                continue
            nome = NOMI[p]
            try:
                q = self._cc_quota(p)
                self._cc_cache_salva(p, q)
                quote[p] = q
                files, parziale = self._cc_file(p)
            except CloudErrore as e:
                risultati.append({'provider': p, 'nome': nome, 'errore': 'Non riesco a leggere %s adesso (%s).' % (nome, str(e)[:40])})
                continue
            a = analizza_file(files, q, ora, parziale)
            cand = scegli_cestino(files, ora)
            a['cestinabili'] = self._cc_dettaglia(p, cand)
            a.update(provider=p, nome=nome, quota=dict(q, libero=(max(0, q['totale'] - q['usato']) if q.get('totale') else None)))
            if p == 'onedrive':
                a['nota_vecchi'] = 'OneDrive non dice quando apri un file: uso la data di ultima modifica.'
            risultati.append(a)
            if not crea:
                continue
            dove = {'google': 'Google Drive > Cestino', 'onedrive': 'OneDrive > Cestino'}[p]
            if a['cestino'] >= 50 * 1024 * 1024:
                self._cc_crea(nome, 'cestino', '%s: cestino da %s' % (nome, gb(a['cestino'])),
                              'Il cestino occupa spazio finche\' non lo svuoti.',
                              'Apri %s, controlla cosa c\'e\' e svuotalo tu se va bene. Lio non svuota mai il cestino.' % dove)
                nuove += 1
            if a['duplicati_spreco'] >= MIN_VECCHIO:
                certi = sum(1 for d in a['duplicati'] if d['certezza'] == 'certo')
                self._cc_crea(nome, 'dup_certo' if certi else 'dup_prob', '%s: %d gruppi di file doppi (%s)' % (nome, a['duplicati_n'], gb(a['duplicati_spreco'])),
                              'Stessi file piu\' volte: tenendone una copia si libera spazio.',
                              'Rivedi l\'elenco dei doppi in Lio > Cloud e tieni una sola copia: le proposte di cestinare i doppi si approvano una per una.')
                nuove += 1
            nuove += self._cc_proposte_cestino(p, nome, a['cestinabili'])
            if a['vecchi']['dimensione'] >= 50 * 1024 * 1024:
                self._cc_crea(nome, 'vecchi', '%s: %d file grandi non aperti da anni (%s)' % (nome, a['vecchi']['n'], gb(a['vecchi']['dimensione'])),
                              'File grandi che non usi da oltre due anni.',
                              'Guardali in Lio > Cloud: se non servono, spostali su un disco tuo o cestinali (restano nel cestino del provider).')
                nuove += 1
        confronto = confronta(quote)
        if crea and quote:
            for c in confronto['consigli']:
                if 'pieno' in c:
                    self._cc_crea('Confronto cloud', 'consiglio', c[:120], 'Un cloud e\' quasi pieno.', c[:120])
                    nuove += 1
        totale = sum(r.get('risparmio_potenziale', 0) for r in risultati)
        return self._cc_ok({'analizzato_il': ora.isoformat(), 'provider': risultati, 'confronto': confronto,
                            'riepilogo': riepilogo(quote),
                            'risparmio_potenziale': totale, 'proposte_nuove': nuove if crea else 0,
                            'avviso': 'Lio non cancella in modo definitivo e non svuota il cestino: cio\' che cestini si recupera dal cestino del provider. Il risparmio e\' una stima da rivedere.'})


    # ================================================================ scritture (tutte con conferma vincolante, mai permanenti)
    def _cc_prepara(self, args):
        """(provider, errore). Ordine fisso: conferma, cloud noto e collegato, permessi di scrittura. Nessuna rete prima di questi controlli."""
        args = args or {}
        if str(args.get('provider') or '').lower().startswith('mega') or str(args.get('provider') or '').lower() == ID_ICLOUD:
            return None, self._cc_err(MSG_MEGA)
        no = self._cc_conferma(args)
        if no:
            return None, no
        p = str(args.get('provider') or '')
        if p not in FILE_TOKEN:
            return None, self._cc_err('Cloud sconosciuto.')
        if not self._cc_collegato(p):
            return None, self._cc_err('%s non e\' collegato.' % NOMI[p])
        if permessi(p, self._cc_token(p).get('scope')) != 'lettura_scrittura':
            return None, self._cc_err('Servono i permessi di scrittura: %s e\' da ricollegare con permessi di scrittura.' % NOMI[p])
        return p, None

    def _cc_w(self, p, metodo, url, json_body=None, data=None, headers=None):
        """Unica porta delle richieste che modificano un cloud: filtro `scrittura_permessa`, token mai restituito."""
        if not scrittura_permessa(metodo, url):
            raise CloudErrore('operazione non consentita')
        h = {'Authorization': 'Bearer ' + self._cc_access(p), 'Accept': 'application/json'}
        h.update(headers or {})
        st, r = self._cc_chiedi(metodo, url, headers=h, json_body=json_body, data=data)
        if st not in (200, 201, 204):
            raise CloudErrore(self._cc_codice(r, st))
        return r

    @staticmethod
    def _cc_q(v):
        return urllib.parse.quote(str(v), safe='')

    def _cc_id_o_root(self, v):
        v = str(v or '').strip() or 'root'
        return v if (v == 'root' or id_valido(v)) else None

    def _cc_voce(self, p, r):
        """Solo id e nome: niente token, niente link, niente altro."""
        return {'id': str(r.get('id') or ''), 'nome': str(r.get('name') or '')}

    def cloud_cartella_crea(self, args):
        p, no = self._cc_prepara(args)
        if no:
            return no
        nome = nome_valido(args.get('nome'))
        gen = self._cc_id_o_root(args.get('genitore'))
        if not nome or gen is None:
            return self._cc_err('Nome o cartella di destinazione non validi.')
        try:
            if p == 'google':
                corpo = {'name': nome, 'mimeType': 'application/vnd.google-apps.folder', 'parents': [gen]}
                r = self._cc_w(p, 'POST', 'https://www.googleapis.com/drive/v3/files?fields=id,name', json_body=corpo)
            else:
                r = self._cc_w(p, 'POST', 'https://graph.microsoft.com/v1.0/me/drive/items/%s/children' % self._cc_q(gen),
                               json_body={'name': nome, 'folder': {}, '@microsoft.graph.conflictBehavior': 'rename'})
        except CloudErrore as e:
            return self._cc_err('Non riesco a creare la cartella (%s).' % str(e)[:40])
        return self._cc_ok(dict(self._cc_voce(p, r), provider=p, creata=True, annullabile=(p == 'google')))

    def cloud_rinomina(self, args):
        p, no = self._cc_prepara(args)
        if no:
            return no
        i = str(args.get('id') or '')
        nome = nome_valido(args.get('nome'))
        if not id_valido(i) or not nome:
            return self._cc_err('Elemento o nome non validi.')
        try:
            vecchio = self._cc_nome_di(p, i)
            if p == 'google':
                r = self._cc_w(p, 'PATCH', 'https://www.googleapis.com/drive/v3/files/%s?fields=id,name' % self._cc_q(i), json_body={'name': nome})
            else:
                r = self._cc_w(p, 'PATCH', 'https://graph.microsoft.com/v1.0/me/drive/items/%s' % self._cc_q(i), json_body={'name': nome})
        except CloudErrore as e:
            return self._cc_err('Non riesco a rinominare (%s).' % str(e)[:40])
        return self._cc_ok(dict(self._cc_voce(p, r), provider=p, rinominato=True, nome_precedente=vecchio, annullabile=True))

    def _cc_nome_di(self, p, i):
        """Nome e genitore attuali (per l'annulla e per sapere da dove si sposta). Sola lettura."""
        if p == 'google':
            r = self._cc_get('google', 'https://www.googleapis.com/drive/v3/files/%s?fields=id,name,parents,trashed' % self._cc_q(i))
            self._cc_ultimo_genitori = [str(x) for x in (r.get('parents') or [])]
        else:
            r = self._cc_get('onedrive', 'https://graph.microsoft.com/v1.0/me/drive/items/%s?$select=id,name,parentReference' % self._cc_q(i))
            self._cc_ultimo_genitori = [str((r.get('parentReference') or {}).get('id') or '')]
        return str(r.get('name') or '')

    def cloud_sposta(self, args):
        p, no = self._cc_prepara(args)
        if no:
            return no
        i = str(args.get('id') or '')
        dest = self._cc_id_o_root(args.get('destinazione'))
        if not id_valido(i) or dest is None:
            return self._cc_err('Elemento o destinazione non validi.')
        if i == dest:
            return self._cc_err('Non si puo\' spostare una cartella dentro se stessa.')
        try:
            nome = self._cc_nome_di(p, i)
            prima = [g for g in self._cc_ultimo_genitori if g]
            if p == 'google':
                url = 'https://www.googleapis.com/drive/v3/files/%s?fields=id,name&addParents=%s' % (self._cc_q(i), self._cc_q(dest))
                if prima:
                    url += '&removeParents=' + self._cc_q(','.join(prima))
                r = self._cc_w(p, 'PATCH', url, json_body={})
            else:
                r = self._cc_w(p, 'PATCH', 'https://graph.microsoft.com/v1.0/me/drive/items/%s' % self._cc_q(i),
                               json_body={'parentReference': {'id': dest}})
        except CloudErrore as e:
            return self._cc_err('Non riesco a spostare (%s).' % str(e)[:40])
        return self._cc_ok(dict(self._cc_voce(p, r), provider=p, spostato=True, cartella_precedente=(prima[0] if prima else ''), annullabile=True))

    def _cc_cestina_uno(self, p, i):
        if p == 'google':
            self._cc_w(p, 'PATCH', 'https://www.googleapis.com/drive/v3/files/%s?fields=id,trashed' % self._cc_q(i), json_body={'trashed': True})
        else:   # Graph: DELETE su un elemento = cestino di OneDrive (mai permanentDelete; filtrato da scrittura_permessa)
            self._cc_w(p, 'DELETE', 'https://graph.microsoft.com/v1.0/me/drive/items/%s' % self._cc_q(i))

    def cloud_cestina(self, args):
        """Sposta nel CESTINO del provider (recuperabile). Mai eliminazione definitiva. `tieni` = id della copia che resta (doppioni)."""
        p, no = self._cc_prepara(args)
        if no:
            return no
        args = args or {}
        ids = args.get('ids') if args.get('ids') else args.get('id')
        if isinstance(ids, str):
            ids = [x for x in ids.split(',') if x.strip()]
        ids = [str(x).strip() for x in (ids if isinstance(ids, (list, tuple)) else [])]
        if not ids or len(ids) > MAX_FILE_COMANDO or len(set(ids)) != len(ids) or not all(id_valido(x) and x != 'root' for x in ids):
            return self._cc_err('Indica da 1 a %d elementi validi da cestinare.' % MAX_FILE_COMANDO)
        tieni = str(args.get('tieni') or '')
        try:
            if tieni:
                if not id_valido(tieni) or tieni in ids:
                    return self._cc_err('La copia da tenere non e\' valida.')
                if p == 'google':
                    k = self._cc_get(p, 'https://www.googleapis.com/drive/v3/files/%s?fields=id,trashed' % self._cc_q(tieni))
                    if k.get('trashed'):
                        return self._cc_err('La copia da tenere e\' gia\' nel cestino: non cestino niente.')
                else:
                    self._cc_get(p, 'https://graph.microsoft.com/v1.0/me/drive/items/%s?$select=id' % self._cc_q(tieni))
        except CloudErrore as e:
            return self._cc_err('Non trovo la copia da tenere (%s): non cestino niente.' % str(e)[:40])
        fatti, falliti = [], []
        for i in ids:
            try:
                self._cc_cestina_uno(p, i)
                fatti.append(i)
            except CloudErrore as e:
                falliti.append({'id': i, 'errore': str(e)[:40]})
        if not fatti:
            return self._cc_err('Non riesco a cestinare (%s).' % falliti[0]['errore'])
        return self._cc_ok({'provider': p, 'cestinati': fatti, 'falliti': falliti, 'permanente': False,
                            'annullabile': p == 'google',
                            'nota': 'Nel cestino di %s: si recupera da li\'.' % NOMI[p] + ('' if p == 'google' else ' Per annullare apri OneDrive > Cestino.')})

    def cloud_ripristina(self, args):
        """Annulla un cestino: toglie dal cestino di Google Drive. OneDrive personale non lo permette via API."""
        p, no = self._cc_prepara(args)
        if no:
            return no
        i = str(args.get('id') or '')
        if not id_valido(i) or i == 'root':
            return self._cc_err('Elemento non valido.')
        if p != 'google':
            return self._cc_err('Per OneDrive il ripristino si fa dal cestino di OneDrive (l\'API non lo permette).')
        try:
            self._cc_w(p, 'PATCH', 'https://www.googleapis.com/drive/v3/files/%s?fields=id,trashed' % self._cc_q(i), json_body={'trashed': False})
        except CloudErrore as e:
            return self._cc_err('Non riesco a ripristinare (%s).' % str(e)[:40])
        return self._cc_ok({'provider': p, 'id': i, 'ripristinato': True})

    # ----- carica un file locale
    def _cc_cartelle_carica(self):
        v = self._cc_args().get('cloud_carica_cartelle')
        if isinstance(v, str):
            v = [x.strip() for x in v.split(',') if x.strip()]
        if not isinstance(v, (list, tuple)) or not v:
            v = [os.path.join(self._cc_dir(), 'cloud_upload')] if self._cc_dir() else []
        return [os.path.realpath(str(x)) for x in v]

    def cloud_carica(self, args):
        """Carica UN file da una cartella locale consentita (apps.yaml `cloud_carica_cartelle`, di base <dati>/cloud_upload).
        Massimo 4 MB, solo estensioni ammesse; non sovrascrive mai (se il nome esiste, il provider rinomina)."""
        p, no = self._cc_prepara(args)
        if no:
            return no
        gen = self._cc_id_o_root(args.get('genitore'))
        if gen is None:
            return self._cc_err('Cartella di destinazione non valida.')
        radici = self._cc_cartelle_carica()
        if not radici:
            return self._cc_err('Nessuna cartella locale consentita per il caricamento.')
        grezzo = str(args.get('percorso') or '')
        if not grezzo or '\x00' in grezzo:
            return self._cc_err('Indica il file da caricare.')
        cand = grezzo if os.path.isabs(grezzo) else os.path.join(radici[0], grezzo)
        reale = os.path.realpath(cand)
        if not any(reale == r or reale.startswith(r.rstrip(os.sep) + os.sep) for r in radici):
            return self._cc_err('Questo percorso non e\' tra le cartelle consentite.')
        nome = os.path.basename(reale)
        ext = nome.rsplit('.', 1)[-1].lower() if '.' in nome else ''
        if not os.path.isfile(reale) or nome.startswith('.') or 'token' in nome.lower() or not nome_valido(nome):
            return self._cc_err('File non ammesso.')
        if ext not in EST_CARICA:
            return self._cc_err('Tipo di file non ammesso (ammessi: %s).' % ', '.join(EST_CARICA))
        try:
            if os.path.getsize(reale) > MAX_CARICA:
                return self._cc_err('File troppo grande: massimo %s.' % gb(MAX_CARICA))
            with open(reale, 'rb') as f:
                dati = f.read(MAX_CARICA + 1)
        except OSError:
            return self._cc_err('Non riesco a leggere il file.')
        if len(dati) > MAX_CARICA:
            return self._cc_err('File troppo grande: massimo %s.' % gb(MAX_CARICA))
        mime = MIME_CARICA.get(ext, 'application/octet-stream')
        try:
            if p == 'google':
                conf = secrets.token_hex(12)
                meta = json.dumps({'name': nome, 'parents': [gen]}).encode()
                corpo = (b'--' + conf.encode() + b'\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n' + meta +
                         b'\r\n--' + conf.encode() + b'\r\nContent-Type: ' + mime.encode() + b'\r\n\r\n' + dati + b'\r\n--' + conf.encode() + b'--')
                r = self._cc_w(p, 'POST', 'https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,name', data=corpo,
                               headers={'Content-Type': 'multipart/related; boundary=' + conf})
            else:
                url = ('https://graph.microsoft.com/v1.0/me/drive/items/%s:/%s:/content?@microsoft.graph.conflictBehavior=rename'
                       % (self._cc_q(gen), self._cc_q(nome)))
                r = self._cc_w(p, 'PUT', url, data=dati, headers={'Content-Type': mime})
        except CloudErrore as e:
            return self._cc_err('Non riesco a caricare (%s).' % str(e)[:40])
        return self._cc_ok(dict(self._cc_voce(p, r), provider=p, caricato=True, dimensione=len(dati), annullabile=(p == 'google')))

    # ----- sfoglia (sola lettura)
    def _cc_sfoglia_mega(self, p, cartella):
        rid = self._cc_mega_id(p)
        if rid is None:
            return self._cc_err('Cloud non collegato.')
        perc = percorso_mega_valido(cartella)
        if perc is None:
            return self._cc_err('Cartella non valida.')
        try:
            out, scaduto = self._cc_rclone_mega(['lsjson', '--max-depth', '1', '--no-mimetype', '--', '%s:%s' % (rid, perc)], T_MEGA_QUOTA)
            if scaduto:
                return self._cc_err('Il cloud e\' lento: riprova tra poco.')
            v = json.loads(out or '[]')
        except CloudErrore as e:
            return self._cc_err('Non riesco a leggere la cartella (%s).' % str(e)[:40])
        except ValueError:
            return self._cc_err('Risposta del cloud non valida.')
        voci = []
        for f in v if isinstance(v, list) else []:
            if not isinstance(f, dict):
                continue
            nome = str(f.get('Name') or '')
            if not nome or '/' in nome:
                continue
            isdir = bool(f.get('IsDir'))
            voci.append({'id': (perc + '/' + nome) if perc else nome, 'nome': nome, 'cartella': isdir,
                         'dimensione': 0 if isdir else max(0, _int(f.get('Size'))), 'modificato': str(f.get('ModTime') or '')})
        voci.sort(key=lambda x: (not x['cartella'], x['nome'].lower()))
        return self._cc_ok({'provider': rid, 'cartella': perc or 'root', 'voci': voci[:MAX_SFOGLIA], 'scrittura': False,
                            'parziale': len(voci) > MAX_SFOGLIA})

    def cloud_sfoglia(self, args=None):
        args = args or {}
        p = str(args.get('provider') or '')
        if p.lower().startswith('mega') or p == ID_ICLOUD:
            return self._cc_sfoglia_mega(p, args.get('cartella'))
        if p not in FILE_TOKEN or not self._cc_collegato(p):
            return self._cc_err('Cloud non collegato.')
        cart = self._cc_id_o_root(args.get('cartella'))
        if cart is None:
            return self._cc_err('Cartella non valida.')
        try:
            if p == 'google':
                q = {'q': "'%s' in parents and trashed=false" % cart, 'pageSize': MAX_SFOGLIA, 'orderBy': 'folder,name',
                     'fields': 'files(id,name,mimeType,size,modifiedTime)'}
                r = self._cc_get(p, 'https://www.googleapis.com/drive/v3/files?' + urllib.parse.urlencode(q))
                voci = [{'id': str(f.get('id')), 'nome': str(f.get('name') or ''), 'cartella': str(f.get('mimeType', '')).endswith('.folder'),
                         'dimensione': _int(f.get('size')), 'modificato': f.get('modifiedTime') or ''} for f in r.get('files') or []]
            else:
                r = self._cc_get(p, 'https://graph.microsoft.com/v1.0/me/drive/items/%s/children?$top=%d&$select=id,name,size,folder,lastModifiedDateTime'
                                 % (self._cc_q(cart), MAX_SFOGLIA))
                voci = [{'id': str(f.get('id')), 'nome': str(f.get('name') or ''), 'cartella': 'folder' in f,
                         'dimensione': _int(f.get('size')), 'modificato': f.get('lastModifiedDateTime') or ''} for f in r.get('value') or []]
        except CloudErrore as e:
            return self._cc_err('Non riesco a leggere la cartella (%s).' % str(e)[:40])
        voci.sort(key=lambda v: (not v['cartella'], v['nome'].lower()))
        return self._cc_ok({'provider': p, 'cartella': cart, 'voci': voci[:MAX_SFOGLIA],
                            'scrittura': permessi(p, self._cc_token(p).get('scope')) == 'lettura_scrittura'})


def modulo_cloud_collega(app):
    return Modulo('cloud_collega', descrizione='Collega Google Drive, OneDrive, MEGA e iCloud Drive, sfoglia, riordina e guarda come risparmiare spazio', comandi=[
        Comando('cloud_collega_stato', app.cloud_collega_stato, LETTURA, lento=True,
                descrizione='Stato di Google Drive, OneDrive e iCloud (collegato, permessi, da configurare, spazio)'),
        Comando('cloud_collega_config', app.cloud_collega_config, SCRITTURA, conferma=True,
                descrizione='Salva gli ID client (non il segreto) e l\'indirizzo di ritorno'),
        Comando('cloud_collega_avvia', app.cloud_collega_avvia, SCRITTURA, lento=True, conferma=True,
                descrizione='Prepara l\'indirizzo del popup di autorizzazione (lettura e scrittura)'),
        Comando('cloud_collega_completa', app.cloud_collega_completa, SCRITTURA, lento=True, conferma=True,
                descrizione='Chiude il collegamento col codice ricevuto; i token restano nel Raspberry'),
        Comando('cloud_scollega', app.cloud_scollega, SCRITTURA, lento=True, conferma=True,
                descrizione='Toglie il collegamento a un cloud e cancella i token dal Raspberry'),
        Comando('cloud_rclone_collega', app.cloud_rclone_collega, SCRITTURA, lento=True, conferma=True,
                descrizione='Collega MEGA o iCloud Drive (credenziali solo in questo passaggio, mai registrate)'),
        Comando('cloud_rclone_2fa', app.cloud_rclone_2fa, SCRITTURA, lento=True, conferma=True,
                descrizione='Secondo passo di iCloud: codice a 6 cifre della verifica in due passaggi'),
        Comando('cloud_rclone_ricollega', app.cloud_rclone_ricollega, SCRITTURA, lento=True, conferma=True,
                descrizione='Ricollega MEGA o iCloud Drive quando l\'accesso e\' scaduto'),
        Comando('cloud_rclone_rimuovi', app.cloud_rclone_rimuovi, SCRITTURA, lento=True, conferma=True,
                descrizione='Toglie il collegamento di Lio a MEGA o iCloud Drive (nessun file sul cloud)'),
        Comando('cloud_spazio_analisi', app.cloud_spazio_analisi, LETTURA, lento=True,
                descrizione='Quota, file grandi, duplicati, file vecchi e cestino; crea proposte (anche di cestinare, da approvare)'),
        Comando('cloud_sfoglia', app.cloud_sfoglia, LETTURA, lento=True, descrizione='Elenco di una cartella del cloud (nomi, dimensioni)'),
        Comando('cloud_cartella_crea', app.cloud_cartella_crea, SCRITTURA, lento=True, conferma=True, descrizione='Crea una cartella nel cloud'),
        Comando('cloud_rinomina', app.cloud_rinomina, SCRITTURA, lento=True, conferma=True, descrizione='Rinomina un file o una cartella nel cloud'),
        Comando('cloud_sposta', app.cloud_sposta, SCRITTURA, lento=True, conferma=True, descrizione='Sposta un file o una cartella in un\'altra cartella del cloud'),
        Comando('cloud_cestina', app.cloud_cestina, SCRITTURA, lento=True, conferma=True,
                descrizione='Sposta nel cestino del cloud (recuperabile): mai eliminazione definitiva'),
        Comando('cloud_ripristina', app.cloud_ripristina, SCRITTURA, lento=True, conferma=True, descrizione='Toglie dal cestino di Google Drive (annulla un cestino)'),
        Comando('cloud_carica', app.cloud_carica, SCRITTURA, lento=True, conferma=True,
                descrizione='Carica un file da una cartella locale consentita (max 4 MB, tipi ammessi), senza sovrascrivere'),
    ])
