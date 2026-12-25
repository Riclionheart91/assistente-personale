"""Test della batteria di valutazione dev/eval_ia.py, solo con LLM finto (senza rete)."""
import io
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "dev"))
import eval_ia as ev  # noqa: E402

with open(os.path.join(ROOT, "dev", "eval_casi.json"), encoding="utf-8") as _f:
    CASI = json.load(_f)


class LLMMuto:
    def generate(self, system, prompt, want_json=False, purpose="analisi"):
        return None


class LLMSbagliato:
    """Risponde sempre la stessa cosa, per provare il conteggio dei fallimenti."""
    def generate(self, system, prompt, want_json=False, purpose="analisi"):
        return '{"azione":"importi"}' if "STRUMENTI DI LETTURA" in system else "ok"


class T(unittest.TestCase):
    def test_casi_ben_formati(self):
        self.assertEqual(ev.valida_casi(CASI), [])
        self.assertGreaterEqual(len(CASI["chat"]), 30)
        self.assertGreaterEqual(len(CASI["bozze"]), 10)
        self.assertGreaterEqual(len(CASI["stato"]), 8)

    def test_casi_malformati(self):
        self.assertTrue(ev.valida_casi({"chat": [{"frase": "x", "atteso": ["boh"]}], "bozze": [], "stato": []}))

    def test_runner_finto_passa_tutto(self):
        res = ev.esegui(CASI, ev.LLMFinto())
        for g in ev.GRUPPI:
            self.assertEqual(res[g]["passati"], res[g]["totali"], res[g]["fallimenti"])
        self.assertEqual(res["chat"]["totali"], len(CASI["chat"]))

    def test_runner_finto_passa_anche_i_casi_a_piu_passi(self):
        out = io.StringIO()
        self.assertEqual(ev.main(["--finto", "--agente", "--solo", "chat", "--soglia", "1.0"], stdout=out), 0, out.getvalue())

    def test_main_finto_esce_0(self):
        out = io.StringIO()
        self.assertEqual(ev.main(["--finto"], stdout=out), 0)
        self.assertIn("chat", out.getvalue())

    def test_solo_e_json(self):
        out = io.StringIO()
        self.assertEqual(ev.main(["--finto", "--solo", "stato", "--json"], stdout=out), 0)
        j = json.loads(out.getvalue())
        self.assertEqual(list(j["gruppi"]), ["stato"])
        self.assertEqual(j["gruppi"]["stato"]["totali"], len(CASI["stato"]))
        self.assertFalse(j["sotto_soglia"])

    def test_sotto_soglia_esce_1_e_elenca_fallimenti(self):
        out = io.StringIO()
        self.assertEqual(ev.main(["--solo", "chat", "--soglia", "0.8"], llm=LLMSbagliato(), stdout=out), 1)
        self.assertIn("atteso", out.getvalue())
        self.assertIn("ottenuto", out.getvalue())
        self.assertIn("quanto ho speso a ottobre", out.getvalue())

    def test_llm_che_non_risponde_non_manda_in_crash(self):
        res = ev.esegui(CASI, LLMMuto())
        self.assertTrue(all(r["passati"] == 0 for r in res.values()))

    def test_senza_chiavi_errore(self):
        old = {k: os.environ.pop(k, None) for k in ("GEMINI_API_KEY", "GROQ_API_KEY")}
        try:
            self.assertEqual(ev.main(["--solo", "stato"], stdout=io.StringIO()), 2)
        finally:
            for k, v in old.items():
                if v is not None:
                    os.environ[k] = v

    def test_providers_da_env(self):
        p = ev.providers_da_env({"GEMINI_API_KEY": "a", "GROQ_API_KEY": "b"})
        self.assertEqual([x["kind"] for x in p], ["gemini", "openai"])
        self.assertEqual(ev.providers_da_env({}), [])

    def test_controlli_bozza(self):
        caso = {"oggetto": "x", "corpo": "Sono 100 euro entro 15/12/2026.",
                "controlli": {"lingua": "it", "max_parole": 12, "segnaposto": "no", "regola": {"non_contiene": ["!"]}}}
        self.assertEqual(ev.controlla_bozza("Ciao, ok per 100 euro entro il 15/12/2026. Riccardo", caso), [])
        p = " ".join(ev.controlla_bozza("Ciao! Ti mando 250 euro il 3 dicembre [boh] senza firma e con molte altre parole inutili", caso))
        for frag in ("firma", "troppo lunga", "importi inventati", "date inventate", "segnaposto", "regola"):
            self.assertIn(frag, p)
        self.assertIn("lingua", " ".join(ev.controlla_bozza("Hi, thanks for your message. Riccardo", caso)))
        self.assertIn("manca il segnaposto", " ".join(ev.controlla_bozza(
            "Ciao Riccardo", {"oggetto": "", "corpo": "", "controlli": {"segnaposto": "si"}})))

    def test_importi_e_date(self):
        self.assertEqual(ev.importi_in("1.250 euro e 340,00 euro e € 12,5"), {1250.0, 340.0, 12.5})
        self.assertEqual(ev.date_in("il 3 dicembre, il 15/12/2026, December 5"), {(3, 12), (15, 12), (5, 12)})

    def test_non_sporca_i_moduli(self):
        prima = {n: sys.modules.get(n) for n in ("appdaemon", "appdaemon.plugins.hass.hassapi", "mail_assistant")}
        ev.carica_mail_assistant()
        dopo = {n: sys.modules.get(n) for n in prima}
        self.assertEqual(prima, dopo)


if __name__ == "__main__":
    unittest.main()
