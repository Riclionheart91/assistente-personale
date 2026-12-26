"""Gli strumenti di lettura della chat come comandi del registro: con «un solo cervello» passano da permessi e controllore.

Il nome di ogni comando comincia con il prefisso del collegamento che legge (vedi permessi._PREFISSI). Solo letture."""
from datetime import datetime

from moduli import Comando, Modulo, LETTURA

# strumento della chat -> comando del registro
COMANDI = {
    'cerca_posta': 'mail_cerca_testo', 'leggi_mail': 'mail_riassunto_testo', 'stato_pratica': 'pratiche_punto_testo',
    'pratiche': 'pratiche_da_fare_testo', 'agenda': 'agenda_testo', 'spese': 'wallet_spese_testo', 'bollette': 'bollette_testo',
    'splitwise': 'splitwise_testo', 'condominio': 'pagamenti_condominio_testo', 'importi': 'pagamenti_importi_testo',
    'inventario_manca': 'inventario_manca_testo', 'inventario_cerca': 'inventario_cerca_testo', 'cerca_cloud': 'cloud_cerca_testo',
    'consigli': 'cloud_consigli_testo', 'casa_stato': 'casa_stato_testo',
}


def modulo_chat(app):
    def comando(strumento):
        def f(args=None):
            return {'ok': True, 'data': {'testo': str(app._strumento_diretto(strumento, args or {}, datetime.now()))}, 'error': None}
        return f
    return Modulo('chat', [Comando(nome, comando(s), LETTURA, descrizione='Chat: lettura «%s»' % s.replace('_', ' '))
                           for s, nome in COMANDI.items()])
