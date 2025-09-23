#!/usr/bin/env python3
"""
Script para agregar nuevas cajas a la base de datos
"""

import sqlite3
import os
from datetime import datetime

def agregar_caja():
    """Agrega una nueva caja a la base de datos."""
    try:
        # Conectar a la base de datos
        conn = sqlite3.connect('data/cajas.db')
        cursor = conn.cursor()
        
        print("=" * 60)
        print("➕ AGREGAR NUEVA CAJA")
        print("=" * 60)
        
        # Solicitar datos de la caja
        print("\nIngresa los datos de la nueva caja:")
        
        id_caja = input("🆔 ID de la caja (ej: C003): ").strip()
        if not id_caja:
            print("❌ El ID es obligatorio")
            return
        
        # Verificar si el ID ya existe
        cursor.execute("SELECT id FROM cajas WHERE id = ?", (id_caja,))
        if cursor.fetchone():
            print(f"❌ Ya existe una caja con ID: {id_caja}")
            return
        
        nombre = input("📝 Nombre de la caja: ").strip()
        if not nombre:
            print("❌ El nombre es obligatorio")
            return
        
        print("\n🏢 Tipo de caja:")
        print("1. Principal")
        print("2. Secundaria")
        print("3. Terciaria")
        tipo_opcion = input("Selecciona (1-3): ").strip()
        tipos = {"1": "Principal", "2": "Secundaria", "3": "Terciaria"}
        tipo = tipos.get(tipo_opcion, "Secundaria")
        
        try:
            lat = float(input("📍 Latitud (ej: 40.7128): ").strip())
        except ValueError:
            print("❌ Latitud inválida")
            return
        
        try:
            lon = float(input("📍 Longitud (ej: -74.0060): ").strip())
        except ValueError:
            print("❌ Longitud inválida")
            return
        
        direccion = input("🏠 Dirección (opcional): ").strip()
        
        print("\n⚡ Estado de la caja:")
        print("1. Operativa")
        print("2. Falla")
        estado_opcion = input("Selecciona (1-2): ").strip()
        estado = "operativa" if estado_opcion == "1" else "falla"
        
        try:
            prioridad = int(input("🔢 Prioridad (1-5, mayor = más importante): ").strip() or "3")
            prioridad = max(1, min(5, prioridad))  # Limitar entre 1 y 5
        except ValueError:
            prioridad = 3
        
        try:
            capacidad = int(input("👥 Capacidad (número de usuarios): ").strip() or "100")
        except ValueError:
            capacidad = 100
        
        # Insertar la caja
        cursor.execute("""
            INSERT INTO cajas (id, nombre, tipo, lat, lon, direccion, estado, prioridad, capacidad, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (id_caja, nombre, tipo, lat, lon, direccion, estado, prioridad, capacidad, datetime.now().isoformat()))
        
        conn.commit()
        conn.close()
        
        print(f"\n✅ Caja '{nombre}' agregada correctamente!")
        print(f"🆔 ID: {id_caja}")
        print(f"📍 Ubicación: {lat}, {lon}")
        print(f"⚡ Estado: {estado}")
        
    except Exception as e:
        print(f"❌ Error al agregar caja: {e}")

def ver_cajas():
    """Muestra todas las cajas."""
    try:
        conn = sqlite3.connect('data/cajas.db')
        cursor = conn.cursor()
        cursor.execute("SELECT id, nombre, tipo, lat, lon, estado FROM cajas ORDER BY estado DESC, prioridad DESC")
        rows = cursor.fetchall()
        
        print("\n" + "=" * 80)
        print("📊 CAJAS ACTUALES")
        print("=" * 80)
        
        for row in rows:
            id_caja, nombre, tipo, lat, lon, estado = row
            estado_emoji = "✅" if estado == "operativa" else "❌"
            print(f"{estado_emoji} {id_caja} - {nombre} ({tipo}) - {lat}, {lon}")
        
        conn.close()
        
    except Exception as e:
        print(f"❌ Error al ver cajas: {e}")

def main():
    """Función principal."""
    while True:
        print("\n" + "=" * 60)
        print("🏢 GESTIÓN DE CAJAS ISP")
        print("=" * 60)
        print("1. Agregar nueva caja")
        print("2. Ver todas las cajas")
        print("3. Salir")
        
        opcion = input("\nSelecciona una opción (1-3): ").strip()
        
        if opcion == "1":
            agregar_caja()
        elif opcion == "2":
            ver_cajas()
        elif opcion == "3":
            print("👋 ¡Hasta luego!")
            break
        else:
            print("❌ Opción inválida")

if __name__ == "__main__":
    main()
