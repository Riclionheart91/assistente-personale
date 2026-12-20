"""Idee (punto 2): motore puro, comandi, feedback, profili separati."""
import json
import os
import sys
import tempfile
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import core_base as CB  # noqa: E402
import idee as ID  # noqa: E402
import api_idee as AI  # noqa: E402
import api_personalita as AP  # noqa: E402

OGGI = date(2026, 12, 20)
SNAP = {'pratiche': [{'id': 1, 'titolo': 'IMU', 'scadenza': '2026-12-23', 'creata': '2026-12-01'},
                     {'id': 2, 'titolo': 'Assicurazione', 'scadenza': None, 'creata': '2026-11-01'}],
        'bollette': [{'id': 7, 'fornitore': 'Enel', 'scadenza': '2026-12-22'}],
        'documenti': [{'id': 3, 'titolo': 'Garanzia lavatrice', 'categoria': 'garanzia', 'data_doc': '2025-01-10'}],
        'mail_da_smistare': 12, 'contratti': {'luce': {}}, 'osservatori_utili': []}


class Motore(unittest.TestCase):
    def test_idee_da_dati_locali_ordinate(self):
        r = ID.genera(SNAP, OGGI)
        tipi = {i['tipo'] for i in r}
        self.assertTrue({'pratica_scade', 'pratica_ferma', 'bolletta', 'garanzia', 'mail', 'risparmio'} <= tipi)
        self.assertEqual([i['utilita'] for i in r], sorted([i['utilita'] for i in r], reverse=True))
        self.assertTrue(all(i['modo'] in ID.MODI for i in r))
        self.assertLessEqual(len(ID.genera(SNAP, OGGI, max_n=3)), 3)

    def test_scartata_non_si_riproporne_per_30_giorni(self):
        r = ID.genera(SNAP, OGGI, scartate={'mail_smistare': '2026-12-01'})
        self.assertNotIn('mail_smistare', [i['id'] for i in r])
        r = ID.genera(SNAP, OGGI, scartate={'mail_smistare': '2026-10-01'})
        self.assertIn('mail_smistare', [i['id'] for i in r])

    def test_tipo_rifiutato_tre_volte_sparisce(self):
        self.assertNotIn('mail', [i['tipo'] for i in ID.genera(SNAP, OGGI, feedback={'mail': 3})])

    def test_nessun_dato_nessuna_idea(self):
        self.assertEqual(ID.genera({}, OGGI), [])


class App:
    pass


def _app(path=None):
    class A(AI.IdeeMixin, AP.PersonalitaMixin):
        _membro = None

        def _idee_oggi(self):
            return OGGI

        class assistant:
            @staticmethod
            def setting(k):
                return 3
    a = A()
    a.db = CB.DB(path or os.path.join(tempfile.mkdtemp(), 'x.db'))
    return a


class Comandi(unittest.TestCase):
    def test_scarta_e_usa_e_giorno_in_cache(self):
        a = _app()
        a.db.q("INSERT INTO bollette(fornitore,scadenza,stato) VALUES('Enel','2026-12-22','da_pagare')")
        r = a.idee_elenco()['data']['idee']
        self.assertEqual(r[0]['tipo'], 'bolletta')
        a.idee_scarta({'id': r[0]['id'], 'tipo': 'bolletta'})
        self.assertEqual(a.idee_elenco()['data']['idee'], [])
        self.assertTrue(a.idee_usa({'tipo': 'bolletta'})['ok'])
        self.assertFalse(a.idee_usa({})['ok'])
        self.assertFalse(a.idee_dimentica_scarti({})['ok'])
        self.assertTrue(a.idee_dimentica_scarti({'conferma': True})['ok'])

    def test_profili_separati(self):
        a, b = _app(), _app()
        a.db.q("INSERT INTO bollette(fornitore,scadenza,stato) VALUES('Enel','2026-12-22','da_pagare')")
        self.assertEqual(len(a.idee_elenco()['data']['idee']), 1)
        self.assertEqual(b.idee_elenco()['data']['idee'], [])
        a.idee_scarta({'id': 'bolletta:1'})
        self.assertEqual(b.db.kv_get('idee_scartate'), None)

    def test_fonte_rotta_non_blocca(self):
        a = _app()
        a.db.q('DROP TABLE documenti')
        self.assertTrue(a.idee_elenco()['ok'])


if __name__ == '__main__':
    unittest.main()
