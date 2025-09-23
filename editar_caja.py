#!/usr/bin/env python3
"""
Script para editar cajas existentes en la base de datos
"""

import sqlite3
import os
from datetime import datetime

def listar_cajas():
    """Lista todas las cajas para selección."""
    try:
        conn = sqlite3.connect('data/cajas.db')
        cursor = conn.cursor()
        cursor.execute("SELECT id, nombre, tipo, lat, lon, direccion, estado, prioridad, capacidad FROM cajas ORDER BY estado DESC, prioridad DESC")
        rows = cursor.fetchall()
        
        print("\n" + "=" * 100)
        print("📊 CAJAS DISPONIBLES PARA EDITAR")
        print("=" * 100)
        print(f"{'#':<3} {'ID':<10} {'Nombre':<20} {'Tipo':<12} {'Estado':<10} {'Prioridad':<9} {'Ubicación'}")
        print("-" * 100)
        
        for i, row in enumerate(rows, 1):
            id_caja, nombre, tipo, lat, lon, direccion, estado, prioridad, capacidad = row
            estado_emoji = "✅" if estado == "operativa" else "❌"
            ubicacion = f"{lat:.6f}, {lon:.6f}"
            print(f"{i:<3} {id_caja:<10} {nombre[:19]:<20} {tipo:<12} {estado_emoji} {estado:<8} {prioridad:<9} {ubicacion}")
        
        conn.close()
        return rows
        
    except Exception as e:
        print(f"❌ Error al listar cajas: {e}")
        return []

def editar_caja():
    """Edita una caja existente."""
    try:
        # Mostrar cajas disponibles
        cajas = listar_cajas()
        if not cajas:
            print("❌ No hay cajas para editar")
            return
        
        # Seleccionar caja
        try:
            seleccion = int(input(f"\nSelecciona el número de la caja a editar (1-{len(cajas)}): ").strip())
            if seleccion < 1 or seleccion > len(cajas):
                print("❌ Selección inválida")
                return
            
            caja_seleccionada = cajas[seleccion - 1]
            id_caja, nombre_actual, tipo_actual, lat_actual, lon_actual, direccion_actual, estado_actual, prioridad_actual, capacidad_actual = caja_seleccionada
            
            print(f"\n📝 Editando caja: {id_caja} - {nombre_actual}")
            print("=" * 60)
            
        except ValueError:
            print("❌ Debes ingresar un número válido")
            return
        
        # Conectar a la base de datos
        conn = sqlite3.connect('data/cajas.db')
        cursor = conn.cursor()
        
        print("\nDeja en blanco para mantener el valor actual")
        print(f"Valor actual: {nombre_actual}")
        nuevo_nombre = input("📝 Nuevo nombre: ").strip()
        if not nuevo_nombre:
            nuevo_nombre = nombre_actual
        
        print(f"\nTipo actual: {tipo_actual}")
        print("1. Principal")
        print("2. Secundaria") 
        print("3. Terciaria")
        tipo_opcion = input("Nuevo tipo (1-3) o Enter para mantener: ").strip()
        tipos = {"1": "Principal", "2": "Secundaria", "3": "Terciaria"}
        nuevo_tipo = tipos.get(tipo_opcion, tipo_actual)
        
        print(f"\nLatitud actual: {lat_actual}")
        try:
            nueva_lat_input = input("📍 Nueva latitud: ").strip()
            nueva_lat = float(nueva_lat_input) if nueva_lat_input else lat_actual
        except ValueError:
            print("❌ Latitud inválida, manteniendo valor actual")
            nueva_lat = lat_actual
        
        print(f"\nLongitud actual: {lon_actual}")
        try:
            nueva_lon_input = input("📍 Nueva longitud: ").strip()
            nueva_lon = float(nueva_lon_input) if nueva_lon_input else lon_actual
        except ValueError:
            print("❌ Longitud inválida, manteniendo valor actual")
            nueva_lon = lon_actual
        
        print(f"\nDirección actual: {direccion_actual}")
        nueva_direccion = input("🏠 Nueva dirección: ").strip()
        if not nueva_direccion:
            nueva_direccion = direccion_actual
        
        print(f"\nEstado actual: {estado_actual}")
        print("1. Operativa")
        print("2. Falla")
        estado_opcion = input("Nuevo estado (1-2) o Enter para mantener: ").strip()
        nuevo_estado = "operativa" if estado_opcion == "1" else ("falla" if estado_opcion == "2" else estado_actual)
        
        print(f"\nPrioridad actual: {prioridad_actual}")
        try:
            nueva_prioridad_input = input("🔢 Nueva prioridad (1-5): ").strip()
            nueva_prioridad = int(nueva_prioridad_input) if nueva_prioridad_input else prioridad_actual
            nueva_prioridad = max(1, min(5, nueva_prioridad))
        except ValueError:
            print("❌ Prioridad inválida, manteniendo valor actual")
            nueva_prioridad = prioridad_actual
        
        print(f"\nCapacidad actual: {capacidad_actual}")
        try:
            nueva_capacidad_input = input("👥 Nueva capacidad: ").strip()
            nueva_capacidad = int(nueva_capacidad_input) if nueva_capacidad_input else capacidad_actual
        except ValueError:
            print("❌ Capacidad inválida, manteniendo valor actual")
            nueva_capacidad = capacidad_actual
        
        # Confirmar cambios
        print(f"\n" + "=" * 60)
        print("📋 RESUMEN DE CAMBIOS")
        print("=" * 60)
        print(f"🆔 ID: {id_caja} (no modificable)")
        print(f"📝 Nombre: {nombre_actual} → {nuevo_nombre}")
        print(f"🏢 Tipo: {tipo_actual} → {nuevo_tipo}")
        print(f"📍 Latitud: {lat_actual} → {nueva_lat}")
        print(f"📍 Longitud: {lon_actual} → {nueva_lon}")
        print(f"🏠 Dirección: {direccion_actual} → {nueva_direccion}")
        print(f"⚡ Estado: {estado_actual} → {nuevo_estado}")
        print(f"🔢 Prioridad: {prioridad_actual} → {nueva_prioridad}")
        print(f"👥 Capacidad: {capacidad_actual} → {nueva_capacidad}")
        
        confirmar = input("\n¿Confirmar cambios? (s/n): ").strip().lower()
        if confirmar not in ['s', 'si', 'y', 'yes']:
            print("❌ Cambios cancelados")
            conn.close()
            return
        
        # Actualizar la caja
        cursor.execute("""
            UPDATE cajas 
            SET nombre = ?, tipo = ?, lat = ?, lon = ?, direccion = ?, 
                estado = ?, prioridad = ?, capacidad = ?, updated_at = ?
            WHERE id = ?
        """, (nuevo_nombre, nuevo_tipo, nueva_lat, nueva_lon, nueva_direccion,
              nuevo_estado, nueva_prioridad, nueva_capacidad, 
              datetime.now().isoformat(), id_caja))
        
        conn.commit()
        conn.close()
        
        print(f"\n✅ Caja '{id_caja}' actualizada correctamente!")
        
    except Exception as e:
        print(f"❌ Error al editar caja: {e}")

def eliminar_caja():
    """Elimina una caja de la base de datos."""
    try:
        cajas = listar_cajas()
        if not cajas:
            print("❌ No hay cajas para eliminar")
            return
        
        try:
            seleccion = int(input(f"\nSelecciona el número de la caja a eliminar (1-{len(cajas)}): ").strip())
            if seleccion < 1 or seleccion > len(cajas):
                print("❌ Selección inválida")
                return
            
            caja_seleccionada = cajas[seleccion - 1]
            id_caja, nombre = caja_seleccionada[0], caja_seleccionada[1]
            
            print(f"\n⚠️  ADVERTENCIA: Se eliminará la caja '{nombre}' (ID: {id_caja})")
            confirmar = input("¿Estás seguro? Esta acción no se puede deshacer (s/n): ").strip().lower()
            
            if confirmar not in ['s', 'si', 'y', 'yes']:
                print("❌ Eliminación cancelada")
                return
            
            conn = sqlite3.connect('data/cajas.db')
            cursor = conn.cursor()
            cursor.execute("DELETE FROM cajas WHERE id = ?", (id_caja,))
            conn.commit()
            conn.close()
            
            print(f"✅ Caja '{nombre}' eliminada correctamente!")
            
        except ValueError:
            print("❌ Debes ingresar un número válido")
            
    except Exception as e:
        print(f"❌ Error al eliminar caja: {e}")

def main():
    """Función principal."""
    while True:
        print("\n" + "=" * 60)
        print("✏️  EDICIÓN DE CAJAS ISP")
        print("=" * 60)
        print("1. Editar caja existente")
        print("2. Eliminar caja")
        print("3. Ver todas las cajas")
        print("4. Salir")
        
        opcion = input("\nSelecciona una opción (1-4): ").strip()
        
        if opcion == "1":
            editar_caja()
        elif opcion == "2":
            eliminar_caja()
        elif opcion == "3":
            listar_cajas()
        elif opcion == "4":
            print("👋 ¡Hasta luego!")
            break
        else:
            print("❌ Opción inválida")

if __name__ == "__main__":
    main()


