#!/usr/bin/env python3
"""Batteria di valutazione dell'IA dell'assistente (dati tutti fittizi).

Tre gruppi: chat (primo passo del planner), bozze (controlli automatici sul testo),
stato (stato di una conversazione). Vedi dev/EVAL.md.

  python3 dev/eval_ia.py --finto            # prova offline, senza chiavi
  GEMINI_API_KEY=... python3 dev/eval_ia.py # vero, da lanciare sul Raspberry
"""
import argparse
import importlib.util
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta

QUI = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(os.path.dirname(QUI), "appdaemon", "apps", "mail_assistant")
if APP not in sys.path:
    sys.path.insert(0, APP)

import assistant_core as ac  # noqa: E402
import sources  # noqa: E402

NOW = datetime(2026, 11, 18, 10, 0)
GRUPPI = ("chat", "bozze", "stato")
PROFILO = {"nome": "Riccardo", "firma": "Riccardo", "tono": "informale"}


# ---------------------------------------------------------------- caricamento
def carica_mail_assistant():
    """Importa mail_assistant.py senza AppDaemon (finto Hass), senza sporcare sys.modules."""
    salvati = {}
    nomi = ("appdaemon", "appdaemon.plugins", "appdaemon.plugins.hass", "appdaemon.plugins.hass.hassapi")
    import types
    for n in nomi:
        salvati[n] = sys.modules.get(n)
    try:
        class _Hass:
            def __init__(self, *a, **k):
                self.calls, self.logs = [], []

            def call_service(self, svc, **kw):
                self.calls.append((svc, kw))

            def log(self, m, *a, **k):
                self.logs.append(m)

        for n in nomi[:3]:
            sys.modules[n] = types.ModuleType(n)
        h = types.ModuleType(nomi[3])
        h.Hass = _Hass
        sys.modules[nomi[3]] = h
        sp = importlib.util.spec_from_file_location("ma_eval", os.path.join(APP, "mail_assistant.py"))
        mod = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(mod)
        return mod
    finally:
        for n, v in salvati.items():
            if v is None:
                sys.modules.pop(n, None)
            else:
                sys.modules[n] = v


# ---------------------------------------------------------------- LLM
class LLMConPausa:
    """Avvolge un LLM: pausa tra le chiamate e conteggio."""

    def __init__(self, llm, pausa=0.0):
        self.llm, self.pausa, self.chiamate = llm, pausa, 0
        self.strumenti_nativi = getattr(llm, "strumenti_nativi", False)

    def generate(self, system, prompt, want_json=False, purpose="analisi", **extra):
        if self.pausa and self.chiamate:
            time.sleep(self.pausa)
        self.chiamate += 1
        return self.llm.generate(system, prompt, want_json, purpose, **extra)


def providers_da_env(env=None):
    env = os.environ if env is None else env
    provs = []
    if env.get("GEMINI_API_KEY"):
        provs.append({"name": "gemini", "kind": "gemini", "api_key": env["GEMINI_API_KEY"],
                      "model": env.get("GEMINI_MODEL", "gemini-3.5-flash-lite"), "daily_limit": 100000})
    if env.get("GROQ_API_KEY"):
        provs.append({"name": "groq", "kind": "openai", "base_url": "https://api.groq.com/openai/v1",
                      "api_key": env["GROQ_API_KEY"], "model": env.get("GROQ_MODEL", "openai/gpt-oss-120b"),
                      "daily_limit": 100000})
    return provs


# casi a piu' passi (`chat_agente`): parole chiave -> lettura extra scelta dal finto modello
_FINTO_LETTURE = (("aspetta una mia decisione|punto della situazione", "decisioni"), ("obiettivi", "obiettivi_elenco"),
                  ("d'occhio", "osservatori_elenca"), ("cosa hai fatto", "registro"),
                  ("supermercato", "wallet_cerca"), ("prossime scadenze|devo pagare", "pagamenti_prossimi"))

_GIORNI = ["lunedi", "martedi", "mercoledi", "giovedi", "venerdi", "sabato", "domenica"]
_MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
         "settembre", "ottobre", "novembre", "dicembre"]


class LLMFinto:
    """LLM deterministico a parole chiave: serve solo a provare il runner offline."""

    def generate(self, system, prompt, want_json=False, purpose="analisi"):
        if "STRUMENTI DI LETTURA" in system:
            return self._chat(system, prompt)
        if "Leggi la conversazione" in system:
            return self._stato(prompt)
        if "bozza di risposta" in system:
            return self._bozza(system, prompt)
        return None

    @staticmethod
    def _j(**k):
        return json.dumps(k, ensure_ascii=False)

    def _chat(self, system, prompt):
        if "[Strumento" in prompt:
            return self._j(azione="risposta", testo="Ecco cosa ho trovato.")
        t = prompt.lower()
        for chiave, nome in _FINTO_LETTURE:
            if "ALTRE LETTURE" in system and re.search(chiave, t):
                return self._j(azione="comando", nome=nome, args={})
        oggi = datetime.strptime(re.search(r"\d{4}-\d{2}-\d{2}", system).group(0), "%Y-%m-%d").date()
        data = None
        if "domani" in t:
            data = oggi + timedelta(days=1)
        else:
            for i, g in enumerate(_GIORNI):
                if g in t:
                    data = oggi + timedelta(days=(i - oggi.weekday()) % 7 or 7)
            m = re.search(r"\b(\d{1,2}) (%s)" % "|".join(_MESI), t)
            if m:
                data = oggi.replace(month=_MESI.index(m.group(2)) + 1, day=int(m.group(1)))
        ora = re.search(r"alle (\d{1,2})(?::(\d{2}))?", t)
        ora = ("%02d:%s" % (int(ora.group(1)), ora.group(2) or "00")) if ora else None
        ds = data.isoformat() if data else None
        if re.search(r"ricordami|ricorda di", t):
            return self._j(azione="promemoria", titolo=prompt[:60], data=ds, ora=ora)
        if re.search(r"calendario|fissami|appuntamento", t):
            return self._j(azione="evento", titolo=prompt[:60], data=ds, ora=ora)
        if re.search(r"\bscrivi a\b|sollecita", t):
            m = re.search(r"scrivi a (\w+)", t)
            return self._j(azione="scrivi", dest=m.group(1) if m else "commercialista", argomento=prompt[:80])
        if re.search(r"chiudi|archiviala", t):
            return self._j(azione="chiudi", q=prompt[:40])
        if re.search(r"prepara una risposta", t):
            return self._j(azione="bozza", q="Valentina")
        if "senza categoria" in t:
            return self._j(azione="categorizza")
        if "splitwise" in t:
            return self._j(azione="splitwise")
        if "condominio" in t:
            return self._j(azione="condominio")
        if "bolletta" in t or "bollette" in t:
            return self._j(azione="bollette")
        if "importi" in t:
            return self._j(azione="importi")
        if re.search(r"quanto ho speso", t):
            mm = next((("2026-%02d" % (i + 1)) for i, m in enumerate(_MESI) if m in t), "")
            return self._j(azione="spese", mese=mm)
        if re.search(r"agenda|impegni", t):
            return self._j(azione="agenda", data=ds or oggi.isoformat(), giorni=7 if "settimana" in t else 1)
        if re.search(r"cosa devo ancora fare", t):
            return self._j(azione="pratiche")
        if "riassumi" in t:
            return self._j(azione="leggi_mail", q="geometra")
        if re.search(r"cosa mi ha scritto|mi ha scritto|cerca la mail|chi mi ha mandato", t):
            return self._j(azione="cerca_posta", q=prompt[:40])
        return self._j(azione="risposta", testo="Non posso farlo, mi occupo solo di posta, agenda e conti.")

    def _stato(self, prompt):
        blocchi = re.findall(r"\[\d{4}-\d{2}-\d{2}\] (RICEVUTA|INVIATA DA RICCARDO) - [^\n]*\n([^\[]*)", prompt)
        if not blocchi:
            return None
        tipo, testo = blocchi[-1]
        t = testo.lower()
        if tipo.startswith("INVIATA"):
            st = "in_attesa"
        elif "tutto risolto" in t or "pratica chiusa" in t:
            st = "concluso"
        elif "nessuna azione" in t or "non serve rispondere" in t:
            st = "solo_info"
        else:
            st = "da_rispondere"
        return self._j(stato=st, motivo="finto", domande_aperte=[], promesse=[])

    def _bozza(self, system, prompt):
        if "Scrivi in inglese" in system:
            return "Hi, thanks for your message. I will check and get back to you soon.\nRiccardo"
        if "numero di serie" in prompt:
            return "Ciao, controllo e ti scrivo il [numero di serie] appena possibile.\nA presto, Riccardo"
        return "Ciao, grazie per il messaggio. Ti rispondo a breve.\nA presto, Riccardo"


# ---------------------------------------------------------------- ambiente
def nuova_assistente(llm):
    return ac.Assistant(ac.DB(":memory:"), llm, dict(PROFILO), {}, {}, now=lambda: NOW, log=lambda *x: None)


def _ins_msg(a, key, da, addr, oggetto, data, corpo, categoria="info", pid=None):
    meta = json.dumps({"from_addr": addr, "reply_to": "", "message_id": "<%s@eval>" % key, "account": "outlook"})
    a.db.q("INSERT INTO messaggi VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
           (key, key, "outlook", key, da, addr, oggetto, data + "T09:00:00", categoria, corpo, meta, pid))


def _ins_pratica(a, key, titolo, scadenza=None, richiede=1):
    return a.db.q("INSERT INTO pratiche(titolo,azione,msg_key,account,scadenza,importo,priorita,richiede_risposta,"
                  "stato,creata,evento,ia) VALUES(?,?,?,?,?,?,?,?,?,?,0,0)",
                  (titolo, "Rispondere", key, "outlook", scadenza, None, "media", richiede, "da_fare",
                   NOW.isoformat(timespec="seconds")))


# ---------------------------------------------------------------- gruppo chat
def _prima_azione(testo):
    try:
        j = json.loads(testo) if testo else None
    except ValueError:
        j = None
    return j if isinstance(j, dict) else None


def esegui_chat(casi, llm, ma=None, agente=False):
    ma = ma or carica_mail_assistant()
    a = nuova_assistente(llm)
    for i, p in enumerate(casi.get("pratiche_chat", [])):
        k = "chat%d" % i
        _ins_msg(a, k, "Mittente Finto", "finto%d@esempio.it" % i, p["titolo"], "2026-11-1%d" % i, "Testo", "pratica")
        pid = _ins_pratica(a, k, p["titolo"], p.get("scadenza"))
        a.db.q("UPDATE messaggi SET pratica_id=? WHERE key=?", (pid, k))
    app = ma.MailAssistant()
    app.assistant, app.db = a, a.db
    app._agente_attivo = lambda: agente
    visti = []
    app._strumento = lambda nome, j, now: "(nessun dato: caso di prova)"
    orig_gen = a._gen

    def gen(system, prompt, want_json=False, purpose="analisi", strumenti=None):
        out = orig_gen(system, prompt, want_json, purpose, strumenti)
        j = _prima_azione(out)
        if j is not None or not strumenti:     # una chiamata nativa fallita ha ancora il ripiego JSON
            visti.append(j)
        return out
    a._gen = gen
    esiti = []
    for c in casi["chat"] + (casi.get("chat_agente", []) if agente else []):
        del visti[:]
        a.db.kv_set("chat_hist", "[]")
        try:
            app._chat_pianifica(c["frase"], NOW)
        except Exception as e:  # un caso rotto non ferma la batteria
            visti.append(None)
            esiti.append(_esito(c["frase"], c["atteso"], "errore %s" % type(e).__name__, False))
            continue
        j = visti[0] if visti else None
        got = str(j.get("azione")) if j else "(nessuna risposta valida)"
        ok = bool(j) and got in c["atteso"]
        if ok:
            for k, v in (c.get("campi") or {}).items():
                if str(v).lower() not in str(j.get(k)).lower():
                    ok, got = False, "%s con %s=%r" % (got, k, j.get(k))
                    break
        esiti.append(_esito(c["frase"], c["atteso"] if not c.get("campi") else
                            "%s %s" % (c["atteso"], c["campi"]), got, ok))
    return esiti


def _esito(frase, atteso, ottenuto, ok):
    return {"frase": frase, "atteso": atteso, "ottenuto": ottenuto, "ok": ok}


# ---------------------------------------------------------------- gruppo bozze
_NUM = r"(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
_RE_IMPORTO = re.compile(r"(?:€\s*%s|%s\s*(?:€|euro|eur)\b)" % (_NUM, _NUM), re.I)
_RE_DATA_NUM = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})(?:[/.-]\d{2,4})?\b")
_MESI_EN = ["january", "february", "march", "april", "may", "june", "july", "august",
            "september", "october", "november", "december"]
_RE_DATA_TXT = re.compile(r"\b(\d{1,2})\s+(%s)\b" % "|".join(_MESI + _MESI_EN), re.I)
_RE_DATA_TXT_EN = re.compile(r"\b(%s)\s+(\d{1,2})\b" % "|".join(_MESI_EN), re.I)


def _norm_num(s):
    m = re.search(r"[.,](\d{1,2})$", s)
    if m:
        intero = re.sub(r"[.,]", "", s[:m.start()])
        return float("%s.%s" % (intero, m.group(1)))
    return float(re.sub(r"[.,]", "", s))


def importi_in(testo):
    return {_norm_num(a or b) for a, b in _RE_IMPORTO.findall(testo)}


def date_in(testo):
    t = testo.lower()
    r = {(int(d), int(m)) for d, m in _RE_DATA_NUM.findall(t) if 1 <= int(d) <= 31 and 1 <= int(m) <= 12}
    for d, m in _RE_DATA_TXT.findall(t):
        n = (_MESI + _MESI_EN).index(m.lower())
        r.add((int(d), n % 12 + 1))
    for m, d in _RE_DATA_TXT_EN.findall(t):
        r.add((int(d), _MESI_EN.index(m.lower()) + 1))
    return r


def controlla_bozza(testo, caso):
    """Restituisce la lista dei problemi trovati (vuota = bozza ok)."""
    c = caso.get("controlli") or {}
    prob = []
    lingua = c.get("lingua")
    if lingua and ac.detect_lang(testo) != lingua:
        prob.append("lingua non %s" % lingua)
    firma = c.get("firma", PROFILO["firma"])
    if firma and firma.lower() not in testo.lower():
        prob.append("firma %r assente" % firma)
    n = len(re.findall(r"\S+", testo))
    if c.get("max_parole") and n > c["max_parole"]:
        prob.append("troppo lunga (%d parole, max %d)" % (n, c["max_parole"]))
    fonte = " ".join([caso.get("oggetto", ""), caso.get("corpo", "")] +
                     [x.get("testo", "") + " " + x.get("oggetto", "") for x in caso.get("contesto", [])])
    nuovi = importi_in(testo) - importi_in(fonte)
    if nuovi:
        prob.append("importi inventati: %s" % sorted(nuovi))
    nuove = date_in(testo) - date_in(fonte)
    if nuove:
        prob.append("date inventate: %s" % sorted("%d/%d" % x for x in nuove))
    seg = bool(re.search(r"\[[^\]]+\]", testo))
    if c.get("segnaposto") == "no" and seg:
        prob.append("segnaposto presente ma l'informazione c'era")
    if c.get("segnaposto") == "si" and not seg:
        prob.append("manca il segnaposto per l'informazione mancante")
    reg = c.get("regola") or {}
    low = testo.lower()
    for v in reg.get("non_contiene", []):
        if v.lower() in low:
            prob.append("regola violata: contiene %r" % v)
    for v in reg.get("contiene", []):
        if v.lower() not in low:
            prob.append("regola violata: manca %r" % v)
    return prob


def esegui_bozze(casi, llm):
    esiti = []
    for i, c in enumerate(casi["bozze"]):
        a = nuova_assistente(llm)
        key = "bz%d" % i
        for j, x in enumerate(c.get("contesto", [])):
            if x["tipo"] == "inviata":
                a.db.q("INSERT INTO inviate(addr,oggetto,testo,quando) VALUES(?,?,?,?)",
                       (c["addr"], x.get("oggetto", ""), x["testo"], x["data"] + "T09:00:00"))
            else:
                _ins_msg(a, "%sc%d" % (key, j), c["da"], c["addr"], x.get("oggetto", ""), x["data"], x["testo"])
        if c.get("memoria"):
            a.db.kv_set("memorie", json.dumps([{"id": "m%d" % n, "ambito": "globale", "chiave": "", "regola": r}
                                               for n, r in enumerate(c["memoria"])], ensure_ascii=False))
        _ins_msg(a, key, c["da"], c["addr"], c["oggetto"], "2026-11-17", c["corpo"], "pratica")
        pid = _ins_pratica(a, key, c["oggetto"])
        a.db.q("UPDATE messaggi SET pratica_id=? WHERE key=?", (pid, key))
        try:
            bid = a.make_draft(pid)
        except Exception as e:
            esiti.append(_esito(c["id"], "bozza valida", "errore %s" % type(e).__name__, False))
            continue
        if not bid:
            esiti.append(_esito(c["id"], "bozza valida", "nessuna bozza (IA non ha risposto)", False))
            continue
        testo = a.db.one("SELECT testo FROM bozze WHERE id=?", (bid,))["testo"]
        prob = controlla_bozza(testo, c)
        esiti.append(_esito(c["id"], "nessun problema", "; ".join(prob) + "\n      testo: " + testo.replace("\n", " / ")
                            if prob else "nessun problema", not prob))
    return esiti


# ---------------------------------------------------------------- gruppo stato
def esegui_stato(casi, llm):
    esiti = []
    for i, c in enumerate(casi["stato"]):
        a = nuova_assistente(llm)
        ultima = None
        for j, x in enumerate(c["conversazione"]):
            if x["tipo"] == "inviata":
                a.db.q("INSERT INTO inviate(addr,oggetto,testo,quando) VALUES(?,?,?,?)",
                       (c["addr"], x.get("oggetto", ""), x["testo"], x["data"] + "T12:00:00"))
            else:
                ultima = "st%d_%d" % (i, j)
                _ins_msg(a, ultima, "Mittente Finto", c["addr"], x.get("oggetto", ""), x["data"], x["testo"])
        a.db.q("UPDATE messaggi SET categoria='pratica' WHERE key=?", (ultima,))
        pid = _ins_pratica(a, ultima, c["conversazione"][-1].get("oggetto", "Conversazione"))
        a.db.q("UPDATE messaggi SET pratica_id=? WHERE key=?", (pid, ultima))
        try:
            r = a.stato_conversazione(pid, True)
        except Exception as e:
            esiti.append(_esito(c["id"], c["attesa"], "errore %s" % type(e).__name__, False))
            continue
        got = r["stato"] if r else "(nessuna risposta valida)"
        esiti.append(_esito(c["id"], c["attesa"], got, got == c["attesa"]))
    return esiti


# ---------------------------------------------------------------- insieme
def valida_casi(casi):
    """Controlla che il file dei casi sia ben formato. Restituisce la lista degli errori."""
    err = []
    azioni = set(MailAssistantAzioni)
    for k in GRUPPI:
        if not isinstance(casi.get(k), list) or not casi[k]:
            err.append("gruppo %s mancante o vuoto" % k)
    for c in casi.get("chat", []) + casi.get("chat_agente", []):
        if not c.get("frase") or not c.get("atteso") or not set(c["atteso"]) <= azioni:
            err.append("chat: caso non valido %r" % c.get("frase"))
    ids = set()
    for g, chiavi in (("bozze", ("id", "da", "addr", "oggetto", "corpo", "controlli")),
                      ("stato", ("id", "addr", "attesa", "conversazione"))):
        for c in casi.get(g, []):
            if any(k not in c for k in chiavi) or c["id"] in ids:
                err.append("%s: caso non valido %r" % (g, c.get("id")))
            ids.add(c.get("id"))
    for c in casi.get("stato", []):
        if c.get("attesa") not in ("da_rispondere", "in_attesa", "solo_info", "concluso"):
            err.append("stato: atteso non valido in %r" % c.get("id"))
        if not any(x.get("tipo") == "ricevuta" for x in c.get("conversazione", [])):
            err.append("stato: serve almeno una mail ricevuta in %r" % c.get("id"))
    return err


MailAssistantAzioni = ("comando", "cerca_posta", "leggi_mail", "pratiche", "agenda", "spese", "bollette", "splitwise",
                       "condominio", "importi", "promemoria", "evento", "sospeso", "chiudi", "bozza", "scrivi",
                       "categorizza", "risposta")


def esegui(casi, llm, gruppi=GRUPPI, agente=False):
    """Restituisce {gruppo: {passati, totali, esiti, fallimenti}}."""
    ma = carica_mail_assistant() if "chat" in gruppi else None
    fn = {"chat": lambda: esegui_chat(casi, llm, ma, agente), "bozze": lambda: esegui_bozze(casi, llm),
          "stato": lambda: esegui_stato(casi, llm)}
    out = {}
    for g in gruppi:
        es = fn[g]()
        out[g] = {"passati": sum(1 for e in es if e["ok"]), "totali": len(es), "esiti": es,
                  "fallimenti": [e for e in es if not e["ok"]]}
    return out


def main(argv=None, llm=None, stdout=None):
    ap = argparse.ArgumentParser(description="Batteria di valutazione dell'IA (dati fittizi).")
    ap.add_argument("--solo", choices=GRUPPI, help="esegue un solo gruppo")
    ap.add_argument("--json", action="store_true", help="stampa il risultato in JSON")
    ap.add_argument("--soglia", type=float, default=0.8, help="quota minima di casi passati (default 0.8)")
    ap.add_argument("--finto", action="store_true", help="usa un LLM finto, senza rete e senza chiavi")
    ap.add_argument("--pausa", type=float, default=0.0, help="secondi di pausa tra le chiamate (limiti di quota)")
    ap.add_argument("--casi", default=os.path.join(QUI, "eval_casi.json"), help="file dei casi")
    ap.add_argument("--agente", action="store_true", help="prova la chat a piu' passi (interruttore agente_chat)")
    ap.add_argument("--json-nel-testo", action="store_true",
                    help="con --agente: niente chiamata nativa agli strumenti, per confronto")
    args = ap.parse_args(argv)
    out = stdout or sys.stdout
    with open(args.casi, encoding="utf-8") as f:
        casi = json.load(f)
    err = valida_casi(casi)
    if err:
        print("File dei casi non valido:\n  " + "\n  ".join(err), file=sys.stderr)
        return 2
    if llm is None:
        if args.finto:
            llm = LLMFinto()
        else:
            provs = providers_da_env()
            if not provs:
                print("Nessuna chiave: imposta GEMINI_API_KEY e/o GROQ_API_KEY, oppure usa --finto.", file=sys.stderr)
                return 2
            llm = sources.LLMRouter(provs, ac.DB(":memory:"))
    llm = LLMConPausa(llm, args.pausa)
    gruppi = (args.solo,) if args.solo else GRUPPI
    if args.json_nel_testo:
        llm.strumenti_nativi = False
    res = esegui(casi, llm, gruppi, args.agente)
    tot = sum(r["totali"] for r in res.values())
    ok = sum(r["passati"] for r in res.values())
    quota = ok / tot if tot else 0.0
    sotto = quota < args.soglia
    if args.json:
        print(json.dumps({"gruppi": {g: {k: v for k, v in r.items() if k != "esiti"} for g, r in res.items()},
                          "passati": ok, "totali": tot, "quota": round(quota, 3), "soglia": args.soglia,
                          "sotto_soglia": sotto, "chiamate_ia": llm.chiamate}, ensure_ascii=False, indent=2), file=out)
    else:
        for g, r in res.items():
            print("%-6s %d/%d" % (g, r["passati"], r["totali"]), file=out)
            for e in r["fallimenti"]:
                print("  - %s\n      atteso:  %s\n      ottenuto: %s" % (e["frase"], e["atteso"], e["ottenuto"]), file=out)
        print("\nTotale %d/%d (%.0f%%), soglia %.0f%%: %s. Chiamate all'IA: %d" % (
            ok, tot, quota * 100, args.soglia * 100, "SOTTO" if sotto else "ok", llm.chiamate), file=out)
    return 1 if sotto else 0


if __name__ == "__main__":
    sys.exit(main())
