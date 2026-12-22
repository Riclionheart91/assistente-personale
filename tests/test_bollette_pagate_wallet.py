import os, sys
from datetime import date
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import motore_soldi as MS

OGGI = date(2026, 12, 22)


def b(i, imp, sc, stato='da_pagare', **k):
    return dict(id=i, importo=imp, scadenza=sc, stato=stato, tipo='luce', fornitore='MyDolomiti', **k)


def mov(d, v, cp='MyDolomiti'):
    return {'data': d, 'importo': v, 'controparte': cp, 'entita': None}


class TestBollettePagateInWallet:
    def test_propone_pagata_se_c_e_l_uscita(self):
        r = MS.bollette_pagate_in_wallet([b(1, 131.80, '2026-12-07'), b(2, 54.49, '2026-12-10'), b(3, 0.0, '2026-12-30')],
                                         [mov('2026-12-05', 131.80), mov('2026-12-09', 54.49)], OGGI)
        assert [x['azione']['args']['id'] for x in r] == [1, 2]
        assert all(x['azione'] == {'comando': 'bolletta_stato', 'args': {'id': x['azione']['args']['id'], 'stato': 'pagata'}} for x in r)

    def test_zero_e_senza_movimento_non_si_propongono(self):
        assert MS.bollette_pagate_in_wallet([b(1, 0.0, '2026-12-30'), b(2, 99.0, '2026-12-10')], [mov('2026-12-05', 131.80)], OGGI) == []

    def test_un_movimento_vale_per_una_bolletta(self):
        r = MS.bollette_pagate_in_wallet([b(1, 50.0, '2026-12-07'), b(2, 50.0, '2026-12-10')], [mov('2026-12-06', 50.0)], OGGI)
        assert len(r) == 1

    def test_movimento_gia_usato_da_bolletta_pagata(self):
        r = MS.bollette_pagate_in_wallet([b(1, 50.0, '2026-12-07', stato='pagata'), b(2, 50.0, '2026-12-10')], [mov('2026-12-06', 50.0)], OGGI)
        assert r == []

    def test_senza_wallet_niente(self):
        assert MS.bollette_pagate_in_wallet([b(1, 50.0, '2026-12-07')], [], OGGI) == []

    def test_movimento_futuro_o_fuori_finestra_ignorato(self):
        assert MS.bollette_pagate_in_wallet([b(1, 50.0, '2026-12-07')], [mov('2026-09-01', 50.0)], OGGI) == []
