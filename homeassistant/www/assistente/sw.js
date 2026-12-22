/* Service worker di Lio: notifiche push + cache dei file statici (stale-while-revalidate).
 * - Cache "lio-static-<versione>", dove <versione> viene da versione.json (se non c'e', "0").
 * - Cambiata la versione, le cache vecchie si cancellano. versione.json non si mette MAI in cache: lo legge
 *   lio_extra_aggiorna.js (banner "Nuova versione") con cache no-store.
 * - File con ?v=<12 esadecimali> (messo da lio_main.js): il contenuto per quell'indirizzo non cambia, quindi cache-first.
 * - File senza versione (es. lio.html, icone): stale-while-revalidate, rispondo dalla cache e aggiorno in background.
 * - Non si tocca: richieste non GET, altre origini, ?v=<timestamp> (modalita' Home Assistant), tutto cio' che non e' un file statico. */
const PREFISSO = 'lio-static-';
const ESTENSIONI = /\.(js|css|html|png|svg|ico|webmanifest|woff2?)$/i;
const VERSIONE_HEX = /[?&]v=[0-9a-f]{12}(?![0-9a-f])/;
const VERSIONE_TEMPO = /[?&]v=\d{13}(?!\d)/;
const CONTROLLO_MS = 5 * 60 * 1000;
let nomeCache = null;      // cache corrente (si ricava da versione.json o da quella gia' presente)
let ultimoControllo = 0;

/* Decide se e come gestire una richiesta. Ritorna 'cache-first' | 'swr' | null (non gestire). Esportata per i test. */
function strategia(req, origine) {
  if (!req || req.method !== 'GET' || req.headers && req.headers.get && req.headers.get('range')) return null;
  let u; try { u = new URL(req.url); } catch (e) { return null; }
  if (u.origin !== origine) return null;
  if (/(^|\/)versione\.json$/.test(u.pathname)) return null;
  if (VERSIONE_TEMPO.test(u.search)) return null;
  const nav = req.mode === 'navigate';
  if (!nav && !ESTENSIONI.test(u.pathname)) return null;
  if (!nav && VERSIONE_HEX.test(u.search)) return 'cache-first';
  return 'swr';
}
/* Chiave di cache: per le pagine si ignora la query (es. ?code=... del login). */
function chiave(req) {
  const u = new URL(req.url);
  return req.mode === 'navigate' ? u.origin + u.pathname : u.href;
}
async function leggiVersione() {
  try {
    const r = await fetch('versione.json?t=' + Date.now(), { cache: 'no-store' });
    if (!r.ok) return null;
    const d = await r.json();
    const v = d && (d.versione != null ? d.versione : d.version);
    return v == null ? null : String(v);
  } catch (e) { return null; }
}
/* Allinea la cache alla versione corrente e cancella le altre. Senza rete non cambia nulla. */
async function allinea() {
  ultimoControllo = Date.now();
  const v = await leggiVersione();
  const attuale = v ? PREFISSO + v : null;
  const nomi = (await caches.keys()).filter((n) => n.startsWith(PREFISSO));
  if (attuale) nomeCache = attuale;
  else if (!nomeCache) nomeCache = nomi[0] || PREFISSO + '0';
  await Promise.all(nomi.filter((n) => n !== nomeCache).map((n) => caches.delete(n)));
}
async function rispondi(event, tipo) {
  const req = event.request;
  if (!nomeCache) await allinea();
  const cache = await caches.open(nomeCache);
  const k = chiave(req);
  const trovata = await cache.match(k);
  const rete = () => fetch(req).then((r) => {
    if (r && r.status === 200 && r.type === 'basic') { try { cache.put(k, r.clone()); } catch (e) { /* ignora */ } }
    return r;
  });
  if (trovata) {
    if (tipo === 'swr') event.waitUntil(rete().catch(() => {}));
    if (Date.now() - ultimoControllo > CONTROLLO_MS) event.waitUntil(allinea().catch(() => {}));
    return trovata;
  }
  return rete();
}

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(allinea().catch(() => {}).then(() => self.clients.claim())));
self.addEventListener('fetch', (event) => {
  const tipo = strategia(event.request, self.location.origin);
  if (tipo) event.respondWith(rispondi(event, tipo).catch(() => fetch(event.request)));
});
/* ---- Notifiche push ----
 * Payload dal motore (push.py): { titolo, testo, tag, vai, url, cat }. iOS toglie il permesso se un push NON mostra
 * una notifica: showNotification va sempre chiamata, anche con un payload illeggibile. */
const SCHERMATE = ['oggi', 'chat', 'feed', 'posta', 'agenda', 'wallet', 'casa', 'centro', 'impostazioni'];
function leggiPayload(ev) {
  let d = {};
  try { d = ev && ev.json ? ev.json() : {}; } catch (e) {
    try { d = { testo: ev.text() }; } catch (e2) { d = {}; }
  }
  return d && typeof d === 'object' ? d : {};
}
/* Titolo, opzioni e schermata da aprire. Pura: la provano i test. */
function costruisciNotifica(d) {
  d = d && typeof d === 'object' ? d : {};
  const vai = SCHERMATE.includes(d.vai) ? d.vai : 'chat';
  return {
    titolo: String(d.titolo || 'Lio').slice(0, 80),
    opzioni: {
      body: String(d.testo || 'Apri Lio per i dettagli.').slice(0, 140),
      tag: d.tag ? String(d.tag).slice(0, 60) : undefined,
      renotify: !!d.tag,
      icon: 'icon-180.png',
      badge: 'icon-180.png',
      lang: 'it',
      data: { vai, url: typeof d.url === 'string' ? d.url : '' },
    },
  };
}
/* Indirizzo da aprire al tocco: quello mandato dal motore se e' della stessa origine del service worker, altrimenti la cartella dell'app. */
function destinazione(data, scope, origine) {
  const vai = data && SCHERMATE.includes(data.vai) ? data.vai : 'chat';
  try {
    const u = new URL((data && data.url) || scope, scope);
    if (u.origin === origine) { u.search = '?vai=' + vai; u.hash = ''; return u.href; }
  } catch (e) { /* ricado sotto */ }
  return scope + '?vai=' + vai;
}
if (typeof module !== 'undefined') module.exports = { strategia, chiave, PREFISSO, costruisciNotifica, destinazione, leggiPayload };

self.addEventListener('push', (event) => {
  const n = costruisciNotifica(leggiPayload(event.data));
  event.waitUntil(self.registration.showNotification(n.titolo, n.opzioni));
});

/* Tocco: se Lio e' gia' aperto lo porta davanti e gli dice dove andare; se e' chiuso lo apre sulla schermata giusta. */
self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const data = event.notification.data || {};
  const vai = SCHERMATE.includes(data.vai) ? data.vai : 'chat';
  event.waitUntil((async () => {
    const schede = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    for (const c of schede) {
      try {
        if (new URL(c.url).origin !== self.location.origin) continue;
        if ('focus' in c) await c.focus();
        c.postMessage({ tipo: 'lio-vai', vai });
        return;
      } catch (e) { /* prova la successiva */ }
    }
    if (self.clients.openWindow) return self.clients.openWindow(destinazione(data, self.registration.scope, self.location.origin));
  })());
});
