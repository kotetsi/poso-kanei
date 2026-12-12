const CACHE = "poso-kanei-v10";
const BG = "poso-kanei-bg-1";   // μοντέλο καθαρίσματος φόντου: κατεβαίνει μία φορά
const FILES = ["./", "index.html", "manifest.json", "icon-192.png", "icon-512.png", "bgremove.js"];
self.addEventListener("install", e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(FILES.map(f => new Request(f, { cache: "reload" }))))); self.skipWaiting(); });
self.addEventListener("activate", e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE && k !== BG).map(k => caches.delete(k))))); self.clients.claim(); });
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (u.origin !== location.origin || e.request.method !== "GET") return;
  if (u.pathname.includes("/bg/")) {
    e.respondWith(caches.open(BG).then(c => c.match(e.request).then(hit => hit || fetch(e.request).then(r => { if (r.ok) c.put(e.request, r.clone()); return r; }))));
    return;
  }
  // πάντα η τελευταία έκδοση από το GitHub (χωρίς την προσωρινή μνήμη του κινητού), αλλιώς η αποθηκευμένη
  e.respondWith(fetch(e.request, { cache: "no-cache" }).then(r => { const c = r.clone(); caches.open(CACHE).then(x => x.put(e.request, c)); return r; }).catch(() => caches.match(e.request)));
});
