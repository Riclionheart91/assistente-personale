"""Fase 2 delle persone: l'ISTANZA personale (Lio della partner) con dati propri.

Come e' fatto: una seconda app AppDaemon con la stessa classe `MailAssistant` ma `istanza: membro`, cartella dati propria
(/config/lio_utenti/<profilo>/: database, token Outlook/Google/Drive, push, kv), calendario proprio, notifiche proprie. Non condivide
con l'istanza di Riccardo nessun file, tabella o token. Condivide soltanto la CASA (stato dei dispositivi, letto da Home Assistant)
e il calendario `calendar.home` (se indicato).

Unico ingresso: il codice personale arriva all'istanza di Riccardo (server 127.0.0.1 `/lio`), che lo controlla e:
- esegue da se' i comandi della Casa (con i limiti della fase 1);
- inoltra gli altri comandi (posta, soldi, agenda, documenti, cloud...) all'istanza personale su 127.0.0.1:`istanza_porta`
  (percorso interno `/istanza`, intestazione con il segreto condiviso `istanza_segreto`, mai da browser, mai da fuori);
- riceve dall'istanza personale le richieste di notifica (`/interno`) e le spedisce ai telefoni di LEI (iscrizioni push in suo possesso).
Qui dentro niente rete, niente file e niente AppDaemon: solo regole (si provano senza Home Assistant)."""
import hmac
import json
import re
import urllib.error
import urllib.request

CARTELLA_BASE = '/config/lio_utenti/'
CARTELLA_RICCARDO = '/config/mail_assistant'
SEGRETO_MIN = 32
CATEGORIA_PERSONALE = 'personale'

# Comandi che l'istanza personale NON esegue mai (Casa, regole di casa, voce della casa, archivio condiviso, persone, diagnostica di Riccardo)
_VIETATI = re.compile(r'^(persone_|casa_|lio_casa|automazioni_|regole_ha|regola_ha|voce_casa|archivio_smb|notifiche_ha|notifica_ingresso|'
                      r'robot_avvia|controlli_config|diag_|metriche|chat_registro|backup|ia_imposta|ha_chat|servizio_stato)')
# Servizi di Home Assistant consentiti all'istanza personale (tutto il resto e' negato: niente luci, serrature, notifiche di Riccardo...)
_SERVIZI_LETTURA = ('calendar/get_events', 'conversation/process')
_SERVIZI_CAL_SCRITTURA = ('calendar/create_event',)
_SERVIZI_TODO = ('todo/get_items', 'todo/add_item', 'todo/remove_item', 'todo/update_item')


def e_membro(args):
    return str((args or {}).get('istanza') or '') == 'membro'


def calendari_consentiti(args):
    """(scrivibili, leggibili): il suo calendario e il condiviso `calendar.home` (se indicato); mai altri."""
    a = args or {}
    suo = str(a.get('calendar_entity') or '').strip()
    cond = str(a.get('calendario_condiviso') or '').strip()
    scrivibili = [x for x in (suo, cond) if x]
    leggibili = scrivibili + [str(x) for x in (a.get('other_calendars') or []) if x and str(x) not in scrivibili]
    return scrivibili, leggibili


def valida_config(args):
    """Errori di configurazione dell'istanza personale (lista vuota = ok). Se ce n'e' anche uno, l'istanza non parte."""
    a = args or {}
    err = []
    prof = str(a.get('profilo_id') or '')
    if not re.match(r'^[a-z0-9_]{2,30}$', prof) or prof == 'principale':
        err.append('profilo_id: serve un nome proprio (lettere minuscole, numeri, _), diverso da «principale»')
    d = str(a.get('data_dir') or '').rstrip('/') + '/'
    if not d.startswith(CARTELLA_BASE) or '..' in d or d.rstrip('/') == CARTELLA_BASE.rstrip('/'):
        err.append('data_dir: deve stare sotto %s<profilo>/ (cartella propria)' % CARTELLA_BASE)
    if d.startswith(CARTELLA_RICCARDO + '/'):
        err.append('data_dir: non puo\' essere la cartella di Riccardo')
    suo = str(a.get('calendar_entity') or '').strip()
    vietati = [str(x) for x in (a.get('calendari_vietati') or ['calendar.personale'])]
    if suo and suo in vietati:
        err.append('calendar_entity: e\' un calendario di Riccardo')
    if suo and suo == str(a.get('calendario_condiviso') or ''):
        err.append('calendar_entity: il calendario personale e il condiviso devono essere diversi')
    cond = str(a.get('calendario_condiviso') or '').strip()
    if cond and cond in vietati:
        err.append('calendario_condiviso: e\' un calendario di Riccardo')
    for k in ('wallet_token', 'splitwise_token', 'gmail_app_password'):
        if a.get(k) and a.get(k) == a.get('_principale_' + k):
            err.append('%s: non usare le credenziali di Riccardo' % k)
    if len(str(a.get('istanza_segreto') or '')) < SEGRETO_MIN:
        err.append('istanza_segreto: almeno %d caratteri (segreto condiviso con l\'istanza di Riccardo)' % SEGRETO_MIN)
    if not a.get('istanza_porta'):
        err.append('istanza_porta: serve la porta interna (127.0.0.1)')
    if not a.get('principale_porta'):
        err.append('principale_porta: serve la porta dell\'istanza di Riccardo (per le notifiche)')
    if a.get('notify_service'):
        err.append('notify_service: l\'istanza personale non manda notifiche tramite Home Assistant')
    return err


def comando_consentito(cmd):
    cmd = str(cmd or '')
    return bool(re.match(r'^[a-z_]{1,40}$', cmd)) and not _VIETATI.match(cmd)


def servizio_vietato(args, servizio, kw):
    """Motivo (testo) se l'istanza personale non puo' chiamare questo servizio di Home Assistant; '' se puo'."""
    s = str(servizio or '')
    kw = kw or {}
    scr, leg = calendari_consentiti(args)
    ent = kw.get('entity_id')
    ents = [str(x) for x in ent] if isinstance(ent, (list, tuple)) else ([str(ent)] if ent else [])
    if s in _SERVIZI_LETTURA:
        if s.startswith('calendar/') and (not ents or any(e not in leg for e in ents)):
            return 'calendario non consentito'
        return ''
    if s in _SERVIZI_CAL_SCRITTURA:
        if len(ents) != 1 or ents[0] not in scr:
            return 'calendario non consentito'
        return ''
    if s in _SERVIZI_TODO:
        mio = str((args or {}).get('todo_entity') or '')
        if not mio or ents != [mio]:
            return 'lista non consentita'
        return ''
    return 'servizio non consentito'


# ------------------------------------------------------------------ ingresso dell'istanza personale (da Riccardo)
def gestisci_istanza(run, segreto, intestazioni, dati):
    """Richiesta inoltrata dall'istanza di Riccardo: {persona, cmd, args}. Ritorna ({ok,data,error}, stato)."""
    def no(stato, msg):
        return {'ok': False, 'data': None, 'error': msg}, stato
    dato = str((intestazioni.get('X-Lio-Istanza') if intestazioni is not None else '') or '')
    if len(str(segreto or '')) < SEGRETO_MIN or not hmac.compare_digest(dato.encode(), str(segreto).encode()):
        return no(401, 'Accesso negato.')
    dati = dati if isinstance(dati, dict) else {}
    cmd = str(dati.get('cmd') or '')
    if not comando_consentito(cmd):
        return no(403, 'Non consentito.')
    args = dati.get('args') if isinstance(dati.get('args'), dict) else {}
    return run(cmd, args), 200


def chiama_istanza(porta, segreto, cmd, args, timeout=70, apri=urllib.request.urlopen):
    """Dall'istanza di Riccardo all'istanza personale. Ritorna ({ok,data,error}, stato). Nessun segreto nei messaggi d'errore."""
    corpo = json.dumps({'cmd': cmd, 'args': args or {}}, ensure_ascii=False).encode()
    rich = urllib.request.Request('http://127.0.0.1:%d/istanza' % int(porta), data=corpo, method='POST',
                                  headers={'Content-Type': 'application/json', 'X-Lio-Istanza': str(segreto)})
    try:
        with apri(rich, timeout=timeout) as r:
            return json.loads(r.read().decode('utf-8')), int(getattr(r, 'status', 200) or 200)
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode('utf-8')), int(e.code)
        except Exception:  # noqa: BLE001
            return {'ok': False, 'data': None, 'error': 'Il tuo Lio personale non risponde.'}, 502
    except Exception:  # noqa: BLE001
        return {'ok': False, 'data': None, 'error': 'Il tuo Lio personale non e\' attivo in questo momento.'}, 503


def spedisci_notifica(porta, segreto, persona_profilo, categoria, titolo, testo, tag, vai, urgente=False, timeout=15,
                      apri=urllib.request.urlopen):
    """Dall'istanza personale all'istanza di Riccardo: chiede di spedire una notifica ai telefoni DI LEI. True se accettata."""
    corpo = json.dumps({'profilo': persona_profilo, 'categoria': categoria, 'titolo': str(titolo)[:120], 'testo': str(testo)[:400],
                        'tag': str(tag or 'lio')[:40], 'vai': str(vai or 'oggi')[:20], 'urgente': bool(urgente)}).encode()
    rich = urllib.request.Request('http://127.0.0.1:%d/interno' % int(porta), data=corpo, method='POST',
                                  headers={'Content-Type': 'application/json', 'X-Lio-Istanza': str(segreto)})
    try:
        with apri(rich, timeout=timeout) as r:
            return bool((json.loads(r.read().decode('utf-8')) or {}).get('ok'))
    except Exception:  # noqa: BLE001
        return False


def gestisci_notifica(persone, segreto, intestazioni, dati, adesso=None, invia=None):
    """Lato Riccardo: riceve la richiesta di notifica dell'istanza personale e la copia ai telefoni della persona con quel profilo.
    Le notifiche sono sempre per la persona 'membro' non revocata, mai per Riccardo."""
    def no(stato, msg):
        return {'ok': False, 'data': None, 'error': msg}, stato
    dato = str((intestazioni.get('X-Lio-Istanza') if intestazioni is not None else '') or '')
    if len(str(segreto or '')) < SEGRETO_MIN or not hmac.compare_digest(dato.encode(), str(segreto).encode()):
        return no(401, 'Accesso negato.')
    dati = dati if isinstance(dati, dict) else {}
    n = persone.notifica_membro(str(dati.get('categoria') or CATEGORIA_PERSONALE), str(dati.get('titolo') or ''), str(dati.get('testo') or ''),
                                tag=str(dati.get('tag') or 'lio'), vai=str(dati.get('vai') or 'oggi'), urgente=bool(dati.get('urgente')),
                                adesso=adesso, invia=invia)
    return {'ok': True, 'data': {'raggiunti': n}, 'error': None}, 200
