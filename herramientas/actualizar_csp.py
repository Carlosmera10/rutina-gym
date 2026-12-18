#!/usr/bin/env python3
"""Actualiza la política de seguridad (CSP) de index.html con las huellas SHA-256
del script y del estilo que van dentro de la página.

Cuándo usarlo: cada vez que cambies el código JavaScript (el <script> sin tipo) o el CSS
(<style>) de index.html. Si no, el navegador bloqueará el código cambiado y la app se verá en blanco.
NO hace falta al cambiar el contenido (fichas, días o guía): va en bloques de datos que no llevan huella.

    python3 herramientas/actualizar_csp.py              # recalcula y guarda
    python3 herramientas/actualizar_csp.py --comprobar  # solo comprueba (lo usa la prueba automática)
"""
import base64, hashlib, os, re, sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(RAIZ, "index.html")

# La política completa. Solo se permiten el código y el estilo de esta página (por su huella)
# y archivos de la propia app; ningún dominio externo. Trusted Types: nada de HTML desde texto;
# la única política (rutina-sw) solo admite la dirección «sw.js».
PLANTILLA = ("default-src 'none'; script-src {scripts}; style-src {estilos}; img-src 'self'; font-src 'self'; "
             "manifest-src 'self'; worker-src 'self'; base-uri 'none'; form-action 'none'; object-src 'none'; "
             "require-trusted-types-for 'script'; trusted-types rutina-sw")

def huella(texto):
    return "'sha256-" + base64.b64encode(hashlib.sha256(texto.encode("utf-8")).digest()).decode() + "'"

def politica(html):
    html = re.sub(r"<!--.*?-->", "", html, flags=re.S)  # los comentarios no cuentan
    scripts = [cuerpo for attrs, cuerpo in re.findall(r"<script([^>]*)>(.*?)</script>", html, re.S)
               if "src=" not in attrs and 'type="application/json"' not in attrs]
    estilos = re.findall(r"<style[^>]*>(.*?)</style>", html, re.S)
    if not scripts or not estilos:
        sys.exit("No encuentro el <script> o el <style> de index.html")
    return PLANTILLA.format(scripts=" ".join(huella(s) for s in scripts), estilos=" ".join(huella(s) for s in estilos))

def main():
    html = open(INDEX, encoding="utf-8").read()
    patron = r'(<meta http-equiv="Content-Security-Policy" content=")([^"]*)(")'
    actual = re.search(patron, html)
    if not actual:
        sys.exit('Falta <meta http-equiv="Content-Security-Policy"> en index.html')
    nueva = politica(html)
    if "--comprobar" in sys.argv:
        if actual.group(2) != nueva:
            print("La CSP de index.html no coincide con el código: ejecuta  python3 herramientas/actualizar_csp.py")
            sys.exit(1)
        print("CSP al día")
        return
    if actual.group(2) == nueva:
        print("CSP ya estaba al día")
        return
    html = re.sub(patron, lambda m: m.group(1) + nueva + m.group(3), html, count=1)
    open(INDEX, "w", encoding="utf-8").write(html)
    print("CSP actualizada")

if __name__ == "__main__":
    main()
