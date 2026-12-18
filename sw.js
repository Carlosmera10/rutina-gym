// Guarda la app para usarla sin conexión en el gimnasio.
// Primero intenta descargar de internet (así siempre ves la última versión);
// solo si no hay conexión usa la copia guardada.
//
// Seguridad (todas las apps comparten el dominio carlosmera10.github.io):
//  - caché con nombre propio («rutina-gym-vN»): no lee ni borra cachés de otras apps;
//  - solo guarda los archivos de esta app (lista FILES) y solo atiende peticiones de su carpeta.
// Sube el número de versión en cada cambio para que el móvil se actualice.
const CACHE = "rutina-gym-v14";
const SCOPE = new URL("./", self.location).pathname;          // «/rutina-gym/»
const FILES = ["./", "index.html", "app.webmanifest", "icon.svg", "icon-192.png", "icon-512.png",
  "fonts/archivo-latin-wdth-normal.woff2", "fonts/archivo-latin-ext-wdth-normal.woff2"];
const OWN = new Set(FILES.map(f => new URL(f, self.location).href));
const INDEX = new URL("index.html", self.location).href;

self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(FILES.map(f => new Request(f, { cache: "reload" })))));
  self.skipWaiting();
});

self.addEventListener("activate", e => {
  // Borra solo versiones anteriores de esta misma app: «rutina-gym-…» y las de su nombre antiguo («tecnica-v1…v13»).
  e.waitUntil(caches.keys().then(keys => Promise.all(
    keys.filter(k => k !== CACHE && (k.startsWith("rutina-gym-") || /^tecnica-v\d+$/.test(k))).map(k => caches.delete(k))
  )));
  self.clients.claim();
});

self.addEventListener("fetch", e => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin || !url.pathname.startsWith(SCOPE)) return;   // no es de esta app
  const key = url.origin + url.pathname;                                               // sin «?…»
  const navigate = req.mode === "navigate";
  if (!OWN.has(key) && !navigate) return;                                              // solo archivos propios
  const target = OWN.has(key) ? key : INDEX;
  e.respondWith(
    fetch(req, { cache: "no-store" })
      .then(res => {
        if (res.ok && res.type === "basic" && OWN.has(key)) {
          const copy = res.clone();
          caches.open(CACHE).then(c => c.put(key, copy));
        }
        return res;
      })
      .catch(() => caches.open(CACHE)
        .then(c => c.match(target).then(r => r || (navigate ? c.match(INDEX) : undefined)))
        .then(r => r || Response.error()))
  );
});
