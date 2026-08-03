"""
alert_checker.py — Vigilante de precios en segundo plano
========================================================

Revisa los precios actuales de un portafolio contra los objetivos de compra/venta
y, si alguno se cumple, envía un email de alerta.

Está pensado para ejecutarse de forma AUTÓNOMA (sin interfaz), por ejemplo desde
GitHub Actions con un cron, de modo que recibas alertas AUNQUE la app de Streamlit
esté cerrada/dormida.

Uso local:
    export EMAIL_SMTP_HOST=smtp.gmail.com
    export EMAIL_SMTP_PORT=587
    export EMAIL_USER=tucorreo@gmail.com
    export EMAIL_PASSWORD=xxxx-contraseña-de-app-xxxx
    export EMAIL_TO=destino@gmail.com
    python alert_checker.py portfolio_ejemplo.csv

El CSV debe tener las columnas: Ticker, Objetivo Compra, Objetivo Venta
(las demás columnas se ignoran; se aceptan variantes de nombre).
"""

from __future__ import annotations

import sys

import pandas as pd

import analysis
import notifications


def _col(df: pd.DataFrame, *claves: str) -> str | None:
    """Encuentra la primera columna cuyo nombre contenga TODAS las claves dadas."""
    for c in df.columns:
        low = c.strip().lower()
        if all(k in low for k in claves):
            return c
    return None


def cargar_objetivos(ruta_csv: str) -> pd.DataFrame:
    """Lee el CSV y devuelve un DataFrame con Ticker / ObjetivoCompra / ObjetivoVenta."""
    df = pd.read_csv(ruta_csv)

    col_ticker = _col(df, "ticker") or df.columns[0]
    col_compra = _col(df, "objetivo", "compra") or _col(df, "buy")
    col_venta = _col(df, "objetivo", "venta") or _col(df, "sell")

    salida = pd.DataFrame()
    salida["Ticker"] = df[col_ticker].astype(str).str.strip().str.upper()
    salida["ObjetivoCompra"] = (
        pd.to_numeric(df[col_compra], errors="coerce").fillna(0.0)
        if col_compra else 0.0)
    salida["ObjetivoVenta"] = (
        pd.to_numeric(df[col_venta], errors="coerce").fillna(0.0)
        if col_venta else 0.0)
    return salida.query("Ticker != '' and Ticker != 'NAN'")


def revisar(ruta_csv: str) -> list[dict]:
    """Descarga precios y devuelve la lista de alertas disparadas."""
    objetivos = cargar_objetivos(ruta_csv)
    alertas: list[dict] = []

    for fila in objetivos.itertuples(index=False):
        # Solo necesitamos el último precio; 5 días es suficiente y rápido.
        hist = analysis.descargar_historico(fila.Ticker, periodo="5d")
        if hist.empty:
            print(f"[aviso] Sin datos para {fila.Ticker}, se omite.")
            continue

        precio_actual = float(hist["Close"].iloc[-1])
        disparadas = analysis.evaluar_alerta(
            fila.Ticker, precio_actual, fila.ObjetivoCompra, fila.ObjetivoVenta)
        for a in disparadas:
            print(f"[ALERTA] {a['mensaje']}")
        alertas.extend(disparadas)

    return alertas


def main() -> int:
    ruta = sys.argv[1] if len(sys.argv) > 1 else "portfolio_ejemplo.csv"
    print(f"Revisando objetivos de precio en: {ruta}")

    alertas = revisar(ruta)
    if not alertas:
        print("Sin alertas: ningún precio ha cruzado sus objetivos.")
        return 0

    canales = notifications.canales_disponibles()
    if not canales:
        print("Hay alertas, pero no hay ningún canal (email/Telegram) configurado. "
              "Revisa las variables de entorno.")
        return 1

    print(f"Enviando por: {', '.join(canales)}")
    asunto = f"🔔 {len(alertas)} alerta(s) de precio en tu portafolio"
    cuerpo = notifications.formatear_alertas(alertas)
    resultados = notifications.notificar(asunto, cuerpo)

    for canal, ok, msg in resultados:
        print(f"[{canal}] {msg}")

    # Éxito si al menos un canal entregó la alerta
    return 0 if any(ok for _, ok, _ in resultados) else 1


if __name__ == "__main__":
    raise SystemExit(main())
