"""
storage.py — Persistencia de la cartera y el seguimiento en Google Sheets
=========================================================================

Guarda los datos POR USUARIO en una hoja de cálculo de Google, de modo que la
cartera sobreviva entre sesiones y dispositivos (a diferencia de st.session_state,
que se borra al cerrar la app).

Autenticación mediante una CUENTA DE SERVICIO de Google Cloud. La configuración
se lee de `st.secrets`:

    GSHEET_ID = "id_de_tu_hoja_de_calculo"     # el tramo largo de la URL de la hoja

    [gcp_service_account]
    type = "service_account"
    project_id = "..."
    private_key_id = "..."
    private_key = "-----BEGIN PRIVATE KEY-----\\n...\\n-----END PRIVATE KEY-----\\n"
    client_email = "...@....iam.gserviceaccount.com"
    ...

Si no está configurado, `configurado()` devuelve False y la app funciona sin
guardado en la nube (solo memoria de sesión).
"""

from __future__ import annotations

import pandas as pd

_SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


def configurado() -> bool:
    """True si hay credenciales de cuenta de servicio y un ID de hoja."""
    try:
        import streamlit as st
        return bool("gcp_service_account" in st.secrets and st.secrets.get("GSHEET_ID"))
    except Exception:
        return False


def _cliente():
    """Crea el cliente de gspread a partir de la cuenta de servicio en secrets."""
    import streamlit as st
    import gspread
    from google.oauth2.service_account import Credentials

    info = dict(st.secrets["gcp_service_account"])
    # Por si la clave privada llega con \n escapados (al pegarla en una sola línea).
    if "private_key" in info and "\\n" in info["private_key"]:
        info["private_key"] = info["private_key"].replace("\\n", "\n")
    creds = Credentials.from_service_account_info(info, scopes=_SCOPES)
    return gspread.authorize(creds)


def _worksheet(nombre: str, encabezados: list[str]):
    """Devuelve la pestaña `nombre` de la hoja, creándola con encabezados si no existe."""
    import streamlit as st
    hoja = _cliente().open_by_key(st.secrets["GSHEET_ID"])
    try:
        ws = hoja.worksheet(nombre)
    except Exception:
        ws = hoja.add_worksheet(title=nombre, rows=200, cols=max(10, len(encabezados)))
    if not ws.get_all_values():           # pestaña vacía → escribimos encabezados
        ws.append_row(encabezados)
    return ws


def _valor(x):
    """Convierte tipos de numpy/pandas a tipos nativos para poder enviarlos a Sheets."""
    if pd.isna(x):
        return ""
    return x.item() if hasattr(x, "item") else x


def cargar(usuario: str, nombre: str, columnas: list[str]) -> tuple[pd.DataFrame, str]:
    """
    Carga las filas del `usuario` de la pestaña `nombre`.
    Devuelve (DataFrame con solo `columnas`, mensaje).
    """
    try:
        ws = _worksheet(nombre, ["Usuario"] + columnas)
        registros = ws.get_all_records()
    except Exception as exc:
        return pd.DataFrame(columns=columnas), f"Error al cargar: {exc}"

    df = pd.DataFrame(registros)
    if df.empty or "Usuario" not in df.columns:
        return pd.DataFrame(columns=columnas), "ok"

    df = df[df["Usuario"].astype(str) == str(usuario)]
    for c in columnas:
        if c not in df.columns:
            df[c] = None
    return df[columnas].reset_index(drop=True), "ok"


def guardar(usuario: str, nombre: str, columnas: list[str],
            df: pd.DataFrame) -> tuple[bool, str]:
    """
    Reemplaza las filas del `usuario` en la pestaña `nombre` por las de `df`.
    Conserva intactas las filas de otros usuarios.
    """
    try:
        ws = _worksheet(nombre, ["Usuario"] + columnas)
        registros = ws.get_all_records()
        otros = [r for r in registros if str(r.get("Usuario")) != str(usuario)]

        nuevas = []
        for row in df.to_dict("records"):
            nuevas.append({"Usuario": usuario, **{c: _valor(row.get(c, "")) for c in columnas}})

        encabezados = ["Usuario"] + columnas
        cuerpo = [[r.get(c, "") for c in encabezados] for r in (otros + nuevas)]

        ws.clear()
        ws.append_row(encabezados)
        if cuerpo:
            ws.append_rows(cuerpo, value_input_option="USER_ENTERED")
        return True, f"Guardado en la nube ({len(nuevas)} fila(s))."
    except Exception as exc:
        return False, f"Error al guardar: {exc}"
