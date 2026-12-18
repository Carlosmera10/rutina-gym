# Técnica de los ejercicios

App web para consultar en el móvil, durante el entrenamiento, cómo hacer cada ejercicio de la rutina:

- **Piernas, Torso + Hombro, Full Body + Brazos y Comba + core**: ejercicios en orden, con series, ficha de técnica, consejos para evitar lesiones y alternativas si la máquina está ocupada.
- **Orden**: qué ejercicios se pueden intercambiar y cuáles no.
- **Superseries opcionales** que se pueden hacer sin ocupar dos máquinas.
- **Guía**: reglas generales y señales para parar.

Funciona sin conexión una vez abierta y se puede añadir a la pantalla de inicio del móvil. Cuando hay conexión descarga siempre la última versión.

## Publicarla con GitHub Pages

1. En el repositorio, ve a **Settings → Pages**.
2. En **Source**, elige **Deploy from a branch**, rama `main` y carpeta `/ (root)`.
3. Guarda. En uno o dos minutos la app estará en `https://<usuario>.github.io/<repositorio>/`.

## Editar el contenido

Todo está en `index.html`:
- Las fichas de técnica (`EX`) y los ejercicios de cada día (`DAYS`: orden, series y superseries) están en el bloque de datos `<script type="application/json" id="datos">`. Es JSON: textos entre comillas dobles y sin coma después del último elemento.
- La pestaña **Guía** está en `<template id="tpl-guia">`.
- Cambiar los datos o la guía **no** obliga a tocar nada más.
- Si cambias el **código** (el `<script>` del final) o el **estilo** (`<style>`), ejecuta después `python3 herramientas/actualizar_csp.py`. Si no, el navegador bloquea el código cambiado y la app se ve en blanco (la prueba automática avisa).
- En cada cambio, sube el número de `CACHE` en `sw.js` (`rutina-gym-v14` → `rutina-gym-v15`…) para que el móvil se actualice.

## Seguridad

Todas mis apps están en `carlosmera10.github.io` y comparten el almacenamiento del navegador, así que esta app está hecha para no poder leer ni filtrar datos de las demás (por ejemplo, el token de Habitica de Hábitos).

- **Sin datos sensibles**: no hay cuentas, tokens ni contraseñas. Solo guarda en `localStorage` tres preferencias propias: `tecnica-gym:tiempo`, `tecnica-gym:tema` y `tecnica-gym:pestana` (el prefijo es el nombre antiguo de esta misma app). No usa IndexedDB ni cookies y no lee ni recorre claves de otras apps.
- **Sin conexiones a terceros**: no hace peticiones de red; la tipografía Archivo (licencia SIL OFL, en `fonts/OFL.txt`) va dentro del repositorio en lugar de cargarse de Google Fonts. No envía la dirección de procedencia (`referrer`).
- **Sin inyección de código (XSS)**: la página se construye con el DOM y todo texto se pone como texto (nada de `innerHTML`). La dirección (`#…`) y lo guardado se validan contra listas cerradas. El único enlace generado (a la app Nivel) solo admite `http`, `https` o `mailto`.
- **Política de seguridad (CSP)** en `<meta>`: solo se ejecutan el script y el estilo de esta página, identificados por su huella SHA-256; ningún dominio externo. **Trusted Types** obligatorio: el navegador rechaza insertar HTML desde texto; la única política (`rutina-sw`) solo admite la dirección `sw.js`. Para recalcular las huellas: `python3 herramientas/actualizar_csp.py`.
- **Dentro de otra web (clickjacking)**: si alguien mete la app en un marco (`iframe`), se queda oculta y sin funcionar. GitHub Pages no permite la cabecera `frame-ancestors`, por eso se hace con código.
- **Service worker** con caché propia (`rutina-gym-vN`): solo guarda los archivos de la lista `FILES`, solo atiende su carpeta y solo borra sus propias versiones antiguas (incluidas las `tecnica-vN` de cuando la app se llamaba así).
- **Exportaciones**: la app no exporta CSV ni Excel.
- **Secretos**: no hay tokens ni claves en el código ni en el historial de git.

### Prueba automática

`.github/workflows/seguridad.yml` se ejecuta en GitHub en cada cambio (y a mano: pestaña **Actions → Prueba de seguridad → Run workflow**). Deja en el navegador un token de Habitica falso, una contraseña de Vacaciones falsa y otros secretos falsos (en `localStorage`, IndexedDB, cookies y caché) y comprueba que la app no los lee, no los muestra y no los envía; prueba XSS, el marco de otra web, el uso normal de todas las pestañas, el service worker y el uso sin conexión. Después, `tests/probar_la_prueba.py` estropea la app a propósito de 13 formas distintas y comprueba que la prueba lo detecta todas las veces.

En el ordenador:

```
pip install playwright && python -m playwright install chromium
python tests/security_test.py
python tests/probar_la_prueba.py
```

### Riesgos que no se pueden arreglar desde la app

- Todas las apps de `carlosmera10.github.io` comparten origen: un fallo en **otra** app puede leer lo de todas (esta no guarda nada sensible). Lo único que lo evita del todo es alojar las apps con datos sensibles en otro origen.
- Las cookies que ponga cualquier app del dominio se envían solas a GitHub en cada visita (esta no usa cookies).
- El botón «Medir el banco» pasa a la app Nivel el nombre del ejercicio y los ángulos por la dirección; Nivel debe mostrarlos siempre como texto.
