"""Bus di eventi minimo: chi produce un fatto lo annuncia, chi se ne occupa si iscrive.

Cosi' una funzione nuova (registro, avvisi, memoria...) si aggiunge iscrivendosi a un evento,
senza modificare il codice che lo produce. Un iscritto che si rompe non ferma mai gli altri
ne' l'azione che ha generato l'evento.
"""


class EventBus:
    def __init__(self, log=print):
        self._iscritti = {}
        self._log = log

    def on(self, evento, funzione):
        self._iscritti.setdefault(evento, []).append(funzione)
        return funzione

    def emit(self, evento, **dati):
        """Chiama tutti gli iscritti. Ritorna quanti hanno risposto senza errori."""
        ok = 0
        for f in list(self._iscritti.get(evento, [])):
            try:
                f(**dati)
                ok += 1
            except Exception as e:  # un iscritto rotto non blocca gli altri
                self._log('bus %s: %s %s' % (evento, type(e).__name__, str(e)[:100]))
        return ok
