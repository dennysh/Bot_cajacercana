"""Genera una red FTTH FICTICIA en Macas para desarrollo y pruebas.

Topología (como una red real de planta externa):

    Nodo/OLT --(cable TRONCAL de 24/48/96 hilos por las calles)--> MANGAS de empalme
        en cada manga se DERIVA un hilo por puerto PON hacia un cable de DISTRIBUCIÓN (12 hilos)
        que recorre las CAJAS NAP de ese puerto -> puertos de caja -> clientes

Los cables siguen las calles reales (ruteo peatonal de OpenStreetMap, resultados guardados en caché).

Uso (desde la raíz del proyecto):
    venv\\Scripts\\python.exe -m src.db.seed_macas

ADVERTENCIA: borra la red y los clientes actuales (hace respaldo antes).
"""

import json
import math
import random
import shutil
import sqlite3
import time
from datetime import datetime
from pathlib import Path

import requests

DB_PATH = Path("data/cajas.db")
SCHEMA_PATH = Path("src/db/schema.sql")
ROUTE_CACHE_PATH = Path("data/cache_rutas.json")

SEED = 42
NUM_CAJAS = 300
NUM_MANGAS = 16            # puntos de derivación
NUM_TRONCALES = 4          # cables troncales que salen del nodo
CAJAS_POR_PON = 4.7        # promedio de cajas por puerto PON
OLT = {"id": "OLT-MACAS-01", "nombre": "OLT Nodo Macas", "ubicacion": "Nodo Macas (ficticio)",
       "lat": -2.2825517665991932, "lon": -78.1209683595571}
NODO = (OLT["lat"], OLT["lon"])
SLOTS = [1, 2, 3, 4]
PUERTOS_POR_SLOT = 16
HILOS_TRONCAL = [24, 48, 96]
HILOS_RAMAL = [6, 12, 24]   # derivaciones desde la troncal hacia zonas laterales
HILOS_DISTRIBUCION = 12

# Código de colores TIA-598 (tubos e hilos, ciclo de 12)
COLORES = ["Azul", "Naranja", "Verde", "Café", "Gris", "Blanco", "Rojo", "Negro",
           "Amarillo", "Violeta", "Rosa", "Aqua"]

# Contorno aproximado de la zona urbana de Macas (lat, lon), trazado sobre OpenStreetMap
ZONA_URBANA = [
    (-2.27485, -78.12671), (-2.27442, -78.1147), (-2.27871, -78.11084), (-2.28902, -78.11084),
    (-2.29761, -78.11298), (-2.3062, -78.11341), (-2.31222, -78.11556), (-2.31909, -78.11899),
    (-2.32424, -78.12242), (-2.32854, -78.12756), (-2.33069, -78.13443), (-2.32854, -78.13871),
    (-2.32167, -78.13828), (-2.31651, -78.13443), (-2.31222, -78.12928), (-2.3062, -78.12714),
    (-2.29933, -78.12628), (-2.29332, -78.12714), (-2.28902, -78.13057), (-2.28129, -78.13099),
    (-2.27699, -78.12928),
]
# Pista del aeropuerto: sin casas, sin cajas
PISTA_AEROPUERTO = [(-2.2873, -78.12113), (-2.28773, -78.1177), (-2.3105, -78.12113), (-2.31007, -78.12431)]

LAT_MIN, LAT_MAX = min(p[0] for p in ZONA_URBANA), max(p[0] for p in ZONA_URBANA)
LON_MIN, LON_MAX = min(p[1] for p in ZONA_URBANA), max(p[1] for p in ZONA_URBANA)

CALLES = [
    "Av. Amazonas", "Soasti", "10 de Agosto", "24 de Mayo", "29 de Mayo", "Bolívar", "Sucre",
    "Tarqui", "Domingo Comín", "Juan de la Cruz", "Guamote", "Don Bosco", "Av. La Ciudad",
    "Cap. Villanueva", "Riobamba", "Quito", "Guayaquil", "Cuenca", "Kiruba", "Av. Edmundo Carvajal",
    "Rafael Rivadeneira", "Amazonas Norte", "Av. Pastaza", "Simón Bolívar", "Luis Rivadeneira",
]
NOMBRES = ["Juan", "María", "Carlos", "Ana", "Luis", "Rosa", "Pedro", "Carmen", "Jorge", "Lucía", "Diego",
           "Patricia", "Miguel", "Sofía", "Andrés", "Gabriela", "José", "Daniela", "Fernando", "Valeria",
           "Wilson", "Nancy", "Edison", "Mayra", "Kevin", "Tatiana", "Santiago", "Jessica", "Marco", "Paola"]
APELLIDOS = ["Pérez", "González", "Rodríguez", "Sánchez", "Torres", "Vargas", "Jiménez", "Mendoza",
             "Zambrano", "Tsamaraint", "Wampash", "Chumpi", "Ankuash", "Velín", "Cárdenas", "Bermeo",
             "Ortiz", "Guamán", "Sarmiento", "Arévalo", "Naichap", "Juwa", "Calle", "León", "Andrade"]
PLANES = ["50 Mbps", "100 Mbps", "100 Mbps", "200 Mbps", "300 Mbps"]


# ---------------------------------------------------------------- geometría

def haversine_m(a: tuple, b: tuple) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


def dentro(punto: tuple, poligono: list) -> bool:
    """Ray casting: ¿el punto (lat, lon) está dentro del polígono?"""
    y, x = punto
    adentro = False
    j = len(poligono) - 1
    for i in range(len(poligono)):
        yi, xi = poligono[i]
        yj, xj = poligono[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            adentro = not adentro
        j = i
    return adentro


def random_point(rng: random.Random, ruteador: "Ruteador" = None) -> tuple:
    """Punto al azar dentro de la zona urbana y fuera de la pista; si hay ruteador, pegado a una calle
    (se descartan los puntos sin calle a menos de 60 m, p. ej. campo o río)."""
    while True:
        p = (rng.uniform(LAT_MIN, LAT_MAX), rng.uniform(LON_MIN, LON_MAX))
        if dentro(p, ZONA_URBANA) and not dentro(p, PISTA_AEROPUERTO):
            if ruteador is None:
                return p
            q, d = ruteador.snap(p)
            if d <= 60 and dentro(q, ZONA_URBANA) and not dentro(q, PISTA_AEROPUERTO):
                return q


def kmeans(puntos: list, k: int, rng: random.Random, iteraciones: int = 40) -> list:
    """K-means simple (k-means++). Devuelve una lista de grupos (listas de puntos), sin grupos vacíos."""
    k = max(1, min(k, len(puntos)))
    centros = [rng.choice(puntos)]
    while len(centros) < k:
        d2 = [min((p[0] - c[0]) ** 2 + (p[1] - c[1]) ** 2 for c in centros) for p in puntos]
        centros.append(rng.choices(puntos, weights=d2)[0])
    grupos = []
    for _ in range(iteraciones):
        grupos = [[] for _ in centros]
        for p in puntos:
            i = min(range(len(centros)), key=lambda i: (p[0] - centros[i][0]) ** 2 + (p[1] - centros[i][1]) ** 2)
            grupos[i].append(p)
        nuevos = [(sum(p[0] for p in g) / len(g), sum(p[1] for p in g) / len(g)) if g else centros[i]
                  for i, g in enumerate(grupos)]
        if nuevos == centros:
            break
        centros = nuevos
    return [g for g in grupos if g]


def centro(puntos: list) -> tuple:
    return (sum(p[0] for p in puntos) / len(puntos), sum(p[1] for p in puntos) / len(puntos))


def orden_vecino_mas_cercano(origen: tuple, puntos: list) -> list:
    pendientes, ruta, actual = list(puntos), [], origen
    while pendientes:
        siguiente = min(pendientes, key=lambda p: haversine_m(actual, p))
        pendientes.remove(siguiente)
        ruta.append(siguiente)
        actual = siguiente
    return ruta


# ---------------------------------------------------------------- ruteo por calles

class Ruteador:
    """Traza cables por las calles con OpenStreetMap (a pie: ignora sentidos de calle). Con caché en disco."""

    URL = "https://routing.openstreetmap.de/routed-foot/route/v1/driving/{coords}?overview=full&geometries=geojson"
    HEADERS = {"User-Agent": "CajaCercanaBot/1.0 (bot de pruebas)"}

    def __init__(self):
        self.cache = json.loads(ROUTE_CACHE_PATH.read_text(encoding="utf-8")) if ROUTE_CACHE_PATH.exists() else {}
        self.red = 0
        self.fallos = 0
        self._ultimo = 0.0

    def guardar(self) -> None:
        ROUTE_CACHE_PATH.write_text(json.dumps(self.cache), encoding="utf-8")

    NEAREST = "https://routing.openstreetmap.de/routed-foot/nearest/v1/driving/{lon},{lat}?number=1"

    def snap(self, p: tuple) -> tuple:
        """Calle más cercana a p (lat, lon): devuelve (punto_sobre_la_calle, metros_de_ajuste). Con caché."""
        clave = f"n:{p[1]:.5f},{p[0]:.5f}"
        if clave not in self.cache:
            res = None
            for intento in range(3):
                espera = 1.1 - (time.time() - self._ultimo)
                if espera > 0:
                    time.sleep(espera)
                self._ultimo = time.time()
                try:
                    r = requests.get(self.NEAREST.format(lon=p[1], lat=p[0]), headers=self.HEADERS, timeout=30)
                    self.red += 1
                    wp = r.json()["waypoints"][0]
                    res = [wp["location"][1], wp["location"][0], wp["distance"]]
                    break
                except Exception as e:
                    print(f"  snap falló ({e}), reintento {intento + 1}")
            if res is None:
                return p, 0.0
            self.cache[clave] = res
        lat, lon, d = self.cache[clave]
        return (lat, lon), d

    def ruta(self, puntos: list) -> dict:
        """puntos [(lat, lon), ...] -> {'geometria': [[lon, lat], ...], 'tramos': [m, ...], 'total': m}"""
        clave = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in puntos)
        if clave in self.cache:
            return self.cache[clave]
        resultado = None
        for intento in range(3):
            espera = 1.1 - (time.time() - self._ultimo)
            if espera > 0:
                time.sleep(espera)
            self._ultimo = time.time()
            try:
                r = requests.get(self.URL.format(coords=clave), headers=self.HEADERS, timeout=30)
                self.red += 1
                data = r.json()
                if r.status_code == 200 and data.get("code") == "Ok":
                    rt = data["routes"][0]
                    resultado = {"geometria": rt["geometry"]["coordinates"],
                                 "tramos": [round(leg["distance"], 1) for leg in rt["legs"]],
                                 "total": round(rt["distance"], 1)}
                    break
            except Exception as e:
                print(f"  ruteo falló ({e}), reintento {intento + 1}")
        if resultado is None:
            # Respaldo: línea recta con factor 1.3 (las calles nunca son rectas)
            self.fallos += 1
            tramos = [round(haversine_m(a, b) * 1.3, 1) for a, b in zip(puntos, puntos[1:])]
            resultado = {"geometria": [[lon, lat] for lat, lon in puntos], "tramos": tramos, "total": sum(tramos)}
        else:
            self.cache[clave] = resultado
        return resultado


# ---------------------------------------------------------------- generación

def punto_cercano(origen: tuple, radio_m: float, rng: random.Random) -> tuple:
    """Punto al azar a menos de `radio_m` de `origen`, dentro de la ciudad y fuera de la pista."""
    for _ in range(200):
        ang, r = rng.uniform(0, 2 * math.pi), radio_m * math.sqrt(rng.random())
        p = (origen[0] + (r * math.sin(ang)) / 111320,
             origen[1] + (r * math.cos(ang)) / (111320 * math.cos(math.radians(origen[0]))))
        if dentro(p, ZONA_URBANA) and not dentro(p, PISTA_AEROPUERTO):
            return p
    return origen


def armar_distribucion(ruteador: Ruteador, manga: tuple, grupo: list, rng: random.Random):
    """Ordena las cajas de un PON y traza su cable por las calles.

    Si un tramo da un rodeo exagerado (caja sin acceso por calle, p. ej. al otro lado de un río),
    esa caja se reubica cerca del punto anterior y se vuelve a rutear.
    """
    cajas = orden_vecino_mas_cercano(manga, grupo)
    ruta = ruteador.ruta([manga] + cajas)
    for _ in range(8):
        previos = [manga] + cajas[:-1]
        malos = [i for i, (a, b, tramo) in enumerate(zip(previos, cajas, ruta["tramos"]))
                 if tramo > 2.5 * haversine_m(a, b) + 300]
        if not malos:
            break
        for i in malos:
            cajas[i] = ruteador.snap(punto_cercano(previos[i], 150, rng))[0]
        cajas = orden_vecino_mas_cercano(manga, cajas)
        ruta = ruteador.ruta([manga] + cajas)
    return cajas, ruta


def rumbo(a: tuple, b: tuple) -> float:
    """Rumbo (grados 0-360) de a hacia b."""
    dlat = b[0] - a[0]
    dlon = (b[1] - a[1]) * math.cos(math.radians(a[0]))
    return math.degrees(math.atan2(dlon, dlat)) % 360


def dif_angulo(a: float, b: float) -> float:
    d = abs(a - b) % 360
    return min(d, 360 - d)


def planear_troncal(ruteador: Ruteador, mangas: list) -> tuple:
    """Separa las mangas de una troncal en ESPINA (avanza siempre hacia afuera por la vía principal)
    y RAMALES (derivaciones de 6/12 hilos hacia zonas que quedan al costado o en sentido contrario).

    Una manga entra a la espina si, yendo desde la última manga de la espina, (a) el camino por calle no es
    un rodeo y (b) no obliga a regresar ni a girar fuerte respecto al rumbo que ya lleva la troncal.
    Las demás se agrupan por la manga de espina más cercana y se alimentan con un ramal.
    """
    pendientes = sorted(mangas, key=lambda m: haversine_m(NODO, m))
    espina, ramales_pend = [], []
    ultimo = NODO
    for m in pendientes:
        if not espina:
            espina.append(m)
            ultimo = m
            continue
        recto = haversine_m(ultimo, m)
        tramo = ruteador.ruta([ultimo, m])["total"]
        avanza = haversine_m(NODO, m) > haversine_m(NODO, ultimo) + 50
        rumbo_ok = dif_angulo(rumbo(ultimo, m), rumbo(NODO, ultimo) if len(espina) == 1 else rumbo(espina[-2], ultimo)) <= 80
        if avanza and rumbo_ok and tramo <= 2.0 * recto + 300:
            espina.append(m)
            ultimo = m
        else:
            ramales_pend.append(m)
    # Cada manga de ramal cuelga de la manga de espina más cercana en línea recta
    grupos = {}
    for m in ramales_pend:
        cercanas = sorted(espina, key=lambda e: haversine_m(e, m))
        padre = min(cercanas, key=lambda e: ruteador.ruta([e, m])["total"])
        grupos.setdefault(padre, []).append(m)
    ramales = []
    for padre, hijos in grupos.items():
        # Se comparte ramal solo si el tramo entre mangas hermanas no es un rodeo
        cadenas = []
        for h in orden_vecino_mas_cercano(padre, hijos):
            if cadenas:
                prev = cadenas[-1][-1]
                if ruteador.ruta([prev, h])["total"] <= 1.5 * haversine_m(prev, h) + 200:
                    cadenas[-1].append(h)
                    continue
            cadenas.append([h])
        ramales.extend((padre, c) for c in cadenas)
    ramales.sort(key=lambda r: espina.index(r[0]))
    return espina, ramales


def main() -> None:
    rng = random.Random(SEED)
    ruteador = Ruteador()

    if DB_PATH.exists():
        backup = DB_PATH.with_name(f"cajas.backup-{datetime.now():%Y%m%d-%H%M%S}.db")
        shutil.copy2(DB_PATH, backup)
        print(f"Respaldo creado: {backup}")

    # 1) Cajas al azar dentro de la ciudad
    puntos = [random_point(rng, ruteador) for _ in range(NUM_CAJAS)]
    ruteador.guardar()

    # 2) Mangas = centros de zonas, pegadas a una calle; las troncales las unen desde el nodo
    zonas_manga = kmeans(puntos, NUM_MANGAS, rng)
    centros_manga = [ruteador.snap(centro(z))[0] for z in zonas_manga]
    troncales_zonas = kmeans(centros_manga, NUM_TRONCALES, rng)
    # orden de las troncales: por ángulo desde el nodo (determinista)
    troncales_zonas.sort(key=lambda z: math.atan2(centro(z)[0] - NODO[0], centro(z)[1] - NODO[1]))

    # 3) Cuántos puertos PON necesita cada manga (≈4.7 cajas por PON, máximo 64 en total)
    max_pon = len(SLOTS) * PUERTOS_POR_SLOT
    zona_de = {c: z for c, z in zip(centros_manga, zonas_manga)}
    pons_por_manga = {c: max(1, round(len(zona_de[c]) / CAJAS_POR_PON)) for c in centros_manga}
    while sum(pons_por_manga.values()) > max_pon:
        c = min((c for c in centros_manga if pons_por_manga[c] > 1), key=lambda c: len(zona_de[c]) / pons_por_manga[c])
        pons_por_manga[c] -= 1

    conn = sqlite3.connect(DB_PATH)
    conn.executescript(
        "DROP TABLE IF EXISTS caja_puertos; DROP TABLE IF EXISTS caja_red; DROP TABLE IF EXISTS pon_fibra; "
        "DROP TABLE IF EXISTS mangas; DROP TABLE IF EXISTS cables; DROP TABLE IF EXISTS pon_puertos; "
        "DROP TABLE IF EXISTS splitters; DROP TABLE IF EXISTS olts;")
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    for table in ("clientes", "consultas", "cajas"):
        conn.execute(f"DELETE FROM {table}")
    conn.execute("DELETE FROM sqlite_sequence WHERE name IN ('pon_puertos', 'consultas')")
    conn.execute("INSERT INTO olts VALUES (:id, :nombre, :ubicacion, :lat, :lon)", OLT)

    # Puertos PON disponibles, en orden: slot 1 puerto 1, 1/2, ... 4/16
    pon_libres = [(s, p) for s in SLOTS for p in range(1, PUERTOS_POR_SLOT + 1)]
    cliente_n = 0
    pon_usados = 0
    tabla_hilos = {}

    for t_idx, mangas_t in enumerate(troncales_zonas, 1):
        troncal_id = f"TR-{t_idx:02d}"
        # Espina de la troncal (avanza hacia afuera) + ramales para las zonas laterales
        espina, ramales = planear_troncal(ruteador, mangas_t)
        ruta_t = ruteador.ruta([NODO] + espina)
        dist_espina, acum = [], 0.0
        for tramo in ruta_t["tramos"]:
            acum += tramo
            dist_espina.append(round(acum, 1))

        n_pon_troncal = sum(pons_por_manga[m] for m in mangas_t)
        hilos_troncal = next((h for h in HILOS_TRONCAL if h >= n_pon_troncal + 2), HILOS_TRONCAL[-1])
        conn.execute("INSERT INTO cables VALUES (?, 'troncal', ?, ?, ?)",
                     (troncal_id, hilos_troncal, ruta_t["total"], json.dumps(ruta_t["geometria"])))
        print(f"{troncal_id}: {hilos_troncal} hilos, {ruta_t['total'] / 1000:.2f} km, "
              f"{len(espina)} mangas en espina, {len(ramales)} ramales, {n_pon_troncal} PON")

        # Lista de mangas a crear: (punto, dist_nodo, ramal_id, ramal_hilos, origen_manga_idx)
        plan = [(m, d, None, None, None) for m, d in zip(espina, dist_espina)]
        for r_idx, (padre, hijos) in enumerate(ramales, 1):
            ramal_id = f"RM-T{t_idx}-{r_idx:02d}"
            ruta_r = ruteador.ruta([padre] + hijos)
            n_pon_ramal = sum(pons_por_manga[h] for h in hijos)
            hilos_ramal = next((h for h in HILOS_RAMAL if h >= n_pon_ramal + 1), HILOS_RAMAL[-1])
            conn.execute("INSERT INTO cables VALUES (?, 'ramal', ?, ?, ?)",
                         (ramal_id, hilos_ramal, ruta_r["total"], json.dumps(ruta_r["geometria"])))
            base = dist_espina[espina.index(padre)]
            acum_r = 0.0
            for hijo, tramo in zip(hijos, ruta_r["tramos"]):
                acum_r += tramo
                plan.append((hijo, round(base + acum_r, 1), ramal_id, hilos_ramal, espina.index(padre) + 1))
            print(f"   {ramal_id}: {hilos_ramal} hilos, {ruta_r['total'] / 1000:.2f} km, "
                  f"{len(hijos)} mangas, {n_pon_ramal} PON, deriva de MG-T{t_idx}-{espina.index(padre) + 1:02d}")

        hilo_actual = 0
        hilo_ramal = {}
        for m_idx, (manga, dist_nodo, ramal_id, _hr, origen_idx) in enumerate(plan, 1):
            manga_id = f"MG-T{t_idx}-{m_idx:02d}"
            origen = f"MG-T{t_idx}-{origen_idx:02d}" if origen_idx else None
            conn.execute("INSERT INTO mangas (id, troncal_id, orden, lat, lon, dist_nodo_m, ramal_id, origen_manga_id) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                         (manga_id, troncal_id, m_idx, round(manga[0], 6), round(manga[1], 6), dist_nodo,
                          ramal_id, origen))

            # Cajas de esta manga repartidas en grupos = un puerto PON por grupo
            grupos = kmeans(zona_de[manga], pons_por_manga[manga], rng)
            grupos.sort(key=lambda g: haversine_m(manga, centro(g)))

            for grupo in grupos:
                slot, puerto = pon_libres[pon_usados]
                pon_usados += 1
                cur = conn.execute("INSERT INTO pon_puertos (olt_id, slot, puerto) VALUES (?, ?, ?)",
                                   (OLT["id"], slot, puerto))
                pon_id = cur.lastrowid

                # Hilo de la troncal asignado a este PON
                hilo_actual += 1
                tubo_color = COLORES[((hilo_actual - 1) // 12) % 12]
                hilo_color = COLORES[(hilo_actual - 1) % 12]
                distribucion_id = f"DI-{slot}{puerto:02d}"
                if ramal_id:
                    hilo_ramal[ramal_id] = hilo_ramal.get(ramal_id, 0) + 1
                conn.execute("INSERT INTO pon_fibra VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                             (pon_id, troncal_id, hilo_actual, tubo_color, hilo_color, manga_id, distribucion_id,
                              ramal_id, hilo_ramal.get(ramal_id) if ramal_id else None))

                # Cable de distribución: sale de la manga y recorre las cajas por las calles
                cajas_orden, ruta_d = armar_distribucion(ruteador, manga, grupo, rng)
                conn.execute("INSERT INTO cables VALUES (?, 'distribucion', ?, ?, ?)",
                             (distribucion_id, HILOS_DISTRIBUCION, ruta_d["total"], json.dumps(ruta_d["geometria"])))
                tabla_hilos[pon_id] = (slot, puerto)

                acumulado = dist_nodo
                for orden, ((lat, lon), tramo) in enumerate(zip(cajas_orden, ruta_d["tramos"]), 1):
                    acumulado += tramo
                    caja_id = f"MC-{slot}{puerto:02d}-{orden:02d}"
                    num_puertos = rng.choice([8, 16, 16])
                    calle1, calle2 = rng.sample(CALLES, 2)
                    conn.execute(
                        "INSERT INTO cajas (id, nombre, tipo, lat, lon, direccion, estado, prioridad, capacidad) "
                        "VALUES (?, ?, ?, ?, ?, ?, 'operativa', ?, ?)",
                        (caja_id, f"NAP {calle1}", f"NAP {num_puertos}", round(lat, 6), round(lon, 6),
                         f"{calle1} y {calle2}, Macas", rng.randint(1, 5), num_puertos))
                    # Documentación de la caja: la primera es PRINCIPAL (splitter 1xN, entra el hilo del PON) y
                    # las demás son SECUNDARIAS (cada una cuelga de una salida del splitter con su propio hilo)
                    if orden == 1:
                        rol, padre, salida, f_tubo, f_color = "principal", None, None, tubo_color, hilo_color
                        n_sec = len(cajas_orden) - 1
                        relacion = next((r for r in (4, 8, 16) if r >= n_sec + 1), 16)  # +1: salida de la propia caja
                        conn.execute("INSERT INTO splitters (caja_id, relacion, num_salidas, obs) VALUES (?, ?, ?, ?)",
                                     (caja_id, f"1x{relacion}", relacion,
                                      "salida 1 = puertos de esta caja; salidas 2.. = cajas secundarias"))
                        principal_id = caja_id
                    else:
                        rol, padre, salida = "secundaria", principal_id, orden
                        f_tubo, f_color = "Azul", COLORES[(orden - 2) % 12]
                    conn.execute("INSERT INTO caja_red (caja_id, pon_id, num_puertos, orden_ruta, dist_tramo_m, dist_acum_m, "
                                 "rol, padre_caja_id, splitter_salida, fibra_tubo, fibra_color) "
                                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                 (caja_id, pon_id, num_puertos, orden, round(tramo, 1), round(acumulado, 1),
                                  rol, padre, salida, f_tubo, f_color))

                    # Puertos de la caja y clientes
                    ocupacion = rng.uniform(0.15, 1.0)
                    for p in range(1, num_puertos + 1):
                        if rng.random() < 0.02:
                            conn.execute("INSERT INTO caja_puertos VALUES (?, ?, NULL, NULL, 'danado')", (caja_id, p))
                            continue
                        if rng.random() > ocupacion:
                            conn.execute("INSERT INTO caja_puertos VALUES (?, ?, NULL, NULL, 'libre')", (caja_id, p))
                            continue
                        cliente_n += 1
                        codigo = f"CLI-{cliente_n:05d}"
                        conn.execute(
                            "INSERT INTO clientes VALUES (?, ?, ?, ?, ?, ?)",
                            (codigo,
                             f"{rng.choice(NOMBRES)} {rng.choice(APELLIDOS)} {rng.choice(APELLIDOS)}",
                             f"14{rng.randint(0, 99999999):08d}",
                             f"09{rng.randint(0, 99999999):08d}",
                             f"{rng.choice(CALLES)} y {rng.choice(CALLES)}, Macas",
                             rng.choice(PLANES)))
                        estado = "suspendido" if rng.random() < 0.08 else "activo"
                        serial = "HWTC" + "".join(rng.choice("0123456789ABCDEF") for _ in range(8))
                        conn.execute("INSERT INTO caja_puertos VALUES (?, ?, ?, ?, ?)",
                                     (caja_id, p, codigo, serial, estado))

    # Los puertos PON sin usar se crean igual (quedan libres para crecimiento)
    for slot, puerto in pon_libres[pon_usados:]:
        conn.execute("INSERT INTO pon_puertos (olt_id, slot, puerto) VALUES (?, ?, ?)", (OLT["id"], slot, puerto))

    conn.commit()
    ruteador.guardar()
    stats = {
        "cajas": conn.execute("SELECT COUNT(*) FROM cajas").fetchone()[0],
        "troncales": conn.execute("SELECT COUNT(*) FROM cables WHERE tipo='troncal'").fetchone()[0],
        "mangas": conn.execute("SELECT COUNT(*) FROM mangas").fetchone()[0],
        "pon_en_uso": pon_usados,
        "clientes": conn.execute("SELECT COUNT(*) FROM clientes").fetchone()[0],
        "libres": conn.execute("SELECT COUNT(*) FROM caja_puertos WHERE estado='libre'").fetchone()[0],
        "rutas_descargadas": ruteador.red,
        "rutas_en_respaldo_recta": ruteador.fallos,
    }
    conn.close()
    print("Red ficticia de Macas generada:", stats)


if __name__ == "__main__":
    main()
