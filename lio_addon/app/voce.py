"""Voce: trascrizione in casa con Whisper (protocollo Wyoming, componente "Whisper" di Home Assistant).

L'audio arriva dal telefono gia' come PCM 16 kHz, 16 bit, mono (nessun ffmpeg). Va solo al componente Whisper
sulla rete di casa; non viene salvato ne' mandato altrove.
"""
import json
import socket

PORTA = 10300
RATE = 16000
MAX_SECONDI = 25
HOST_DEFAULT = 'core-whisper'


class VoceNonDisponibile(Exception):
    pass


def _scrivi(sock, tipo, data=None, payload=b''):
    testa = {'type': tipo}
    if data:
        testa['data'] = data
    if payload:
        testa['payload_length'] = len(payload)
    sock.sendall((json.dumps(testa) + '\n').encode() + payload)


def _leggi(f):
    riga = f.readline()
    if not riga:
        raise VoceNonDisponibile('Whisper ha chiuso la connessione.')
    testa = json.loads(riga.decode('utf-8'))
    data = dict(testa.get('data') or {})
    n = testa.get('data_length')
    if n:
        data.update(json.loads(f.read(n).decode('utf-8')))
    p = testa.get('payload_length')
    if p:
        f.read(p)
    return testa.get('type'), data


def _connetti(host, timeout):
    try:
        return socket.create_connection((host, PORTA), timeout=timeout)
    except OSError as e:
        raise VoceNonDisponibile('Non raggiungo Whisper (%s).' % host) from e


def disponibile(host=HOST_DEFAULT, timeout=3):
    """True se il componente Whisper risponde sulla rete di casa."""
    try:
        _connetti(host, timeout).close()
        return True
    except VoceNonDisponibile:
        return False


def stato(host=HOST_DEFAULT, timeout=6):
    """{'disponibile', 'host', 'motivo'}: provo il nome scelto e poi quello standard. Il Raspberry sotto carico
    (Whisper che carica il modello) e' lento a rispondere, quindi aspetto qualche secondo per tentativo."""
    motivi = []
    for h in dict.fromkeys([host or HOST_DEFAULT, HOST_DEFAULT]):
        try:
            _connetti(h, timeout).close()
            return {'disponibile': True, 'host': h, 'motivo': ''}
        except VoceNonDisponibile as e:
            c = e.__cause__
            motivi.append('%s: %s' % (h, (getattr(c, 'strerror', None) or type(c).__name__ if c else str(e))))
    return {'disponibile': False, 'host': host, 'motivo': '; '.join(motivi)}


def trascrivi(pcm, host=HOST_DEFAULT, lingua='it', timeout=90):
    """Testo (puo' essere vuoto) dell'audio PCM16 mono 16 kHz."""
    if not pcm or len(pcm) % 2:
        raise ValueError('audio non valido')
    if len(pcm) > RATE * 2 * MAX_SECONDI:
        raise ValueError('audio troppo lungo')
    s = _connetti(host, 5)
    try:
        s.settimeout(timeout)
        f = s.makefile('rb')
        _scrivi(s, 'transcribe', {'language': lingua})
        fmt = {'rate': RATE, 'width': 2, 'channels': 1}
        _scrivi(s, 'audio-start', fmt)
        for i in range(0, len(pcm), 8192):
            _scrivi(s, 'audio-chunk', fmt, pcm[i:i + 8192])
        _scrivi(s, 'audio-stop')
        for _ in range(50):
            tipo, data = _leggi(f)
            if tipo == 'transcript':
                return str(data.get('text') or '').strip()
        raise VoceNonDisponibile('Whisper non ha risposto.')
    except socket.timeout as e:
        raise VoceNonDisponibile('Whisper ci mette troppo.') from e
    except (OSError, ValueError) as e:
        if isinstance(e, ValueError) and 'audio' in str(e):
            raise
        raise VoceNonDisponibile('Problema con Whisper.') from e
    finally:
        s.close()
