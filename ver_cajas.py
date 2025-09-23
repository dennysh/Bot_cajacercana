#!/usr/bin/env python3
"""
Script para ver las cajas en la base de datos
"""

import sqlite3
import os

def ver_cajas():
    """Muestra todas las cajas en la base de datos."""
    try:
        # Conectar a la base de datos
        conn = sqlite3.connect('data/cajas.db')
        cursor = conn.cursor()
        
        # Obtener todas las cajas
        cursor.execute("SELECT * FROM cajas ORDER BY estado DESC, prioridad DESC")
        rows = cursor.fetchall()
        
        print("=" * 80)
        print("📊 CAJAS EN LA BASE DE DATOS")
        print("=" * 80)
        
        if not rows:
            print("❌ No hay cajas en la base de datos")
            return
        
        for row in rows:
            id_caja, nombre, tipo, lat, lon, direccion, estado, prioridad, capacidad, updated_at = row
            
            print(f"\n🆔 ID: {id_caja}")
            print(f"📝 Nombre: {nombre}")
            print(f"🏢 Tipo: {tipo}")
            print(f"📍 Coordenadas: {lat}, {lon}")
            print(f"🏠 Dirección: {direccion}")
            print(f"⚡ Estado: {estado}")
            print(f"🔢 Prioridad: {prioridad}")
            print(f"👥 Capacidad: {capacidad}")
            print(f"📅 Actualizado: {updated_at}")
            print("-" * 40)
        
        # Estadísticas
        cursor.execute("SELECT COUNT(*) FROM cajas WHERE estado = 'operativa'")
        operativas = cursor.fetchone()[0]
        
        cursor.execute("SELECT COUNT(*) FROM cajas WHERE estado = 'falla'")
        fallas = cursor.fetchone()[0]
        
        print(f"\n📈 ESTADÍSTICAS:")
        print(f"✅ Cajas operativas: {operativas}")
        print(f"❌ Cajas en falla: {fallas}")
        print(f"📊 Total de cajas: {len(rows)}")
        
        conn.close()
        
    except Exception as e:
        print(f"❌ Error al acceder a la base de datos: {e}")

if __name__ == "__main__":
    ver_cajas()


