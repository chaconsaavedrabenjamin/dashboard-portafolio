"""
analysis.py — Núcleo de análisis técnico reutilizable
=====================================================

Contiene la descarga de datos, el cálculo manual de indicadores, la lógica de
decisión (COMPRAR/MANTENER/VENDER) y la evaluación de alertas de precio.

Se mantiene SIN dependencias de Streamlit a propósito, para que pueda importarse
tanto desde `app.py` (dashboard) como desde `alert_checker.py` (vigilante que
corre en GitHub Actions sin interfaz gráfica).
"""

from __future__ import annotations

import pandas as pd
import yfinance as yf


# ---------------------------------------------------------------------------
# 1. INDICADORES TÉCNICOS (cálculo manual con pandas)
# ---------------------------------------------------------------------------
def calcular_rsi(precios: pd.Series, periodo: int = 14) -> pd.Series:
    """RSI clásico de Wilder usando media exponencial (EWM)."""
    delta = precios.diff()
    ganancia = delta.clip(lower=0.0)
    perdida = -delta.clip(upper=0.0)
    media_ganancia = ganancia.ewm(alpha=1 / periodo, min_periods=periodo).mean()
    media_perdida = perdida.ewm(alpha=1 / periodo, min_periods=periodo).mean()
    rs = media_ganancia / media_perdida
    return 100 - (100 / (1 + rs))


def calcular_macd(
    precios: pd.Series, rapida: int = 12, lenta: int = 26, señal: int = 9
) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Devuelve (línea MACD, línea de señal, histograma)."""
    ema_rapida = precios.ewm(span=rapida, adjust=False).mean()
    ema_lenta = precios.ewm(span=lenta, adjust=False).mean()
    macd = ema_rapida - ema_lenta
    linea_señal = macd.ewm(span=señal, adjust=False).mean()
    return macd, linea_señal, macd - linea_señal


def calcular_bollinger(
    precios: pd.Series, periodo: int = 20, num_std: float = 2.0
) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Devuelve (banda superior, media central, banda inferior)."""
    media = precios.rolling(window=periodo).mean()
    desviacion = precios.rolling(window=periodo).std()
    return media + desviacion * num_std, media, media - desviacion * num_std


def enriquecer_con_indicadores(df: pd.DataFrame) -> pd.DataFrame:
    """Agrega todas las columnas de indicadores a un DataFrame OHLC."""
    df = df.copy()
    cierre = df["Close"]
    df["SMA50"] = cierre.rolling(window=50).mean()
    df["SMA200"] = cierre.rolling(window=200).mean()
    df["RSI"] = calcular_rsi(cierre, 14)
    df["MACD"], df["MACD_signal"], df["MACD_hist"] = calcular_macd(cierre)
    df["BB_sup"], df["BB_med"], df["BB_inf"] = calcular_bollinger(cierre)
    return df


# ---------------------------------------------------------------------------
# 2. DESCARGA DE DATOS
# ---------------------------------------------------------------------------
def descargar_historico(ticker: str, periodo: str = "2y") -> pd.DataFrame:
    """
    Descarga el histórico diario de un ticker (~2 años para poder calcular SMA200).
    Devuelve un DataFrame vacío si falla o no hay datos.
    """
    try:
        data = yf.download(
            ticker, period=periodo, interval="1d",
            auto_adjust=True, progress=False,
        )
    except Exception:
        return pd.DataFrame()

    if data is None or data.empty:
        return pd.DataFrame()

    if isinstance(data.columns, pd.MultiIndex):
        data.columns = data.columns.get_level_values(0)

    return data[["Open", "High", "Low", "Close", "Volume"]].dropna(how="all")


def obtener_info_fundamental(ticker: str) -> dict:
    """Nombre largo y sector de la empresa (datos fundamentales básicos)."""
    try:
        info = yf.Ticker(ticker).info
        return {
            "nombre": info.get("longName", ticker),
            "sector": info.get("sector", "N/D"),
        }
    except Exception:
        return {"nombre": ticker, "sector": "N/D"}


# ---------------------------------------------------------------------------
# 3. LÓGICA DE DECISIÓN (4 criterios -> veredicto)
# ---------------------------------------------------------------------------
def analizar_accion(df: pd.DataFrame) -> dict:
    """
    Aplica los 4 criterios sobre la última sesión y devuelve veredicto,
    puntuación y justificación.

    Sistema de puntos (+1 alcista / -1 bajista / 0 neutral):
        >=  2 -> COMPRAR   |   <= -2 -> VENDER   |   resto -> MANTENER
    """
    ultima = df.iloc[-1]
    puntos = 0
    just: list[str] = []

    # Criterio 1: RSI
    rsi = ultima["RSI"]
    if pd.notna(rsi):
        if rsi < 30:
            puntos += 1
            just.append(f"RSI {rsi:.0f} (<30): sobrevendido, posible rebote.")
        elif rsi > 70:
            puntos -= 1
            just.append(f"RSI {rsi:.0f} (>70): sobrecomprado, posible corrección.")
        else:
            just.append(f"RSI {rsi:.0f}: zona neutral.")

    # Criterio 2: Cruce de medias (Golden / Death Cross)
    sma50, sma200 = ultima["SMA50"], ultima["SMA200"]
    if pd.notna(sma50) and pd.notna(sma200) and len(df) >= 2:
        sma50_prev, sma200_prev = df["SMA50"].iloc[-2], df["SMA200"].iloc[-2]
        if pd.notna(sma50_prev) and pd.notna(sma200_prev):
            if sma50_prev <= sma200_prev and sma50 > sma200:
                puntos += 1
                just.append("Golden Cross reciente (SMA50 sobre SMA200): señal alcista.")
            elif sma50_prev >= sma200_prev and sma50 < sma200:
                puntos -= 1
                just.append("Death Cross reciente (SMA50 bajo SMA200): señal bajista.")
            elif sma50 > sma200:
                just.append("SMA50 sobre SMA200: tendencia de fondo alcista.")
            else:
                just.append("SMA50 bajo SMA200: tendencia de fondo bajista.")

    # Criterio 3: MACD
    macd, señal = ultima["MACD"], ultima["MACD_signal"]
    if pd.notna(macd) and pd.notna(señal):
        if macd > señal:
            puntos += 1
            just.append("MACD sobre su línea de señal: momentum positivo.")
        else:
            puntos -= 1
            just.append("MACD bajo su línea de señal: momentum negativo.")

    # Criterio 4: Bandas de Bollinger
    precio = ultima["Close"]
    bb_sup, bb_inf = ultima["BB_sup"], ultima["BB_inf"]
    if pd.notna(bb_sup) and pd.notna(bb_inf):
        if precio <= bb_inf:
            puntos += 1
            just.append("Precio en/bajo banda inferior de Bollinger: posible rebote.")
        elif precio >= bb_sup:
            puntos -= 1
            just.append("Precio en/sobre banda superior de Bollinger: posible corrección.")
        else:
            just.append("Precio dentro de las bandas de Bollinger: sin extremo de volatilidad.")

    if puntos >= 2:
        veredicto = "COMPRAR"
    elif puntos <= -2:
        veredicto = "VENDER"
    else:
        veredicto = "MANTENER"

    return {
        "veredicto": veredicto,
        "puntuacion": puntos,
        "rsi": rsi,
        "precio": precio,
        "justificacion": " ".join(just),
    }


# ---------------------------------------------------------------------------
# 4. EVALUACIÓN DE ALERTAS DE PRECIO
# ---------------------------------------------------------------------------
def evaluar_alerta(
    ticker: str,
    precio_actual: float,
    objetivo_compra: float | None,
    objetivo_venta: float | None,
) -> list[dict]:
    """
    Compara el precio actual con los objetivos de compra/venta definidos.

    - Alerta de COMPRA  : el precio cae hasta/por debajo del objetivo de compra.
    - Alerta de VENTA   : el precio sube hasta/por encima del objetivo de venta.

    Devuelve una lista de dicts (puede haber 0, 1 o 2 alertas por ticker).
    """
    alertas: list[dict] = []

    if objetivo_compra and objetivo_compra > 0 and precio_actual <= objetivo_compra:
        alertas.append({
            "ticker": ticker,
            "tipo": "COMPRA",
            "precio_actual": precio_actual,
            "objetivo": objetivo_compra,
            "mensaje": (
                f"🟢 {ticker}: precio ${precio_actual:,.2f} ≤ objetivo de compra "
                f"${objetivo_compra:,.2f}. Oportunidad de COMPRA."
            ),
        })

    if objetivo_venta and objetivo_venta > 0 and precio_actual >= objetivo_venta:
        alertas.append({
            "ticker": ticker,
            "tipo": "VENTA",
            "precio_actual": precio_actual,
            "objetivo": objetivo_venta,
            "mensaje": (
                f"🔴 {ticker}: precio ${precio_actual:,.2f} ≥ objetivo de venta "
                f"${objetivo_venta:,.2f}. Considera VENDER."
            ),
        })

    return alertas
