"""Voce: stato del riconoscimento in casa e trascrizione di una frase. Mixin di Assistant."""
import base64
import binascii

import voce


class VoceMixin:
    def _voce_host(self):
        return self.setting('whisper_host') or voce.HOST_DEFAULT

    def _api_voce_stato(self, args):
        st = voce.stato(self._voce_host())
        if not st['disponibile']:
            self.log('voce: Whisper non raggiungibile (%s)' % st['motivo'])
        return self._ok(st)

    def _api_voce_trascrivi(self, args):
        """Frase detta a voce -> testo. L'audio (PCM 16 kHz mono in base64) non viene salvato."""
        try:
            pcm = base64.b64decode(str(args.get('audio') or ''), validate=True)
        except (binascii.Error, ValueError):
            return self._err('Audio non valido.')
        try:
            testo = voce.trascrivi(pcm, self._voce_host())
        except voce.VoceNonDisponibile as e:
            self.log('voce errore: %s' % e)
            return self._err('Non riesco a capire la voce adesso: controlla che il componente Whisper sia acceso.')
        except ValueError:
            return self._err('Audio non valido o troppo lungo (massimo %d secondi).' % voce.MAX_SECONDI)
        return self._ok({'testo': testo[:500]})
