"""Esporta (PDF/XLSX/DOCX/MD) e podcast: tutto finisce in Libreria; Lio cancella solo cio' che ha creato lui."""
import base64
import json
import os
import re
import urllib.request
from datetime import datetime

import esporta as EX
import podcast as PC
import voce_casa as VC
from moduli import Comando, Modulo, LETTURA, SCRITTURA

K_PREFS = 'podcast_prefs'
PREFS0 = {'voce': '', 'durata': 'normale', 'ora_giorno': '07:30', 'giorno_sett': 6, 'ora_sett': '18:00', 'programmato': False,
          'altoparlanti': False, 'sezioni': list(PC.SEZIONI), 'entita_tts': 'tts.google_ai_tts', 'ospiti': 'input_boolean.modalita_ospiti',
          'lingua': 'it'}
MAX_AUDIO = 10 * 1024 * 1024


def _ok(d):
    return {'ok': True, 'data': d, 'error': None}


def _err(m):
    return {'ok': False, 'data': None, 'error': m}


class EsportaMixin:
    # ---- esportazione ------------------------------------------------------
    def esporta_formati(self, args=None):
        return _ok({'formati': [{'id': k, 'nome': v.get('nome', k)} for k, v in EX.FORMATI.items()]})

    def _esp_sorgente(self, a):
        """(titolo, testo) dalla voce di Libreria o dal testo passato. Mai file fuori Libreria."""
        vid = str(a.get('id') or '')
        if vid:
            v = self._lib().voce(vid)
            if not v:
                return None, None, None
            t = self._lib()._testo(v, EX.MAX_CARATTERI)
            if not t:
                return None, None, None
            return v.get('titolo') or 'Documento', t, vid
        t = str(a.get('testo') or '')
        if not t.strip():
            return None, None, None
        return str(a.get('titolo') or 'Documento')[:100], t[:EX.MAX_CARATTERI], ''

    def esporta_crea(self, args):
        a = args or {}
        if a.get('conferma') is not True:
            return _err('Serve la tua conferma per creare il file.')
        fmt = str(a.get('formato') or '').lower()
        if fmt not in EX.FORMATI:
            return _err('Formato non disponibile.')
        titolo, testo, vid = self._esp_sorgente(a)
        if not testo:
            return _err('Non trovo il contenuto da esportare.')
        try:
            dati, ext, _mime = EX.crea(fmt, titolo, testo)
        except Exception as e:  # noqa: BLE001
            self.log('esporta: %s' % type(e).__name__)
            return _err('Non riesco a creare questo file.')
        nome = EX.nome_file(titolo, ext if str(ext).startswith('.') else '.' + str(ext), datetime.now().strftime('%y%m%d%H%M%S'))
        rel = 'esportazioni/%s' % os.path.basename(nome)
        p = os.path.join(self._lib().radice, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as f:
            f.write(dati)
        chiave = 'exp:%s:%s' % (vid, fmt) if vid else None
        v = self._lib().registra(titolo, 'esportazione', 'esporta', '', rel, chiave=chiave, extra={'formato': fmt, 'sorgente': vid})
        if not v:
            return _err('Non riesco a salvare il file.')
        return _ok({'voce': v})

    # ---- podcast ------------------------------------------------------------
    def podcast_prefs(self, args=None):
        try:
            p = json.loads(self.db.kv_get(K_PREFS) or '{}')
        except (ValueError, TypeError):
            p = {}
        r = dict(PREFS0)
        r.update({k: v for k, v in p.items() if k in PREFS0})
        return _ok(r)

    def podcast_imposta(self, args):
        a = args or {}
        r = dict(self.podcast_prefs()['data'])
        if a.get('durata') in PC.DURATE:
            r['durata'] = a['durata']
        for k in ('ora_giorno', 'ora_sett'):
            if re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', str(a.get(k) or '')):
                r[k] = a[k]
        if isinstance(a.get('giorno_sett'), int) and 0 <= a['giorno_sett'] <= 6:
            r['giorno_sett'] = a['giorno_sett']
        for k in ('programmato', 'altoparlanti'):
            if isinstance(a.get(k), bool):
                r[k] = a[k]
        if isinstance(a.get('sezioni'), list):
            r['sezioni'] = [s for s in a['sezioni'] if s in PC.SEZIONI]
        for k in ('voce', 'entita_tts', 'ospiti', 'lingua'):
            if isinstance(a.get(k), str) and re.fullmatch(r'[\w.\-]{0,60}', a[k]):
                r[k] = a[k]
        self.db.kv_set(K_PREFS, json.dumps(r))
        return _ok(r)

    def _pod_dati(self, sezioni):
        d = {'saluto': 'Ciao'}
        try:
            t = self.assistant._api_today({})
            t = (t.get('data') if isinstance(t, dict) and 'data' in t else t) or {}
            d['saluto'] = t.get('saluto_ora') or 'Ciao'
            if 'urgenti' in sezioni:
                d['urgenti'] = t.get('urgenti') or []
            if 'scadenze' in sezioni:
                d['scadenze'] = t.get('scadenze') or []
            d['bozze_pronte'] = t.get('bozze_pronte') or 0
        except Exception as e:  # noqa: BLE001
            self.log('podcast: dati %s' % type(e).__name__)
        return d

    def _pod_sezioni(self, prefs):
        """Le sezioni scelte, meno quelle di collegamenti spenti dal Centro permessi (mai superare i permessi)."""
        ok = []
        mappa = {'urgenti': 'posta', 'scadenze': 'posta', 'bozze': 'posta', 'agenda': 'calendario', 'casa': 'casa'}
        for s in prefs['sezioni']:
            try:
                if self._perm().livello(mappa.get(s, s)) == 'nessuno':
                    continue
            except Exception:  # noqa: BLE001
                pass
            ok.append(s)
        return ok

    def podcast_copione(self, args=None):
        a = args or {}
        pr = self.podcast_prefs()['data']
        sez = self._pod_sezioni(pr)
        tipo = 'settimana' if a.get('tipo') == 'settimana' else 'giorno'
        dati = self._pod_dati(sez)
        return _ok({'privato': PC.costruisci(dati, tipo, pr['durata'], sez, True),
                    'sicuro': PC.costruisci(dati, tipo, pr['durata'], sez, False)})

    def _pod_tts(self, testo, pr):
        """Audio da HA TTS (best effort). Ritorna bytes mp3 o None. Resta in locale: niente servizi esterni da Lio."""
        import os as _os
        tok = _os.environ.get('SUPERVISOR_TOKEN', '').strip()
        base = 'http://supervisor/core'
        if not tok:
            return None
        out = b''
        for b in PC.blocchi(testo):
            body = json.dumps({'engine_id': pr['entita_tts'], 'message': b, 'language': pr['lingua'],
                               **({'options': {'voice': pr['voce']}} if pr['voce'] else {})}).encode()
            rq = urllib.request.Request(base + '/api/tts_get_url', body, {'Authorization': 'Bearer ' + tok, 'Content-Type': 'application/json'})
            with urllib.request.urlopen(rq, timeout=60) as r:  # noqa: S310
                url = json.loads(r.read().decode()).get('path') or ''
            if not url.startswith('/api/tts_proxy/'):
                return None
            with urllib.request.urlopen(urllib.request.Request(base + url, headers={'Authorization': 'Bearer ' + tok}), timeout=90) as r:  # noqa: S310
                out += r.read(MAX_AUDIO + 1)
            if len(out) > MAX_AUDIO:
                return None
        return out or None

    def podcast_crea(self, args):
        a = args or {}
        if a.get('conferma') is not True:
            return _err('Serve la tua conferma per creare il podcast.')
        pr = self.podcast_prefs()['data']
        tipo = 'settimana' if a.get('tipo') == 'settimana' else 'giorno'
        c = self.podcast_copione({'tipo': tipo})['data']
        adesso = datetime.now()
        base = 'podcast/%s_%s' % (tipo, adesso.strftime('%Y%m%d_%H%M'))
        rad = self._lib().radice
        os.makedirs(os.path.join(rad, 'podcast'), exist_ok=True)
        with open(os.path.join(rad, base + '.md'), 'w', encoding='utf-8') as f:
            f.write('# Podcast %s\n\n%s\n' % ('della settimana' if tipo == 'settimana' else 'del giorno', c['privato']))
        titolo = 'Podcast %s %s' % ('settimana' if tipo == 'settimana' else 'giorno', adesso.strftime('%d/%m'))
        v = self._lib().registra(titolo, 'podcast', 'podcast', '', base + '.md', chiave='pod:%s:%s' % (tipo, adesso.strftime('%Y%m%d')),
                                 extra={'formato': 'md', 'kind': tipo})
        audio = None
        if a.get('audio', True):
            try:
                audio = self._pod_tts(c['privato'], pr)
            except Exception as e:  # noqa: BLE001
                self.log('podcast: audio %s' % type(e).__name__)
        va = None
        if audio:
            with open(os.path.join(rad, base + '.mp3'), 'wb') as f:
                f.write(audio)
            va = self._lib().registra(titolo + ' (audio)', 'podcast', 'podcast', '', base + '.mp3', extra={'formato': 'mp3', 'kind': tipo})
        return _ok({'testo': v, 'audio': va, 'audio_ok': bool(audio)})

    def podcast_altoparlanti(self, args=None):
        """Legge in casa SOLO la versione sicura, se: opzione accesa, sei in casa, non e' silenzio, non c'e' modalita' ospiti, tetto giornaliero."""
        pr = self.podcast_prefs()['data']
        if getattr(self, '_membro', False):
            return _err('Gli altoparlanti di casa sono dell\'istanza principale.')
        if not pr['altoparlanti']:
            return _err('Gli altoparlanti sono spenti per il podcast.')
        adesso = datetime.now()
        db = self.assistant.db
        vp = VC.prefs(db)
        if not VC.in_casa(self) or VC.in_silenzio(vp, adesso) or VC.annunci_oggi(db, adesso) >= VC.MAX_VOCE_GIORNO:
            return _err('Ora non e\' il momento di parlare in casa.')
        try:
            if pr['ospiti'] and str(self.get_state(pr['ospiti'])).lower() == 'on':
                return _err('Modalita\' ospiti attiva: non parlo.')
        except Exception:  # noqa: BLE001
            pass
        testo = self.podcast_copione({})['data']['sicuro']
        self.fire_event(VC.EVENTO, **VC.dati_evento(vp, testo))
        VC.conta_oggi(db, adesso)
        return _ok({'letto': True})

    def podcast_tick(self, kwargs=None):
        """Ogni minuto: se e' l'ora programmata, crea il podcast (una volta al giorno). Mai cose a pagamento o invii."""
        if not self.giro_attivo('podcast'):
            return
        try:
            pr = self.podcast_prefs()['data']
            if not pr['programmato']:
                return
            n = datetime.now()
            sett = n.weekday() == pr['giorno_sett'] and n.strftime('%H:%M') == pr['ora_sett']
            if not (n.strftime('%H:%M') == pr['ora_giorno'] or sett):
                return
            self.podcast_crea({'conferma': True, 'tipo': 'settimana' if sett else 'giorno'})
            if pr['altoparlanti'] and not getattr(self, '_membro', False):
                self.podcast_altoparlanti({})
        except Exception as e:  # noqa: BLE001
            self.log('podcast: tick %s' % type(e).__name__)


def modulo_esporta(app):
    c = Comando
    return Modulo('esporta', [
        c('esporta_formati', app.esporta_formati, LETTURA, descrizione='Formati in cui Lio puo\' creare un file'),
        c('esporta_crea', app.esporta_crea, SCRITTURA, conferma=True, descrizione='Crea un PDF, XLSX, DOCX o MD da un risultato e lo mette in Libreria'),
        c('podcast_prefs', app.podcast_prefs, LETTURA, descrizione='Impostazioni del podcast'),
        c('podcast_imposta', app.podcast_imposta, SCRITTURA, descrizione='Cambia le impostazioni del podcast'),
        c('podcast_copione', app.podcast_copione, LETTURA, descrizione='Anteprima del copione del podcast'),
        c('podcast_crea', app.podcast_crea, SCRITTURA, conferma=True, lento=True, descrizione='Crea il podcast del giorno o della settimana'),
        c('podcast_altoparlanti', app.podcast_altoparlanti, SCRITTURA, conferma=True, descrizione='Legge in casa la versione sicura del podcast'),
    ], 'File ed audio: esporta e podcast')
