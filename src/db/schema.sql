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

-- Índices para optimizar consultas
CREATE INDEX IF NOT EXISTS idx_cajas_estado ON cajas(estado);
CREATE INDEX IF NOT EXISTS idx_cajas_coords ON cajas(lat, lon);
CREATE INDEX IF NOT EXISTS idx_consultas_user ON consultas(telegram_user_id);
CREATE INDEX IF NOT EXISTS idx_consultas_ts ON consultas(ts);
