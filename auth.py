"""
auth.py — Pantalla de acceso (login) del dashboard
==================================================

Autenticación sencilla por usuario/contraseña para proteger el dashboard.

⚠️ Las credenciales NO están escritas en el código: se leen de `st.secrets`
(sección [credentials]), es decir, de `.streamlit/secrets.toml` en local o del
panel *Secrets* en Streamlit Cloud. Ese archivo está en `.gitignore` y no se
sube al repositorio, para no exponer las contraseñas públicamente.

Formato esperado en secrets.toml:

    [credentials]
    "Benjamin Chacon" = "una-contraseña"
    "Matias Mujica"   = "otra-contraseña"

La comparación usa hmac.compare_digest para evitar fugas por tiempo de respuesta.
"""

from __future__ import annotations

import hmac

import streamlit as st


def _credenciales() -> dict[str, str]:
    """Lee el diccionario usuario->contraseña desde st.secrets."""
    try:
        if "credentials" in st.secrets:
            return {str(u): str(p) for u, p in st.secrets["credentials"].items()}
    except Exception:
        pass
    return {}


def _verificar(usuario: str, password: str) -> bool:
    """Comprueba usuario/contraseña de forma segura frente a ataques de tiempo."""
    creds = _credenciales()
    esperado = creds.get(usuario.strip())
    if esperado is None:
        # Igual ejecutamos una comparación para no revelar si el usuario existe.
        hmac.compare_digest(password, password)
        return False
    return hmac.compare_digest(password, esperado)


def _pantalla_login() -> None:
    """Dibuja el formulario de acceso centrado."""
    col_izq, col_centro, col_der = st.columns([1, 1.4, 1])
    with col_centro:
        st.markdown("<div style='height: 6vh'></div>", unsafe_allow_html=True)
        st.markdown(
            "<h1 style='text-align:center'>🔐 Acceso al Dashboard</h1>"
            "<p style='text-align:center;color:#9aa0aa'>"
            "Introduce tus credenciales para continuar.</p>",
            unsafe_allow_html=True,
        )

        if not _credenciales():
            st.error(
                "No hay credenciales configuradas. Crea `.streamlit/secrets.toml` "
                "con una sección `[credentials]` (ver `secrets.toml.example`)."
            )
            return

        with st.form("formulario_login", clear_on_submit=False):
            usuario = st.text_input("👤 Usuario", placeholder="Nombre de usuario")
            password = st.text_input("🔑 Contraseña", type="password",
                                     placeholder="Contraseña")
            entrar = st.form_submit_button("Entrar", use_container_width=True,
                                           type="primary")

        if entrar:
            if _verificar(usuario, password):
                st.session_state.autenticado = True
                st.session_state.usuario = usuario.strip()
                st.rerun()
            else:
                st.error("❌ Usuario o contraseña incorrectos.")

        st.caption(
            "🔒 Herramienta privada. El acceso está restringido a usuarios autorizados."
        )


def requerir_login() -> bool:
    """
    Puerta de acceso. Devuelve True si el usuario está autenticado.
    Si no lo está, muestra la pantalla de login y devuelve False
    (el llamador debe hacer `st.stop()`).
    """
    if st.session_state.get("autenticado"):
        return True
    _pantalla_login()
    return False


def barra_usuario() -> None:
    """Muestra el usuario activo y un botón de cerrar sesión en la barra lateral."""
    with st.sidebar:
        st.success(f"👤 Sesión: **{st.session_state.get('usuario', '')}**")
        if st.button("🚪 Cerrar sesión", use_container_width=True):
            st.session_state.autenticado = False
            st.session_state.pop("usuario", None)
            st.rerun()
        st.divider()
