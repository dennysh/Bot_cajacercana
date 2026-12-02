#!/usr/bin/env python3
"""
Script para obtener información del bot y enlaces para compartir
"""

import os

import requests
import json
from dotenv import load_dotenv


def _leer_token() -> str:
    """El token se lee de la variable TELEGRAM_TOKEN (archivo .env); nunca va escrito en el código."""
    load_dotenv()
    token = os.getenv("TELEGRAM_TOKEN")
    if not token:
        raise SystemExit("Falta TELEGRAM_TOKEN en el archivo .env")
    return token


def obtener_info_bot():
    """Obtiene información del bot desde la API de Telegram."""
    try:
        # Token del bot
        token = _leer_token()

        # URL de la API
        url = f"https://api.telegram.org/bot{token}/getMe"
        
        # Hacer petición
        response = requests.get(url)
        data = response.json()
        
        if data['ok']:
            bot_info = data['result']
            
            print("=" * 60)
            print("🤖 INFORMACIÓN DEL BOT")
            print("=" * 60)
            print(f"🆔 ID: {bot_info['id']}")
            print(f"👤 Nombre: {bot_info['first_name']}")
            print(f"🔗 Username: @{bot_info['username']}")
            print(f"✅ Es bot: {bot_info['is_bot']}")
            print(f"🌐 Puede unirse a grupos: {bot_info.get('can_join_groups', 'N/A')}")
            print(f"💬 Puede leer mensajes: {bot_info.get('can_read_all_group_messages', 'N/A')}")
            print(f"🔧 Soporta comandos inline: {bot_info.get('supports_inline_queries', 'N/A')}")
            
            print("\n" + "=" * 60)
            print("🔗 ENLACES PARA COMPARTIR")
            print("=" * 60)
            
            username = bot_info['username']
            
            # Enlaces directos
            print(f"📱 Enlace directo: https://t.me/{username}")
            print(f"🌐 Enlace web: https://web.telegram.org/k/#@{username}")
            print(f"📲 Enlace móvil: tg://resolve?domain={username}")
            
            print("\n" + "=" * 60)
            print("📋 CÓMO COMPARTIR")
            print("=" * 60)
            print("1. Copia el enlace: https://t.me/{username}")
            print("2. Compártelo en WhatsApp, email, redes sociales")
            print("3. O busca @{username} en Telegram")
            print("4. Los usuarios pueden enviar /start para comenzar")
            
            return bot_info
            
        else:
            print(f"❌ Error: {data['description']}")
            return None
            
    except Exception as e:
        print(f"❌ Error al obtener información: {e}")
        return None

def generar_codigo_qr():
    """Genera código QR para el bot."""
    try:
        import qrcode
        
        # Enlace del bot
        username = requests.get(f"https://api.telegram.org/bot{_leer_token()}/getMe").json()["result"]["username"]
        bot_link = f"https://t.me/{username}"
        
        # Crear QR
        qr = qrcode.QRCode(version=1, box_size=10, border=5)
        qr.add_data(bot_link)
        qr.make(fit=True)
        
        # Crear imagen
        img = qr.make_image(fill_color="black", back_color="white")
        img.save("bot_qr.png")
        
        print(f"\n📱 Código QR generado: bot_qr.png")
        print(f"🔗 Enlace en el QR: {bot_link}")
        
    except ImportError:
        print("\n💡 Para generar QR instala: pip install qrcode[pil]")
    except Exception as e:
        print(f"❌ Error generando QR: {e}")

def main():
    """Función principal."""
    print("🔍 Obteniendo información del bot...")
    
    bot_info = obtener_info_bot()
    
    if bot_info:
        print("\n" + "=" * 60)
        print("📱 INSTRUCCIONES PARA USUARIOS")
        print("=" * 60)
        print("1. Abre Telegram")
        print("2. Busca el bot por nombre o usa el enlace")
        print("3. Envía /start para comenzar")
        print("4. Escribe 'caja más cercana' y envía tu ubicación")
        print("5. Recibe la caja más cercana con enlaces a mapas")
        
        # Generar QR si es posible
        generar_codigo_qr()

if __name__ == "__main__":
    main()


