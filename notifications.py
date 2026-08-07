"""
notifications.py — Envío de alertas por email y Telegram
========================================================

Usa solo la librería estándar (smtplib/email para correo, urllib para Telegram),
así que no añade dependencias al proyecto.

La configuración se lee de:
  1. `st.secrets` (cuando corre dentro de Streamlit / Streamlit Cloud), o
  2. variables de entorno (cuando corre en GitHub Actions o en local).

Claves de EMAIL:
  EMAIL_SMTP_HOST   p.ej. smtp.gmail.com
  EMAIL_SMTP_PORT   p.ej. 587
  EMAIL_USER        tu correo remitente
  EMAIL_PASSWORD    contraseña de aplicación (NO tu contraseña normal)
  EMAIL_TO          destinatario de las alertas (por defecto, el propio remitente)

Claves de TELEGRAM:
  TELEGRAM_BOT_TOKEN   token que te da @BotFather al crear el bot
  TELEGRAM_CHAT_ID     id del chat/usuario/grupo destino

Nota de seguridad: nunca subas estas credenciales al repositorio.
"""

from __future__ import annotations

import os
import smtplib
import ssl
from email.message import EmailMessage

import certifi
import requests


# ---------------------------------------------------------------------------
# 0. LECTURA DE SECRETOS (st.secrets con respaldo en variables de entorno)
# ---------------------------------------------------------------------------
def _secret(clave: str, defecto: str | None = None) -> str | None:
    """Devuelve el valor de una clave desde st.secrets o, si no, del entorno."""
    # 1) Intentar st.secrets (solo si Streamlit está disponible y activo)
    try:
        import streamlit as st  # import diferido: no obligamos a tener Streamlit

        if hasattr(st, "secrets") and clave in st.secrets:
            valor = st.secrets.get(clave)
            if valor not in (None, ""):
                return str(valor)
    except Exception:
        pass  # Sin Streamlit o sin secrets: caemos a variables de entorno

    # 2) Variable de entorno
    return os.environ.get(clave, defecto)


# ---------------------------------------------------------------------------
# 1. CANAL: EMAIL (SMTP)
# ---------------------------------------------------------------------------
def _config_email() -> dict:
    return {
        "host": _secret("EMAIL_SMTP_HOST"),
        "port": _secret("EMAIL_SMTP_PORT", "587"),
        "user": _secret("EMAIL_USER"),
        "password": _secret("EMAIL_PASSWORD"),
        "to": _secret("EMAIL_TO") or _secret("EMAIL_USER"),
    }


def email_configurado() -> bool:
    """True si hay credenciales suficientes para enviar correo."""
    c = _config_email()
    return all([c["host"], c["port"], c["user"], c["password"], c["to"]])


def enviar_email(asunto: str, cuerpo: str) -> tuple[bool, str]:
    """Envía un email de texto plano. Devuelve (éxito, mensaje). No lanza excepciones."""
    c = _config_email()
    if not email_configurado():
        return False, "Configuración de email incompleta."

    mensaje = EmailMessage()
    mensaje["Subject"] = asunto
    mensaje["From"] = c["user"]
    mensaje["To"] = c["to"]
    mensaje.set_content(cuerpo)

    try:
        # Usamos el paquete certifi para el contexto SSL: evita el error
        # "CERTIFICATE_VERIFY_FAILED" del Python de python.org en macOS.
        contexto = ssl.create_default_context(cafile=certifi.where())
        with smtplib.SMTP(c["host"], int(c["port"]), timeout=20) as servidor:
            servidor.starttls(context=contexto)
            servidor.login(c["user"], c["password"])
            servidor.send_message(mensaje)
        return True, f"Email enviado a {c['to']}."
    except Exception as exc:
        return False, f"Error al enviar email: {exc}"


# ---------------------------------------------------------------------------
# 2. CANAL: TELEGRAM (Bot API vía HTTPS)
# ---------------------------------------------------------------------------
def telegram_configurado() -> bool:
    """True si hay token de bot y chat_id configurados."""
    return bool(_secret("TELEGRAM_BOT_TOKEN") and _secret("TELEGRAM_CHAT_ID"))


def enviar_telegram(texto: str) -> tuple[bool, str]:
    """
    Envía un mensaje por Telegram usando la Bot API. Devuelve (éxito, mensaje).
    No lanza excepciones: en caso de error devuelve (False, motivo).
    """
    token = _secret("TELEGRAM_BOT_TOKEN")
    chat_id = _secret("TELEGRAM_CHAT_ID")
    if not (token and chat_id):
        return False, "Configuración de Telegram incompleta."

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        resp = requests.post(url, data={
            "chat_id": chat_id,
            "text": texto,
            "disable_web_page_preview": "true",
        }, timeout=20)
        respuesta = resp.json()
        if respuesta.get("ok"):
            return True, "Mensaje de Telegram enviado."
        return False, f"Telegram rechazó el envío: {respuesta.get('description', 'desconocido')}"
    except Exception as exc:
        return False, f"Error al enviar Telegram: {exc}"


# ---------------------------------------------------------------------------
# 3. DESPACHADOR: envía por todos los canales configurados
# ---------------------------------------------------------------------------
def canales_disponibles() -> list[str]:
    """Lista de canales listos para usar, p.ej. ['email', 'telegram']."""
    canales = []
    if email_configurado():
        canales.append("email")
    if telegram_configurado():
        canales.append("telegram")
    return canales


def notificar(asunto: str, cuerpo: str) -> list[tuple[str, bool, str]]:
    """
    Envía la alerta por cada canal configurado.
    Devuelve una lista de (canal, éxito, mensaje) para poder informar al usuario.
    """
    resultados: list[tuple[str, bool, str]] = []
    if email_configurado():
        ok, msg = enviar_email(asunto, cuerpo)
        resultados.append(("email", ok, msg))
    if telegram_configurado():
        ok, msg = enviar_telegram(f"{asunto}\n\n{cuerpo}")
        resultados.append(("telegram", ok, msg))
    return resultados


# ---------------------------------------------------------------------------
# 4. FORMATO DE MENSAJE
# ---------------------------------------------------------------------------
def formatear_alertas(alertas: list[dict]) -> str:
    """Convierte una lista de alertas en un cuerpo de mensaje legible."""
    if not alertas:
        return "Sin alertas activas."
    lineas = ["Se han activado las siguientes alertas:\n"]
    for a in alertas:
        if a.get("mensaje"):
            lineas.append(f"• {a['mensaje']}")
        else:
            lineas.append(
                f"• [{a['tipo']}] {a['ticker']}: "
                f"precio actual ${a['precio_actual']:,.2f} / objetivo ${a['objetivo']:,.2f}"
            )
    lineas.append("\n— Dashboard de Portafolio (aviso automático, no es asesoramiento financiero).")
    return "\n".join(lineas)
