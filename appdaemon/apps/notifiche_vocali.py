from urllib.parse import quote

import appdaemon.plugins.hass.hassapi as hass
from presence_utils import tv_accesa as tv_accesa_util


class NotificheVocali(hass.Hass):
    """
    Annuncia via TTS sugli altoparlanti di casa (Sonos + gli altri media_player
    del gruppo "Tutta la casa") le notifiche importanti, quando Riccardo è in
    casa - comodo se il telefono è in un'altra stanza o in silenzioso.

    Aggiunta 2026-09-23 su richiesta di Riccardo: "utilizza Sonos per farmi
    arrivare le notifiche quando sono a casa". Uso la stessa lista di
    altoparlanti già usata da finestre_clima.py (_annuncia_tts), per
    coerenza con quello che è già stato testato e funziona in questa casa.

    Volume scelto in base al contesto (vedi packages/notifiche_vocali_helpers.yaml,
    regolabili da dashboard senza toccare il codice):
      - fascia oraria 22:00-6:00 -> volume basso SEMPRE (default 13%),
        qualunque sia lo stato di input_boolean.dormendo o delle finestre
        (FIX 2026-09-26 su richiesta di Riccardo: prima questo volume
        basso scattava solo se "dormendo" era acceso, quindi se eri
        ancora sveglio dopo le 22 senza aver attivato "dormendo" il
        volume restava quello di giorno/finestre. Ora la fascia oraria
        ha sempre la precedenza, indipendentemente da "dormendo").
      - altrimenti finestra aperta in cucina o soggiorno -> volume più
        alto (default 30%): più rumore di fondo da coprire.
      - altrimenti "giorno" -> volume medio (default 25%).

    FIX 2026-09-25 su richiesta di Riccardo: se la TV (media_player.tv) è
    accesa, non deve arrivare NESSUNA notifica sugli altoparlanti Sonos
    del salotto (si sovrapporrebbero all'audio della TV) - l'annuncio va
    SOLO sui due diffusori Google Cast di camera e bagno
    (my_bedroom_speaker_2, bathroom_speaker_2), a volume fisso 60%,
    ignorando la logica giorno/notte/finestre in quel caso - Riccardo ha
    confermato 2026-09-26 che questo vale ANCHE tra le 22 e le 6 (con TV
    accesa in quella fascia resta 60%, non scende a 13%).

    AGGIUNTA 2026-12-08 (canale voce di Lio): l'evento puo' portare, oltre a
    `messaggio`, anche
      - `altoparlanti`: lista di media_player scelti da Lio (Impostazioni >
        Come ti avviso). Gli non raggiungibili vengono saltati. Con la TV
        accesa restano comunque solo quelli di camera e bagno.
      - `volume`: 5-80, vale di giorno; di notte resta il volume basso.
      - `prova`: true = prova dal pannello (ignora "dormendo" e il doppione).
    Senza questi campi funziona come prima. Se un altoparlante di default
    (le voci Music Assistant *_2) non risponde, uso la voce nativa dello
    stesso dispositivo. Sonos: annuncio con announce=true (abbassa la musica
    e la riprende); Google Cast: tts/speak come sempre. Stesso testo entro
    90 secondi: una volta sola.

    Come usarla da un'automazione o script YAML: basta fare
        - event: notifica_vocale_casa
          event_data:
            messaggio: "Testo da annunciare"
    Non serve altro: questa app pensa da sola a capire se sei in casa, se
    la TV è accesa, quale volume usare, e su quali altoparlanti.
    """

    # Stessa lista di finestre_clima.py::_annuncia_tts - altoparlanti
    # "reali" (Sonos) + le voci music_assistant equivalenti, già verificate
    # funzionanti in questa casa. Usata quando la TV è spenta.
    #
    # FIX 2026-09-26 (episodio "musica ripartita da sola dopo la notifica
    # di fine ciclo della lavatrice"): rimossa "media_player.living_room_living_room"
    # (la barra Sonos nativa, il "Sonos Beam" del salotto) da questa lista.
    # È il sospettato principale: quando Sonos interrompe la riproduzione
    # per un annuncio TTS e poi lo termina, a volte ripristina da solo
    # quello che c'era in coda prima (musica lasciata in pausa, magari a
    # volume alto) - un comportamento nativo di Sonos, non un'automazione
    # di questa casa.
    #
    # FIX 2026-09-26 (bis): rimosso anche "media_player.living_room".
    # Dal registro entità di Home Assistant risulta che è lo STESSO
    # identico dispositivo fisico di "living_room_living_room" (stesso
    # unique_id RINCON_48A6B8324EF701400) - solo esposto una seconda volta
    # tramite l'integrazione Music Assistant invece che quella Sonos
    # nativa. Escludere solo il primo alias non isolava nulla: gli
    # annunci continuavano comunque a passare sulla stessa barra Sonos
    # tramite questo secondo nome.
    #
    # FIX 2026-09-28 (episodio confermato nei log del 25-26/09): rimossi
    # anche "media_player.all" e "media_player.sala_bagno". Erano rimasti
    # apposta su richiesta di Riccardo di non isolare troppo gli annunci,
    # ma sono gruppi Music Assistant che includono comunque la barra
    # Sonos come membro - un annuncio su questi gruppi la interrompe
    # esattamente come un annuncio diretto. Nei log del 26/09 mattina
    # (dopo la notifica di fine ciclo lavatrice delle 7:10) si vedono due
    # riavvii "fantasma" della barra Sonos (7:19:02 e 7:32:43) SENZA
    # nessun context_id, cioè senza che nessuna automazione li abbia
    # comandati - la prova che il problema passava ancora dal gruppo
    # "all"/"sala_bagno". Restano quindi solo altoparlanti che non
    # toccano fisicamente la barra Sonos: camera, bagno (Google Cast) e
    # living_room_2 (bridge AirPlay separato, non lo stesso hardware).
    ALTOPARLANTI = [
        "media_player.my_bedroom_speaker_2",
        "media_player.bathroom_speaker_2",
    ]

    # Con la TV accesa, annuncio solo qui (Google Cast, camera e bagno),
    # per non sovrapporsi all'audio della TV in salotto.
    ALTOPARLANTI_TV_ACCESA = [
        "media_player.my_bedroom_speaker_2",
    ]
    VOLUME_TV_ACCESA = 60
    ENTITA_TV = "media_player.tv"
    # Altoparlanti Sonos nativi (annuncio con announce) e Cast ammessi con la TV accesa
    SONOS = ("media_player.sonos_roam", "media_player.living_room_living_room")
    CAST_CON_TV = ("media_player.my_bedroom_speaker", "media_player.my_bedroom_speaker_2")
    DOPPIONE_SECONDI = 90

    # Finestre che, se aperte, alzano il volume (più rumore di fondo):
    # cucina e soggiorno, come indicato da Riccardo.
    SENSORI_FINESTRE_RUMORE = (
        "binary_sensor.finestra_cucina",
        "binary_sensor.finestra_soggiorno",
    )

    def initialize(self):
        self.person_entity = self.args.get("person_entity", "person.rl_home")
        self.tts_entity = self.args.get("tts_entity", "tts.google_ai_tts")
        self.h_abilitate = "input_boolean.notifiche_vocali_abilitate"
        self.h_volume_notte = "input_number.notifiche_vocali_volume_notte"
        self.h_volume_giorno = "input_number.notifiche_vocali_volume_giorno"
        self.h_volume_finestre = "input_number.notifiche_vocali_volume_finestre_aperte"

        self._ultimo = (None, None)
        self.listen_event(self.on_notifica_vocale, "notifica_vocale_casa")

    def on_notifica_vocale(self, event_name, data, kwargs):
        messaggio = (data or {}).get("messaggio")
        if not messaggio:
            self.log("notifica_vocale_casa ricevuto senza 'messaggio', ignorato.",
                      level="WARNING")
            return

        if self.get_state(self.h_abilitate) == "off":
            return

        if (self.get_state(self.person_entity) != "home"
                and self.get_state("device_tracker.rics_iphone") != "home"):
            return  # Riccardo non è in casa: niente da annunciare

        prova = (data or {}).get("prova") is True
        # Dopo "Buonanotte" (dormendo acceso) nessun annuncio vocale
        if not prova and self.get_state("input_boolean.dormendo") == "on":
            self.log("Notifica vocale saltata: dormendo/buonanotte attivo.", level="DEBUG")
            return

        # Stesso testo di poco fa (es. Lio e un'automazione per lo stesso evento): una volta sola
        adesso = self.datetime()
        if not prova and self._ultimo[0] == messaggio and self._ultimo[1] is not None \
                and 0 <= (adesso - self._ultimo[1]).total_seconds() < self.DOPPIONE_SECONDI:
            self.log("Notifica vocale saltata: doppione.", level="DEBUG")
            return
        self._ultimo = (messaggio, adesso)

        scelti = self._lista((data or {}).get("altoparlanti"))
        tv_accesa = tv_accesa_util(self)
        if tv_accesa:
            base = [p for p in scelti if p in self.CAST_CON_TV] or list(self.ALTOPARLANTI_TV_ACCESA)
            altoparlanti = self._raggiungibili(base)
            volume = self.VOLUME_TV_ACCESA / 100
        else:
            altoparlanti = self._raggiungibili(scelti or list(self.ALTOPARLANTI))
            volume = self._volume_scelto((data or {}).get("volume")) / 100

        if not altoparlanti:
            self.log("Notifica vocale: nessun altoparlante raggiungibile, salto.", level="WARNING")
            return

        for player in altoparlanti:
            try:
                self.call_service("media_player/volume_set", entity_id=player, volume_level=volume)
                self._parla(player, messaggio)
            except Exception as e:
                self.log(f"Notifica vocale: altoparlante {player} non disponibile ({e}), salto.",
                          level="DEBUG")

        self.log(f"Notifica vocale annunciata (TV accesa={tv_accesa}, volume {int(volume*100)}%, "
                  f"altoparlanti {altoparlanti}): {messaggio}")

    @staticmethod
    def _lista(v):
        if not isinstance(v, list):
            return []
        return [str(x) for x in v if str(x).startswith("media_player.")][:8]

    def _raggiungibile(self, entity_id):
        return self.get_state(entity_id) not in (None, "unavailable", "unknown")

    def _raggiungibili(self, elenco):
        """Per ognuno: se non risponde provo la voce nativa dello stesso dispositivo (senza il suffisso _2/_3)."""
        out = []
        for p in elenco:
            scelta = None
            for c in (p, p.rsplit("_", 1)[0] if p[-2:] in ("_2", "_3") else None):
                if c and self._raggiungibile(c):
                    scelta = c
                    break
            if scelta and scelta not in out:
                out.append(scelta)
        return out

    def _volume_scelto(self, richiesto):
        base = self._volume_da_usare()
        try:
            r = float(richiesto)
        except (TypeError, ValueError):
            return base
        if not 5 <= r <= 80:
            return base
        ora = self.datetime().hour
        if ora >= 22 or ora < 6 or self.get_state("input_boolean.dormendo") == "on":
            return min(r, base)      # di notte il volume resta basso comunque
        return r

    def _parla(self, player, messaggio):
        if player in self.SONOS or "sonos" in player:
            # Sonos: announce=true abbassa la musica e la riprende, senza interromperla
            try:
                self.call_service(
                    "media_player/play_media", entity_id=player, media_content_type="music",
                    media_content_id="media-source://tts/%s?message=%s" % (self.tts_entity, quote(messaggio)),
                    announce=True)
                return
            except Exception as e:
                self.log(f"Notifica vocale: announce su {player} non riuscito ({e}), provo tts/speak.", level="DEBUG")
        self.call_service("tts/speak", entity_id=self.tts_entity, media_player_entity_id=player, message=messaggio)

    def _volume_da_usare(self):
        # FIX 2026-09-26 su richiesta di Riccardo: tra le 22:00 e le 6:00
        # il volume basso ("notte", default 13%) si applica SEMPRE, a
        # prescindere da input_boolean.dormendo e dalle finestre aperte -
        # prima scattava solo con "dormendo" acceso, quindi restare
        # svegli dopo le 22 senza attivarlo lasciava il volume a
        # giorno/finestre (25-30%). La fascia oraria ha ora la precedenza
        # assoluta su tutto il resto (tranne il caso TV accesa, gestito
        # separatamente in on_notifica_vocale).
        ora = self.datetime().hour
        if ora >= 22 or ora < 6:
            return self._float(self.h_volume_notte, 10)
        if ora < 10:
            # mattina: mai alto appena svegli
            return min(12, self._float(self.h_volume_giorno, 18))

        # FIX 2026-09-23: "dormendo" acceso ha comunque la precedenza
        # sulle finestre anche fuori dalla fascia 22-6 (es. un pisolino
        # pomeridiano) - di notte/riposo il volume basso serve a non
        # disturbare, non deve saltare a 30 solo perche' una finestra e'
        # aperta. Il volume "finestre aperte" (30) vale solo altrimenti,
        # quando serve coprire piu' rumore di fondo.
        if self.get_state("input_boolean.dormendo") == "on":
            return self._float(self.h_volume_notte, 13)
        finestra_aperta = any(
            self.get_state(sensore) == "on" for sensore in self.SENSORI_FINESTRE_RUMORE
        )
        if finestra_aperta:
            return self._float(self.h_volume_finestre, 30)
        return self._float(self.h_volume_giorno, 25)

    def _float(self, entity_id, default):
        try:
            return float(self.get_state(entity_id))
        except (TypeError, ValueError):
            return default
