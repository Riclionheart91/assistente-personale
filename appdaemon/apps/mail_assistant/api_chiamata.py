"""Chiamata continua (prova): la voce di Lio arriva da un motore TTS di Home Assistant e il microfono resta aperto,
come in una telefonata. Qui il lato server: scelta del motore, interruttore e sintesi di una frase alla volta.
Il testo da pronunciare va solo al motore scelto dall'utente (consiglio: uno locale, es. Piper); niente e' salvato."""
import base64
import json
import os
import re
import urllib.request

import flusso as FL
from moduli import Comando, Modulo, LETTURA, SCRITTURA

KV_ATTIVA = 'chiamata_continua'
KV_TTS = 'tts_chiamata'
KV_FLUSSO = 'chiamata_flusso'      # «dico cosa sto facendo»: spento di default
MAX_TESTO = 400
MAX_AUDIO = 4 * 1024 * 1024
RX_TTS = re.compile(r'^tts\.[a-z0-9_]{1,60}$')
BASE = 'http://supervisor/core'


class ChiamataMixin:
    def _tts_motori(self):
        try:
            stati = self.get_state('tts')
        except Exception as e:      # noqa: BLE001
            self.log('chiamata: motori TTS non letti: %s' % type(e).__name__)
            return []
        if isinstance(stati, dict):
            return sorted(k for k in stati if RX_TTS.match(str(k)))
        return sorted(str(x.get('entity_id')) for x in (stati or []) if isinstance(x, dict) and RX_TTS.match(str(x.get('entity_id') or '')))

    def voce_continua_stato(self, args=None):
        tts = self.db.kv_get(KV_TTS) or ''
        attiva = self.db.kv_get(KV_ATTIVA) == '1'
        return {'ok': True, 'error': None, 'data': {
            'attiva': attiva, 'tts': tts, 'motori': self._tts_motori(), 'pronta': bool(attiva and tts)}}

    def voce_continua_imposta(self, args):
        a = args or {}
        if 'attiva' in a:
            if not isinstance(a['attiva'], bool):
                return {'ok': False, 'data': None, 'error': 'Valore non valido.'}
            self.db.kv_set(KV_ATTIVA, '1' if a['attiva'] else '0')
        if 'tts' in a:
            t = str(a['tts'] or '')
            if t and (not RX_TTS.match(t) or t not in self._tts_motori()):
                return {'ok': False, 'data': None, 'error': 'Motore vocale non trovato in Home Assistant.'}
            self.db.kv_set(KV_TTS, t)
        return self.voce_continua_stato()

    def voce_parla(self, args):
        """Una frase -> audio (mp3/wav in base64). Solo con la chiamata continua accesa e un motore scelto."""
        a = args or {}
        testo = re.sub(r'\s+', ' ', str(a.get('testo') or '')).strip()[:MAX_TESTO]
        motore = self.db.kv_get(KV_TTS) or ''
        if self.db.kv_get(KV_ATTIVA) != '1' or not RX_TTS.match(motore):
            return {'ok': False, 'data': None, 'error': 'La chiamata continua non è attiva: scegli il motore vocale in Impostazioni.'}
        if not testo:
            return {'ok': False, 'data': None, 'error': 'Niente da dire.'}
        tok = os.environ.get('SUPERVISOR_TOKEN', '').strip()
        if not tok:
            return {'ok': False, 'data': None, 'error': 'Home Assistant non raggiungibile.'}
        try:
            body = json.dumps({'engine_id': motore, 'message': testo, 'language': 'it'}).encode()
            rq = urllib.request.Request(BASE + '/api/tts_get_url', body, {'Authorization': 'Bearer ' + tok, 'Content-Type': 'application/json'})
            with urllib.request.urlopen(rq, timeout=20) as r:  # noqa: S310
                url = json.loads(r.read().decode()).get('path') or ''
            if not url.startswith('/api/tts_proxy/'):
                return {'ok': False, 'data': None, 'error': 'Il motore vocale non ha risposto.'}
            with urllib.request.urlopen(urllib.request.Request(BASE + url, headers={'Authorization': 'Bearer ' + tok}), timeout=30) as r:  # noqa: S310
                mime = (r.headers.get('Content-Type') or 'audio/mpeg').split(';')[0].strip()
                audio = r.read(MAX_AUDIO + 1)
        except Exception as e:      # noqa: BLE001
            self.log('chiamata: sintesi non riuscita: %s' % type(e).__name__)
            return {'ok': False, 'data': None, 'error': 'Non riesco a generare la voce adesso.'}
        if not audio or len(audio) > MAX_AUDIO or not mime.startswith('audio/'):
            return {'ok': False, 'data': None, 'error': 'Audio non valido.'}
        return {'ok': True, 'error': None, 'data': {'mime': mime, 'audio': base64.b64encode(audio).decode()}}

    # ----- frasi mentre Lio cerca (flusso.py). Si agganciano alla chat senza toccare api_chat.py: questo mixin viene prima
    #       di ChatMixin in MailAssistant, quindi chat/_strumento/_chat_comando passano di qui e proseguono con super().
    def _flusso(self):
        f = self.__dict__.get('_flusso_obj')
        if f is None:
            f = self.__dict__.setdefault('_flusso_obj', FL.Flusso())
        return f

    def _flusso_attivo(self):
        return self.db.kv_get(KV_FLUSSO) == '1'

    def chat(self, args):
        if not (isinstance(args, dict) and args.get('voce') is True and self._flusso_attivo()):
            return super().chat(args)
        f = self._flusso()
        f.apri()
        try:
            return super().chat(args)
        finally:
            f.chiudi()

    def _strumento(self, nome, j, now):
        self._flusso().passo(nome)
        return super()._strumento(nome, j, now)

    def _chat_comando(self, nome, args):
        self._flusso().passo(nome)
        return super()._chat_comando(nome, args)

    def flusso_stato(self, args=None):
        return {'ok': True, 'error': None, 'data': {'attivo': self._flusso_attivo()}}

    def flusso_imposta(self, args):
        v = (args or {}).get('attivo')
        if not isinstance(v, bool):
            return {'ok': False, 'data': None, 'error': 'Valore non valido.'}
        self.db.kv_set(KV_FLUSSO, '1' if v else '0')
        return self.flusso_stato()

    def flusso_leggi(self, args=None):
        frasi = self._flusso().leggi() if self._flusso_attivo() else []
        return {'ok': True, 'error': None, 'data': {'frasi': frasi}}


def modulo_chiamata(app):
    c = Comando
    return Modulo('chiamata', [
        c('voce_continua_stato', app.voce_continua_stato, LETTURA, descrizione='Chiamata continua: acceso/spento e motore vocale'),
        c('voce_continua_imposta', app.voce_continua_imposta, SCRITTURA, descrizione='Accende la chiamata continua e sceglie il motore vocale'),
        c('voce_parla', app.voce_parla, LETTURA, lento=True, descrizione='Genera l\'audio di una frase con il motore vocale di Home Assistant'),
        c('flusso_stato', app.flusso_stato, LETTURA, descrizione='Chiamata: Lio dice cosa sta facendo (acceso/spento)'),
        c('flusso_imposta', app.flusso_imposta, SCRITTURA, descrizione='Accende o spegne le frasi di avanzamento in chiamata'),
        c('flusso_leggi', app.flusso_leggi, LETTURA, descrizione='Frasi di avanzamento del messaggio in corso'),
    ], 'Chiamata continua')
