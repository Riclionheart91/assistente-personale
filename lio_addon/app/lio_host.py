"""Processo figlio dell'add-on: avvia UNA istanza di Lio (principale o partner) senza AppDaemon.

Uso:  python lio_host.py <nome_istanza> <file_json_argomenti>
Codici di uscita: 0 fermato in modo pulito, 2 errore di configurazione, 3 avvio rifiutato (un'altra copia di Lio e' attiva).
"""
import json
import os
import signal
import sys
import threading

os.environ.setdefault('LIO_HOST', 'addon')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

USCITA_OK, USCITA_CONFIG, USCITA_RIFIUTATO = 0, 2, 3


def carica_classe():
    import mail_assistant
    return mail_assistant.MailAssistant


def esegui(nome, args, classe=None, ferma=None):
    """Costruisce l'app, la avvia e resta in attesa del segnale di stop. Ritorna il codice di uscita."""
    classe = classe or carica_classe()
    app = classe(args=args, name=nome) if _accetta_nome(classe) else classe(args)
    fermo = ferma or threading.Event()
    for s in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(s, lambda *_: fermo.set())
        except ValueError:      # non e' il thread principale (test)
            pass
    app.avvia_host()
    if getattr(app, 'avvio_rifiutato', ''):
        app.log('avvio rifiutato (%s): un\'altra copia di Lio e\' attiva' % app.avvio_rifiutato, level='ERROR')
        app.ferma_host()
        return USCITA_RIFIUTATO
    fermo.wait()
    app.ferma_host()
    return USCITA_OK


def _accetta_nome(classe):
    import inspect
    try:
        return 'name' in inspect.signature(classe.__init__).parameters
    except (TypeError, ValueError):
        return False


def main(argv):
    if len(argv) != 3:
        sys.stderr.write(__doc__)
        return USCITA_CONFIG
    try:
        with open(argv[2], encoding='utf-8') as f:
            args = json.load(f)
        assert isinstance(args, dict)
    except Exception as e:  # noqa: BLE001
        sys.stderr.write('argomenti illeggibili: %s\n' % type(e).__name__)
        return USCITA_CONFIG
    return esegui(argv[1], args)


if __name__ == '__main__':
    sys.exit(main(sys.argv))
