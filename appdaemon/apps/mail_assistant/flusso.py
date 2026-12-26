"""Chiamata: cosa dire mentre Lio sta ancora cercando. Il modello risponde tutto insieme (e la risposta si controlla intera:
numeri verificati contro i dati letti), quindi a pezzi escono SOLO frasi fisse scritte qui: mai testo del modello, mai dati.
Modulo puro. Il turno e' legato al thread che esegue la chat; il pannello legge le frasi con un altro comando."""
import threading

MAX_FRASI = 3
MAX_TURNI = 4
GENERICA = 'Sto controllando.'
_POSTA = 'Sto guardando la posta.'
_AGENDA = 'Guardo l\'agenda.'
_SOLDI = 'Controllo i conti.'
_CLOUD = 'Cerco nei tuoi file.'
_CASA = 'Guardo la casa.'
_SPESA = 'Guardo cosa c\'e\' in casa.'
FRASI = {
    'cerca_posta': _POSTA, 'leggi_mail': _POSTA, 'stato_pratica': _POSTA, 'pratiche': 'Guardo le pratiche.', 'mail_feed': _POSTA,
    'agenda': _AGENDA, 'spese': _SOLDI, 'bollette': _SOLDI, 'splitwise': _SOLDI, 'condominio': _SOLDI, 'importi': _SOLDI,
    'pagamenti_prossimi': _SOLDI, 'wallet_cerca': _SOLDI, 'cerca_cloud': _CLOUD, 'consigli': _CLOUD, 'casa_stato': _CASA,
    'inventario_manca': _SPESA, 'inventario_cerca': _SPESA,
}


class Flusso:
    def __init__(self):
        self._lock = threading.Lock()
        self._tl = threading.local()
        self._turni = {}
        self._n = 0

    def apri(self):
        with self._lock:
            self._n += 1
            self._turni[self._n] = []
            while len(self._turni) > MAX_TURNI:
                self._turni.pop(min(self._turni))
            self._tl.turno = self._n
            return self._n

    def chiudi(self):
        """Arrivata la risposta, le frasi di questo turno non servono piu'."""
        with self._lock:
            self._turni.pop(getattr(self._tl, 'turno', None), None)
            self._tl.turno = None

    def passo(self, nome):
        """Senza un turno aperto in questo thread non succede nulla."""
        with self._lock:
            frasi = self._turni.get(getattr(self._tl, 'turno', None))
            if frasi is None or len(frasi) >= MAX_FRASI:
                return
            f = FRASI.get(str(nome), GENERICA)
            if f not in frasi:
                frasi.append(f)

    def leggi(self):
        with self._lock:
            return [{'turno': t, 'i': i, 'testo': f} for t in sorted(self._turni) for i, f in enumerate(self._turni[t])]
