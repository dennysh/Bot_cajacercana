# Makefile para Caja Cercana ISP Bot

.PHONY: help setup install seed run test clean lint

# Variables
PYTHON = python
VENV = .venv
PIP = $(VENV)/Scripts/pip
PYTHON_VENV = $(VENV)/Scripts/python

help: ## Mostrar ayuda
	@echo "Comandos disponibles:"
	@echo "  setup     - Configurar entorno virtual e instalar dependencias"
	@echo "  install   - Instalar dependencias"
	@echo "  seed      - Crear base de datos y cargar datos de ejemplo"
	@echo "  run       - Ejecutar el bot"
	@echo "  test      - Ejecutar tests"
	@echo "  clean     - Limpiar archivos temporales"
	@echo "  lint      - Verificar código con flake8"

setup: ## Configurar entorno virtual e instalar dependencias
	@echo "🔧 Configurando entorno virtual..."
	$(PYTHON) -m venv $(VENV)
	@echo "📦 Instalando dependencias..."
	$(PIP) install -r requirements.txt
	@echo "✅ Configuración completada"

install: ## Instalar dependencias
	@echo "📦 Instalando dependencias..."
	$(PIP) install -r requirements.txt
	@echo "✅ Dependencias instaladas"

seed: ## Crear base de datos y cargar datos de ejemplo
	@echo "🌱 Creando base de datos y cargando datos de ejemplo..."
	$(PYTHON_VENV) -m src.db.seed
	@echo "✅ Base de datos creada y sembrada"

run: ## Ejecutar el bot
	@echo "🤖 Iniciando bot..."
	$(PYTHON_VENV) -m src.bot.main

test: ## Ejecutar tests
	@echo "🧪 Ejecutando tests..."
	$(PYTHON_VENV) -m pytest tests/ -v

clean: ## Limpiar archivos temporales
	@echo "🧹 Limpiando archivos temporales..."
	rm -rf __pycache__/
	rm -rf src/__pycache__/
	rm -rf src/*/__pycache__/
	rm -rf .pytest_cache/
	rm -rf .coverage
	@echo "✅ Limpieza completada"

lint: ## Verificar código con flake8
	@echo "🔍 Verificando código..."
	$(PYTHON_VENV) -m flake8 src/ --max-line-length=100
	@echo "✅ Verificación completada"
