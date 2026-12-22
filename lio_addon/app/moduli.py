"""Moduli di dominio: il formato comune con cui ogni area di Lio (Casa, Soldi, Posta...) si presenta al resto.

Un modulo dichiara: i comandi che il pannello puo' chiamare, quali sono di sola lettura, quali lenti (thread a parte),
quali scrivono e quali chiedono conferma, e gli strumenti che un orchestratore potra' usare. Il registro e' l'unico posto
che smista: aggiungere un'area significa registrare un modulo, non toccare l'elenco dei comandi.
Il codice dei domini resta dove sta; qui c'e' solo la descrizione e lo smistamento."""
from dataclasses import dataclass, field
from typing import Callable

LETTURA, SCRITTURA = 'lettura', 'scrittura'

# Argomenti che contengono segreti (password, codici 2FA...): non devono MAI finire in log, registro, kv, cronologia, risposte.
# Ovunque gli argomenti di un comando vengano registrati o stampati si passa da `oscura_args`.
ARGOMENTI_SENSIBILI = ('password', 'codice', 'pass', '2fa', 'secret', 'segreto', 'token', 'chiave', 'api_key', 'apikey')
_ESATTI_DA_AZZERARE = frozenset(('password', 'pass', 'codice', 'codice_2fa', '2fa', 'otp', 'chiave', 'api_key', 'apikey'))


def _sensibile(k):
    k = str(k).lower()
    return any(x in k for x in ARGOMENTI_SENSIBILI)


def oscura_args(args):
    """Copia degli argomenti con i valori sensibili sostituiti da '***' (ricorsiva su dict e liste). Mai modifica l'originale."""
    if isinstance(args, dict):
        return {k: ('***' if _sensibile(k) else oscura_args(v)) for k, v in args.items()}
    if isinstance(args, (list, tuple)):
        return [oscura_args(v) for v in args]
    return args


def azzera_sensibili(args):
    """Svuota IN PLACE i segreti noti (password, codici) dal dizionario degli argomenti, appena non servono piu'."""
    if isinstance(args, dict):
        for k in list(args):
            if str(k).lower() in _ESATTI_DA_AZZERARE:
                args[k] = ''
    return args


@dataclass(frozen=True)
class Comando:
    nome: str
    fn: Callable
    tipo: str = LETTURA            # LETTURA non cambia niente; SCRITTURA si
    lento: bool = False            # parla con servizi esterni o con l'IA: mai sul thread comune
    conferma: bool = False         # chiede sempre la conferma di chi usa Lio
    descrizione: str = ''          # una riga, la leggera' anche l'orchestratore
    delega: bool = False           # True: lo smista Assistant.api (con i suoi controlli dopo); False: lo esegue il registro


@dataclass
class Modulo:
    nome: str
    comandi: list = field(default_factory=list)
    descrizione: str = ''

    def __post_init__(self):
        visti = set()
        for c in self.comandi:
            if c.tipo not in (LETTURA, SCRITTURA):
                raise ValueError('tipo non valido: %s' % c.nome)
            if c.nome in visti:
                raise ValueError('comando ripetuto: %s' % c.nome)
            visti.add(c.nome)


class Registro:
    def __init__(self):
        self._moduli = {}
        self._comandi = {}

    def aggiungi(self, modulo):
        if modulo.nome in self._moduli:
            raise ValueError('modulo gia\' registrato: %s' % modulo.nome)
        for c in modulo.comandi:
            if c.nome in self._comandi:
                raise ValueError('comando gia\' di un altro modulo: %s' % c.nome)
        self._moduli[modulo.nome] = modulo
        for c in modulo.comandi:
            self._comandi[c.nome] = (modulo.nome, c)
        return modulo

    def ha(self, nome):
        return nome in self._comandi

    def esegui(self, nome, args):
        return self._comandi[nome][1].fn(args)

    def delega(self, nome):
        return self._comandi[nome][1].delega

    def tipo(self, nome):
        return self._comandi[nome][1].tipo

    def dominio(self, nome):
        return self._comandi[nome][0]

    def lenti(self):
        return frozenset(n for n, (_m, c) in self._comandi.items() if c.lento)

    def letture(self):
        return frozenset(n for n, (_m, c) in self._comandi.items() if c.tipo == LETTURA)

    def moduli(self):
        return sorted(self._moduli)

    def strumenti(self, dominio=None, solo_lettura=False):
        """Comandi descritti per un orchestratore: [{nome, dominio, tipo, conferma, descrizione}]."""
        out = []
        for n, (m, c) in sorted(self._comandi.items()):
            if dominio and m != dominio:
                continue
            if solo_lettura and c.tipo != LETTURA:
                continue
            out.append({'nome': n, 'dominio': m, 'tipo': c.tipo, 'conferma': c.conferma, 'descrizione': c.descrizione})
        return out


def da_classi(nome, descrizione, assistente, classi, leggere=(), lenti=()):
    """Descrive come modulo i comandi `_api_<nome>` gia' scritti in alcune classi (mixin), senza cambiarli.

    Ogni comando e' smistato come prima, con `assistente.api(nome, args)`. Si ricava da solo cio' che il pannello gia' sa:
    sola lettura (elenco `leggere`), lento (elenco `lenti`), e se chiede la conferma (il codice controlla 'conferma')."""
    import inspect
    comandi, visti = [], set()
    for cl in classi:
        for attr, fn in sorted(vars(cl).items()):
            if not attr.startswith('_api_') or not callable(fn):
                continue
            cmd = attr[5:]
            if cmd in visti:
                continue
            visti.add(cmd)
            try:
                src = inspect.getsource(fn)
            except (OSError, TypeError):
                src = ''
            doc = (inspect.getdoc(fn) or '').strip().split('\n')[0][:140]
            comandi.append(Comando(cmd, (lambda a, c=cmd: assistente.api(c, a)),
                                   LETTURA if cmd in leggere else SCRITTURA, cmd in lenti,
                                   cmd in CONFERMA_VINCOLANTE or "args.get('conferma')" in src or 'conferma' in src and 'is not True' in src,
                                   doc, True))
    return Modulo(nome, comandi, descrizione)


# comandi che il motore rifiuta senza args['conferma'] is True (controllo nel corpo): la marcatura e' vincolante, non ricavata
CONFERMA_VINCOLANTE = frozenset({'outlook_ricollega_avvia', 'esporta_crea', 'podcast_crea', 'podcast_altoparlanti', 'accantonamento_salva', 'accantonamento_elimina', 'bolletta_reclamo', 'settings_set', 'push_disattiva',
                                  'archivio_smb_scansiona', 'archivio_smb_imposta', 'archivio_smb_copie',
                                  'agente_elimina', 'agente_config', 'uscita_regola_togli', 'uscita_config', 'agente_provider_collega', 'agente_provider_scollega', 'agente_web_collega',
                                  'memoria_aggiungi', 'memoria_modifica', 'memoria_dimentica', 'memoria_escludi', 'memoria_escludi_togli', 'memoria_proposta_accetta',
                                  'memoria_dimentica_tutto', 'acquisti_togli', 'acquisti_monitor_togli', 'acquisti_config', 'mail_feed_azione', 'mail_feed_viste',
                                  'osserva_togli', 'osserva_config', 'mcp_server_aggiungi', 'mcp_server_togli', 'mcp_server_imposta', 'mcp_strumento_imposta',
                                  'mcp_chiama', 'obiettivo_crea', 'obiettivo_chiudi', 'obiettivo_elimina', 'obiettivi_config', 'obiettivo_rapporto_libreria',
                                  'controllore_imposta', 'contratto_promemoria', 'contratto_pratica', 'contratto_libreria', 'contratto_osservatore', 'contratto_elimina'})

# a quale area appartiene ogni mixin dell'Assistant (cio' che non e' qui sotto va in 'sistema')
DOMINIO_MIXIN = {
    'SoldiMixin': 'soldi', 'SoldiRegoleMixin': 'soldi', 'AccantonamentiMixin': 'soldi', 'BolletteMixin': 'soldi',
    'PostaMixin': 'posta', 'FeedMixin': 'posta', 'RegoleMixin': 'posta', 'BozzeMixin': 'posta', 'OutlookStrutturaMixin': 'posta', 'IngestMixin': 'posta',
    'PraticheMixin': 'pratiche', 'DocumentiMixin': 'pratiche', 'AllegatiMixin': 'pratiche', 'StoricoMixin': 'pratiche',
    'InventarioMixin': 'inventario', 'PromemoriaMixin': 'agenda',
}
DESCRIZIONI = {
    'soldi': 'Wallet, spese, budget, salvadanai, accantonamenti, bollette',
    'posta': 'Mail, mittenti, regole e bozze di risposta',
    'pratiche': 'Pratiche, documenti, allegati e storico',
    'inventario': 'Cosa manca in casa e dove sta cosa',
    'agenda': 'Promemoria e scadenze',
    'sistema': 'Impostazioni, copie di sicurezza, notifiche, stile, voce',
}


def da_assistente(assistente, leggere=(), lenti=()):
    """Un modulo per area, ricavato dai mixin dell'Assistant (ognuno con i suoi `_api_*`). Un comando compare una volta sola."""
    gruppi = {}
    for cl in type(assistente).__mro__:
        if any(a.startswith('_api_') for a in vars(cl)):
            gruppi.setdefault(DOMINIO_MIXIN.get(cl.__name__, 'sistema'), []).append(cl)
    return [da_classi(n, DESCRIZIONI.get(n, n), assistente, cl, leggere, lenti) for n, cl in sorted(gruppi.items())]
