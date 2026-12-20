"""Client WebSocket minimo (RFC 6455), solo libreria standard: serve a ha_adapter per parlare con Home Assistant.

Supporta ws:// e wss://, frammentazione, messaggi lunghi (get_states), ping/pong e chiusura. Niente estensioni, niente
compressione. E' pensato per un solo lettore (il thread di ascolto) e piu' scrittori (invio protetto da un lucchetto).
"""
import base64
import hashlib
import os
import socket
import ssl
import struct
import threading
from urllib.parse import urlparse

GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
MAX_MESSAGGIO = 64 * 1024 * 1024  # un get_states grande puo' pesare qualche MB; oltre e' un errore


class WSErrore(Exception):
    pass


class WSChiuso(WSErrore):
    pass


class MiniWS:
    def __init__(self, url, timeout=15, intestazioni=None, contesto_ssl=None):
        u = urlparse(url)
        if u.scheme not in ('ws', 'wss'):
            raise WSErrore('schema non supportato')
        self.host, self.porta = u.hostname, u.port or (443 if u.scheme == 'wss' else 80)
        self.percorso = (u.path or '/') + (('?' + u.query) if u.query else '')
        self.sicuro = u.scheme == 'wss'
        self.timeout = timeout
        self.extra = dict(intestazioni or {})
        self.ctx = contesto_ssl
        self.sock = None
        self._invio = threading.Lock()
        self._buf = b''
        self.chiuso = False

    # --- connessione ---------------------------------------------------------------------------------
    def connetti(self):
        s = socket.create_connection((self.host, self.porta), timeout=self.timeout)
        if self.sicuro:
            s = (self.ctx or ssl.create_default_context()).wrap_socket(s, server_hostname=self.host)
        chiave = base64.b64encode(os.urandom(16)).decode()
        righe = ['GET %s HTTP/1.1' % self.percorso, 'Host: %s:%d' % (self.host, self.porta), 'Upgrade: websocket',
                 'Connection: Upgrade', 'Sec-WebSocket-Key: ' + chiave, 'Sec-WebSocket-Version: 13']
        righe += ['%s: %s' % (k, v) for k, v in self.extra.items()]
        s.sendall(('\r\n'.join(righe) + '\r\n\r\n').encode())
        self.sock = s
        testa = self._leggi_fino(b'\r\n\r\n')
        prima = testa.split(b'\r\n', 1)[0].decode('latin-1')
        if ' 101 ' not in prima + ' ':
            self.chiudi_socket()
            raise WSErrore('handshake rifiutato: ' + prima[:40])
        atteso = base64.b64encode(hashlib.sha1((chiave + GUID).encode()).digest()).decode().lower()
        if ('sec-websocket-accept: ' + atteso) not in testa.decode('latin-1').lower():
            self.chiudi_socket()
            raise WSErrore('risposta di handshake non valida')
        self.sock.settimeout(None)
        return self

    def _leggi_fino(self, marcatore):
        while marcatore not in self._buf:
            dati = self.sock.recv(4096)
            if not dati:
                raise WSChiuso('connessione chiusa durante l\'handshake')
            self._buf += dati
            if len(self._buf) > 65536:
                raise WSErrore('intestazioni troppo lunghe')
        testa, _, resto = self._buf.partition(marcatore)
        self._buf = resto
        return testa

    def _leggi(self, n):
        while len(self._buf) < n:
            dati = self.sock.recv(max(4096, n - len(self._buf)))
            if not dati:
                raise WSChiuso('connessione chiusa')
            self._buf += dati
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    # --- invio ------------------------------------------------------------------------------------------
    def _frame(self, opcode, payload):
        testa = bytes([0x80 | opcode])
        n = len(payload)
        if n < 126:
            testa += bytes([0x80 | n])
        elif n < 65536:
            testa += bytes([0x80 | 126]) + struct.pack('>H', n)
        else:
            testa += bytes([0x80 | 127]) + struct.pack('>Q', n)
        maschera = os.urandom(4)
        # maschera con XOR a blocchi: veloce anche per messaggi grandi
        if n:
            k = int.from_bytes((maschera * (n // 4 + 1))[:n], 'big')
            payload = (int.from_bytes(payload, 'big') ^ k).to_bytes(n, 'big')
        return testa + maschera + payload

    def invia(self, testo):
        if self.chiuso or self.sock is None:
            raise WSChiuso('connessione chiusa')
        with self._invio:
            self.sock.sendall(self._frame(0x1, testo.encode('utf-8')))

    def _invia_ctrl(self, opcode, payload=b''):
        try:
            with self._invio:
                self.sock.sendall(self._frame(opcode, payload[:125]))
        except OSError:
            pass

    def ping(self):
        self._invia_ctrl(0x9)

    # --- ricezione ----------------------------------------------------------------------------------------
    def ricevi(self):
        """Ritorna il prossimo messaggio di testo. Solleva WSChiuso alla chiusura. Risponde da solo ai ping."""
        pezzi, opcode0 = [], None
        totale = 0
        while True:
            b0, b1 = self._leggi(2)
            fin, opcode = bool(b0 & 0x80), b0 & 0x0F
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack('>H', self._leggi(2))[0]
            elif n == 127:
                n = struct.unpack('>Q', self._leggi(8))[0]
            maschera = self._leggi(4) if b1 & 0x80 else None
            if n > MAX_MESSAGGIO or totale + n > MAX_MESSAGGIO:
                raise WSErrore('messaggio troppo grande')
            dati = self._leggi(n) if n else b''
            if maschera and n:
                k = int.from_bytes((maschera * (n // 4 + 1))[:n], 'big')
                dati = (int.from_bytes(dati, 'big') ^ k).to_bytes(n, 'big')
            if opcode == 0x8:
                self._invia_ctrl(0x8, dati[:2])
                self.chiudi_socket()
                raise WSChiuso('chiusa dal server')
            if opcode == 0x9:
                self._invia_ctrl(0xA, dati)
                continue
            if opcode == 0xA:
                continue
            if opcode in (0x1, 0x2):
                opcode0 = opcode
                pezzi = [dati]
            elif opcode == 0x0:
                pezzi.append(dati)
            else:
                raise WSErrore('opcode sconosciuto')
            totale += n
            if fin:
                raw = b''.join(pezzi)
                return raw.decode('utf-8') if opcode0 == 0x1 else raw.decode('utf-8', 'replace')

    def chiudi_socket(self):
        self.chiuso = True
        try:
            if self.sock is not None:
                self.sock.close()
        except OSError:
            pass

    def chiudi(self):
        if not self.chiuso and self.sock is not None:
            self._invia_ctrl(0x8, struct.pack('>H', 1000))
        self.chiudi_socket()
