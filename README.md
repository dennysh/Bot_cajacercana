# 🤖 Caja Cercana ISP Bot

Bot de Telegram para encontrar la caja ISP más cercana usando geolocalización y cálculos de distancia Haversine.

## 🚀 Características

- ✅ **Búsqueda por ubicación**: Encuentra la caja más cercana usando tu ubicación
- ✅ **Búsqueda por nombre/ID**: Busca cajas específicas con `/buscar`
- ✅ **Integración con mapas**: Enlaces directos a Google Maps y OpenStreetMap
- ✅ **Base de datos SQLite**: Almacenamiento local con consultas optimizadas
- ✅ **Cálculos geográficos**: Fórmula de Haversine para distancias precisas
- ✅ **Throttling**: Control de velocidad para evitar spam
- ✅ **Logging completo**: Monitoreo y debugging
- ✅ **Validación robusta**: Validación de coordenadas y entradas

## 📁 Estructura del Proyecto

```
Caja Cercana ISP/
├── src/
│   ├── bot/
│   │   ├── __init__.py
│   │   ├── main.py          # Bot principal
│   │   ├── handlers.py      # Manejadores de comandos
│   │   ├── validators.py    # Validadores de entrada
│   │   └── settings.py      # Configuración
│   ├── db/
│   │   ├── __init__.py
│   │   ├── models.py        # Modelos y CRUD
│   │   ├── seed.py          # Datos de ejemplo
│   │   └── schema.sql       # Esquema de BD
│   └── services/
│       ├── __init__.py
│       ├── geo.py           # Cálculos geográficos
│       └── maps.py          # Integración con mapas
├── data/
│   └── cajas.db            # Base de datos SQLite
├── env.example             # Variables de entorno
├── requirements.txt        # Dependencias
├── Makefile               # Comandos de automatización
└── README.md              # Este archivo
```

## 🛠️ Instalación y Configuración

### 1. Clonar el Repositorio
```bash
git clone <repository-url>
cd caja-cercana-isp-bot
```

### 2. Configurar Entorno Virtual
```bash
# Crear entorno virtual
python -m venv .venv

# Activar entorno virtual
# En Windows:
.venv\Scripts\activate
# En Linux/Mac:
source .venv/bin/activate
```

### 3. Instalar Dependencias
```bash
pip install -r requirements.txt
```

### 4. Configurar Variables de Entorno
```bash
# Copiar archivo de ejemplo
copy env.example .env

# Editar .env con tu token de Telegram
TELEGRAM_TOKEN=tu_token_aqui
DB_PATH=./data/cajas.db
RADIUS_M=5000
ALLOWED_USERS=
CITY_DEFAULT=Quito
```

### 5. Crear Base de Datos y Cargar Datos
```bash
python -m src.db.seed
```

### 6. Ejecutar el Bot
```bash
python -m src.bot.main
```

## 🎯 Uso del Bot

### Comandos Disponibles

- `/start` - Mensaje de bienvenida y instrucciones
- `/ayuda` - Ayuda detallada del bot
- `/buscar <nombre>` - Buscar caja específica por nombre o ID

### Flujo de Uso

1. **Iniciar conversación**: Envía `/start`
2. **Buscar caja más cercana**: 
   - Escribe "caja más cercana"
   - Toca "📍 Enviar mi ubicación"
   - Recibe la caja más cercana con enlaces a mapas
3. **Buscar caja específica**: Usa `/buscar central` o `/buscar Q001`

### Ejemplo de Respuesta

```
📍 Caja Central Quito
📏 Distancia: 1.2km
🏠 Dirección: Av. Amazonas y Colón, Quito

🗺️ [Abrir en Google Maps](https://maps.google.com/...)
🚗 [Cómo llegar](https://maps.google.com/dir/...)
```

## ⚙️ Configuración Avanzada

### Variables de Entorno

| Variable | Descripción | Valor por Defecto |
|----------|-------------|-------------------|
| `TELEGRAM_TOKEN` | Token del bot de Telegram | Requerido |
| `DB_PATH` | Ruta de la base de datos | `./data/cajas.db` |
| `RADIUS_M` | Radio de búsqueda en metros | `5000` |
| `ALLOWED_USERS` | Usuarios permitidos (vacío = todos) | `` |
| `CITY_DEFAULT` | Ciudad por defecto | `Quito` |
| `COOLDOWN_SECONDS` | Tiempo entre consultas | `3` |

### Personalización

#### Agregar Nuevas Cajas
Edita `src/db/seed.py` y agrega nuevas cajas:

```python
Caja(
    id="N001",
    nombre="Nueva Caja",
    tipo="Secundaria",
    lat=-0.1807,
    lon=-78.4678,
    direccion="Nueva dirección",
    estado="operativa",
    prioridad=3,
    capacidad=200
)
```

#### Modificar Radio de Búsqueda
Cambia `RADIUS_M` en el archivo `.env`:

```env
RADIUS_M=10000  # 10km
```

## 🧪 Testing

### Ejecutar Tests
```bash
# Usando Makefile
make test

# O directamente
python -m pytest tests/ -v
```

### Tests Disponibles
- Cálculos de distancia Haversine
- Búsqueda de cajas más cercanas
- Validación de coordenadas
- Formateo de mensajes

## 📊 Monitoreo

### Health Check
El bot incluye un health check interno que verifica:
- Estado de la base de datos
- Número de cajas operativas
- Configuración del bot

### Logs
Los logs se muestran en consola con formato:
```
2025-01-21 10:30:45 - bot - INFO - Mensaje de log
```

## 🚀 Despliegue

### Desarrollo Local
```bash
make run
```

### Producción
1. Configurar variables de entorno
2. Ejecutar en servidor con supervisor/systemd
3. Configurar backup de base de datos
4. Monitorear logs

## 🔧 Comandos de Desarrollo

```bash
# Configurar proyecto completo
make setup

# Solo instalar dependencias
make install

# Crear base de datos
make seed

# Ejecutar bot
make run

# Ejecutar tests
make test

# Limpiar archivos temporales
make clean

# Verificar código
make lint
```

## 📝 Datos de Ejemplo

El bot incluye datos de ejemplo de cajas en Ecuador:
- **Quito**: 3 cajas (Central, Norte, Sur)
- **Cuenca**: 2 cajas (Central, Norte)
- **Morona Santiago**: 1 caja (Macas)

## 🤝 Contribución

1. Fork el proyecto
2. Crear rama para feature (`git checkout -b feature/nueva-funcionalidad`)
3. Commit cambios (`git commit -am 'Agregar nueva funcionalidad'`)
4. Push a la rama (`git push origin feature/nueva-funcionalidad`)
5. Crear Pull Request

## 📄 Licencia

Este proyecto está bajo la Licencia MIT. Ver `LICENSE` para más detalles.

## 🆘 Soporte

Si tienes problemas:
1. Revisa los logs del bot
2. Verifica la configuración de variables de entorno
3. Asegúrate de que la base de datos esté creada
4. Verifica que el token de Telegram sea válido

## 📞 Contacto

- **Desarrollador**: Tu Nombre
- **Email**: tu@email.com
- **Telegram**: @tu_usuario

---

¡Disfruta usando el bot Caja Cercana ISP! 🚀