"""Centro permessi di Lio: per ogni collegamento, che cosa Lio puo' fare. Motore puro (nessuna rete, nessun HA).

Livelli (dal piu' stretto): nessuno < lettura < lettura_proposta < scrittura_conferma.
  nessuno            Lio non guarda e non tocca niente di quel collegamento (neanche dal pannello).
  lettura            Lio puo' solo leggere.
  lettura_proposta   Lio legge e puo' PROPORRE azioni: le esegui tu approvandole.
  scrittura_conferma Lio puo' anche scrivere, ma ogni scrittura resta con la conferma di chi usa Lio.
Un unico punto di controllo: `Permessi.controlla(comando, tipo, attore)`; chi non e' autorizzato riceve `NonPermesso`.
Attori: 'lio' (orchestratore, Assistente, proattivita': applica il livello scelto) e 'utente' (tocchi diretti nel
pannello: solo 'nessuno' li ferma, e 'lettura' ferma le scritture). Ogni decisione resta nel registro attivita'.
Predefiniti prudenti: scrivere non e' mai il predefinito. Il registro e' separato per istanza (ogni profilo ha il suo kv).
"""
import json
from datetime import datetime

LIVELLI = ('nessuno', 'lettura', 'lettura_proposta', 'scrittura_conferma')
NOMI_LIVELLO = {'nessuno': 'Nessun accesso', 'lettura': 'Solo lettura', 'lettura_proposta': 'Lettura e proposta',
                'scrittura_conferma': 'Lettura e scrittura con conferma'}
CONNESSIONI = ('posta', 'cloud', 'calendario', 'casa', 'soldi', 'archivio', 'esterne', 'acquisti', 'condivisione', 'mcp')
NOMI_CONN = {'posta': 'Posta e pratiche', 'cloud': 'Cloud (Drive, OneDrive, Mega)', 'calendario': 'Calendario e promemoria',
             'casa': 'Casa', 'soldi': 'Soldi', 'archivio': 'Archivio in rete', 'esterne': 'Internet e AI esterne', 'acquisti': 'Acquisti e ricerche prodotti', 'condivisione': 'Pagine condivise', 'mcp': 'Strumenti esterni (MCP)'}
PREDEFINITI = {'posta': 'lettura_proposta', 'cloud': 'lettura_proposta', 'calendario': 'lettura_proposta', 'casa': 'lettura_proposta',
               'soldi': 'lettura_proposta', 'archivio': 'lettura_proposta', 'esterne': 'lettura', 'acquisti': 'lettura_proposta', 'condivisione': 'lettura_proposta', 'mcp': 'lettura_proposta'}
RICHIESTO = {'lettura': 1, 'proposta': 2, 'scrittura': 3}
KV_LIV, KV_REG = 'permessi_livelli', 'permessi_registro'
MAX_REG = 300

_PREFISSI = (
    ('contratto_', 'archivio'),     # prima di 'contratt' (offerte luce/gas): l'analisi dei contratti legge i documenti dell'utente
    ('mcp', 'mcp'),
    ('acquist', 'acquisti'), ('pagine_', 'condivisione'),
    ('osservatori_', None),         # richiami: ogni fonte controlla il suo collegamento da se' (api_richiami._ric_permesso)
    ('outlook_ricollega', None),    # collega l'account: lo conferma l'utente su microsoft.com, non e' un permesso di Lio
    ('osserva', 'esterne'),
    ('archivio_smb', 'archivio'), ('cloud_', 'cloud'), ('mega_', 'cloud'), ('documento_carica_mega', 'cloud'), ('backup_ora', 'cloud'),
    ('casa_', 'casa'), ('lio_casa', 'casa'), ('casa', 'casa'),
    ('wallet', 'soldi'), ('bollett', 'soldi'), ('accantonament', 'soldi'), ('splitwise', 'soldi'), ('pagament', 'soldi'),
    ('contratt', 'soldi'), ('offert', 'soldi'), ('arera', 'soldi'), ('mercato', 'soldi'),
    ('timer', 'calendario'), ('luoghi', 'calendario'), ('sveglia', 'calendario'),
    ('evento', 'calendario'), ('promemoria', 'calendario'), ('ha_agenda', 'calendario'), ('agenda', 'calendario'),
    ('mail', 'posta'), ('allegat', 'posta'), ('pratic', 'posta'), ('cartelle_outlook', 'posta'), ('sposta', 'posta'),
    ('cestina', 'posta'), ('bozza', 'posta'), ('mittent', 'posta'), ('outlook', 'posta'), ('riassunto', 'posta'),
    ('chiudi', 'posta'), ('non_attinente', 'posta'), ('documento', 'posta'), ('documenti', 'posta'),
)
_LETTURA = ('_stato', '_elenco', '_cerca', '_leggi', '_dettaglio', '_scheda', '_verifica', '_cartelle', '_home', '_vista', '_diagnostica')


class NonPermesso(Exception):
    def __init__(self, messaggio):
        super().__init__(messaggio)
        self.messaggio = messaggio


def connessione_di(comando):
    c = str(comando or '')
    for pre, conn in _PREFISSI:
        if c.startswith(pre):
            return conn
    return None


def tipo_di(comando, registro_tipo=None):
    """'lettura' | 'proposta' | 'scrittura'. Se il registro sa il tipo lo si usa; altrimenti si deduce dal nome (prudente)."""
    c = str(comando or '')
    if 'proponi' in c or c.endswith('_proposta'):
        return 'proposta'
    if registro_tipo == 'lettura':
        return 'lettura'
    if registro_tipo == 'scrittura':
        return 'scrittura'
    if c.endswith(_LETTURA) or c in ('mail', 'pratiche', 'pratica', 'wallet', 'bollette', 'splitwise', 'regole', 'registro', 'memorie', 'contratti', 'decisioni', 'sparite'):
        return 'lettura'
    return 'scrittura'


class Permessi:
    def __init__(self, kv_get, kv_set, adesso=None):
        self._get, self._set = kv_get, kv_set
        self._adesso = adesso or datetime.now
        self._cache_ts = None

    # --- livelli ---
    def livelli(self):
        try:
            d = json.loads(self._get(KV_LIV) or '{}')
        except (ValueError, TypeError):
            d = {}
        out = dict(PREDEFINITI)
        for k, v in (d.items() if isinstance(d, dict) else []):
            if k in CONNESSIONI and v in LIVELLI:
                out[k] = v
        return out

    def livello(self, conn):
        return self.livelli().get(conn, 'nessuno')       # connessione sconosciuta: chiusa

    def imposta(self, conn, livello):
        if conn not in CONNESSIONI or livello not in LIVELLI:
            raise ValueError('permesso non valido')
        d = self.livelli()
        prima = d[conn]
        d[conn] = livello
        self._set(KV_LIV, json.dumps(d, ensure_ascii=False))
        self._scrivi(conn, 'impostazione', 'permesso', 'ok', '%s: %s → %s' % (NOMI_CONN[conn], NOMI_LIVELLO[prima], NOMI_LIVELLO[livello]), 'utente')
        return d

    # --- controllo unico ---
    def consenti(self, conn, tipo, attore):
        liv = self.livello(conn)
        n = LIVELLI.index(liv)
        if attore == 'utente':                 # tocco diretto dell'utente: ferma solo 'nessuno' e le scritture in 'lettura'
            return n >= (1 if tipo == 'lettura' else 2)
        return n >= RICHIESTO.get(tipo, 3)

    def controlla(self, comando, registro_tipo=None, attore='lio'):
        conn = connessione_di(comando)
        if conn is None:
            return None                         # comando non legato a un collegamento (impostazioni, stato di Lio...)
        tipo = tipo_di(comando, registro_tipo)
        if self.consenti(conn, tipo, attore):
            if tipo != 'lettura':
                self._scrivi(conn, comando, tipo, 'ok', '', attore)
            return conn
        self._scrivi(conn, comando, tipo, 'negato', 'livello: ' + NOMI_LIVELLO[self.livello(conn)], attore)
        raise NonPermesso('«%s» è al livello «%s»: non posso farlo. Puoi cambiarlo in Impostazioni › Permessi.' % (NOMI_CONN[conn], NOMI_LIVELLO[self.livello(conn)]))

    def consenti_esterne(self):
        return self.consenti('esterne', 'lettura', 'lio')

    # --- registro attivita' ---
    def _scrivi(self, conn, comando, tipo, esito, nota, attore):
        try:
            lst = json.loads(self._get(KV_REG) or '[]')
        except (ValueError, TypeError):
            lst = []
        lst.append({'quando': self._adesso().isoformat(timespec='seconds'), 'conn': conn, 'comando': str(comando)[:40],
                    'tipo': tipo, 'esito': esito, 'nota': str(nota)[:120], 'attore': attore})
        self._set(KV_REG, json.dumps(lst[-MAX_REG:], ensure_ascii=False))

    def registro(self, conn=None, esito=None, limite=60):
        try:
            lst = json.loads(self._get(KV_REG) or '[]')
        except (ValueError, TypeError):
            lst = []
        lst = [r for r in lst if isinstance(r, dict) and (not conn or r.get('conn') == conn) and (not esito or r.get('esito') == esito)]
        return list(reversed(lst))[:max(1, min(int(limite or 60), 200))]

    def stato(self):
        liv = self.livelli()
        return {'connessioni': [{'id': c, 'nome': NOMI_CONN[c], 'livello': liv[c], 'predefinito': PREDEFINITI[c]} for c in CONNESSIONI],
                'livelli': [{'id': l, 'nome': NOMI_LIVELLO[l]} for l in LIVELLI]}


# ----- browser integrato (browser.py): connessione propria. Predefinito «nessuno»: si accende da Impostazioni › Permessi.
CONNESSIONI = CONNESSIONI + ('browser',)
NOMI_CONN['browser'] = 'Browser integrato'
PREDEFINITI['browser'] = 'nessuno'
_PREFISSI = (('browser', 'browser'), ('naviga', 'browser')) + _PREFISSI

# ----- connettori API (connettori_api.py): connessione propria. Predefinito «nessuno»: si accende da Impostazioni › Permessi.
# Livelli: nessuno / lettura (chiamate di sola lettura) / scrittura_conferma (anche le scritture dichiarate, sempre con conferma).
CONNESSIONI = CONNESSIONI + ('connettori',)
NOMI_CONN['connettori'] = 'Connettori API'
PREDEFINITI['connettori'] = 'nessuno'
_PREFISSI = (('connettor', 'connettori'),) + _PREFISSI
_tipo_di_base = tipo_di


def tipo_di(comando, registro_tipo=None):      # noqa: F811  «collegati a...»: cercare la documentazione e' una lettura
    if str(comando or '') == 'connettore_proponi':
        return 'lettura'
    return _tipo_di_base(comando, registro_tipo)
