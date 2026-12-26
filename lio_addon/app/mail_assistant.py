"""App AppDaemon: assistente personale (Fase 1). Wrapper sottile sul core."""
import hmac
import json
import os
import re
import threading
import time
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ha_adapter  # noqa: E402

hass = ha_adapter.hassapi()   # AppDaemon (come oggi) oppure LioHost (add-on): stessa classe, stesso codice
import assistant_core as core  # noqa: E402
import sources  # noqa: E402
from emoji_eventi import titolo_evento  # noqa: E402
import casa  # noqa: E402
from core_base import FASCE, _senza_accenti, in_quiet_hours, parse_when, segnaposto  # noqa: E402
import inventario  # noqa: E402
import metriche  # noqa: E402
import push  # noqa: E402
from api_casa import CasaMixin, modulo_casa  # noqa: E402
from api_controlli import ControlliMixin, modulo_controlli  # noqa: E402
from api_orchestratore import OrchestratoreMixin, modulo_orchestratore  # noqa: E402
from permessi import NonPermesso as PermNon  # noqa: E402
from api_permessi import PermessiMixin, modulo_permessi  # noqa: E402
from api_controllore import ControlloreMixin, modulo_controllore  # noqa: E402
from api_memoria import MemoriaMixin, modulo_memoria  # noqa: E402
from api_memoria_cresce import MemoriaCresceMixin  # noqa: E402
from api_agente import AgenteMixin, modulo_agente, modulo_uscita, modulo_libreria  # noqa: E402
from api_pagine import PagineMixin, modulo_pagine  # noqa: E402
from api_acquisti import AcquistiMixin, modulo_acquisti  # noqa: E402
from api_connettori import ConnettoriMixin, modulo_connettori, modulo_servizi_api  # noqa: E402
from api_spesa import SpesaMixin, modulo_spesa  # noqa: E402
from api_osservatori import OsservatoriMixin, modulo_osservatori  # noqa: E402
from api_richiami import RichiamiMixin, modulo_richiami  # noqa: E402
from api_routine import RoutineMixin, modulo_routine  # noqa: E402
from api_outlook_login import OutlookLoginMixin, modulo_outlook_login  # noqa: E402
from api_idee import IdeeMixin, modulo_idee  # noqa: E402
from api_personalita import PersonalitaMixin, modulo_personalita  # noqa: E402
from api_esporta import EsportaMixin, modulo_esporta  # noqa: E402
from api_giri import GiriMixin, modulo_giri  # noqa: E402
from api_chiamata import ChiamataMixin, modulo_chiamata  # noqa: E402
from api_mcp import McpMixin, modulo_mcp  # noqa: E402
from api_browser import BrowserMixin, modulo_browser  # noqa: E402
from api_obiettivi import ObiettiviMixin, modulo_obiettivi  # noqa: E402
from api_contratti import ContrattiMixin, modulo_contratti  # noqa: E402
from api_salute import SaluteMixin, modulo_salute  # noqa: E402
from api_anagrafica import AnagraficaMixin, modulo_anagrafica  # noqa: E402
from api_regole_ha import modulo_regole_ha  # noqa: E402
from api_automazioni import modulo_automazioni  # noqa: E402
from api_voce_casa import modulo_voce_casa  # noqa: E402
import voce_casa  # noqa: E402
from api_cloud_collega import CloudCollegaMixin, modulo_cloud_collega  # noqa: E402
from api_notifiche_ha import modulo_notifiche_ha  # noqa: E402
from api_casa_nuovi import modulo_casa_nuovi  # noqa: E402
import api_utenti  # noqa: E402
import istanza  # noqa: E402
import server_persone  # noqa: E402
import scelta_modello  # noqa: E402
import api_chat_strumenti  # noqa: E402
import api_prova_chat  # noqa: E402
from api_prova_chat import ProvaChatMixin  # noqa: E402
from api_capo import CapoMixin, modulo_capo  # noqa: E402
from api_chat import (ChatMixin, CARATTERE_LIO, correggi_refusi, find_dict, scelte_chiarimento, modulo_thread)  # noqa: E402,F401
from moduli import Registro, da_assistente, azzera_sensibili  # noqa: E402
from api_stile import scegli_destinatario  # noqa: E402

# Unico destinatario ammesso per le notifiche (iPhone di Riccardo).
NOTIFY_TARGET = "notify/mobile_app_rics_iphone"


def extract_items(obj):
    """Cerca ricorsivamente la chiave 'items' (forma di todo/get_items variabile)."""
    if isinstance(obj, dict):
        if "items" in obj and isinstance(obj["items"], list):
            return obj["items"]
        for v in obj.values():
            r = extract_items(v)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = extract_items(v)
            if r is not None:
                return r
    return None


def map_action(action):
    """Da id azione della notifica a (tipo, id). Es. 'SEND_12' -> ('send', 12)."""
    if not action or "_" not in str(action):
        return None
    prefix, _, rest = str(action).rpartition("_")
    kinds = {"SEND": "send", "EDIT": "edit", "DISCARD": "discard",
             "EVENT": "event_add", "IGNORE": "event_ignore",
             "MOVE": "move", "KEEP": "keep", "TRASH": "trash", "CLOSE": "close", "LATER": "later"}
    if prefix in kinds and rest.isdigit():
        return kinds[prefix], int(rest)
    return None


COMANDI_LENTI = frozenset({"contratto_analizza", "agente_provider_prova", "agente_web_prova", "archivio_smb_stato", "archivio_smb_elenco", "archivio_smb_leggi", "push_prova", "lio_suggerimenti", "lio_casa_rapido", "casa_comando", "chat", "mail_cestina", "voce_trascrivi", "sposta", "cestina",
                           # parlano con servizi esterni (MEGA, Drive, Outlook, Wallet) o aspettano l'IA: mai sul thread comune
                           "consigli", "cloud_cerca", "cloud_leggi", "mega_cartelle", "mail_allegato", "wallet_cerca", "diag_cpu",
                           "bollette_riallinea",
                           # foto di documenti: scrivono file, leggono il testo (se c'e' un lettore) e parlano con MEGA
                           "documento_foto", "documento_proponi", "documento_crea", "documento_carica_mega"})

class MailAssistant(CapoMixin, ProvaChatMixin, MemoriaCresceMixin, RoutineMixin, ChiamataMixin, GiriMixin, CasaMixin, ControlliMixin, OrchestratoreMixin, BrowserMixin, AgenteMixin, AcquistiMixin, ConnettoriMixin, SpesaMixin, SaluteMixin, ContrattiMixin, ObiettiviMixin, PagineMixin, EsportaMixin, IdeeMixin, PersonalitaMixin, OsservatoriMixin, RichiamiMixin, OutlookLoginMixin, MemoriaMixin, McpMixin, PermessiMixin, ControlloreMixin, AnagraficaMixin, CloudCollegaMixin, ChatMixin, hass.Hass):
    todo_attivo = True  # initialize() lo mette a False se apps.yaml non dice altrimenti
    metriche = None     # initialize() crea metriche.Metriche(); nei test resta None
    SUGG_FRESCO = 30.0     # secondi: una copia dei suggerimenti cosi' giovane si da' senza fare altro
    SUGG_VALIDA = {"casa": 180.0, "oggi": 600.0}   # fino a quando una copia si da' subito (poi si ricalcola aspettando)
    SUGG_VALIDA_STD = 1800.0
    SUGG_RINNOVO = 120.0   # ogni quanto tengo calde le copie mentre l'app viene usata
    SUGG_VISTA = 1200.0    # una schermata aperta negli ultimi 20 minuti si tiene calda, le altre no
    SUGG_RITARDO = 1.5     # dopo una modifica aspetto un attimo: piu' modifiche ravvicinate fanno un giro solo
    _sugg_lock = threading.Lock()

    # i mixin (anagrafica) rispondono col formato comune anche quando girano sull'app e non sull'Assistant
    def _err(self, msg):
        return {"ok": False, "data": None, "error": msg}

    def _ok(self, data=None):
        return {"ok": True, "data": data, "error": None}

    @property
    def moduli(self):
        """Le aree di Lio si presentano da qui (vedi moduli.py). Nasce alla prima richiesta."""
        r = self.__dict__.get("_moduli")
        if r is None:
            r = Registro()
            membro = self._membro
            if not membro:      # l'istanza personale non ha la Casa: la Casa resta tutta nell'istanza di Riccardo
                r.aggiungi(modulo_casa(self))
            r.aggiungi(modulo_controlli(self))
            if not membro:
                r.aggiungi(modulo_regole_ha(self))
                r.aggiungi(modulo_automazioni(self))
                r.aggiungi(modulo_voce_casa(self))
            r.aggiungi(modulo_orchestratore(self))
            r.aggiungi(api_chat_strumenti.modulo_chat(self))
            r.aggiungi(modulo_capo(self))
            r.aggiungi(api_prova_chat.modulo_prova_chat(self))
            r.aggiungi(modulo_agente(self))
            r.aggiungi(modulo_acquisti(self))
            r.aggiungi(modulo_connettori(self))
            r.aggiungi(modulo_servizi_api(self))
            r.aggiungi(modulo_spesa(self))
            r.aggiungi(modulo_osservatori(self))
            r.aggiungi(modulo_richiami(self))
            r.aggiungi(modulo_routine(self))
            r.aggiungi(modulo_outlook_login(self))
            r.aggiungi(modulo_idee(self))
            r.aggiungi(modulo_personalita(self))
            r.aggiungi(modulo_mcp(self))
            r.aggiungi(modulo_browser(self))
            r.aggiungi(modulo_obiettivi(self))
            r.aggiungi(modulo_contratti(self))
            r.aggiungi(modulo_salute(self))
            r.aggiungi(modulo_uscita(self))
            r.aggiungi(modulo_permessi(self))
            r.aggiungi(modulo_controllore(self))
            r.aggiungi(modulo_memoria(self))
            r.aggiungi(modulo_libreria(self))
            r.aggiungi(modulo_esporta(self))
            r.aggiungi(modulo_giri(self))
            r.aggiungi(modulo_chiamata(self))
            r.aggiungi(modulo_pagine(self))
            r.aggiungi(modulo_thread(self))
            r.aggiungi(modulo_anagrafica(self))
            r.aggiungi(modulo_cloud_collega(self))
            if not membro:
                r.aggiungi(modulo_notifiche_ha(self))
                r.aggiungi(modulo_casa_nuovi(self))
                r.aggiungi(api_utenti.modulo_persone(self, lambda: self.persone, self._istanza_stato, self._istanza_azione))
            # le altre aree: stessi comandi di prima, ora descritti nel registro (lettura/scrittura/conferma/lento)
            for m in da_assistente(self.assistant, self.READ_CMDS, COMANDI_LENTI):
                r.aggiungi(m)
            self.__dict__["_moduli"] = r
        return r

    @property
    def _membro(self):
        return istanza.e_membro(getattr(self, "args", None))

    def initialize(self):
        a = self.args
        if self._membro:
            errori = istanza.valida_config(a)
            if errori:                      # configurazione che mescolerebbe i dati con quelli di Riccardo: non parte
                for e in errori:
                    self.log("Istanza personale NON avviata: %s" % e)
                return
        self.todo_entity = a.get("todo_entity", "todo.promemoria" if not self._membro else "")
        # La lista CalDAV "Promemoria ⚠️" non e' la lista vera di Apple (formato nuovo, non raggiungibile da qui):
        # non ci scrivo piu' finche' non c'e' il collegamento con i Comandi.
        self.todo_attivo = bool(a.get("todo_attivo", False))
        # istanza personale: nessun calendario di default (mai quello di Riccardo); scrive solo nel suo e nel condiviso
        self.calendar_entity = a.get("calendar_entity", "calendar.personale" if not self._membro else "")
        self.calendario_condiviso = str(a.get("calendario_condiviso") or "")
        self.other_calendars = list(a.get("other_calendars", []) or [])  # sola lettura
        if self.calendario_condiviso and self.calendario_condiviso not in self.other_calendars and self.calendario_condiviso != self.calendar_entity:
            self.other_calendars.append(self.calendario_condiviso)
        self.max_proposals = int(a.get("max_proposals_per_brief", 3))
        self.ingest_minutes = int(a.get("ingest_minutes", 10))
        data_dir = a.get("data_dir", "/config/mail_assistant")
        os.makedirs(data_dir, exist_ok=True)
        self.data_dir = data_dir
        # Una sola copia di Lio per volta: lucchetto sulla cartella dati e, tra AppDaemon e add-on, controllo del sensore
        self.avvio_rifiutato = ""
        self._lock_istanza, chi = ha_adapter.acquisisci_lock(data_dir, ha_adapter.nome_host(self))
        if self._lock_istanza is None:
            self.avvio_rifiutato = "lucchetto"
            self.log("Lio e' gia' in esecuzione su questi dati (%s): questa copia non parte." % chi)
            return
        altro = self._altro_host_attivo()
        if altro and not self.args.get("forza_avvio"):
            self.avvio_rifiutato = "altro_host"
            ha_adapter.rilascia_lock(self._lock_istanza)
            self._lock_istanza = None
            self.log("Lio e' gia' attivo in %s (sensor.lio_attivo): questa copia non parte, cosi' non arrivano notifiche doppie." % altro)
            return
        self.db = core.DB(os.path.join(data_dir, "assistente.db"))
        profile = {}
        try:
            import yaml
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   a.get("profile_file", "profilo.yaml"))) as f:
                profile = yaml.safe_load(f) or {}
        except Exception as e:
            self.log("Profilo non letto: %s" % e)
        self.profile = profile
        self.gmail_user = a.get("gmail_user")
        self.gmail_pw = a.get("gmail_app_password")
        self.gmail = (sources.GmailImap(self.gmail_user, self.gmail_pw)
                      if self.gmail_user and self.gmail_pw else None)
        cid = a.get("outlook_client_id")
        self.graph = (sources.GraphClient(cid, os.path.join(data_dir, "token_outlook.json"))
                      if cid else None)
        # restano anche quelli senza chiave nei file: la si puo' incollare dall'app
        provs = [dict(p, api_key=None) if str(p.get("api_key") or "").startswith("CHIAVE_") else p
                 for p in (a.get("providers") or [])]
        self.llm = sources.LLMRouter(provs, self.db)
        self.llm.chiave_app = lambda nome: self._ag_chiavi().dai(nome)
        self.llm.conta = lambda nome, ti, to, ok: self._ag_router().consumi.aggiungi(nome, ti, to, ok, chat=True)
        self.metriche = metriche.Metriche()
        self.llm.scegli = lambda lista: (scelta_modello.scegli(lista, self._ag_impost().leggi()['attivi'], self._ag_chiavi().dai)
                                        if self.assistant.setting('cervello_unico') else lista)
        self.llm.misura = self.metriche.registra  # tempo e esito di ogni chiamata ai modelli
        self.assistant = core.Assistant(
            self.db, self.llm, self.profile, self.make_senders(), dict(a), now=datetime.now, log=self.log)
        self.assistant.pagate_wallet = lambda: __import__('controlli_soldi').bollette_pagate_ids(self)
        self._last_brief_date = None
        self._login = None
        self._login_info = None
        self._outlook_error = False
        self.assistant.graph = self.graph
        self.assistant.data_dir = data_dir
        tok = str(self.args.get("wallet_token") or "").strip()
        stok = str(self.args.get("splitwise_token") or "").strip()
        self.assistant.splitwise = sources.SplitwiseClient(stok) if (len(stok) >= 20 and not stok.startswith("CHIAVE_")) else None
        self.assistant.wallet = sources.WalletClient(tok) if (len(tok) >= 20 and not tok.startswith("CHIAVE_")) else None
        itok = str(self.args.get("inventario_token") or "").strip()
        self.assistant.inventario = (inventario.InventarioClient(self.args.get("inventario_url") or inventario.URL_DEFAULT, itok)
                                     if (len(itok) >= 8 and not itok.startswith("CHIAVE_")) else None)
        self.assistant.eventi_agenda = self._eventi_prossimi
        if not self._membro:   # «Delega»: avvisa chi in casa ha l'accesso (categoria casa); nessuno collegato -> 0 e Lio lo dice
            self.assistant.delega_fn = lambda titolo, testo: self.persone.notifica("casa", "Un favore da Lio: " + titolo, testo, tag="delega", vai="oggi")
        self.assistant.casa_entita = self._lio_casa_entita
        self.refresh_flags()
        self._persone_server = None
        if self._membro:
            # Lio personale: niente eventi, endpoint o sensori condivisi con l'istanza di Riccardo. Si parla solo con lui, su 127.0.0.1.
            try:
                self._persone_server = server_persone.avvia(
                    int(a.get("istanza_porta")), lambda d, ip: ({"ok": False, "data": None, "error": "Non trovato."}, 404), [], self.log,
                    rotte={"/istanza": self._istanza_ingresso})
            except Exception as e:  # noqa: BLE001
                self.log("istanza personale: server non avviato: %s" % type(e).__name__)
        else:
            self.listen_event(self.on_action, "mobile_app_notification_action")
            self.listen_event(self.salute_azione, "mobile_app_notification_action")  # bottoni del timer
            self.listen_event(self.on_cmd, "assistente_cmd")  # comandi dal pannello in Home Assistant
            self.register_endpoint(self.on_http, "assistente")  # comandi dalla pagina standalone
            self.register_endpoint(self.on_http_persona, "lio")  # persone con codice personale (partner): solo comandi consentiti
            porta = self.args.get("persone_porta")
            if porta:
                try:
                    origini = self.args.get("persone_origini") or ["https://riclionheart91.github.io"]
                    rotte = {"/interno": self._interno_notifica} if len(str(self.args.get("istanza_segreto") or "")) >= istanza.SEGRETO_MIN else None
                    self._persone_server = server_persone.avvia(int(porta), self._persone_gestisci, origini, self.log, rotte=rotte,
                                                                    host=server_persone.host_valido(self.args.get("persone_bind")),
                                                                    rotta_get=self._pagine_get,
                                                                    rotte_esterne={"/salute": self.salute_rotta})
                except Exception as e:  # noqa: BLE001
                    self.log("persone: server non avviato: %s" % type(e).__name__)
        self.run_every(self.tick, "now+5", 60)
        if not self._membro:
            self.run_every(self.heartbeat, "now+2", 60)   # sensor.lio_attivo: se manca, Home Assistant manda lui le notifiche
        self.run_every(self.push_giro, "now+120", 600)
        self.run_every(self.podcast_tick, "now+60", 60)   # podcast programmato (spento di default)
        self.run_every(self.obiettivi_giro, "now+1500", 3600)   # promemoria graduali degli obiettivi: silenzio e tetto giornaliero rispettati
        self.run_every(self.salute_giro, "now+45", 60)   # timer, promemoria di luogo, sensori dell'app HA
        self.run_every(self.acquisti_giro, "now+900", 3600)   # monitor dei prezzi: dentro i tetti e solo col consenso di uscita
        self.run_every(self.osservatori_giro, "now+1200", 1800)   # osservatori: ogni 30 min, dentro i tetti e solo col consenso di uscita
        self.run_every(self.richiami_giro, "now+1500", 1800)   # richiami (lavori lunghi): pochi controlli per giro, solo lettura, permessi rispettati
        self.run_every(self.capo_giro, "now+150", 120)   # missioni del capo (interruttore `capo_chat`)
        self.run_every(self.routine_giro, "now+90", 60)   # routine dell'utente (interruttore «iniziativa», spento di default)
        self.run_in(self.agente_giro_avvio, 45)           # lavori dell'Assistente rimasti a meta' per un riavvio
        if not self._membro:                               # la Casa la guarda solo l'istanza di Riccardo
            self.run_every(self.controlli_giro, "now+300", 1800)  # controlli sulla casa, ogni mezz'ora
            self.run_in(self.casa_nuovi_giro, 120)  # nuovi dispositivi: la prima volta memorizza lo stato attuale
            self.run_every(self.casa_nuovi_giro, "now+21720", 6 * 3600)  # poi ogni 6 ore: propone, non aggiunge mai da solo
        threading.Thread(target=push.assicura_cryptography, args=(self.log,), daemon=True).start()
        self.run_every(self.sync_mail_giro, "now+30", self.ingest_minutes * 60)
        self.run_daily(self.notte, "03:30:00")
        if self.assistant.wallet:
            self.run_every(self.sync_wallet, "now+180", 30 * 60)
        self.run_every(self.sync_todo, "now+60", int(a.get("todo_sync_minutes", 10)) * 60)
        self.run_every(self._salva_metriche, "now+300", 300)  # riepilogo dei tempi su SQLite, mai una scrittura per comando
        self.publish_status()
        self.run_in(self._arera_avvio, 90)  # offerte luce e gas da ARERA, scaricate in secondo piano
        self.run_in(self._preriscalda, 25)  # Soldi pronta alla prima apertura dopo un riavvio
        self.run_in(self._sugg_preriscalda, 45)  # suggerimenti pronti alla prima apertura dopo un riavvio
        self.log("MailAssistant avviato")

    def _salva_metriche(self, kwargs=None):
        try:
            if self.metriche is not None:
                self.metriche.salva(self.db, date.today().isoformat())
        except Exception as e:
            self.log("Errore salvataggio misure: %s" % type(e).__name__)

    def _altro_host_attivo(self):
        """Nome dell'altro «host» (appdaemon o addon) se Lio e' gia' attivo la' (sensore aggiornato da meno di 150 s), altrimenti ''."""
        try:
            v = self.get_state("sensor.lio_attivo", attribute="all")
            if not isinstance(v, dict):
                return ""
            att = v.get("attributes") or {}
            altro = str(att.get("host") or "appdaemon")     # le versioni vecchie non scrivono «host»: erano AppDaemon
            if altro == ha_adapter.nome_host(self):
                return ""
            ping = datetime.fromisoformat(str(att.get("ultimo_ping")))
            if ping.tzinfo is None:
                return ""
            return altro if (datetime.now().astimezone() - ping).total_seconds() < 150 else ""
        except Exception:  # noqa: BLE001
            return ""

    def terminate(self):
        ha_adapter.rilascia_lock(getattr(self, "_lock_istanza", None))
        srv = getattr(self, "_persone_server", None)
        if srv is not None:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:  # noqa: BLE001
                pass
        self._salva_metriche()

    def _misura(self, voce, ms, ok=True):
        m = getattr(self, "metriche", None)
        if m is not None:
            m.registra(voce, ms, ok)

    def _preriscalda(self, kwargs=None):
        try:
            getattr(self.assistant, "scheda_riscalda", lambda: False)()
        except Exception as e:
            self.log("Errore riscaldamento Soldi: %s" % type(e).__name__)

    # --- suggerimenti di Lio: la copia piu' recente si da' subito, si rinnova dietro le quinte -------------
    # Il calcolo tocca Wallet, calendario e casa (1-3 s): chi apre una schermata non deve aspettarlo ogni volta.
    # Dopo un comando che scrive, o mail nuove, le copie non valgono piu' e quelle viste da poco si rifanno subito.
    def _sugg_dict(self):
        return self.__dict__.setdefault("_sugg", {"copie": {}, "gen": 0, "blocchi": {}, "visto": {},
                                                  "programmato": False, "caldo_giorno": ""})

    def _sugg_schermate(self):
        return getattr(self.assistant, "LIO_TAB", ("oggi", "posta", "wallet", "agenda", "casa"))

    def _sugg_blocco(self, tab):
        """Un lucchetto per schermata: due richieste insieme fanno un calcolo solo."""
        with self._sugg_lock:
            return self._sugg_dict()["blocchi"].setdefault(tab, threading.Lock())

    def _sugg_buona(self, c, tab, ora, gen, oggi):
        """Una copia si da' subito solo se: nessuna modifica dopo, stesso giorno, abbastanza giovane per la schermata."""
        return bool(c and c["gen"] == gen and c["giorno"] == oggi
                    and ora - c["t"] < self.SUGG_VALIDA.get(tab, self.SUGG_VALIDA_STD))

    def _sugg_copia(self, res):
        out = json.loads(json.dumps(res))
        try:
            if isinstance(out.get("data"), dict):
                out["data"]["silenzio"] = bool(in_quiet_hours(datetime.now()))  # dipende dall'ora, non dalla copia
        except Exception:
            pass
        return out

    def _sugg_calcola(self, tab):
        """Calcola (o rifa') i suggerimenti di una schermata e tiene la copia. Chi arriva dopo aspetta e usa quella."""
        st = self._sugg_dict()
        with self._sugg_blocco(tab):
            with self._sugg_lock:
                gen = st["gen"]
                c = st["copie"].get(tab)
            oggi = datetime.now().date().isoformat()
            if c and c["gen"] == gen and c["giorno"] == oggi and time.monotonic() - c["t"] < self.SUGG_FRESCO:
                return c["res"]  # l'ha appena rifatta qualcun altro
            res = self.assistant.api("lio_suggerimenti", {"tab": tab})
            if res.get("ok"):
                with self._sugg_lock:
                    st["copie"][tab] = {"t": time.monotonic(), "gen": gen, "giorno": oggi, "res": res}
            return res

    def _sugg_rinfresca_dietro(self, schermate, ritardo=0.0):
        """Rifa' le copie in un thread, una schermata alla volta. Ritorna il thread."""
        def lavoro():
            if ritardo:
                time.sleep(ritardo)
            with self._sugg_lock:
                self._sugg_dict()["programmato"] = False
            for tab in schermate:
                try:
                    self._sugg_calcola(tab)
                except Exception as e:
                    self.log("Suggerimenti in secondo piano (%s): %s" % (tab, type(e).__name__))
        t = threading.Thread(target=lavoro, daemon=True)
        t.start()
        return t

    def _suggerimenti(self, args):
        args = args if isinstance(args, dict) else {}
        tab = str(args.get("tab") or "oggi")
        if set(args) - {"tab"} or tab not in self._sugg_schermate():
            return self.assistant.api("lio_suggerimenti", args)  # richiesta fuori dall'ordinario: nessuna copia
        st = self._sugg_dict()
        ora = time.monotonic()
        with self._sugg_lock:
            st["visto"][tab] = ora
            c = st["copie"].get(tab)
            gen = st["gen"]
        if self._sugg_buona(c, tab, ora, gen, datetime.now().date().isoformat()):
            if ora - c["t"] >= self.SUGG_FRESCO:
                self._sugg_rinfresca_dietro([tab])  # la copia si da' subito, la prossima volta sara' piu' fresca
            return self._sugg_copia(c["res"])
        return self._sugg_copia(self._sugg_calcola(tab))

    def _sugg_viste(self, ora):
        st = self._sugg_dict()
        with self._sugg_lock:
            return [t for t, v in st["visto"].items() if ora - v < self.SUGG_VISTA]

    def _sugg_sporca(self):
        """Qualcosa e' cambiato: le copie non valgono piu'; le schermate viste da poco si rifanno subito, dietro le quinte."""
        try:
            st = self._sugg_dict()
            with self._sugg_lock:
                st["gen"] += 1
            viste = self._sugg_viste(time.monotonic())
            with self._sugg_lock:
                gia = st["programmato"]
                if viste and not gia:
                    st["programmato"] = True
            if viste and not gia:
                self._sugg_rinfresca_dietro(viste, ritardo=self.SUGG_RITARDO)
        except Exception as e:
            self.log("Errore suggerimenti: %s" % type(e).__name__)

    def _sugg_tick(self, now):
        """Ogni minuto: le schermate aperte da poco si tengono calde; la mattina si preparano tutte prima del briefing."""
        st = self._sugg_dict()
        ora = time.monotonic()
        with self._sugg_lock:
            copie = dict(st["copie"])
            gen = st["gen"]
        da_fare = []
        if not in_quiet_hours(now):
            giorno = now.date().isoformat()
            da_fare = [t for t in self._sugg_viste(ora)
                       if t not in copie or copie[t]["gen"] != gen or copie[t]["giorno"] != giorno
                       or ora - copie[t]["t"] >= self.SUGG_RINNOVO]
        if 6 <= now.hour < 8 and st["caldo_giorno"] != now.date().isoformat():
            st["caldo_giorno"] = now.date().isoformat()
            da_fare = list(self._sugg_schermate())
        if da_fare:
            self._sugg_rinfresca_dietro(da_fare)

    def _sugg_preriscalda(self, kwargs=None):
        try:
            self._sugg_rinfresca_dietro(["oggi", "posta", "wallet"])
        except Exception as e:
            self.log("Errore riscaldamento suggerimenti: %s" % type(e).__name__)

    def sync_wallet(self, kwargs=None):
        """Nota i cambi fatti in Wallet fuori dall'assistente e applica le regole automatiche."""
        try:
            self.assistant.api("wallet_sync", {})
        except Exception as e:
            self.log("Errore sync Wallet: %s" % type(e).__name__)

    def _arera_avvio(self, kwargs=None):
        try:
            self.assistant._api_arera_aggiorna({})
        except Exception as e:
            self.log("Errore offerte ARERA: %s" % type(e).__name__)

    def notte(self, kwargs=None):
        self._arera_avvio()
        try:
            self.assistant.backup_notte()
        except Exception as e:
            self.log("Errore copia notturna: %s" % type(e).__name__)
        try:    # indice leggero dell'archivio in rete (sola lettura, in un thread a parte)
            threading.Thread(target=self.assistant.smb_scansione, daemon=True).start()
        except Exception as e:
            self.log("Errore indice archivio: %s" % type(e).__name__)

    def make_senders(self):
        """Invio risposte: usato dal core SOLO dopo la conferma dalla notifica."""
        senders = {}
        if self.gmail:
            def send_gmail(meta, subject, to, body):
                msg = sources.build_reply(meta, body, self.gmail_user)
                sources.smtp_send(msg, self.gmail_user, self.gmail_pw)
            senders["gmail"] = send_gmail
        if self.graph:
            def send_outlook(meta, subject, to, body):
                if not meta.get("graph_id"):
                    raise RuntimeError("id messaggio Outlook mancante")
                self.graph.reply(meta["graph_id"], body)
            senders["outlook"] = send_outlook
        return senders

    # --- notifiche -------------------------------------------------------
    VERSIONE_HEARTBEAT = "2026-12-08"

    def casa_nuovi_giro(self, kwargs=None):
        """Cerca dispositivi nuovi in Home Assistant e li PROPONE nel Centro (api_casa_nuovi.py)."""
        try:
            self.moduli                                    # il modulo si registra alla prima richiesta e crea il servizio
            s = self.__dict__.get("_casa_nuovi")
            if s is not None:
                s.giro()
        except Exception as e:
            self.log("casa_nuovi giro errore: %s" % type(e).__name__)

    def heartbeat(self, kwargs=None):
        """Ogni minuto dice a Home Assistant che Lio e' vivo (sensor.lio_attivo). Se il segnale manca o ha piu' di 3 minuti,
        le automazioni mandano le notifiche direttamente (script.lio_notifica) e solo in quel caso."""
        try:
            self.set_state("sensor.lio_attivo", state="on", attributes={
                "ultimo_ping": datetime.now().astimezone().isoformat(timespec="seconds"), "versione": self.VERSIONE_HEARTBEAT,
                "friendly_name": "Lio attivo", "icon": "mdi:robot-happy", "host": ha_adapter.nome_host(self)})
        except Exception as e:
            self.log("heartbeat errore: %s" % type(e).__name__)

    def _notifica_ha(self, titolo, testo, tag="lio"):
        """Ripiego: l'app Home Assistant (notify.mobile_app_*). Il target e' fisso."""
        if self._membro:        # mai sul telefono di Riccardo: l'istanza personale chiede a lui di avvisare LEI
            return self._avvisa_lei("Lio", titolo, testo, tag)
        self.call_service(NOTIFY_TARGET, title=titolo, message=testo, data={"tag": tag})

    def _avvisa_lei(self, categoria, titolo, testo, tag="lio", vai="oggi", urgente=False):
        return istanza.spedisci_notifica(int(self.args.get("principale_porta") or 0), self.args.get("istanza_segreto"),
                                         str(self.args.get("profilo_id") or ""), istanza.CATEGORIA_PERSONALE, titolo, testo, tag, vai, urgente)

    def call_service(self, service, **kwargs):
        """L'istanza personale puo' chiamare solo i servizi elencati in istanza.py (calendari suoi, liste sue, lettura)."""
        if self._membro:
            motivo = istanza.servizio_vietato(self.args, service, kwargs)
            if motivo:
                self.log("Istanza personale: %s negato (%s)" % (service, motivo))
                return None
        return super().call_service(service, **kwargs)

    def push_giro(self, kwargs=None):
        """Ogni 10 minuti: scadenze, bollette, mail urgenti e proposte nuove. Web push se c'e' un dispositivo iscritto, altrimenti l'app HA."""
        try:
            if self.battito_attivo():
                return self.battito_push_giro()
            push.invia_avvisi(self.assistant.db, datetime.now(), lambda t, x: self._notifica_ha(t, x, "lio"))
        except Exception as e:
            self.log("push errore: %s" % type(e).__name__)

    DATA_AMMESSI = ("image", "attachment", "video", "url", "clickAction", "actions", "group", "subtitle", "sticky", "ttl", "priority",
                    "channel", "importance", "entity_id", "action_data", "alert_once", "color", "persistent", "notification_icon", "push")

    def notify(self, title, text, actions=None, tag=None, now=None, categoria=None, vai="oggi", chiave=None,
               separato=False, data=None, urgente=False, diretto=False):
        """Invia solo se fuori dal silenzio; altrimenti in coda. Ritorna True se inviata.
        Con `categoria` (scadenze, proposte, mail, casa) passa dal web push di Lio (preferenze, silenzio e tetto giornaliero
        suoi) e ripiega sull'app HA; senza categoria, o con azioni (bottoni Invia/Modifica che il web push non ha), va all'app HA."""
        now = now or datetime.now()
        # «battito»: urgenze, avvisi di casa contati a parte e codici di accesso passano sempre
        if not (diretto or urgente or separato or tag == "outlook_login") and self.battito_attivo():
            return self.battito_notifica(title, text, actions, tag, now, categoria, vai, chiave, data)
        if not urgente and not core.can_notify(now):
            self.assistant.queue_notification(title, text)
            return False
        if self._membro:        # Lio personale: niente voce in casa, niente app di Riccardo. Solo i telefoni di lei; mai la categoria «casa».
            if categoria == "casa":
                return False
            return self._avvisa_lei(categoria or "Lio", title, text, tag or categoria or "lio", vai or "oggi", urgente)
        voce = {'push': True, 'voce': False}
        extra = {k: v for k, v in (data or {}).items() if k in self.DATA_AMMESSI} if isinstance(data, dict) else {}
        if categoria and not urgente:
            # avviso anche a voce sugli altoparlanti di casa, se l'hai scelto per questa categoria (di default no)
            voce = voce_casa.annuncia(self, categoria, title, text, now)
            if not voce['push']:
                return voce['voce']
        if categoria and not actions and not extra:
            r = push.invia_ora(self.assistant.db, categoria, title, text, tag or categoria, vai, chiave,
                               lambda t, x: self._notifica_ha(t, x, tag or "lio"), now, separato=separato, urgente=urgente)
            return r in ("webpush", "ha", "duplicato")
        if categoria and not urgente and not push.prefs(self.assistant.db)["categorie"].get(categoria, False):
            return False  # categoria spenta: vale anche per le notifiche con immagine o pulsanti (che vanno all'app HA)
        data = {"push": {"interruption-level": "time-sensitive" if urgente else "active"}}
        data.update(extra)
        if actions:
            data["actions"] = actions
        if tag:
            data["tag"] = tag
        # Il target e' fisso: nessun altro dispositivo.
        self.call_service(NOTIFY_TARGET, title=title, message=text, data=data)
        return True

    # --- ciclo principale ------------------------------------------------
    def tick(self, kwargs=None):
        try:
            now = datetime.now()
            try:
                last = self._last_brief_date or self.db.kv_get("last_brief_date")
                if isinstance(last, str):
                    last = datetime.strptime(last[:10], "%Y-%m-%d").date()
                if self.assistant.brief_enabled() and core.brief_due(now, last) and now >= getattr(self, "_brief_riprova", now):
                    brief = self.assistant.build_brief(now)
                    # dal web push di Lio (icona Lio; il tocco apre l'app). Se non parte (silenzio push, tetto) riprovo tra 10 minuti
                    inviata = self.notify(brief["title"], brief["text"], tag="brief", now=now, categoria="scadenze")
                    if not inviata:
                        if not push.prefs(self.assistant.db)["categorie"].get("scadenze", False):
                            inviata = True          # categoria spenta dall'utente: il briefing di oggi e' deciso, non lo ritento
                        else:
                            self._brief_riprova = now + timedelta(minutes=10)
                    if inviata:
                        # segnato PRIMA del resto: se qualcosa dopo fallisce, il briefing non riparte ogni minuto
                        self._last_brief_date = now.date()
                        self.assistant.mark_brief_sent(now, brief.get("due_ids", []), brief.get("avvisi_keys", []))
                        self.send_proposals(now)
            except Exception as e:
                self.log("Errore tick (briefing): %s %s" % (type(e).__name__, str(e)[:100]))
            # ogni passo e' protetto da solo: se uno fallisce gli altri (solleciti, auto-spostamenti) vanno avanti
            for nome, passo in (
                    ("riepilogo", lambda: self._riepilogo_sera(now)),
                    ("vita", lambda: self._vita_giro(now)),
                    ("variazioni", lambda: getattr(self.assistant, "recupera_variazioni_costo", lambda: 0)()),
                    ("scadenze", lambda: getattr(self.assistant, "riapri_scadenze_chiuse", lambda: 0)()),
                    ("doppie", lambda: getattr(self.assistant, "pulisci_pratiche_doppie", lambda: 0)()),
                    ("osservatori", lambda: [self.notify(t, x, tag="osserva", now=now, categoria="proposte") for t, x in self.assistant.controlla_osservatori()]),
                    ("login", lambda: self.poll_login()),
                    ("auto_move", lambda: self.assistant.auto_move_pending()),
                    ("solleciti", lambda: getattr(self.assistant, "prepara_solleciti", lambda: None)()),
                    # tiene calda la scheda Soldi (thread a parte, al massimo ogni ~5 minuti, mai di notte)
                    ("scheda_soldi", lambda: getattr(self.assistant, "scheda_riscalda", lambda: False)()),
                    # i suggerimenti restano pronti mentre l'app viene usata (thread a parte)
                    ("suggerimenti", lambda: self._sugg_tick(now)),
                    # foto di documenti dimenticate a meta': via dopo 3 ore (controllo al massimo ogni 10 minuti)
                    ("documenti_temp", lambda: getattr(self.assistant, "documenti_pulisci", lambda: 0)()),
                    # i consigli del cloud si preparano da soli prima del briefing (thread a parte, una volta al giorno)
                    ("consigli", lambda: getattr(self.assistant, "consigli_riscalda", lambda a=None: False)(now))):
                try:
                    passo()
                except Exception as e:
                    self.log("Errore tick (%s): %s %s" % (nome, type(e).__name__, str(e)[:100]))
        except Exception as e:
            self.log("Errore tick: %s" % e)

    def _vita_giro(self, now):
        """Ogni ~30 minuti di giorno: chiude da solo le pratiche con prova certa (e avvisa), propone le altre, scrive il battito
        (`vita_ultimo_giro`) che l'app legge per dire «Lio e' fermo». Al primo giro dopo un buco lungo avvisa che e' ripartito."""
        ora = time.time()
        if ora - getattr(self, "_vita_t", 0) < 1800:
            return
        self._vita_t = ora
        db = self.assistant.db
        prima = db.kv_get("vita_ultimo_giro")
        db.kv_set("vita_ultimo_giro", now.isoformat(timespec="seconds"))
        try:
            if prima and not getattr(self, "_vita_gap_dato", False):
                ore = (now - datetime.fromisoformat(str(prima)[:19])).total_seconds() / 3600.0
                self._vita_gap_dato = True
                if ore >= 3 and self.assistant.vita_puo_avvisare():
                    if self.notify("Lio \u00E8 ripartito", "Ero fermo da circa %d ore: ho ricontrollato tutto." % round(ore), tag="vita_gap", now=now):
                        self.assistant.vita_ho_avvisato()
        except Exception as e:
            self.log("vita gap errore: %s" % type(e).__name__)
        if not (7 <= now.hour < 22) or not self.assistant.setting("pratiche_proattive"):
            return
        chiuse = self.assistant.vita_chiusure_alte()
        if chiuse and self.assistant.vita_puo_avvisare():
            testo = "; ".join("%s (%s)" % (c["titolo"][:40], c["motivo"].rstrip(".")[:60]) for c in chiuse[:2])
            if self.notify("Ho chiuso %d %s" % (len(chiuse), "pratica" if len(chiuse) == 1 else "pratiche"), testo, tag="vita_chiuse", now=now, categoria="proposte"):
                self.assistant.vita_ho_avvisato()
        # le proposte «chiudo?» nascono dal giro dei controlli (controlli_pratiche), che gira da solo ogni 30 minuti

    def _riepilogo_sera(self, now):
        """Una notifica alle 21 (prima del silenzio delle 22) con cio' che resta aperto. Una volta al giorno."""
        if now.hour != 21 or not self.assistant.setting("riepilogo_sera"):
            return
        oggi = now.date().isoformat()
        if self.db.kv_get("last_sera_date") == oggi:
            return
        self.db.kv_set("last_sera_date", oggi)  # anche se non c'e' niente da dire: non riprovo ogni minuto
        r = self.assistant.build_sera(now)
        if r:
            pids = getattr(self.assistant, "_sera_pids", None) or []
            # dal web push di Lio (icona Lio, il tocco apre l'app: Chiudi/Rimanda stanno nella scheda «Adesso»).
            # I bottoni nella notifica c'erano solo sul canale HA: se il web push non raggiunge nessun telefono, ripiega li' senza bottoni.
            if self.notify(r["title"], r["text"], None, tag="sera", now=now, categoria="scadenze") and pids:
                self.assistant.vita_ho_avvisato()

    def aggiungi_scadenze_auto(self):
        """Le scadenze delle pratiche aperte vanno da sole nel calendario personale (una volta sola per pratica)."""
        for e in self.assistant.pending_events(10):
            try:
                res = self.assistant.handle_action("EVENT_%d" % e["pratica_id"])
                if res.get("ok") and res.get("event"):
                    self.create_event(res["event"])
                    self.assistant.registra("evento_auto", "%s, %s" % (e["titolo"], e["scadenza"]))
            except Exception as ex:
                self.log("Errore scadenza automatica: %s" % type(ex).__name__)

    def send_proposals(self, now):
        left = self.max_proposals
        for d in self.assistant.pending_drafts(left):
            if left <= 0:
                break
            acts = [
                {"action": "SEND_%d" % d["id"], "title": "Invia"},
                {"action": "EDIT_%d" % d["id"], "title": "Modifica",
                 "behavior": "textInput"},
                {"action": "DISCARD_%d" % d["id"], "title": "Scarta",
                 "destructive": True},
            ]
            if self.notify("Bozza: %s" % d["titolo"], d["testo"], acts,
                           tag="draft_%d" % d["id"], now=now):
                self.assistant.mark_draft_notified(d["id"])
                left -= 1
        if self.assistant.setting("scadenze_auto"):
            self.aggiungi_scadenze_auto()
        for e in self.assistant.pending_events(max(left, 0)):
            acts = [
                {"action": "EVENT_%d" % e["pratica_id"], "title": "Aggiungi al calendario"},
                {"action": "IGNORE_%d" % e["pratica_id"], "title": "Ignora"},
            ]
            if self.notify("Scadenza: %s" % e["titolo"], str(e["scadenza"]), acts,
                           tag="event_%d" % e["pratica_id"], now=now):
                self.assistant.mark_event_proposed(e["pratica_id"])

        for m in self.assistant.pending_moves(2):
            acts = [
                {"action": "MOVE_%d" % m["pratica_id"], "title": "Sposta"},
                {"action": "KEEP_%d" % m["pratica_id"], "title": "Lascia dov'e'"},
            ]
            if self.notify("Archivia: %s" % m["titolo"], "Propongo la cartella %s" % m["cartella"], acts,
                           tag="move_%d" % m["pratica_id"], now=now):
                self.assistant.mark_move_proposed(m["pratica_id"])

    # --- sync posta ------------------------------------------------------
    _sync_lock = threading.Lock()

    def _falliti(self):
        return list(getattr(self.assistant, "ingest_falliti", None) or [])

    def sync_mail(self, kwargs=None):
        # due giri insieme (callback sovrapposte) leggerebbero le stesse mail: il secondo salta
        if not self._sync_lock.acquire(False):
            return
        prima = self._conta_posta()
        try:
            self._sync_gmail()
            self._sync_outlook()
        finally:
            self._sync_lock.release()
        self.publish_status()
        if self._conta_posta() != prima:  # mail o pratiche nuove: i suggerimenti si rifanno subito
            self._sugg_sporca()

    def _conta_posta(self):
        try:
            r = self.db.one("SELECT (SELECT COUNT(*) FROM messaggi) m, (SELECT COUNT(*) FROM pratiche) p")
            return (r["m"], r["p"]) if r else None
        except Exception:
            return None

    def _sync_gmail(self):
        if not self.gmail:
            return
        try:
            for _ in range(5):  # fino a 500 mail per giro, a lotti da 100, dalle piu' vecchie
                last_uid = int(self.db.kv_get("gmail_last_uid") or 0)
                mails = self.gmail.fetch_new(last_uid, since_days=30, limit=100)
                validita = getattr(self.gmail, "uidvalidity", None)
                if validita is not None:
                    prima = self.db.kv_get("gmail_uidvalidity")
                    self.db.kv_set("gmail_uidvalidity", str(validita))
                    if prima and prima != str(validita) and last_uid:
                        self.log("Gmail: gli UID sono cambiati (UIDVALIDITY %s -> %s), riparto dagli ultimi 30 giorni" % (prima, validita))
                        self.db.kv_set("gmail_last_uid", "0")
                        continue
                if not mails:
                    break
                self.assistant.ingest("gmail", mails)
                uids = [int(m["uid"]) for m in mails]
                rotti = [int(f["uid"]) for f in self._falliti() if str(f.get("uid", "")).isdigit()]
                # il cursore non supera la prima mail che e' andata male: al giro dopo si riprova
                nuovo = (min(rotti) - 1) if rotti else max(uids)
                if nuovo <= last_uid:
                    break
                self.db.kv_set("gmail_last_uid", str(nuovo))
                if rotti or len(mails) < 100:
                    break
        except Exception as e:
            self.log("Errore sync Gmail: %s" % type(e).__name__)

    def _sync_outlook(self):
        if not self.graph:
            return
        try:
            if not self.graph.has_token():
                self.start_login()
                return
            since = self.db.kv_get("outlook_since") or \
                (datetime.now() - timedelta(days=30)).isoformat(timespec="seconds")
            now_iso = datetime.now().isoformat(timespec="seconds")
            mails = self.graph.inbox_since(since, 100)
            completo = getattr(mails, "completo", True)
            if mails:
                self.assistant.ingest("outlook", mails)
            falliti = [f["date"] for f in self._falliti() if f.get("date")] if mails else []
            if falliti:
                nuovo = min(min(falliti), now_iso)  # si riparte dalla prima mail andata male
            elif not completo and mails and mails[-1].get("date"):
                nuovo = mails[-1]["date"]  # pagine non finite: si riparte dall'ultima mail letta
            else:
                nuovo = now_iso
            if nuovo < since:
                nuovo = since
            self.db.kv_set("outlook_since", nuovo[:19])
            self._outlook_error = False
            self.assistant.controlla_sparite()
            getattr(self.assistant, "controlla_fuori_posta", lambda: 0)()
        except Exception as e:
            self._outlook_error = True
            self.log("Errore sync Outlook: %s" % type(e).__name__)

    # --- login Outlook ---------------------------------------------------
    def start_login(self):
        if self._login:
            return
        r = self.graph.start_device_login()
        self._login = {"device_code": r["device_code"],
                       "interval": int(r.get("interval", 5)),
                       "next": datetime.now(),
                       "expires": datetime.now() + timedelta(seconds=int(r.get("expires_in", 900)))}
        # Il codice non e' un segreto.
        self.notify("Collega Outlook",
                    "Vai su %s e inserisci il codice %s" % (r["verification_uri"], r["user_code"]),
                    tag="outlook_login")

    def poll_login(self):
        l = self._login
        if not l:
            return
        now = datetime.now()
        if now > l["expires"]:
            self._login = None
            return
        if now < l["next"]:
            return
        l["next"] = now + timedelta(seconds=l["interval"])
        try:
            if self.graph.poll_device_login(l["device_code"]):
                self._login = None
                self.log("Outlook collegato")
        except Exception as e:
            self.log("Errore login Outlook: %s" % type(e).__name__)

    # --- sync lista attivita' -------------------------------------------
    def sync_todo(self, kwargs=None):
        if not self.todo_attivo:
            return
        try:
            res = self.call_service("todo/get_items", entity_id=self.todo_entity,
                                    status=["needs_action", "completed"])
            items = extract_items(res) or []
            existing = {str(i.get("summary")) for i in items if isinstance(i, dict)}
            riaperte = self.assistant.todo_riaperte() if hasattr(self.assistant, "todo_riaperte") else set()
            for i in items:
                if isinstance(i, dict) and i.get("status") == "completed":
                    sm = str(i.get("summary"))
                    if sm in riaperte:
                        # la pratica l'ho riaperta io: la voce completata e' vecchia, la tolgo e la rimetto da fare
                        self.call_service("todo/remove_item", entity_id=self.todo_entity, item=sm)
                        existing.discard(sm)
                        self.assistant.todo_riaperta_ok(sm)
                        continue
                    self.assistant.close_by_summary(i.get("summary"))
            for p in self.assistant.open_pratiche():
                s = self.assistant.todo_summary(p)
                if s in existing:
                    continue
                kw = {"entity_id": self.todo_entity, "item": s}
                if p.get("scadenza"):
                    kw["due_date"] = str(p["scadenza"])[:10]
                self.call_service("todo/add_item", **kw)
        except Exception as e:
            self.log("Errore sync todo: %s" % type(e).__name__)

    # --- comandi dal pannello --------------------------------------------
    def refresh_flags(self):
        """Stato dei servizi mostrato nel pannello (nessun segreto)."""
        try:
            if self.graph is None:
                outlook = "da_collegare"
            elif self._outlook_error:
                outlook = "errore"
            else:
                outlook = "collegato" if self.graph.has_token() else "da_collegare"
            try:
                cal = self.get_state(self.calendar_entity)
                icloud = "errore" if cal in (None, "unavailable", "unknown") else "collegato"
            except Exception:
                icloud = "errore"
            self.assistant.flags = {"outlook": outlook, "icloud": icloud, "wallet": "collegato" if self.assistant.wallet else "non_configurato",
                                    "splitwise": "collegato" if self.assistant.splitwise else "non_configurato",
                                    "ia_attiva": bool(self.llm.providers)}
        except Exception as e:
            self.log("Errore stato servizi: %s" % type(e).__name__)

    # comandi di sola lettura: niente aggiornamento del sensore in Home Assistant
    READ_CMDS = frozenset(("vita_stato", "lio_suggerimenti", "pagamenti_prossimi", "documento_foto", "documento_pagina_togli", "documento_annulla", "documento_proponi", "documento_stato", "documenti_elenco", "appunti_elenco", "proposte_pronte", "voce_stato", "voce_trascrivi", "allegati_stato", "cartelle_outlook", "status", "today", "home", "pratiche", "pratica", "mail", "mail_feed", "mail_feed_viste", "mail_feed_perche", "mail_dettaglio", "riassunto",
                           "settings_get", "servizio_stato", "wallet_scrittura_verifica", "outlook_invio_verifica", "ha_agenda", "wallet", "bollette", "bollette_confronta", "stile_stato", "wallet_scheda", "wallet_verifica", "wallet_categorie", "wallet_categorie_elenco", "wallet_cerca", "wallet_regole", "splitwise",
                           "sposta_proponi", "storico_stato", "memorie", "pratica_stato", "registro", "regole", "regola_proponi", "contratti", "decisioni", "sparite", "mega_stato", "inventario_manca", "inventario_cerca", "cloud_stato", "cloud_cerca", "cloud_leggi", "consigli", "diag_cpu", "metriche", "chat_registro", "wallet_etichette_elenco", "wallet_regole_elenco", "wallet_regola_proponi", "mail_allegato", "mega_cartelle", "casa_elenco", "lio_casa_rapido", "casa_home", "casa_vista", "casa_diagnostica", "archivio_smb_stato", "archivio_smb_cerca", "archivio_smb_elenco", "archivio_smb_leggi", "agente_lavori", "agente_stato", "agente_uscite", "ricerca_stato", "ricerca_risultato", "analisi_stato", "analisi_risultato", "compito_stato", "compito_risultato", "ricerca_avvia", "analisi_avvia", "compito_avvia", "ricerca_annulla", "analisi_annulla", "compito_annulla", "compito_pausa", "compito_riprendi", "acquisti_lista", "acquisto_stato", "acquisto_risultato", "idee_elenco", "personalita_stato", "personalita_anteprima", "personalita_da_frase", "mcp_server_elenco", "mcp_registro", "obiettivi_elenco", "obiettivo_scheda", "obiettivi_modelli", "obiettivo_anteprima", "obiettivi_piano", "obiettivi_stato", "obiettivo_proponi_soldi", "obiettivo_rapporto", "contratto_elenco", "contratto_risultato", "contratto_confronta", "contratto_analizza"))

    def diag_cpu(self, args):
        """Diagnostica a richiesta (sola lettura): CPU per thread dell'intero AppDaemon in una finestra breve, con le
        funzioni viste mentre il thread lavorava davvero. Serve a capire chi consuma, anche tra le altre app."""
        import collections
        secs = max(5, min(30, int(args.get("secondi") or 15)))
        hz = os.sysconf("SC_CLK_TCK")

        def tick():
            out = {}
            try:
                for tid in os.listdir("/proc/self/task"):
                    try:
                        with open("/proc/self/task/%s/stat" % tid) as f:
                            p = f.read().rsplit(")", 1)[1].split()
                        out[int(tid)] = int(p[11]) + int(p[12])
                    except (OSError, IndexError, ValueError):
                        pass
            except OSError:
                pass
            return out
        me = threading.get_ident()
        nomi = {}
        for t in threading.enumerate():
            if t.native_id:
                nomi[t.native_id] = (t.name, t.ident)
        ident2nat = {v[1]: k for k, v in nomi.items()}
        a = tick()
        prev = dict(a)
        t0 = time.time()
        firme = collections.defaultdict(collections.Counter)
        while time.time() - t0 < secs:
            time.sleep(0.05)
            now = tick()
            frames = sys._current_frames()
            for ident, fr in frames.items():
                if ident == me:
                    continue
                nat = ident2nat.get(ident)
                if nat is None or now.get(nat, 0) <= prev.get(nat, 0):
                    continue  # in attesa, non sta consumando CPU
                righe = []
                f = fr
                while f is not None and len(righe) < 4:
                    nome = os.path.basename(f.f_code.co_filename)
                    if not nome.startswith("threading"):
                        righe.append("%s:%s" % (nome, f.f_code.co_name))
                    f = f.f_back
                firme[nat][" < ".join(righe)] += 1
            prev = now
        dur = max(0.001, time.time() - t0)
        b = tick()
        rows = []
        for nat, tk in b.items():
            d = (tk - a.get(nat, tk)) / float(hz)
            if d <= 0:
                continue
            rows.append({"thread": (nomi.get(nat) or ("tid%d" % nat,))[0], "cpu_pct_core": round(d / dur * 100, 1),
                         "top": [{"dove": k, "campioni": v} for k, v in firme[nat].most_common(3)]})
        rows.sort(key=lambda r: -r["cpu_pct_core"])
        return {"secondi": round(dur, 1), "totale_pct_core": round(sum(r["cpu_pct_core"] for r in rows), 1), "thread": rows[:8]}

    def run_cmd(self, cmd, args):
        """Esegue un comando del pannello (da evento HA o da richiesta HTTP). Ritorna {ok,data,error}."""
        args = args if isinstance(args, dict) else {}
        t0 = time.monotonic()
        try:
            # lo stato dei servizi costa una chiamata a Home Assistant: lo rinnovo al massimo ogni 30 secondi
            if cmd in ("status", "home", "servizio_stato") or getattr(self, "_flags_t", None) is None or t0 - self._flags_t > 30:
                self.refresh_flags()
                self._flags_t = t0
            self._perm_controlla(cmd, 'utente')
            blocco = self._ctl_gate(cmd, args, 'utente')      # controllore indipendente, dopo i permessi
            if blocco:
                return blocco
            if cmd == "chat":
                res = self.chat(args)
            elif cmd == "istanza_stato" and self._membro:
                res = self.istanza_stato(args)
            elif cmd == "istanza_scollega" and self._membro:
                res = self.istanza_scollega(args)
            elif cmd == "ha_agenda":
                res = self.ha_agenda(args)
            elif cmd == "ha_chat":
                res = self.ha_chat(args)
            elif cmd == "diag_cpu":
                res = {"ok": True, "data": self.diag_cpu(args), "error": None}
            elif cmd == "metriche":
                res = {"ok": True, "data": self.metriche_dati(args), "error": None}
            elif cmd == "chat_registro":
                res = {"ok": True, "data": self.chat_registro(args), "error": None}
            elif cmd == "lio_suggerimenti":
                res = self._suggerimenti(args)
            elif self.moduli.ha(cmd) and not self.moduli.delega(cmd):   # Casa e controlli: li esegue il registro
                res = self.moduli.esegui(cmd, args)
            else:
                res = self.assistant.api(cmd, args)
                if cmd == "evento" and res.get("ok") and (res.get("data") or {}).get("event"):
                    self.create_event(res["data"]["event"])
                elif cmd == "documento_crea" and res.get("ok"):
                    self._documento_evento(res["data"])
        except PermNon as e:
            res = {"ok": False, "data": None, "error": e.messaggio}
        except Exception as e:
            self.log("Errore comando %s: %s" % (cmd, type(e).__name__))
            res = {"ok": False, "data": None, "error": "Errore interno."}
        finally:
            azzera_sensibili(args)   # password e codici 2FA non restano in memoria piu' del necessario
        anteprima = cmd == "bollette_riallinea" and args.get("conferma") is not True  # mostra soltanto, non scrive
        if cmd not in self.READ_CMDS and cmd not in self.moduli.letture() and not anteprima:
            self.publish_status()
            self._sugg_sporca()
        ms = int((time.monotonic() - t0) * 1000)
        if ms >= 400:
            self.log("Comando %s: %d ms" % (cmd, ms))
        if cmd not in ("metriche", "chat_registro"):
            self._misura("cmd:" + cmd, ms, bool(res.get("ok")))
        return res

    def metriche_dati(self, args):
        """Tempi dei comandi e dei modelli (dall'ultimo avvio e di oggi), uso dei modelli, come va la chat oggi."""
        oggi = date.today().isoformat()
        riep = self.metriche.riepilogo()[:40] if self.metriche is not None else []
        salvate = [dict(r) for r in self.db.all("SELECT voce, n, err, tot_ms, max_ms FROM metriche WHERE giorno=? "
                                                "ORDER BY tot_ms DESC LIMIT 40", (oggi,))]
        llm = [dict(r) for r in self.db.all("SELECT provider, n FROM llm_uso WHERE giorno=?", (oggi,))]
        per_via = {r["via"]: r["n"] for r in self.db.all("SELECT via, COUNT(*) n FROM chat_log WHERE quando>=? GROUP BY via", (oggi,))}
        esiti = {r["esito"]: r["n"] for r in self.db.all("SELECT esito, COUNT(*) n FROM chat_log WHERE quando>=? GROUP BY esito", (oggi,))}
        return {"dall_avvio": riep, "oggi_salvate": salvate, "modelli_oggi": llm,
                "chat_oggi_per_via": per_via, "chat_oggi_esiti": esiti}

    def ha_agenda(self, args):
        # solo i calendari noti, in sola lettura
        consentiti = [self.calendar_entity] + list(self.other_calendars or [])
        ent = [e for e in (args.get("entities") or []) if e in consentiti] or [self.calendar_entity]
        rx = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2})?$")
        a, b = str(args.get("start", "")), str(args.get("end", ""))
        if not (rx.match(a) and rx.match(b)):
            return {"ok": False, "data": None, "error": "Date non valide."}
        r = self.call_service("calendar/get_events", entity_id=ent, start_date_time=a, end_date_time=b)
        per = find_dict(r, lambda d: any(e in d for e in ent)) or {}
        return {"ok": True, "data": {e: per[e] for e in ent if e in per}, "error": None}

    def _eventi_prossimi(self, giorni):
        """Eventi dei prossimi giorni come (inizio, titolo): serve ai consigli. Solo lettura."""
        d0 = date.today()
        cal = [self.calendar_entity] + list(self.other_calendars or [])
        r = self.ha_agenda({"entities": cal, "start": d0.isoformat() + "T00:00:00",
                            "end": (d0 + timedelta(days=giorni)).isoformat() + "T00:00:00"})
        out = []
        for _ent, v in ((r.get("data") or {}) if r.get("ok") else {}).items():
            for e in (v or {}).get("events", []):
                out.append((str(e.get("start", "")), str(e.get("summary") or "")))
        return sorted(out)

    def on_cmd(self, event_name, data, kwargs=None):
        data = data or {}
        req_id = str(data.get("req_id", ""))
        cmd = str(data.get("cmd", ""))

        def esegui():
            try:
                res = self.run_cmd(cmd, data.get("args"))
            except Exception as e:
                self.log("Errore comando %s: %s" % (cmd, type(e).__name__))
                res = {"ok": False, "data": None, "error": "Errore interno, riprova."}
            self.fire_event("assistente_reply", req_id=req_id, ok=bool(res.get("ok")),
                            data=res.get("data"), error=res.get("error"))
        if cmd in COMANDI_LENTI or cmd in self.moduli.lenti():
            # i comandi lenti (Outlook, voce, chat) non devono bloccare gli altri, chat compresa
            threading.Thread(target=esegui, daemon=True).start()
        else:
            esegui()

    def on_http(self, data, **kwargs):
        """Endpoint REST /api/appdaemon/assistente (protetto da api_key di AppDaemon)."""
        data = data if isinstance(data, dict) else {}
        # La chiave viene controllata qui (non ci si affida solo ad AppDaemon): senza chiave configurata, chiuso.
        atteso = str(self.args.get("api_token") or "")
        dato = str(data.get("key") or "")
        if len(atteso) < 16 or not hmac.compare_digest(dato.encode(), atteso.encode()):
            return {"ok": False, "data": None, "error": "Accesso negato."}, 401
        cmd = str(data.get("cmd", ""))
        if not re.match(r"^[a-z_]{1,40}$", cmd):
            return {"ok": False, "data": None, "error": "Comando non valido."}, 400
        return self.run_cmd(cmd, data.get("args")), 200

    # --- persone con codice personale ------------------------------------
    @property
    def persone(self):
        p = self.__dict__.get("_persone")
        if p is None:
            p = api_utenti.Persone(self.assistant.db, str(self.args.get("profilo_id") or "principale"))
            self.__dict__["_persone"] = p
        return p

    def _persone_gestisci(self, data, ip=""):
        def entita(eid):
            return next((x for x in self._casa_tutte() if x["id"] == eid), None)

        def vapid():
            return push.chiave_pubblica(self.assistant.db) if push.cripto_disponibile() else None
        return api_utenti.gestisci(self.persone, self.run_cmd, data, ip, entita, vapid, self._inoltra_membro if self._istanza_configurata() else None)

    # --- Lio personale della partner (istanza con dati propri, vedi istanza.py) -----------------
    def _istanza_configurata(self):
        return bool(self.args.get("istanza_porta")) and len(str(self.args.get("istanza_segreto") or "")) >= istanza.SEGRETO_MIN

    def _inoltra_membro(self, cmd, args):
        """Dall'istanza di Riccardo all'istanza personale della persona 'membro' (gia' autenticata e con comando consentito)."""
        return istanza.chiama_istanza(self.args.get("istanza_porta"), self.args.get("istanza_segreto"), cmd, args)

    def _istanza_stato(self):
        conf = self._istanza_configurata()
        persona = next((p for p in self.persone.elenco() if p["ruolo"] == "membro" and not p["revocata"]), None)
        out = {"configurata": conf, "attiva": False, "persona": persona["nome"] if persona else None,
               "dispositivi": persona["dispositivi"] if persona else 0, "mail": None, "cloud": None}
        if conf:
            res, st = self._inoltra_membro("istanza_stato", {})
            if st == 200 and res.get("ok"):
                out.update(attiva=True, mail=res["data"].get("mail"), cloud=res["data"].get("cloud"))
        return out

    def _istanza_azione(self, azione):
        cosa = {"scollega_mail": "mail", "scollega_cloud": "cloud", "reset": "reset"}.get(azione)
        if not cosa:
            raise ValueError("Azione non valida.")
        if not self._istanza_configurata():
            raise ValueError("L'istanza personale non e' configurata.")
        res, st = self._inoltra_membro("istanza_scollega", {"cosa": cosa, "conferma": True})
        if st != 200 or not res.get("ok"):
            raise ValueError(res.get("error") or "Il Lio personale non risponde.")
        self.persone.audit(None, "istanza_" + azione, "", "ok")
        return res["data"]

    def _interno_notifica(self, dati, intestazioni, peer):
        """/interno: l'istanza personale chiede di avvisare LEI. Solo con il segreto, solo da questo computer."""
        return istanza.gestisci_notifica(self.persone, self.args.get("istanza_segreto"), intestazioni, dati)

    # istanza personale (lato sua):
    def _istanza_ingresso(self, dati, intestazioni, peer):
        def esegui(cmd, args):
            if cmd == "pagine_servi":     # solo l'istanza di Riccardo, col segreto: serve il link di una pagina di questa istanza
                return self.pagine_servi_interno(args)
            return self.run_cmd(cmd, args)
        return istanza.gestisci_istanza(esegui, self.args.get("istanza_segreto"), intestazioni, dati)

    FILE_COLLEGAMENTI = {"mail": ("token_outlook.json",), "cloud": ("token_gdrive.json", "token_onedrive.json", "rclone.conf")}

    def istanza_stato(self, args=None):
        d = self.data_dir
        return {"ok": True, "error": None, "data": {
            "mail": os.path.exists(os.path.join(d, "token_outlook.json")) or bool(self.gmail),
            "cloud": any(os.path.exists(os.path.join(d, f)) for f in self.FILE_COLLEGAMENTI["cloud"]),
            "profilo": str(self.args.get("profilo_id") or "")}}

    def istanza_scollega(self, args):
        """Toglie i collegamenti (token e configurazione) SOLO di questa istanza. «reset» toglie anche i segnalibri della posta."""
        args = args or {}
        cosa = str(args.get("cosa") or "")
        if args.get("conferma") is not True:
            return {"ok": False, "data": None, "error": "Serve la conferma."}
        if cosa not in ("mail", "cloud", "reset"):
            return {"ok": False, "data": None, "error": "Scelta non valida."}
        file = list(self.FILE_COLLEGAMENTI["mail"]) if cosa in ("mail", "reset") else []
        file += list(self.FILE_COLLEGAMENTI["cloud"]) if cosa in ("cloud", "reset") else []
        tolti = 0
        for f in file:
            pth = os.path.join(self.data_dir, os.path.basename(f))
            try:
                if os.path.exists(pth):
                    os.remove(pth)
                    tolti += 1
            except OSError:
                pass
        if cosa in ("mail", "reset"):
            for k in ("gmail_last_uid", "gmail_uidvalidity", "outlook_since"):
                self.db.kv_set(k, "")
        return {"ok": True, "error": None, "data": {"scollegati": tolti}}

    def on_http_persona(self, data, **kwargs):
        """Endpoint /api/appdaemon/lio. AppDaemon non passa l'indirizzo di chi chiama: vale il tetto globale dei tentativi.
        Meglio il server dedicato (persone_porta): vede l'indirizzo vero e non richiede l'api_key di AppDaemon."""
        return self._persone_gestisci(data if isinstance(data, dict) else {}, "")

    # --- azioni dalle notifiche -----------------------------------------
    def on_action(self, event_name, data, kwargs=None):
        try:
            action = (data or {}).get("action")
            if not map_action(action):
                return
            if self._ctl_gate_notifica(action):
                return
            res = self.assistant.handle_action(action, (data or {}).get("reply_text"))
            if res.get("event"):
                self.create_event(res["event"])
            if res.get("draft"):
                self.propose_draft(res["draft"])
            self.publish_status()
        except Exception as e:
            self.log("Errore azione: %s" % type(e).__name__)

    def create_event(self, ev):
        day = datetime.strptime(str(ev["scadenza"])[:10], "%Y-%m-%d").date()
        self.call_service("calendar/create_event", entity_id=self.calendar_entity,
                          summary=titolo_evento(ev["titolo"]), start_date=day.isoformat(),
                          end_date=(day + timedelta(days=1)).isoformat())

    def crea_evento_cal(self, titolo, giorno, ora=None, durata=60, luogo="", descrizione=""):
        """Evento nel calendario personale (mai negli altri): tutto il giorno, oppure con ora e durata. True se la richiesta e' partita."""
        try:
            d = datetime.strptime(str(giorno)[:10], "%Y-%m-%d").date()
            dati = {"entity_id": self.calendar_entity, "summary": titolo_evento(titolo)}
            if ora:
                inizio = datetime.strptime("%s %s" % (d.isoformat(), ora), "%Y-%m-%d %H:%M")
                dati["start_date_time"] = inizio.strftime("%Y-%m-%d %H:%M:%S")
                dati["end_date_time"] = (inizio + timedelta(minutes=int(durata or 60))).strftime("%Y-%m-%d %H:%M:%S")
            else:
                dati["start_date"] = d.isoformat()
                dati["end_date"] = (d + timedelta(days=1)).isoformat()
            if luogo:
                dati["location"] = luogo
            if descrizione:
                dati["description"] = descrizione
            self.call_service("calendar/create_event", **dati)
            return True
        except Exception as e:
            self.log("Errore evento in calendario: %s" % type(e).__name__)
            return False

    def _documento_evento(self, d):
        """Dopo documento_crea: l'evento (gia' confermato insieme al documento) entra nel calendario personale."""
        ev = d.get("evento")
        if not ev:
            return
        ok = self.crea_evento_cal(ev["titolo"], ev["data"], ev.get("ora"), ev.get("durata") or 60,
                                  ev.get("luogo") or "", ev.get("descrizione") or "")
        ev["creato"] = ok
        try:
            self.assistant.documento_evento_esito(d["id"], ok)
        except Exception as e:
            self.log("Errore esito evento documento: %s" % type(e).__name__)

    def propose_draft(self, d):
        """Dopo 'Modifica': rimanda la bozza rifatta con gli stessi pulsanti."""
        acts = [
            {"action": "SEND_%d" % d["id"], "title": "Invia"},
            {"action": "EDIT_%d" % d["id"], "title": "Modifica", "behavior": "textInput"},
            {"action": "DISCARD_%d" % d["id"], "title": "Scarta", "destructive": True},
        ]
        if self.notify("Bozza: %s" % d["titolo"], d["testo"], acts, tag="draft_%d" % d["id"]):
            self.assistant.mark_draft_notified(d["id"])

    def publish_status(self):
        if self._membro:
            return              # il sensore e' di Riccardo: l'istanza personale non scrive in Home Assistant
        try:
            st = self.assistant.status()
            self.set_state("sensor.assistente_riepilogo", state=str(st.get("aperte", 0)),
                           attributes=st)
        except Exception as e:
            self.log("Errore stato: %s" % type(e).__name__)
