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

import io
import os

import pandas as pd
import requests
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
# 2. DESCARGA DE DATOS (con respaldo automático entre varias fuentes)
# ---------------------------------------------------------------------------
# Nombres legibles de cada fuente disponible.
FUENTES = {
    "yahoo": "Yahoo Finance",
    "stooq": "Stooq",
    "twelvedata": "Twelve Data",
}

# Orden de intento cuando la fuente es "auto".
# Twelve Data va primero por ser la más fiable (si no hay API key, se salta sola).
_ORDEN_AUTO = ["twelvedata", "yahoo", "stooq"]

_PERIODO_DIAS = {"5d": 10, "1mo": 40, "1y": 365, "2y": 730, "3y": 1095, "5y": 1825}


def _secret(clave: str, defecto: str | None = None) -> str | None:
    """Lee una clave de st.secrets (si hay Streamlit) o de variables de entorno."""
    try:
        import streamlit as st  # import diferido: analysis no depende de Streamlit

        if hasattr(st, "secrets") and clave in st.secrets:
            valor = st.secrets.get(clave)
            if valor not in (None, ""):
                return str(valor)
    except Exception:
        pass
    return os.environ.get(clave, defecto)


def _periodo_a_dias(periodo: str) -> int:
    return _PERIODO_DIAS.get(periodo, 730)


# --- Fuente 1: Yahoo Finance (yfinance) ------------------------------------
def _descargar_yahoo(ticker: str, periodo: str) -> pd.DataFrame:
    try:
        data = yf.download(ticker, period=periodo, interval="1d",
                           auto_adjust=True, progress=False)
    except Exception:
        return pd.DataFrame()
    if data is None or data.empty:
        return pd.DataFrame()
    if isinstance(data.columns, pd.MultiIndex):
        data.columns = data.columns.get_level_values(0)
    return data[["Open", "High", "Low", "Close", "Volume"]].dropna(how="all")


# --- Fuente 2: Stooq (CSV, sin API key) ------------------------------------
def _descargar_stooq(ticker: str, desde: pd.Timestamp) -> pd.DataFrame:
    """Descarga el CSV diario de Stooq. Para acciones de EE.UU. se usa el sufijo .us."""
    simbolo = ticker.lower()
    if "." not in simbolo:
        simbolo += ".us"
    try:
        resp = requests.get(
            "https://stooq.com/q/d/l/", params={"s": simbolo, "i": "d"},
            headers={"User-Agent": "Mozilla/5.0"}, timeout=20,
        )
        texto = resp.text
    except Exception:
        return pd.DataFrame()

    # Si Stooq devuelve HTML (reto anti-bot) en vez de CSV, descartamos.
    if not texto.lstrip().startswith("Date"):
        return pd.DataFrame()

    try:
        df = pd.read_csv(io.StringIO(texto))
        df["Date"] = pd.to_datetime(df["Date"])
        df = df.set_index("Date").sort_index()
    except Exception:
        return pd.DataFrame()

    df = df[df.index >= desde]
    cols = [c for c in ["Open", "High", "Low", "Close", "Volume"] if c in df.columns]
    return df[cols].dropna(how="all")


# --- Fuente 3: Twelve Data (JSON, API key gratuita) ------------------------
def _descargar_twelvedata(ticker: str, dias: int) -> pd.DataFrame:
    """Descarga vía Twelve Data. Requiere TWELVEDATA_API_KEY en secrets/entorno."""
    key = _secret("TWELVEDATA_API_KEY")
    if not key:
        return pd.DataFrame()

    outputsize = min(5000, max(dias, 30))
    try:
        resp = requests.get(
            "https://api.twelvedata.com/time_series",
            params={"symbol": ticker, "interval": "1day",
                    "outputsize": outputsize, "apikey": key},
            timeout=20,
        )
        data = resp.json()
    except Exception:
        return pd.DataFrame()

    if not isinstance(data, dict) or data.get("status") == "error" or "values" not in data:
        return pd.DataFrame()

    try:
        df = pd.DataFrame(data["values"])
        df["datetime"] = pd.to_datetime(df["datetime"])
        df = df.set_index("datetime").sort_index()
        df = df.rename(columns={"open": "Open", "high": "High", "low": "Low",
                                "close": "Close", "volume": "Volume"})
        for c in ["Open", "High", "Low", "Close", "Volume"]:
            if c in df.columns:
                df[c] = pd.to_numeric(df[c], errors="coerce")
    except Exception:
        return pd.DataFrame()

    cols = [c for c in ["Open", "High", "Low", "Close", "Volume"] if c in df.columns]
    return df[cols].dropna(how="all")


def descargar_con_fuente(
    ticker: str, periodo: str = "2y", fuente: str = "auto"
) -> tuple[pd.DataFrame, str]:
    """
    Descarga el histórico probando fuentes hasta obtener datos.

    `fuente`: "auto" (prueba Yahoo -> Stooq -> Twelve Data) o una concreta
    ("yahoo", "stooq", "twelvedata").

    Devuelve (DataFrame, nombre_de_la_fuente_usada). Si ninguna responde,
    devuelve (DataFrame vacío, "ninguna").
    """
    dias = _periodo_a_dias(periodo)
    desde = pd.Timestamp.today().normalize() - pd.Timedelta(days=dias)
    orden = _ORDEN_AUTO if fuente == "auto" else [fuente]

    for f in orden:
        if f == "yahoo":
            df = _descargar_yahoo(ticker, periodo)
        elif f == "stooq":
            df = _descargar_stooq(ticker, desde)
        elif f == "twelvedata":
            df = _descargar_twelvedata(ticker, dias)
        else:
            df = pd.DataFrame()
        if not df.empty:
            return df, FUENTES.get(f, f)

    return pd.DataFrame(), "ninguna"


def descargar_historico(ticker: str, periodo: str = "2y",
                        fuente: str = "auto") -> pd.DataFrame:
    """Envoltorio compatible: devuelve solo el DataFrame (sin la fuente)."""
    df, _ = descargar_con_fuente(ticker, periodo, fuente)
    return df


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


def obtener_fundamentales(ticker: str) -> dict:
    """Métricas fundamentales clave (de Yahoo Finance) para el análisis experto."""
    try:
        info = yf.Ticker(ticker).info
    except Exception:
        return {}
    if not isinstance(info, dict):
        return {}
    campos = {
        "nombre": info.get("longName"),
        "sector": info.get("sector"),
        "industria": info.get("industry"),
        "precio": info.get("currentPrice") or info.get("regularMarketPrice"),
        "market_cap": info.get("marketCap"),
        "pe_trailing": info.get("trailingPE"),
        "pe_forward": info.get("forwardPE"),
        "peg": info.get("pegRatio"),
        "ev_ebitda": info.get("enterpriseToEbitda"),
        "margen_bruto": info.get("grossMargins"),
        "margen_operativo": info.get("operatingMargins"),
        "margen_neto": info.get("profitMargins"),
        "roe": info.get("returnOnEquity"),
        "crecimiento_ingresos": info.get("revenueGrowth"),
        "fcf": info.get("freeCashflow"),
        "deuda_total": info.get("totalDebt"),
        "deuda_capital": info.get("debtToEquity"),
        "dividendo_pct": info.get("dividendYield"),
        "beta": info.get("beta"),
        "objetivo_analistas": info.get("targetMeanPrice"),
        "recomendacion_analistas": info.get("recommendationKey"),
    }
    return {k: v for k, v in campos.items() if v is not None}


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
                f"{ticker}: precio ${precio_actual:,.2f} ≤ objetivo de compra "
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
                f"{ticker}: precio ${precio_actual:,.2f} ≥ objetivo de venta "
                f"${objetivo_venta:,.2f}. Considera VENDER."
            ),
        })

    return alertas


# ---------------------------------------------------------------------------
# 5. ANÁLISIS POR RANGO (máx/mín del período, zonas y puntajes 0-100)
# ---------------------------------------------------------------------------
def analizar_rango(df: pd.DataFrame, meses: int = 12) -> dict:
    """
    Analiza el precio actual frente al máximo/mínimo de los últimos `meses`,
    define zonas de compra/venta y calcula puntajes 0-100 de compra y de venta.

    El puntaje combina: posición en el rango (40%), RSI (25%), MACD (20%) y
    Bandas de Bollinger (15%).
    """
    if df.empty:
        return {}

    corte = df.index.max() - pd.Timedelta(days=int(round(meses * 30.44)))
    ventana = df[df.index >= corte]
    if len(ventana) < 5:
        ventana = df

    cierre = ventana["Close"]
    precio = float(df["Close"].iloc[-1])
    maximo, minimo = float(cierre.max()), float(cierre.min())
    rango = maximo - minimo
    pos = (precio - minimo) / rango * 100 if rango > 0 else 50.0
    dist_max = (maximo - precio) / precio * 100 if precio > 0 else 0.0
    dist_min = (precio - minimo) / precio * 100 if precio > 0 else 0.0
    zona_compra = (minimo, minimo + 0.25 * rango)
    zona_venta = (maximo - 0.25 * rango, maximo)

    ult = df.iloc[-1]
    rsi = ult.get("RSI", float("nan"))
    macd, sig = ult.get("MACD", float("nan")), ult.get("MACD_signal", float("nan"))
    bb_sup = ult.get("BB_sup", float("nan"))
    bb_med = ult.get("BB_med", float("nan"))
    bb_inf = ult.get("BB_inf", float("nan"))

    def clamp(x: float) -> float:
        return max(0.0, min(1.0, x))

    # --- Puntaje de COMPRA (señales alcistas, 0..1 cada una) ---
    s_rango_c = clamp((100 - pos) / 100)
    s_rsi_c = clamp((70 - rsi) / 40) if pd.notna(rsi) else 0.5
    s_macd_c = 1.0 if (pd.notna(macd) and pd.notna(sig) and macd > sig) else 0.0
    if pd.notna(bb_inf) and precio <= bb_inf:
        s_boll_c = 1.0
    elif pd.notna(bb_med) and precio < bb_med:
        s_boll_c = 0.5
    else:
        s_boll_c = 0.0
    puntaje_compra = round(100 * (0.40 * s_rango_c + 0.25 * s_rsi_c
                                  + 0.20 * s_macd_c + 0.15 * s_boll_c))

    # --- Puntaje de VENTA (señales bajistas) ---
    s_rango_v = clamp(pos / 100)
    s_rsi_v = clamp((rsi - 30) / 40) if pd.notna(rsi) else 0.5
    s_macd_v = 1.0 if (pd.notna(macd) and pd.notna(sig) and macd < sig) else 0.0
    if pd.notna(bb_sup) and precio >= bb_sup:
        s_boll_v = 1.0
    elif pd.notna(bb_med) and precio > bb_med:
        s_boll_v = 0.5
    else:
        s_boll_v = 0.0
    puntaje_venta = round(100 * (0.40 * s_rango_v + 0.25 * s_rsi_v
                                 + 0.20 * s_macd_v + 0.15 * s_boll_v))

    return {
        "meses": meses, "precio": precio, "max": maximo, "min": minimo,
        "posicion_pct": pos, "dist_max_pct": dist_max, "dist_min_pct": dist_min,
        "zona_compra": zona_compra, "zona_venta": zona_venta,
        "puntaje_compra": int(puntaje_compra), "puntaje_venta": int(puntaje_venta),
    }


def explicar_rango(r: dict) -> str:
    """Frase explicativa del análisis de rango (por qué comprar/vender)."""
    if not r:
        return ""
    partes = [
        f"En {r['meses']} meses oscila entre ${r['min']:,.2f} (mín) y "
        f"${r['max']:,.2f} (máx); ahora está en el {r['posicion_pct']:.0f}% del rango."
    ]
    if r["posicion_pct"] <= 25:
        partes.append(f"Cerca del mínimo → zona de COMPRA "
                      f"(${r['zona_compra'][0]:,.2f}–${r['zona_compra'][1]:,.2f}).")
    elif r["posicion_pct"] >= 75:
        partes.append(f"Cerca del máximo → zona de VENTA "
                      f"(${r['zona_venta'][0]:,.2f}–${r['zona_venta'][1]:,.2f}).")
    else:
        partes.append("En la zona media del rango.")
    return " ".join(partes)


def evaluar_alerta_rango(ticker: str, r: dict, umbral_pct: float = 5.0) -> list[dict]:
    """Alertas cuando el precio está cerca del máximo o mínimo del período."""
    if not r:
        return []
    alertas: list[dict] = []
    if r["dist_min_pct"] <= umbral_pct or r["posicion_pct"] <= 15:
        alertas.append({
            "ticker": ticker, "tipo": "COMPRA",
            "precio_actual": r["precio"], "objetivo": r["min"],
            "mensaje": (f"{ticker}: ${r['precio']:,.2f} cerca del MÍNIMO de "
                        f"{r['meses']}m (${r['min']:,.2f}). Zona interesante de COMPRA."),
        })
    if r["dist_max_pct"] <= umbral_pct or r["posicion_pct"] >= 85:
        alertas.append({
            "ticker": ticker, "tipo": "VENTA",
            "precio_actual": r["precio"], "objetivo": r["max"],
            "mensaje": (f"{ticker}: ${r['precio']:,.2f} cerca del MÁXIMO de "
                        f"{r['meses']}m (${r['max']:,.2f}). Zona interesante de VENTA."),
        })
    return alertas


# ---------------------------------------------------------------------------
# 6. NOTICIAS (Finnhub con API key; Yahoo Finance como respaldo sin key)
# ---------------------------------------------------------------------------
_PALABRAS_POS = {
    "beats", "surge", "soar", "record", "upgrade", "rally", "jump", "gain", "gains",
    "strong", "profit", "growth", "raises", "outperform", "bullish", "buy", "boost",
    "sube", "récord", "gana", "beneficio", "crece", "mejora", "supera", "alcista",
}
_PALABRAS_NEG = {
    "miss", "plunge", "drop", "fall", "cut", "cuts", "downgrade", "loss", "weak",
    "lawsuit", "probe", "warning", "slump", "bearish", "sell", "crash", "fraud",
    "cae", "pierde", "recorte", "demanda", "caída", "débil", "baja", "bajista",
}


def _sentimiento(texto: str) -> str:
    """Sentimiento heurístico por palabras clave (positivo/negativo/neutral)."""
    t = (texto or "").lower()
    pos = sum(1 for w in _PALABRAS_POS if w in t)
    neg = sum(1 for w in _PALABRAS_NEG if w in t)
    if pos > neg:
        return "positivo"
    if neg > pos:
        return "negativo"
    return "neutral"


def _fecha_ts(ts, unidad=None) -> "pd.Timestamp | None":
    """Convierte a Timestamp UTC de forma segura; None si no se puede."""
    try:
        f = pd.to_datetime(ts, unit=unidad, utc=True, errors="coerce") if unidad \
            else pd.to_datetime(ts, utc=True, errors="coerce")
        return f if pd.notna(f) else None
    except Exception:
        return None


def _noticias_finnhub(ticker: str, dias: int = 7, max_items: int = 8) -> list[dict]:
    key = _secret("FINNHUB_API_KEY")
    if not key:
        return []
    try:
        hoy = pd.Timestamp.now().normalize()
        desde = hoy - pd.Timedelta(days=dias)
        resp = requests.get(
            "https://finnhub.io/api/v1/company-news",
            params={"symbol": ticker, "from": desde.strftime("%Y-%m-%d"),
                    "to": hoy.strftime("%Y-%m-%d"), "token": key},
            timeout=15)
        data = resp.json()
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    out = []
    for it in data[:max_items]:
        try:
            if not isinstance(it, dict):
                continue
            titulo = str(it.get("headline") or "").strip()
            if not titulo:
                continue
            resumen = str(it.get("summary") or "")
            out.append({"ticker": ticker, "titulo": titulo,
                        "editor": str(it.get("source") or ""),
                        "enlace": str(it.get("url") or ""),
                        "fecha": _fecha_ts(it.get("datetime"), unidad="s"),
                        "resumen": resumen,
                        "sentimiento": _sentimiento(f"{titulo} {resumen}")})
        except Exception:
            continue
    return out


def _noticias_yfinance(ticker: str, max_items: int = 8) -> list[dict]:
    try:
        raw = yf.Ticker(ticker).news or []
    except Exception:
        return []
    if not isinstance(raw, list):
        return []
    out = []
    for it in raw[:max_items]:
        try:
            if not isinstance(it, dict):
                continue
            cont = it.get("content")
            c = cont if isinstance(cont, dict) else it
            titulo = str(c.get("title") or it.get("title") or "").strip()
            if not titulo:
                continue
            prov = c.get("provider")
            editor = prov.get("displayName", "") if isinstance(prov, dict) else ""
            editor = editor or it.get("publisher") or ""
            cu = c.get("canonicalUrl") or c.get("clickThroughUrl")
            enlace = cu.get("url", "") if isinstance(cu, dict) else ""
            enlace = enlace or it.get("link") or ""
            fecha = _fecha_ts(it.get("providerPublishTime"), unidad="s")
            if fecha is None:
                fecha = _fecha_ts(c.get("pubDate") or c.get("displayTime"))
            out.append({"ticker": ticker, "titulo": titulo, "editor": str(editor),
                        "enlace": str(enlace), "fecha": fecha, "resumen": "",
                        "sentimiento": _sentimiento(titulo)})
        except Exception:
            continue
    return out


def obtener_noticias(ticker: str, max_items: int = 8) -> list[dict]:
    """Noticias del ticker: Finnhub si hay API key, si no Yahoo Finance. Nunca lanza."""
    try:
        if _secret("FINNHUB_API_KEY"):
            finn = _noticias_finnhub(ticker, max_items=max_items)
            if finn:
                return finn
        return _noticias_yfinance(ticker, max_items=max_items)
    except Exception:
        return []


def evaluar_alerta_noticia(ticker: str, noticias: list[dict], horas: int = 24) -> list[dict]:
    """Alerta si hay noticias en las últimas `horas` (prioriza las no neutrales)."""
    if not noticias:
        return []
    ahora = pd.Timestamp.now(tz="UTC")
    recientes = [n for n in noticias if n.get("fecha") is not None and pd.notna(n["fecha"])
                 and (ahora - n["fecha"]).total_seconds() <= horas * 3600]
    if not recientes:
        return []
    fuertes = [n for n in recientes if n["sentimiento"] != "neutral"]
    muestra = (fuertes or recientes)[0]
    tipo = {"positivo": "COMPRA", "negativo": "VENTA"}.get(muestra["sentimiento"], "NOTICIA")
    return [{
        "ticker": ticker, "tipo": tipo,
        "precio_actual": float("nan"), "objetivo": float("nan"),
        "mensaje": (f"{ticker}: {len(recientes)} noticia(s) reciente(s) "
                    f"({muestra['sentimiento']}) — «{muestra['titulo'][:100]}»"),
    }]
