# Bot_cajacercana — contexto del proyecto

Responde siempre en **español**. El dueño es desarrollador de ISP/fibra óptica (agencia Criden) y este es un
proyecto de portafolio para pasar a desarrollo con IA.

## Qué es
Bot de Telegram para técnicos de un ISP de fibra (GPON). Antes era rule-based (caja NAP más cercana por
ubicación, SQLite). Ahora tiene un **agente en lenguaje natural con Gemini (function calling)** sobre la red
OLT → Slot → Puerto PON → Caja NAP → Puerto → Cliente.

- **LLM: Gemini (o ChatGPT), NO la API de Claude** (decisión del dueño por costo).
- La red de **Macas (Ecuador) es FICTICIA**: se genera con `src/db/seed_macas.py`. No son datos reales.
- Rama de trabajo: `agente-red-ftth` (la base es `main`, bot original).

## Poner en marcha en una PC nueva
1. Python 3.12. `python -m venv venv` y `venv\Scripts\pip install -r requirements.txt`
2. Copiar `env.example` a `.env` y llenar: `TELEGRAM_TOKEN`, `GEMINI_API_KEY`, `ADMIN_USERS`
   (ids de Telegram, separados por coma), `TECNICO_USERS`. **El `.env` nunca se sube a git.**
3. Arrancar: `venv\Scripts\python.exe -X utf8 -u -m src.bot.main`
   (el bot muere al cerrar la sesión; hay que relanzarlo).
4. `data\cajas.db` ya viene con la red ficticia. Para regenerarla (borra clientes y red, hace respaldo):
   `venv\Scripts\python.exe -X utf8 -m src.db.seed_macas` (~10 min la primera vez; usa internet para rutas OSRM,
   luego salen de `data/cache_rutas.json`).

## Arquitectura
- `src/bot/` — handlers y arranque de Telegram, `settings.py` (lee `.env`, roles).
- `src/services/agent.py` — agente Gemini con herramientas (`info_pon`, `info_troncal`, `info_manga`, hoja de
  ruta, mapas…). Prueba una lista de modelos en orden (10 s de timeout cada uno).
- `src/db/red.py` — consultas de la red (`RedRepository`), CSV de hoja de ruta, mapas PNG y KML.
- `src/db/seed_macas.py` — generador de la red ficticia. `schema.sql` — esquema.
- `src/services/maps.py`, `geo.py` — mapas y distancias.

## Topología de la red (generada)
Nodo/OLT (-2.2825517665991932, -78.1209683595571) → cables **TRONCALES** `TR-01..04` (24/48/96 hilos) por las
vías principales (avanzan hacia afuera, sin ir y volver) → **MANGAS** `MG-Tn-nn` → un hilo por PON
(códigos de color TIA-598: tubo e hilo) → cable de **DISTRIBUCIÓN** `DI-SPP` (12 hilos) → **CAJAS** `MC-SPP-OO`.
Las zonas laterales o sin salida se alimentan con **RAMALES** `RM-Tn-nn` de 6/12/24 hilos que nacen en una manga
de la troncal (tablas `cables.tipo='ramal'`, `mangas.ramal_id/origen_manga_id`, `pon_fibra.ramal_id/ramal_hilo`).
Mangas y cajas se pegan a calles reales con OSRM `nearest` (rutas con ruteo peatonal de
routing.openstreetmap.de, caché en `data/cache_rutas.json`). 4 slots × 16 PON, 300 cajas, ~64 PON en uso.

## Decisiones importantes
- **Privacidad:** Gemini solo ve **códigos** de cliente (`CLI-00123`). Los nombres se agregan localmente y solo
  para admins. `/cliente CODIGO` es solo admin. No enviar datos personales a ninguna API.
- **Roles:** `ADMIN_USERS` y `TECNICO_USERS` en `.env`.
- **Modelos Gemini:** el principal es `gemini-3.5-flash-lite` (rápido, ~1 s); fallback `gemini-3.1-flash-lite`
  (`GEMINI_FALLBACK_MODELS`). `gemini-2.5-*` dan 404 para cuentas nuevas y los `3.x-flash` normales fueron lentos o
  devolvieron 503; no usarlos de respaldo.
- **Mapas:** por defecto foto PNG (staticmap + tiles OSM, caché en `data/tile_cache`) y, para PON único, botón
  de Google Maps. El KML solo si se pide (el dueño no puede abrir KML en el teléfono).
- Cajas restringidas a un polígono urbano de Macas (excluye la pista del aeropuerto).
- `pydantic` se quitó de `requirements.txt` (no se usa y choca con `google-genai`).

## Trampas conocidas (Windows)
- Windows PowerShell 5.1 estropea acentos con `Get-Content/Set-Content`. Edita archivos con el editor/Python
  en UTF-8, y ejecuta Python con `-X utf8`.
- Si la terminal es vieja, Python puede no estar en el PATH: `%LOCALAPPDATA%\Programs\Python\Python312`.
- El historial de git se reescribió el 2026-12-02 para quitar un token viejo de Telegram (ya muerto). No hay
  nada que hacer al respecto. **Nunca escribir tokens ni claves en el código.**

## Cajas documentadas y splitters
Cada caja es **PRINCIPAL** (cuelga del PON, lleva splitter 1x4/1x8/1x16, tabla `splitters`) o **SECUNDARIA**
(`caja_red.padre_caja_id` + `splitter_salida` + `fibra_tubo/fibra_color`). La asignación de hilos la decide el
técnico: **no hay regla fija**, se usa lo documentado. `/nueva_caja` (admin/técnico) las registra; si hay una caja a
menos de 80 m (`CAJA_DIST_MIN_M`) pregunta si actualizarla o crear otra. Todo queda en la tabla `auditoria`.

## Cortes de fibra (`src/services/cortes.py`)
Herramientas `localizar_corte` (PON + distancia OTDR, también por foto con visión de Gemini), `corte_en_cable`
(cable roto a X m) e `impacto_corte`. Responde hilos con etiquetado, ordenados por clientes activos; los clientes van
en un **HTML de reparación** local (nunca en el chat ni hacia Gemini). Distancia obligatoria al nodo; si hay
`dist_medida_m` (OTDR) manda; holgura de fibra 2 %. La distancia de una caja = troncal + ramal + distribución.

## Pruebas
`venv\Scripts\python.exe -m pytest` (sin internet ni Gemini; red mínima en `tests/conftest.py`). GitHub Actions
(`.github/workflows/tests.yml`) las corre en cada push. Correrlas antes de subir cambios.

## Reglas de seguridad
No registrar URLs de Telegram en logs (`httpx` está en WARNING: la URL lleva el token). No subir a GitHub sin que el
dueño lo pida.

## Pendiente
- **Rehacer el trazado** según el mapa que dio el dueño: troncales de **48 hilos** por los ejes principales
  (Av. América, Av. 13 de Abril, hacia el aeropuerto/Jaime Roldós, Barrio Sangay y el este) y ramales de **12 hilos**
  por calles laterales. Falta que confirme dónde está el nodo y cuántas troncales (¿4?).
- Enlace web para la lista de reparación y despliegue 24/7 en la nube (el dueño dijo: después).
- Comando para cargar distancias medidas con OTDR; asignar clientes/editar cajas desde el bot.
- Importación de datos reales para otros ISP; README de portafolio.
