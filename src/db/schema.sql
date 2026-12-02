-- Esquema de base de datos para Caja Cercana ISP

-- Tabla de cajas ISP
CREATE TABLE IF NOT EXISTS cajas (
    id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    tipo TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    direccion TEXT,
    estado TEXT NOT NULL DEFAULT 'operativa',
    prioridad INTEGER DEFAULT 1,
    capacidad INTEGER DEFAULT 100,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- Tabla de consultas realizadas
CREATE TABLE IF NOT EXISTS consultas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_user_id TEXT NOT NULL,
    user_lat REAL NOT NULL,
    user_lon REAL NOT NULL,
    caja_id TEXT NOT NULL,
    distancia_m REAL NOT NULL,
    ts TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (caja_id) REFERENCES cajas(id)
);

-- ===== Red FTTH: OLT -> Slot -> Puerto PON -> Caja -> Puerto de caja -> Cliente =====

CREATE TABLE IF NOT EXISTS olts (
    id TEXT PRIMARY KEY,              -- ej. OLT-MACAS-01
    nombre TEXT NOT NULL,
    ubicacion TEXT,
    lat REAL,
    lon REAL
);

CREATE TABLE IF NOT EXISTS pon_puertos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    olt_id TEXT NOT NULL,
    slot INTEGER NOT NULL,
    puerto INTEGER NOT NULL,
    UNIQUE (olt_id, slot, puerto),
    FOREIGN KEY (olt_id) REFERENCES olts(id)
);

-- Datos de red de cada caja (tabla aparte para no romper la tabla cajas)
CREATE TABLE IF NOT EXISTS caja_red (
    caja_id TEXT PRIMARY KEY,
    pon_id INTEGER NOT NULL,
    num_puertos INTEGER NOT NULL,      -- 8 o 16
    orden_ruta INTEGER NOT NULL,       -- orden físico de la caja en el recorrido del puerto PON
    dist_tramo_m REAL,                 -- metros de cable desde la caja anterior (o desde el nodo)
    dist_acum_m REAL,                  -- metros de cable acumulados desde el nodo
    FOREIGN KEY (caja_id) REFERENCES cajas(id),
    FOREIGN KEY (pon_id) REFERENCES pon_puertos(id)
);

-- Planta externa: cables troncales (nodo -> mangas) y de distribución (manga -> cajas)
CREATE TABLE IF NOT EXISTS cables (
    id TEXT PRIMARY KEY,               -- TR-01 (troncal) | DI-103 (distribución del PON slot1/puerto3)
    tipo TEXT NOT NULL,                -- troncal | ramal | distribucion
    hilos INTEGER NOT NULL,            -- 12, 24, 48, 96
    longitud_m REAL,
    geometria TEXT                     -- JSON [[lon, lat], ...] siguiendo las calles
);

-- Mangas de empalme sobre una troncal: aquí se derivan hilos hacia los cables de distribución
CREATE TABLE IF NOT EXISTS mangas (
    id TEXT PRIMARY KEY,               -- MG-T1-02
    troncal_id TEXT NOT NULL,
    orden INTEGER NOT NULL,            -- posición a lo largo de la troncal
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    dist_nodo_m REAL,                  -- metros de cable (troncal + ramal) desde el nodo
    ramal_id TEXT,                     -- RM-T2-01 si la manga cuelga de un ramal (NULL = en la troncal)
    origen_manga_id TEXT,              -- manga de la troncal donde nace ese ramal
    FOREIGN KEY (troncal_id) REFERENCES cables(id)
);

-- Qué hilo de qué troncal alimenta cada puerto PON, y dónde se deriva
CREATE TABLE IF NOT EXISTS pon_fibra (
    pon_id INTEGER PRIMARY KEY,
    troncal_id TEXT NOT NULL,
    hilo INTEGER NOT NULL,             -- 1..hilos de la troncal
    tubo_color TEXT NOT NULL,          -- código TIA-598 (12 colores)
    hilo_color TEXT NOT NULL,
    manga_id TEXT NOT NULL,
    distribucion_id TEXT NOT NULL,
    ramal_id TEXT,                     -- si el PON está en un ramal: cable de 6/12/24 hilos
    ramal_hilo INTEGER,                -- hilo usado dentro del ramal
    FOREIGN KEY (pon_id) REFERENCES pon_puertos(id),
    FOREIGN KEY (troncal_id) REFERENCES cables(id),
    FOREIGN KEY (manga_id) REFERENCES mangas(id),
    FOREIGN KEY (distribucion_id) REFERENCES cables(id)
);

-- Datos personales: SOLO se leen localmente, nunca se envían a Gemini
CREATE TABLE IF NOT EXISTS clientes (
    codigo TEXT PRIMARY KEY,           -- ej. CLI-00123 (lo único que ve Gemini)
    nombre TEXT NOT NULL,
    cedula TEXT,
    telefono TEXT,
    direccion TEXT,
    plan TEXT
);

-- Ocupación de cada puerto de cada caja
CREATE TABLE IF NOT EXISTS caja_puertos (
    caja_id TEXT NOT NULL,
    puerto INTEGER NOT NULL,
    cliente_codigo TEXT,               -- NULL = puerto libre
    onu_serial TEXT,
    estado TEXT NOT NULL DEFAULT 'libre',  -- libre | activo | suspendido | danado
    PRIMARY KEY (caja_id, puerto),
    FOREIGN KEY (caja_id) REFERENCES cajas(id),
    FOREIGN KEY (cliente_codigo) REFERENCES clientes(codigo)
);

-- Índices para optimizar consultas
CREATE INDEX IF NOT EXISTS idx_cajas_estado ON cajas(estado);
CREATE INDEX IF NOT EXISTS idx_cajas_coords ON cajas(lat, lon);
CREATE INDEX IF NOT EXISTS idx_consultas_user ON consultas(telegram_user_id);
CREATE INDEX IF NOT EXISTS idx_consultas_ts ON consultas(ts);
CREATE INDEX IF NOT EXISTS idx_caja_red_pon ON caja_red(pon_id);
CREATE INDEX IF NOT EXISTS idx_caja_puertos_cliente ON caja_puertos(cliente_codigo);
