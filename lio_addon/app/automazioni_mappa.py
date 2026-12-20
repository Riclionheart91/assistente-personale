"""Mappa dichiarativa dei motori di casa -> helper di Home Assistant che li regolano. Solo dati (nessuna logica).

Generata leggendo i package del Pi (packages/*_helpers.yaml): ogni motore (AppDaemon o automazioni YAML) e' regolato da
input_number / input_boolean / input_select / input_datetime / input_text. Lio cambia SOLO queste entita'.
I flag `delicato` (sorveglianza, telecamere, Frigate, privacy) richiedono la conferma rafforzata (conferma_delicata).
Serrature, cancelli, garage, allarmi veri: mai in questa mappa."""

TIPI = ('numero', 'interruttore', 'scelta', 'orario', 'testo')


def N(e, nome, gruppo, unita, lo, hi, step, desc='', **k):
    return dict(entity=e, nome=nome, gruppo=gruppo, tipo='numero', unita=unita, min=lo, max=hi, step=step, descrizione=desc, **k)


def B(e, nome, gruppo, desc='', **k):
    return dict(entity=e, nome=nome, gruppo=gruppo, tipo='interruttore', descrizione=desc, **k)


def S(e, nome, gruppo, opzioni, desc='', **k):
    return dict(entity=e, nome=nome, gruppo=gruppo, tipo='scelta', opzioni=list(opzioni), descrizione=desc, **k)


def T(e, nome, gruppo, desc='', **k):
    return dict(entity=e, nome=nome, gruppo=gruppo, tipo='orario', descrizione=desc, **k)


def X(e, nome, gruppo, desc='', **k):
    return dict(entity=e, nome=nome, gruppo=gruppo, tipo='testo', descrizione=desc, **k)


def _stanza_estate(n, N_):
    g = N_
    p = n.lower()
    return [
        N('input_number.clima_%s_temp_comfort' % p, 'Temperatura comfort (a casa)', g, '°C', 22, 30, 0.5, 'Obiettivo quando sei in casa.'),
        N('input_number.clima_%s_temp_minima' % p, 'Temperatura minima assoluta', g, '°C', 20, 28, 0.5),
        N('input_number.clima_%s_temp_risparmio_fuori_casa' % p, 'Temperatura risparmio (fuori casa)', g, '°C', 24, 30, 0.5),
        N('input_number.clima_%s_soglia_sicurezza_casa' % p, 'Soglia di sicurezza (in casa)', g, '°C', 24, 32, 0.5),
        N('input_number.clima_%s_soglia_sicurezza_fuori' % p, 'Soglia di sicurezza (fuori casa)', g, '°C', 26, 34, 0.5, 'Tetto di caldo per la gatta quando sei fuori.'),
        N('input_number.clima_%s_umidita_max' % p, 'Umidità massima', g, '%', 40, 70, 1),
        N('input_number.clima_%s_isteresi_minuti' % p, 'Isteresi anti-sbalzi', g, 'min', 0, 60, 1, 'Evita accensioni e spegnimenti ravvicinati.'),
        N('input_number.clima_%s_boost_rientro_durata_minuti' % p, 'Durata raffreddamento rapido al rientro', g, 'min', 5, 60, 5),
        N('input_number.clima_%s_margine_emergenza_finestra_aperta' % p, 'Margine emergenza con finestra aperta', g, '°C', 0, 10, 0.5),
        N('input_number.clima_%s_soglia_accensione_prolungata' % p, 'Soglia accensione prolungata', g, '°C', 26, 34, 0.5),
        N('input_number.clima_%s_ore_minime_sopra_soglia' % p, 'Ore minime sopra soglia prima di accendere', g, 'h', 0, 24, 1),
        B('input_boolean.clima_%s_sicurezza_attiva' % p, 'Protezione caldo attiva', g),
    ]


def _stanza_inverno(n, N_):
    g = N_
    p = n.lower()
    return [
        B('input_boolean.clima_%s_invernale_abilitato' % p, 'Riscaldamento abilitato', g),
        N('input_number.clima_%s_invernale_temp_giorno' % p, 'Temperatura di giorno', g, '°C', 16, 22, 0.5),
        N('input_number.clima_%s_invernale_temp_notte' % p, 'Temperatura di notte', g, '°C', 14, 20, 0.5),
        N('input_number.clima_%s_invernale_soglia_fuori_casa' % p, 'Soglia anti-freddo (fuori casa)', g, '°C', 10, 18, 0.5),
        N('input_number.clima_%s_invernale_soglia_emergenza' % p, 'Soglia emergenza condizionatore', g, '°C', 12, 19, 0.5),
        N('input_number.clima_%s_invernale_temp_target_emergenza' % p, 'Target emergenza condizionatore', g, '°C', 16, 21, 0.5),
        N('input_number.clima_%s_invernale_margine_comfort' % p, 'Margine comfort per le notifiche', g, '°C', 0.5, 4, 0.5),
        N('input_number.clima_%s_invernale_soglia_minima_ventilazione' % p, 'Soglia minima dopo ventilazione', g, '°C', 14, 24, 0.5),
    ]


MOTORI = [
    dict(id='clima_estate', nome='Clima estate', icona='❄️', gruppo='Clima',
         descrizione='Raffrescamento, risparmio fuori casa e protezione dal caldo (maggio-settembre).',
         interruttore='input_boolean.clima_automazione_attiva', regole=(), delicato=False,
         parametri=[
             B('input_boolean.clima_automazione_attiva', 'Automazione clima attiva', 'Generale', 'Interruttore generale del clima automatico.'),
             N('input_number.clima_meteo_soglia_temp', 'Soglia temperatura previsioni', 'Generale', '°C', 20, 35, 0.5),
             N('input_number.clima_attesa_rientro_minuti', 'Attesa dopo il rientro WiFi', 'Generale', 'min', 0, 30, 1),
             N('input_number.clima_conferma_presenza_minuti', 'Minuti di conferma prima di darti fuori casa', 'Generale', 'min', 0, 30, 1),
             N('input_number.clima_volume_tts', 'Volume annunci', 'Generale', '%', 0, 100, 5),
             T('input_datetime.clima_notifiche_orario_chiusura', 'Orario chiusura finestra notifiche', 'Generale'),
         ] + _stanza_estate('Alaska', 'Alaska') + _stanza_estate('Pingu', 'Pingu')),
    dict(id='clima_inverno', nome='Clima inverno', icona='🔥', gruppo='Clima',
         descrizione='Riscaldamento, anti-freddo fuori casa ed emergenza (ottobre-aprile).',
         interruttore='input_boolean.clima_invernale_automazione_attiva',
         regole=('clima_spegni_partenza', 'clima_accendi_ritorno'), delicato=False,
         parametri=[
             B('input_boolean.clima_invernale_automazione_attiva', 'Automazione invernale attiva', 'Generale'),
             B('input_boolean.clima_centralizzato_attivo', 'Riscaldamento centralizzato attivo', 'Generale'),
         ] + _stanza_inverno('Alaska', 'Alaska') + _stanza_inverno('Pingu', 'Pingu')),
    dict(id='tapparelle', nome='Tapparelle', icona='🪟', gruppo='Casa',
         descrizione='Chiusura col sole, pioggia e vento; apertura alla sveglia; notte.',
         interruttore='input_boolean.tapparelle_automazione_attiva',
         regole=('tapparelle_', 'sicurezza_finestre_chiusura_automatica'), delicato=False,
         parametri=[
             B('input_boolean.tapparelle_automazione_attiva', 'Automazione generale attiva', 'Generale'),
             B('input_boolean.tapparelle_camera_abilitato', 'Camera da letto abilitata', 'Generale'),
             B('input_boolean.tapparelle_cucina_abilitato', 'Cucina abilitata', 'Generale'),
             B('input_boolean.tapparelle_pioggia_abilitato', 'Protezione pioggia abilitata', 'Generale'),
             B('input_boolean.tapparelle_apertura_sveglia_abilitato', 'Apri alla sveglia', 'Generale'),
             B('input_boolean.notte_tapparelle', 'Blocco notte attivo', 'Generale', 'Tiene ferme le tapparelle durante la notte.'),
             B('input_boolean.dormendo', 'Sto dormendo / Buonanotte', 'Generale'),
             N('input_number.tapparelle_posizione_chiusura_sole', 'Posizione contro il sole', 'Posizioni', '%', 0, 100, 5, '0 = chiusa, 100 = aperta.'),
             N('input_number.tapparelle_posizione_chiusura_notte', 'Posizione di notte', 'Posizioni', '%', 0, 100, 5),
             N('input_number.tapparelle_posizione_apertura', 'Posizione aperta', 'Posizioni', '%', 0, 100, 5),
             N('input_number.tapparelle_posizione_chiusura_pioggia', 'Posizione con pioggia', 'Posizioni', '%', 0, 100, 5),
             N('input_number.tapparelle_posizione_chiusura_vento', 'Posizione con vento forte', 'Posizioni', '%', 0, 100, 5),
             N('input_number.tapparelle_camera_azimuth_min', 'Camera: azimut sole minimo', 'Sole', '°', 0, 360, 5),
             N('input_number.tapparelle_camera_azimuth_max', 'Camera: azimut sole massimo', 'Sole', '°', 0, 360, 5),
             N('input_number.tapparelle_cucina_azimuth_min', 'Cucina: azimut sole minimo', 'Sole', '°', 0, 360, 5),
             N('input_number.tapparelle_cucina_azimuth_max', 'Cucina: azimut sole massimo', 'Sole', '°', 0, 360, 5),
             N('input_number.tapparelle_elevazione_minima', 'Elevazione minima del sole', 'Sole', '°', 0, 90, 1),
             N('input_number.tapparelle_temp_minima_chiusura', 'Temperatura esterna minima per chiudere', 'Sole', '°C', 10, 40, 0.5),
             N('input_number.tapparelle_temp_stanza_soglia', 'Temperatura stanza per chiudere', 'Sole', '°C', 22, 34, 0.5),
             N('input_number.tapparelle_nuvolosita_massima', 'Nuvolosità massima', 'Sole', '%', 0, 100, 5),
             N('input_number.tapparelle_cucina_sporto_tetto_m', 'Sporto del tetto (cucina)', 'Geometria', 'm', 0, 3, 0.05),
             N('input_number.tapparelle_cucina_altezza_finestra_m', 'Altezza finestra sotto lo sporto (cucina)', 'Geometria', 'm', 0.5, 4, 0.1),
             N('input_number.tapparelle_pioggia_soglia_mm', 'Soglia pioggia', 'Meteo', 'mm', 0, 5, 0.1),
             N('input_number.tapparelle_pioggia_velocita_caduta_ms', 'Velocità caduta pioggia', 'Meteo', 'm/s', 3, 10, 0.5),
             N('input_number.tapparelle_vento_soglia_kmh', 'Soglia vento per chiudere', 'Meteo', 'km/h', 20, 100, 5),
         ]),
    dict(id='sveglia', nome='Sveglia', icona='⏰', gruppo='Casa',
         descrizione='Musica e tapparelle al risveglio, speaker e playlist.',
         interruttore=None, regole=('sveglia_',), delicato=False,
         parametri=[
             N('input_number.sveglia_timeout_minuti', 'Minuti prima della musica', 'Generale', 'min', 1, 60, 1),
             N('input_number.sveglia_volume_musica', 'Volume musica', 'Generale', '%', 0, 100, 5),
             N('input_number.sveglia_step2_ritardo_minuti', 'Ritardo secondo passo', 'Generale', 'min', 1, 30, 1),
             N('input_number.sveglia_step2_posizione_camera', 'Posizione tapparella camera (secondo passo)', 'Generale', '%', 0, 100, 5),
             S('input_select.sveglia_playlist', 'Playlist', 'Musica', ['Buongiorno', 'Relax', 'Energia', 'Taylor+Harry', 'Personalizzata (usa testo sorgente)']),
             X('input_text.sveglia_sorgente_musica', 'Sorgente musica', 'Musica'),
             B('input_boolean.sveglia_usa_google_sdk', 'Musica in camera via Google Assistant', 'Musica'),
             B('input_boolean.sveglia_speaker_camera', 'Speaker camera da letto', 'Speaker'),
             B('input_boolean.sveglia_speaker_salotto', 'Speaker salotto', 'Speaker'),
             B('input_boolean.sveglia_speaker_bagno', 'Speaker bagno', 'Speaker'),
             B('input_boolean.sveglia_speaker_tutta_casa', 'Tutta la casa', 'Speaker'),
             T('input_datetime.sveglia_controllo_mancato_orario', 'Controllo sveglia mancata (feriali)', 'Controlli'),
             T('input_datetime.sveglia_controllo_mancato_orario_weekend', 'Controllo sveglia mancata (weekend)', 'Controlli'),
         ]),
    dict(id='vacanza', nome='Vacanza', icona='🏖️', gruppo='Casa',
         descrizione='Casa in ferie: boiler spento e movimenti casuali di tapparelle.',
         interruttore='input_boolean.modalita_vacanza', regole=('vacanza_',), delicato=False,
         parametri=[
             B('input_boolean.modalita_vacanza', 'Modalità vacanza', 'Generale'),
             N('input_number.vacanza_movimento_random_min_ore', 'Intervallo minimo tra i movimenti', 'Movimenti', 'h', 0.5, 12, 0.5),
             N('input_number.vacanza_movimento_random_max_ore', 'Intervallo massimo tra i movimenti', 'Movimenti', 'h', 0.5, 12, 0.5),
         ]),
    dict(id='notifiche_vocali', nome='Notifiche vocali', icona='🔊', gruppo='Voce',
         descrizione='Annunci sugli altoparlanti di casa, volumi per orario, riepiloghi a voce.',
         interruttore='input_boolean.notifiche_vocali_abilitate', regole=('musica_limite_notturno', 'tv_accesa_ferma_musica'), delicato=False,
         parametri=[
             B('input_boolean.notifiche_vocali_abilitate', 'Annunci vocali abilitati', 'Generale'),
             N('input_number.notifiche_vocali_volume_notte', 'Volume di notte', 'Volumi', '%', 0, 100, 1),
             N('input_number.notifiche_vocali_volume_giorno', 'Volume di giorno', 'Volumi', '%', 0, 100, 1),
             N('input_number.notifiche_vocali_volume_finestre_aperte', 'Volume con finestre aperte', 'Volumi', '%', 0, 100, 1),
             N('input_number.musica_limite_notturno_percento', 'Limite volume musica notturno', 'Volumi', '%', 0, 100, 5),
             B('input_boolean.riepilogo_mattina_attivo', 'Riepilogo mattutino', 'Riepiloghi'),
             B('input_boolean.riepilogo_sera_attivo', 'Riepilogo serale', 'Riepiloghi'),
             B('input_boolean.riepilogo_voce_attiva', 'Riepilogo anche a voce', 'Riepiloghi'),
             T('input_datetime.riepilogo_ora_mattina', 'Orario riepilogo mattutino', 'Riepiloghi'),
             T('input_datetime.riepilogo_ora_sera', 'Orario riepilogo serale', 'Riepiloghi'),
         ]),
    dict(id='sorveglianza', nome='Sorveglianza', icona='🛡️', gruppo='Sicurezza',
         descrizione='Modalità «fuori casa»: attiva telecamere e rilevamenti quando la casa è vuota.',
         interruttore='input_boolean.presenza_video', regole=('sorveglianza_',), delicato=True,
         parametri=[
             B('input_boolean.presenza_video', "Modalità 'fuori casa' (Sorveglianza)", 'Generale', 'Accende o spegne la sorveglianza di tutta la casa.', delicato=True),
         ]),
    dict(id='telecamere', nome='Telecamere', icona='📹', gruppo='Sicurezza',
         descrizione='Frigate, registrazione, rilevamento movimento, privacy e infrarossi.',
         interruttore=None, regole=('frigate_', 'camera_soggiorno_', 'sicurezza_camera_', 'sicurezza_persona_'), delicato=True,
         parametri=[
             B('input_boolean.soggiorno_telecamera_attiva', 'Soggiorno: telecamera attiva (Frigate)', 'Frigate', delicato=True),
             B('input_boolean.cucina_telecamera_attiva', 'Cucina: telecamera attiva (Frigate)', 'Frigate', delicato=True),
             B('switch.soggiorno_video_1_registrazione_video', 'Soggiorno: registrazione video', 'Telecamera soggiorno', delicato=True),
             B('switch.soggiorno_video_1_tracciamento_del_movimento', 'Soggiorno: tracciamento movimento', 'Telecamera soggiorno', delicato=True),
             B('switch.soggiorno_video_1_allarme_di_movimento', 'Soggiorno: allarme di movimento', 'Telecamera soggiorno', delicato=True),
         ]),
    dict(id='gatto', nome='Gatto', icona='🐱', gruppo='Casa',
         descrizione='Rilevamenti del comportamento del gatto (suoni, tavolo, graffi) e report giornaliero.',
         interruttore=None, regole=('cat_',), delicato=False, parametri=[]),
    dict(id='finestre', nome='Finestre', icona='🚪', gruppo='Casa',
         descrizione='Avvisi se esci con le finestre aperte.',
         interruttore=None, regole=('sicurezza_finestre_',), delicato=False, parametri=[]),
    dict(id='elettrodomestici', nome='Elettrodomestici', icona='🧺', gruppo='Casa',
         descrizione='Avvisi di fine ciclo di lavatrice, asciugatrice e lavastoviglie.',
         interruttore=None, regole=('notifica_fine_ciclo_',), delicato=False,
         parametri=[
             N('input_number.lavatrice_program_duration', 'Lavatrice: durata programma', 'Durate', 'min', 0, 600, 1),
             N('input_number.asciugatrice_program_duration', 'Asciugatrice: durata programma', 'Durate', 'min', 0, 600, 1),
         ]),
    dict(id='monitor_connessione', nome='Connessione internet', icona='📡', gruppo='Sistema',
         descrizione='Avvisi su cadute di rete e report settimanale.',
         interruttore=None, regole=('monitor_connessione_',), delicato=False, parametri=[]),
]
