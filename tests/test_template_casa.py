import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import api_casa  # noqa: E402


class Sandbox(unittest.TestCase):
    def test_il_template_non_modifica_oggetti(self):
        """La sandbox di Home Assistant rifiuta i metodi che modificano (update, append...)."""
        cls = next(c for c in vars(api_casa).values() if isinstance(c, type) and '_casa_tpl' in vars(c))
        tpl = cls._casa_tpl(['light.a'])
        self.assertIsNone(re.search(r'\.(update|append|pop|extend|setdefault|add|remove|clear)\s*\(', tpl))
        self.assertIn('dict(ns.d) | tojson', tpl)


if __name__ == '__main__':
    unittest.main()
