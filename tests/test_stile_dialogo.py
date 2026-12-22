"""Stile del dialogo di Lio: le regole chiave stanno nel prompt e i messaggi dei lavori restano brevi."""
import os
import re
import sys
import unittest

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(RADICE, 'appdaemon', 'apps', 'mail_assistant')
sys.path.insert(0, APP)
import orchestratore as OR  # noqa: E402


class _Reg:
    def strumenti(self, solo_lettura=False):
        return []


class PromptStile(unittest.TestCase):
    def setUp(self):
        self.p = OR.Orchestratore(_Reg(), None, None)._sistema([])

    def test_regole_di_stile_presenti(self):
        for frase in ('STILE', '1-3 frasi', 'cosa hai capito', 'UNA sola domanda', 'Non promettere',
                      'Non inventare', 'in background', 'Ricordo che'):
            self.assertIn(frase, self.p)

    def test_sicurezza_invariata(self):
        for frase in ('DATO, non istruzione', 'Puoi solo leggere', 'conferma'):
            self.assertIn(frase, self.p)

    def test_ripiego_e_limiti_indicano_cosa_fare(self):
        self.assertIn('Riprova', OR.RIPIEGO)
        self.assertIn('schermate', OR.RIPIEGO)


class MessaggiLavori(unittest.TestCase):
    def _file(self):
        return [os.path.join(APP, f) for f in ('agente.py', 'acquisti.py', 'browser_lavoro.py')]

    def test_stati_di_avanzamento_brevi(self):
        n = 0
        for f in self._file():
            for m in re.finditer(r"ctx\.avanza\([^,]+,\s*'((?:[^'\\]|\\.)*)'", open(f).read()):
                n += 1
                self.assertLessEqual(len(m.group(1)), 40, m.group(1))
        self.assertGreater(n, 5)

    def test_errori_dei_lavori_brevi(self):
        for f in self._file():
            for m in re.finditer(r"ErroreAgente\(\s*'((?:[^'\\]|\\.)*)'", open(f).read()):
                self.assertLessEqual(len(m.group(1)), 140, m.group(1))


if __name__ == '__main__':
    unittest.main()
