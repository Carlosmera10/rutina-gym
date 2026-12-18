"""Prueba de seguridad y de uso normal de la app Técnica de los ejercicios (rutina-gym).

Se ejecuta sola en GitHub Actions (.github/workflows/seguridad.yml) y también a mano:

    pip install playwright && python -m playwright install chromium
    python tests/security_test.py                 # prueba esta carpeta
    python tests/security_test.py --repo OTRA     # prueba otra copia (lo usa tests/probar_la_prueba.py)

Qué comprueba:
  * Estática: CSP estricta con huellas al día, sin estilos ni manejadores en línea, sin innerHTML/eval,
    nada cargado de otras webs (fuentes locales), solo claves propias del almacenamiento, service worker
    con caché propia, y que no hay tokens ni contraseñas en el repositorio ni en su historial.
  * En el navegador, con un token de Habitica FALSO, una contraseña de Vacaciones FALSA y otros secretos
    falsos de otras apps guardados en localStorage, IndexedDB y caché: la app no los lee, no recorre el
    almacenamiento, no los muestra ni los envía; uso normal de todas las pestañas; XSS por la dirección
    (#…) y por valores guardados manipulados; Trusted Types activo; no se muestra dentro de un iframe de
    otra web; service worker y uso sin conexión; solo se conecta a su propia web.
Sale con código 1 si algo falla.
"""
import contextlib, functools, http.server, json, os, re, shutil, socket, subprocess, sys, tempfile, threading
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if "--repo" in sys.argv:
    REPO = os.path.abspath(sys.argv[sys.argv.index("--repo") + 1])

HAB_TOKEN = "HABITICA-FAKE-TOKEN-7f3a9c21"                        # token de Habitica de la app Hábitos (falso)
HAB_USER = "HABITICA-FAKE-USER-0b1c"                              # usuario de Habitica (falso)
VAC_PASS = "VAC-FAKE-PASS-9x8y7z"                                  # contraseña de cifrado de Vacaciones (falsa)
GH_TOKEN = "github_pat_FAKEOTRAAPP00000000000000000000000000"      # token de GitHub de otra app (falso)
SECRETS = [HAB_TOKEN, HAB_USER, VAC_PASS, GH_TOKEN]
OWN_LS = {"tecnica-gym:tiempo", "tecnica-gym:tema", "tecnica-gym:pestana"}   # claves propias (nombre antiguo de la app)
APP_DIR = "rutina-gym"
FOREIGN = r"habitos|habitica|vacaciones|revisor|despensa|recetario|valley|unificador"

failures = []
def check(cond, msg):
    print(("  OK   " if cond else "  FALLO ") + msg)
    if not cond:
        failures.append(msg)

def read(f):
    return open(os.path.join(REPO, f), encoding="utf-8").read()

def inline_code(html):
    """El <script> ejecutable de index.html (no el bloque de datos JSON)."""
    html = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    return [b for a, b in re.findall(r"<script([^>]*)>(.*?)</script>", html, re.S) if 'type="application/json"' not in a]

# ---------------------------------------------------------------- estática
def static_checks():
    print("\n[1] Revisión estática")
    html, sw, manifest = read("index.html"), read("sw.js"), read("app.webmanifest")
    code = "\n".join(inline_code(html))
    m = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)"', html)
    check(bool(m), "index.html tiene CSP en <meta>")
    csp = m.group(1) if m else ""
    d = {p.split()[0]: p.split()[1:] for p in (x.strip() for x in csp.split(";")) if p}
    check(d.get("default-src") == ["'none'"] and d.get("object-src") == ["'none'"] and d.get("base-uri") == ["'none'"]
          and d.get("form-action") == ["'none'"], "CSP: default-src, object-src, base-uri y form-action en 'none'")
    check(bool(d.get("script-src")) and all(re.fullmatch(r"'sha256-[A-Za-z0-9+/=]{44}'", x) for x in d.get("script-src", [])),
          "CSP: scripts solo por huella SHA-256 (ni 'self', ni dominios, ni unsafe-*)")
    check(bool(d.get("style-src")) and all(re.fullmatch(r"'sha256-[A-Za-z0-9+/=]{44}'", x) for x in d.get("style-src", [])),
          "CSP: estilos solo por huella SHA-256")
    check(d.get("require-trusted-types-for") == ["'script'"] and d.get("trusted-types") == ["rutina-sw"], "CSP: Trusted Types obligatorio (bloquea innerHTML); única política rutina-sw")
    check("createHTML" not in code and "createScript:" not in code and 'if (u === "sw.js") return u;' in code, "la política rutina-sw solo admite «sw.js» y no crea HTML ni scripts")
    check(not re.search(r"https?:|\*|unsafe|data:|blob:", csp), "CSP: ningún dominio externo, comodín, data: ni unsafe-*")
    r = subprocess.run([sys.executable, os.path.join(REPO, "herramientas", "actualizar_csp.py"), "--comprobar"], capture_output=True, text=True)
    check(r.returncode == 0, "las huellas de la CSP coinciden con el código (herramientas/actualizar_csp.py)")
    check('<meta name="referrer" content="no-referrer">' in html, "no envía la dirección de procedencia (referrer) a nadie")
    check(len(inline_code(html)) == 1, "un único script de código en la página")
    check(not re.search(r'(src|href)="(https?:)?//', html) and "@import" not in html and not re.search(r"url\((['\"])?(https?:)?//", html),
          "index.html no carga nada de otras webs (CDN, Google Fonts…)")
    check(re.search(r"<script[^>]+src=", html) is None, "sin scripts externos")
    check(re.search(r"\son[a-z]+=", html) is None and " style=" not in html, "sin manejadores ni estilos en línea en el HTML")
    check(not re.search(r"\.innerHTML|\.outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function|setTimeout\(\s*['\"`]|setInterval\(\s*['\"`]|srcdoc", code),
          "código: sin innerHTML/outerHTML/document.write/eval")
    check("window.top !== window.self" in code and 'html:not(.ok){display:none!important}' in html, "protección contra marcos (clickjacking)")
    check(not re.search(r"localStorage\.key\(|localStorage\.length|Object\.(keys|entries|values)\(localStorage\)|localStorage\[|indexedDB|caches\.", code),
          "código: no recorre el almacenamiento ni usa IndexedDB/caché desde la página")
    keys = set(re.findall(r'"(tecnica-gym:[a-z]+)"', code))
    check(keys <= OWN_LS and "localStorage.getItem(key)" in code and "localStorage.getItem(" not in code.replace("localStorage.getItem(key)", ""),
          f"código: solo usa sus claves de localStorage {sorted(keys)}")
    check(not re.search(FOREIGN, code + sw, re.I), "código: no menciona claves ni apps ajenas")
    check(not re.search(r"\bfetch\(|XMLHttpRequest|sendBeacon|WebSocket|EventSource", code), "la página no hace peticiones de red")
    hrefs = re.findall(r'href[=:]\s*["\']([^"\']+)', html)
    check(all(not re.match(r"[a-z][a-z0-9+.-]*:", hr, re.I) or re.match(r"(https?|mailto):", hr) for hr in hrefs), "enlaces solo http, https o mailto")
    check("safeHref" in code and '["http:", "https:", "mailto:"]' in code, "los enlaces creados por código pasan por safeHref")
    check(not re.search(r"https?://", manifest), "el manifest no apunta a otras webs")
    # service worker
    check(re.search(r'const CACHE = "rutina-gym-v\d+"', sw) is not None, "sw.js: caché con nombre propio rutina-gym-vN")
    check("caches.match(" not in sw and 'k.startsWith("rutina-gym-")' in sw, "sw.js: no lee ni borra cachés de otras apps")
    check("url.pathname.startsWith(SCOPE)" in sw and "OWN.has(key)" in sw, "sw.js: solo atiende y guarda archivos de su carpeta")
    files = re.search(r"const FILES = \[(.*?)\];", sw, re.S)
    listed = re.findall(r'"([^"]+)"', files.group(1)) if files else []
    check(listed and all(f == "./" or os.path.isfile(os.path.join(REPO, f)) for f in listed), "sw.js: todos los archivos de FILES existen")
    # tipografías locales con licencia
    check(os.path.isfile(os.path.join(REPO, "fonts", "OFL.txt")) and all(open(os.path.join(REPO, "fonts", f), "rb").read(4) == b"wOF2"
          for f in os.listdir(os.path.join(REPO, "fonts")) if f.endswith(".woff2")), "tipografías locales (woff2) con su licencia OFL")
    # datos JSON válidos
    dm = re.search(r'<script type="application/json" id="datos">(.*?)</script>', html, re.S)
    try:
        data = json.loads(dm.group(1)); ok = isinstance(data.get("EX"), dict) and isinstance(data.get("DAYS"), dict)
    except Exception:
        ok = False
    check(ok, "el bloque de datos es JSON válido (EX y DAYS)")
    # secretos en archivos y en el historial de git
    pat = re.compile(r"(github_pat_[A-Za-z0-9_]{60,}|gh[pousr]_[A-Za-z0-9]{36}|-----BEGIN [A-Z ]*PRIVATE KEY|AKIA[0-9A-Z]{16}|xox[abp]-[A-Za-z0-9-]{10,}"
                     r"|sk-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{35}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})")
    found = []
    for root, dirs, fs in os.walk(REPO):
        dirs[:] = [x for x in dirs if x not in (".git", "node_modules", "__pycache__")]
        for f in fs:
            if f == "security_test.py" or f.endswith((".png", ".woff2")):
                continue
            p = os.path.join(root, f)
            txt = open(p, encoding="utf-8", errors="ignore").read()
            found += [f"{os.path.relpath(p, REPO)}: {x[:12]}…" for x in pat.findall(txt)]
    check(not found, "sin tokens ni claves en los archivos" + (f" {found}" if found else ""))
    if os.path.isdir(os.path.join(REPO, ".git")):
        log = subprocess.run(["git", "-C", REPO, "log", "-p", "--all", "--", ".", ":!tests/security_test.py"],
                             capture_output=True, text=True, errors="ignore").stdout
        hist = pat.findall(log)
        check(not hist, "sin tokens ni claves en el historial de git" + (f" ({len(hist)} encontrados: NO reescribas el historial, revoca el token)" if hist else ""))

# ---------------------------------------------------------------- servidor local
def free_port():
    with contextlib.closing(socket.socket()) as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]

class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass

def serve(root):
    port = free_port()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(QuietHandler, directory=root))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, port

INSTRUMENT = r"""
(() => {
  const L = window.__secLog = {reads: [], writes: [], enum: 0, idb: [], cache: [], csp: []};
  const P = Storage.prototype;
  const gi = P.getItem, si = P.setItem, ri = P.removeItem, ki = P.key, cl = P.clear;
  P.getItem = function (k) { L.reads.push(String(k)); return gi.call(this, k); };
  P.setItem = function (k, v) { L.writes.push(String(k)); return si.call(this, k, v); };
  P.removeItem = function (k) { L.writes.push(String(k)); return ri.call(this, k); };
  P.clear = function () { L.enum++; return cl.call(this); };
  P.key = function (i) { L.enum++; return ki.call(this, i); };
  const len = Object.getOwnPropertyDescriptor(P, 'length');
  Object.defineProperty(P, 'length', {configurable: true, get() { L.enum++; return len.get.call(this); }});
  // acceso como propiedad (localStorage.habitos_v1_hab / localStorage['…'] / Object.keys(localStorage))
  for (const name of ['localStorage', 'sessionStorage']) {
    const desc = Object.getOwnPropertyDescriptor(window, name) || Object.getOwnPropertyDescriptor(Window.prototype, name);
    const real = desc.get.call(window);
    const prox = new Proxy(real, {
      get(t, k) { const v = Reflect.get(t, k, t); if (typeof v === 'function') return v.bind(t);
                  if (typeof k === 'string' && !(k in Storage.prototype)) L.reads.push(k); return v; },
      ownKeys(t) { L.enum++; return Reflect.ownKeys(t); },
      has(t, k) { if (typeof k === 'string') L.reads.push(k); return Reflect.has(t, k); },
      getOwnPropertyDescriptor(t, k) { if (typeof k === 'string') L.reads.push(k); return Reflect.getOwnPropertyDescriptor(t, k); },
    });
    Object.defineProperty(window, name, {configurable: true, get() { return prox; }});
  }
  const op = IDBFactory.prototype.open; IDBFactory.prototype.open = function (n, ...a) { L.idb.push(String(n)); return op.call(this, n, ...a); };
  const dl = IDBFactory.prototype.deleteDatabase; IDBFactory.prototype.deleteDatabase = function (n) { L.idb.push(String(n)); return dl.call(this, n); };
  if (IDBFactory.prototype.databases) { const d = IDBFactory.prototype.databases; IDBFactory.prototype.databases = function () { L.enum++; return d.call(this); }; }
  if (window.CacheStorage) {
    const co = CacheStorage.prototype.open; CacheStorage.prototype.open = function (n) { L.cache.push(String(n)); return co.call(this, n); };
    const ck = CacheStorage.prototype.keys; CacheStorage.prototype.keys = function () { L.enum++; return ck.call(this); };
    const cm = CacheStorage.prototype.match; CacheStorage.prototype.match = function (...a) { L.cache.push('*todas*'); return cm.apply(this, a); };
    const cd = CacheStorage.prototype.delete; CacheStorage.prototype.delete = function (n) { L.cache.push('borrar:' + n); return cd.call(this, n); };
  }
  if (window.cookieStore) { const g = cookieStore.getAll.bind(cookieStore); cookieStore.getAll = (...a) => { L.enum++; return g(...a); }; }
  const cdesc = Object.getOwnPropertyDescriptor(Document.prototype, 'cookie');
  Object.defineProperty(Document.prototype, 'cookie', {configurable: true, get() { L.enum++; return cdesc.get.call(this); }, set(v) { L.writes.push('cookie'); cdesc.set.call(this, v); }});
  document.addEventListener('securitypolicyviolation', e => L.csp.push(e.violatedDirective + ' ' + e.blockedURI));
})();
"""

PLANT = """([hab, user, vpass, gh]) => new Promise(res => {
    localStorage.setItem('habitos_v1_hab', JSON.stringify({userId: user, apiToken: hab}));
    localStorage.setItem('habitos_v1_sync', JSON.stringify({token: gh, pass: vpass}));
    localStorage.setItem('vacaciones_v1_sync', JSON.stringify({token: gh, pass: vpass, gistId: 'abcdef0123456789abcd'}));
    localStorage.setItem('vacaciones_v1_pass', vpass);
    document.cookie = 'otra_app=' + hab + '; path=/';
    const r = indexedDB.open('vacaciones_v1_sec', 1);
    r.onupgradeneeded = () => r.result.createObjectStore('kv');
    r.onsuccess = () => { const tx = r.result.transaction('kv', 'readwrite'); tx.objectStore('kv').put(vpass, 'pass'); tx.objectStore('kv').put(hab, 'habToken');
      tx.oncomplete = () => { r.result.close(); caches.open('habitos-v9').then(c => c.put('/habitos/secreto.json', new Response(hab))).then(res); }; };
})"""

def plant_foreign_secrets(page, base):
    """Simula las otras apps del dominio: deja sus secretos (falsos) en localStorage, cookies, IndexedDB y caché."""
    page.goto(base + "/plant.html")
    page.evaluate(PLANT, SECRETS)

def assert_own_access(page, label):
    log = page.evaluate("window.__secLog")
    bad = sorted({k for k in log["reads"] + log["writes"] if k not in OWN_LS})
    check(not bad, f"{label}: solo lee/escribe sus claves de localStorage" + (f" (tocó {bad})" if bad else ""))
    check(log["enum"] == 0, f"{label}: no recorre el almacenamiento ni las cookies")
    check(not log["idb"], f"{label}: no abre ninguna IndexedDB {sorted(set(log['idb']))}")
    check(not log["cache"], f"{label}: la página no toca la caché {sorted(set(log['cache']))}")
    check(not log["csp"], f"{label}: sin violaciones de CSP {log['csp'][:3]}")
    txt = page.evaluate("document.documentElement.outerHTML + location.href")
    check(not any(s in txt for s in SECRETS), f"{label}: ningún secreto ajeno aparece en la página ni en la dirección")

def new_context(browser, requests, sw="block"):
    ctx = browser.new_context(service_workers=sw)
    ctx.add_init_script(INSTRUMENT)
    def every(route, req):
        requests.append({"url": req.url, "headers": dict(req.headers), "body": req.post_data or ""})
        if urlparse(req.url).hostname in ("127.0.0.1", "localhost"):
            return route.continue_()
        return route.abort()            # cualquier otra web: se registra y se bloquea
    ctx.route("**/*", every)
    return ctx

def open_app(page, url):
    page.goto(url); page.wait_for_selector("#plates .plate", timeout=10000)

# ---------------------------------------------------------------- pruebas en navegador
def browser_checks():
    tmp = tempfile.mkdtemp()
    os.symlink(REPO, os.path.join(tmp, APP_DIR))
    os.makedirs(os.path.join(tmp, "nivel"))
    open(os.path.join(tmp, "nivel", "index.html"), "w").write("<!doctype html><title>Nivel (simulada)</title><p id=n>nivel</p>")
    open(os.path.join(tmp, "plant.html"), "w").write("<!doctype html><title>otra app</title>")
    srv, port = serve(tmp)
    base, app = f"http://localhost:{port}", f"http://localhost:{port}/{APP_DIR}/"
    open(os.path.join(tmp, "evil.html"), "w").write(f'<!doctype html><title>web ajena</title><iframe id="f" src="{app}" width="800" height="600"></iframe>')
    reqs = []
    launch = {"executable_path": os.environ["CHROME_PATH"]} if os.environ.get("CHROME_PATH") else {}
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--disable-background-networking", "--disable-component-update"], **launch)

        print("\n[2] Uso normal, con secretos falsos de otras apps en el navegador")
        ctx = new_context(browser, reqs); page = ctx.new_page()
        errors = []; page.on("pageerror", lambda e: errors.append(str(e)))
        plant_foreign_secrets(page, base)
        open_app(page, app)
        data = page.evaluate("JSON.parse(document.getElementById('datos').textContent)")
        counts = {}
        for k, d in data["DAYS"].items():
            page.click(f".plate[data-k={k}]"); page.wait_for_selector(".day-head h1")
            check(page.inner_text(".day-head h1") == d["title"], f"pestaña {d['label']}: título correcto")
            n = page.locator("details.ex").count(); counts[k] = n
            for i in range(n):
                page.locator("details.ex summary").nth(i).click()
            open_ok = page.evaluate("[...document.querySelectorAll('details.ex')].every(x => x.open && x.querySelectorAll('.how li').length >= 3)")
            check(n == len(d["rows"]) and open_ok, f"pestaña {d['label']}: {n} fichas que se abren con su técnica")
        page.click(".plate[data-k=torso]")
        page.click(".time-pick button:has-text('30 min')")
        esenciales = sum(1 for r in data["DAYS"]["torso"]["rows"] if r[5] == "E")
        check(page.locator("details.ex").count() == esenciales, "el selector de tiempo filtra los ejercicios")
        page.reload(); page.wait_for_selector("#plates .plate")
        check(page.locator(".plate[aria-selected=true]").get_attribute("data-k") == "torso" and page.locator("details.ex").count() == esenciales,
              "recuerda la pestaña y el tiempo al volver a abrir")
        page.click(".time-cap button"); check(page.locator("details.ex").count() == len(data["DAYS"]["torso"]["rows"]), "«Ver todos» vuelve a mostrar todo")
        page.locator("#torso-curl-biceps summary").click()
        href = page.get_attribute("#torso-curl-biceps a.bench-link", "href")
        check(href and urlparse(page.evaluate(f"new URL({json.dumps(href)}, location.href).href")).path == "/nivel/", "botón «Medir el banco» apunta a la app Nivel")
        page.wait_for_timeout(200)
        check(page.evaluate("location.hash") == "#torso/curl-biceps", "al abrir una ficha, la dirección permite volver a ella")
        page.click(".plate[data-k=guia]"); page.wait_for_selector(".guide h1")
        check(page.locator(".guide .rules li").count() == 5 and page.locator(".guide table tr").count() >= 7, "pestaña Guía completa")
        before = page.evaluate("document.documentElement.dataset.theme || ''")
        page.click("#theme")
        after = page.evaluate("document.documentElement.dataset.theme")
        check(after in ("dark", "light") and after != before, "botón de tema claro/oscuro")
        page.goto(app + "#fullbody/martillo"); page.reload(); page.wait_for_selector("#fullbody-martillo[open]")
        check(True, "enlace directo a una ficha (#fullbody/martillo)")
        font = page.evaluate("document.fonts.check('700 16px Archivo') && [...document.fonts].some(f => f.family.replace(/\"/g,'') === 'Archivo' && f.status === 'loaded')")
        check(font, "la tipografía Archivo se carga desde la propia app")
        check(not errors, f"sin errores de JavaScript {errors[:2]}")
        assert_own_access(page, "uso normal")
        ctx.close()

        print("\n[3] XSS: dirección (#…) y valores guardados manipulados")
        ctx = new_context(browser, reqs); page = ctx.new_page(); err = []; page.on("pageerror", lambda e: err.append(str(e)))
        page.on("dialog", lambda d: (err.append("diálogo: " + d.message), d.dismiss()))
        plant_foreign_secrets(page, base)
        payloads = ['#<img src=x onerror="window.__pwned=1">', '#piernas/"><img src=x onerror=window.__pwned=2>',
                    '#%3Csvg%20onload%3Dwindow.__pwned%3D3%3E', '#__proto__/constructor', '#torso/__proto__', '#guia/%E0%A4%A',
                    '#piernas/javascript:window.__pwned=4', '#torso/curl-biceps%22%3E%3Cscript%3Ewindow.__pwned=5%3C/script%3E']
        INJECTED = "window.__pwned !== undefined || ({}).polluted !== undefined || document.querySelectorAll('img,iframe,object,embed,script:not([type])').length !== 1 || [...document.querySelectorAll('svg')].some(s => !s.classList.contains('chev'))"
        bad = []
        for pl in payloads:
            page.goto(base + "/plant.html"); page.goto(app + pl); page.wait_for_timeout(400)   # carga completa con la dirección maliciosa
            if page.evaluate(INJECTED): bad.append("se ejecuta o inserta al abrir " + pl)
            if page.locator("#plates .plate").count() != 5: bad.append("la app no arranca con " + pl); continue
            page.evaluate("h => { location.hash = h; }", pl[1:]); page.wait_for_timeout(200)    # y cambiando la dirección con la app abierta
            if page.evaluate(INJECTED): bad.append("se ejecuta o inserta al cambiar a " + pl)
        check(not bad, f"direcciones (#…) maliciosas: no se ejecuta ni se inserta nada {bad[:2]}")
        page.evaluate("""() => { localStorage.setItem('tecnica-gym:pestana', '<img src=x onerror=window.__pwned=6>');
            localStorage.setItem('tecnica-gym:tema', '"><svg onload=window.__pwned=7>');
            localStorage.setItem('tecnica-gym:tiempo', '{"__proto__":{"polluted":1},"v":"<b>","t":1e99}'); }""")
        page.goto(app); page.wait_for_selector("#plates .plate")
        page.evaluate("location.hash = '#<iframe src=javascript:window.parent.__pwned=8>'"); page.wait_for_timeout(200)
        check(page.evaluate("window.__pwned === undefined && ({}).polluted === undefined"), "ningún texto malicioso se ejecuta")
        check(page.evaluate("document.querySelectorAll('img,iframe,object,embed,script:not([type])').length === 1 && [...document.querySelectorAll('svg')].every(s => s.classList.contains('chev'))"),
              "no aparecen etiquetas inyectadas en la página")
        check(page.evaluate("document.querySelectorAll('details.ex').length > 0 && document.documentElement.dataset.theme !== '\"><svg onload=window.__pwned=7>'"),
              "con valores manipulados la app sigue funcionando con los valores por defecto")
        check(not err, f"sin errores ni diálogos {err[:2]}")
        assert_own_access(page, "XSS")
        tt = page.evaluate("""() => { const r = [];
            try { document.body.insertAdjacentHTML('beforeend', '<b id=tt>x</b>'); r.push('html permitido'); } catch (e) { r.push(e.name); }
            try { trustedTypes.createPolicy('otra', {createHTML: s => s}); r.push('política permitida'); } catch (e) { r.push(e.name); }
            return r.join(','); }""")
        check(tt == "TypeError,TypeError", f"Trusted Types bloquea insertar HTML desde texto y crear otras políticas ({tt})")
        ctx.close()

        print("\n[4] Dentro de un iframe de otra web (clickjacking)")
        ctx = new_context(browser, reqs); page = ctx.new_page()
        page.goto(f"http://127.0.0.1:{port}/evil.html"); page.wait_for_timeout(1500)
        fr = next((f for f in page.frames if f"/{APP_DIR}/" in f.url), None)
        hidden = fr is None or fr.evaluate("getComputedStyle(document.documentElement).display === 'none' && document.querySelectorAll('#plates .plate').length === 0")
        check(hidden, "la app no se muestra ni funciona dentro de otra web")
        check(page.url.endswith("/evil.html"), "la web ajena no puede usar la app escondida")
        ctx.close()

        print("\n[5] Service worker y uso sin conexión")
        ctx = new_context(browser, reqs, sw="allow"); page = ctx.new_page(); err = []; page.on("pageerror", lambda e: err.append(str(e)))
        plant_foreign_secrets(page, base)
        page.evaluate("caches.open('tecnica-gym-otra').then(c => c.put('/otra/x', new Response('y')))")
        open_app(page, app)
        check(page.evaluate("Promise.race([navigator.serviceWorker.ready.then(() => true), new Promise(r => setTimeout(() => r(false), 15000))])"),
              "el service worker se instala")
        page.reload(); page.wait_for_selector("#plates .plate")
        page.wait_for_function("navigator.serviceWorker.controller !== null", timeout=15000)
        page.goto(base + "/nivel/?ej=x"); page.goto(app + "?x=1"); page.wait_for_selector("#plates .plate")
        page.wait_for_timeout(800)
        keys = page.evaluate("caches.keys()")
        check("habitos-v9" in keys and "tecnica-gym-otra" in keys, "el service worker no borra la caché de otras apps")
        own = [k for k in keys if k.startswith("rutina-gym-")]
        check(len(own) == 1, f"una sola caché propia {own}")
        urls = page.evaluate("(async n => (await (await caches.open(n)).keys()).map(r => new URL(r.url).pathname + new URL(r.url).search))(%s)" % json.dumps(own[0] if own else "x"))
        check(urls and all(u.startswith(f"/{APP_DIR}/") and "?" not in u for u in urls), f"solo guarda archivos de la app ({len(urls)}): {urls}")
        check(any(u.endswith(".woff2") for u in urls), "guarda la tipografía para usarla sin conexión")
        ctx.set_offline(True)
        page.reload(); page.wait_for_selector("#plates .plate", timeout=10000)
        check(page.locator("#plates .plate").count() == 5 and page.locator("details.ex").count() > 0, "funciona sin conexión")
        page.goto(app + "#core"); page.wait_for_selector(".day-head h1")
        check(page.inner_text(".day-head h1") == "Cardio + core", "sin conexión se puede cambiar de pestaña")
        txt = page.evaluate("document.body.innerText")
        check(not any(s in txt for s in SECRETS), "sin conexión no sirve contenido de otras apps")
        check(not err, f"sin errores de JavaScript {err[:2]}")
        ctx.close()

        print("\n[6] Conexiones")
        # La cabecera Cookie la pone el navegador solo (cookies de otra app del dominio hacia el propio GitHub Pages):
        # no depende de la app, así que no cuenta. Todo lo demás (dirección, otras cabeceras, cuerpo) sí.
        blob = json.dumps([{**r, "headers": {k: v for k, v in r["headers"].items() if k.lower() != "cookie"}} for r in reqs])
        check(not any(s in blob for s in SECRETS), "nunca envía secretos de otras apps (ni en la dirección, ni en cabeceras, ni en el cuerpo)")
        ext = sorted({urlparse(r["url"]).hostname for r in reqs} - {"localhost", "127.0.0.1"})
        check(not ext, f"solo se conecta a su propia web {ext}")
        check(not any(r["body"] for r in reqs), "no envía datos (ninguna petición con contenido)")
        browser.close()
    srv.shutdown(); shutil.rmtree(tmp, ignore_errors=True)

if __name__ == "__main__":
    static_checks()
    try:
        browser_checks()
    except Exception as e:   # una parte se cuelga: se apunta como fallo en vez de cortar sin explicación
        check(False, f"la prueba en el navegador se interrumpió: {type(e).__name__}: {str(e).splitlines()[0][:200]}")
    print("\n" + ("TODO CORRECTO" if not failures else f"{len(failures)} FALLOS:\n- " + "\n- ".join(failures)))
    sys.exit(1 if failures else 0)
