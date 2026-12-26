"""«Un solo cervello»: quali modelli usa la chat lo decidono le stesse impostazioni dell'app usate dai lavori.

Rispetta gli spegnimenti fatti nell'app e aggiunge i provider gratuiti (o locali) collegati li' e assenti dai file.
Non aggiunge mai un provider a pagamento. Modulo puro."""
import provider_ai as PA

ORDINE = ('gemini', 'groq', 'ollama')       # solo questi si possono aggiungere alla chat
TETTO_GIORNO = 200


def scegli(lista, attivi, chiave):
    """`lista`: provider della chat (file). `attivi`: interruttori dell'app. `chiave(nome)`: chiave incollata nell'app."""
    out = [p for p in lista if attivi.get(p['name']) is not False]
    nomi = {p['name'] for p in lista}
    for n in ORDINE:
        if n in nomi or not attivi.get(n):
            continue
        k = chiave(n)
        if not k:
            continue
        c = PA.CATALOGO[n]
        p = {'name': n, 'kind': c['kind'], 'model': c['modello'], 'api_key': k, 'daily_limit': TETTO_GIORNO}
        if c['kind'] == 'openai':
            p['base_url'] = c['base_url']
        out.append(p)
    return out or lista      # spegnere tutto non deve zittire la chat
