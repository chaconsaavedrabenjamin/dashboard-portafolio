"""
📊 Dashboard de Análisis de Portafolio de Acciones
==================================================

Analiza un portafolio con datos de Yahoo Finance y emite un veredicto
automatizado (COMPRAR / MANTENER / VENDER) por acción usando 4 criterios
técnicos (RSI, cruce SMA50/200, MACD y Bandas de Bollinger).

Además permite definir OBJETIVOS DE PRECIO de compra/venta por acción y
recibir ALERTAS visuales y por email cuando el precio los cruza.

La lógica de análisis y notificaciones vive en `analysis.py` y `notifications.py`
para poder reutilizarla desde el vigilante en segundo plano (`alert_checker.py`).
"""

from __future__ import annotations

import io
from datetime import datetime

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import ai_analyst
import analysis
import auth
import branding
import notifications
import storage

# ---------------------------------------------------------------------------
# 1. CONFIGURACIÓN GENERAL DE LA PÁGINA
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="Dashboard de Portafolio",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
        /* Contenedor principal más estrecho y aireado */
        .block-container { padding-top: 2.5rem; max-width: 1180px; }

        /* Tipografía sobria */
        h1 { font-weight: 600; letter-spacing: -0.02em; font-size: 1.7rem; }
        h2, h3 { font-weight: 600; letter-spacing: -0.01em; color: #f0ede8; }

        /* Tarjetas de métricas discretas */
        [data-testid="stMetric"] {
            background-color: #2b2a29;
            border: 1px solid #45413c;
            border-radius: 8px;
            padding: 14px 16px;
        }
        [data-testid="stMetricLabel"] p {
            font-size: 0.72rem; letter-spacing: 0.04em; text-transform: uppercase;
            color: #9c948b; font-weight: 500;
        }
        [data-testid="stMetricValue"] { font-size: 1.5rem; font-weight: 600; }

        /* Separadores y barra lateral */
        hr { border-color: #45413c; margin: 0.8rem 0; }
        [data-testid="stSidebar"] { border-right: 1px solid #45413c; }
        [data-testid="stSidebar"] h2 {
            font-size: 0.74rem; letter-spacing: 0.08em; text-transform: uppercase;
            color: #9c948b; font-weight: 600; margin-bottom: 0.2rem;
        }

        /* Botones planos y formales */
        .stButton button { border-radius: 6px; font-weight: 500; }
    </style>
    """,
    unsafe_allow_html=True,
)

# Colores de veredicto: rojo de marca para VENDER; verde/ámbar sobrios para el resto.
COLOR_VEREDICTO = {"COMPRAR": "#5f9e78", "MANTENER": "#c2a24a", "VENDER": "#d6472e"}

# Etiquetas del selector de fuente de datos (compartidas por las dos secciones).
_ETIQUETAS_FUENTE = {
    "auto": "Automática (Twelve Data → Yahoo → Stooq)",
    "twelvedata": "Solo Twelve Data (requiere API key)",
    "yahoo": "Solo Yahoo Finance",
    "stooq": "Solo Stooq (sin API key)",
}

# Universo por defecto para el escáner de oportunidades (acciones populares de EE.UU.).
UNIVERSO_SUGERIDO = ["AAPL", "MSFT", "GOOGL", "AMZN", "NVDA", "META", "TSLA",
                     "AMD", "NFLX", "JPM", "V", "KO", "DIS", "PYPL", "INTC"]


def estilo_veredicto(val: str) -> str:
    """Fondo de color para la celda de veredicto."""
    return (f"background-color: {COLOR_VEREDICTO.get(val, '#78909c')}; "
            "color: #0e1117; font-weight: 700;")


def estilo_gp(val: float) -> str:
    """Texto verde si hay ganancia, rojo (de marca) si hay pérdida."""
    if pd.isna(val):
        return ""
    return f"color: {'#5f9e78' if val >= 0 else '#d6472e'}; font-weight: 700;"


def esc(texto) -> str:
    """Escapa el '$' para que Streamlit no lo interprete como fórmula LaTeX."""
    return str(texto).replace("$", "\\$")


def _stream_sin_latex(gen):
    """Envuelve un generador de texto escapando '$' (evita el render LaTeX)."""
    for trozo in gen:
        yield trozo.replace("$", "\\$")


# ---------------------------------------------------------------------------
# 1b. PUERTA DE ACCESO (login): nada se renderiza sin autenticación
# ---------------------------------------------------------------------------
if not auth.requerir_login():
    st.stop()

# Usuario ya autenticado: logo de marca + sesión + botón de cerrar sesión.
branding.logo_sidebar()
auth.barra_usuario()


# ---------------------------------------------------------------------------
# 2. DESCARGA CACHEADA (envuelve las funciones puras de analysis.py)
# ---------------------------------------------------------------------------
@st.cache_data(ttl=60 * 60, show_spinner=False)
def descargar_historico(ticker: str, periodo: str, fuente: str) -> tuple[pd.DataFrame, str]:
    return analysis.descargar_con_fuente(ticker, periodo, fuente)


@st.cache_data(ttl=60 * 60, show_spinner=False)
def obtener_info_fundamental(ticker: str) -> dict:
    return analysis.obtener_info_fundamental(ticker)


@st.cache_data(ttl=30 * 60, show_spinner=False)
def obtener_noticias(ticker: str) -> list[dict]:
    return analysis.obtener_noticias(ticker)


@st.cache_data(ttl=60 * 60, show_spinner=False)
def obtener_fundamentales(ticker: str) -> dict:
    return analysis.obtener_fundamentales(ticker)


def _datos_para_analista(ticker: str, periodo: str, fuente: str, meses: int) -> str:
    """Reúne fundamentales + técnico + noticias en un texto para el analista IA."""
    lineas: list[str] = []

    fund = obtener_fundamentales(ticker)
    etiquetas = {
        "nombre": "Nombre", "sector": "Sector", "industria": "Industria",
        "precio": "Precio actual ($)", "market_cap": "Capitalización",
        "pe_trailing": "P/E (trailing)", "pe_forward": "P/E (forward)", "peg": "PEG",
        "ev_ebitda": "EV/EBITDA", "margen_bruto": "Margen bruto", "margen_operativo": "Margen operativo",
        "margen_neto": "Margen neto", "roe": "ROE", "crecimiento_ingresos": "Crecimiento de ingresos",
        "fcf": "Free Cash Flow", "deuda_total": "Deuda total", "deuda_capital": "Deuda/Capital",
        "dividendo_pct": "Dividend yield", "beta": "Beta",
        "objetivo_analistas": "Precio objetivo medio (consenso analistas)",
        "recomendacion_analistas": "Consenso analistas",
    }
    if fund:
        lineas.append("FUNDAMENTALES (Yahoo Finance):")
        for k, v in fund.items():
            lineas.append(f"- {etiquetas.get(k, k)}: {v}")
    else:
        lineas.append("FUNDAMENTALES: no disponibles ahora mismo (usa tu conocimiento del sector).")

    df, _ = descargar_historico(ticker, periodo, fuente)
    if df is not None and not df.empty:
        ind = analysis.enriquecer_con_indicadores(df)
        an = analysis.analizar_accion(ind)
        r = analysis.analizar_rango(ind, meses)
        lineas.append("")
        lineas.append("TÉCNICO:")
        lineas.append(f"- Precio ${an['precio']:.2f} · RSI(14) {an['rsi']:.0f} · Veredicto técnico: {an['veredicto']}")
        if r:
            lineas.append(f"- Rango {meses}m: mín ${r['min']:.2f} / máx ${r['max']:.2f} "
                          f"(posición {r['posicion_pct']:.0f}% del rango)")
            lineas.append(f"- Puntaje compra {r['puntaje_compra']}/100 · venta {r['puntaje_venta']}/100")

    ns = obtener_noticias(ticker)
    if ns:
        lineas.append("")
        lineas.append("NOTICIAS RECIENTES (con sentimiento estimado):")
        for n in ns[:6]:
            lineas.append(f"- [{n.get('sentimiento','')}] {n.get('titulo','')} ({n.get('editor','')})")

    return "\n".join(lineas)


def _tabla_metricas(ticker: str, periodo: str, fuente: str, meses: int) -> pd.DataFrame:
    """Ficha ordenada (métrica/valor) de fundamentales + técnico para mostrar en tabla."""
    def money(x):
        try:
            x = float(x)
            for u, d in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
                if abs(x) >= u:
                    return f"${x / u:,.2f}{d}"
            return f"${x:,.0f}"
        except Exception:
            return "—"

    def pct(x):
        try:
            return f"{float(x) * 100:.1f}%"
        except Exception:
            return "—"

    def num(x):
        try:
            return f"{float(x):.2f}"
        except Exception:
            return "—"

    fund = obtener_fundamentales(ticker)
    filas: list[dict] = []
    def add(m, v):
        if v not in (None, "", "—"):
            filas.append({"Métrica": m, "Valor": v})

    add("Empresa", fund.get("nombre"))
    add("Sector", fund.get("sector"))
    add("Industria", fund.get("industria"))
    if fund.get("precio") is not None:
        add("Precio", f"${float(fund['precio']):,.2f}")
    add("Capitalización", money(fund.get("market_cap")) if fund.get("market_cap") else None)
    add("P/E (trailing)", num(fund["pe_trailing"]) if fund.get("pe_trailing") else None)
    add("P/E (forward)", num(fund["pe_forward"]) if fund.get("pe_forward") else None)
    add("EV/EBITDA", num(fund["ev_ebitda"]) if fund.get("ev_ebitda") else None)
    add("Margen operativo", pct(fund["margen_operativo"]) if fund.get("margen_operativo") is not None else None)
    add("Margen neto", pct(fund["margen_neto"]) if fund.get("margen_neto") is not None else None)
    add("ROE", pct(fund["roe"]) if fund.get("roe") is not None else None)
    add("Crecimiento de ingresos", pct(fund["crecimiento_ingresos"]) if fund.get("crecimiento_ingresos") is not None else None)
    add("Free Cash Flow", money(fund["fcf"]) if fund.get("fcf") else None)
    add("Deuda/Capital", num(fund["deuda_capital"]) if fund.get("deuda_capital") is not None else None)
    add("Dividend yield", pct(fund["dividendo_pct"]) if fund.get("dividendo_pct") is not None else None)
    add("Beta", num(fund["beta"]) if fund.get("beta") is not None else None)
    if fund.get("objetivo_analistas"):
        add("PT consenso analistas", f"${float(fund['objetivo_analistas']):,.2f}")
    add("Consenso analistas", str(fund["recomendacion_analistas"]).upper() if fund.get("recomendacion_analistas") else None)

    df, _ = descargar_historico(ticker, periodo, fuente)
    if df is not None and not df.empty:
        ind = analysis.enriquecer_con_indicadores(df)
        an = analysis.analizar_accion(ind)
        r = analysis.analizar_rango(ind, meses)
        add("Veredicto técnico", an["veredicto"])
        add("RSI (14)", f"{an['rsi']:.0f}")
        if r:
            add(f"Rango {meses} meses", f"${r['min']:,.2f} – ${r['max']:,.2f}")
            add("Puntaje compra / venta", f"{r['puntaje_compra']}/100 · {r['puntaje_venta']}/100")

    return pd.DataFrame(filas)


def mostrar_noticias(noticias: list[dict], maximo: int = 12) -> None:
    """Lista las noticias ordenadas por fecha, con sentimiento estimado y enlace."""
    if not noticias:
        st.caption("No hay noticias disponibles ahora mismo. Para un feed más fiable, "
                   "añade FINNHUB_API_KEY en los secrets (gratis en finnhub.io).")
        return
    def _tiene_fecha(n):
        return n.get("fecha") is not None and pd.notna(n["fecha"])

    con_fecha = [n for n in noticias if _tiene_fecha(n)]
    con_fecha.sort(key=lambda n: n["fecha"], reverse=True)
    orden = con_fecha + [n for n in noticias if not _tiene_fecha(n)]
    etiqueta = {"positivo": "Positivo", "negativo": "Negativo", "neutral": "Neutral"}
    for n in orden[:maximo]:
        try:
            fecha_txt = (n["fecha"].tz_convert(None).strftime("%d %b %Y, %H:%M")
                         if _tiene_fecha(n) else "")
        except Exception:
            fecha_txt = ""
        tk, tit = n.get("ticker", ""), n.get("titulo", "")
        if n.get("enlace"):
            st.markdown(f"**{tk}** · [{tit}]({n['enlace']})")
        else:
            st.markdown(f"**{tk}** · {tit}")
        st.caption(f"Sentimiento estimado: {etiqueta.get(n.get('sentimiento'), 'Neutral')} · "
                   f"{n.get('editor', '')} · {fecha_txt}")


# ---------------------------------------------------------------------------
# 3. GRÁFICOS INTERACTIVOS (Plotly)
# ---------------------------------------------------------------------------
def construir_grafico(df: pd.DataFrame, ticker: str,
                      objetivo_compra: float | None = None,
                      objetivo_venta: float | None = None,
                      zona_compra: tuple | None = None,
                      zona_venta: tuple | None = None) -> go.Figure:
    """Velas + SMA + Bollinger, MACD y RSI, con objetivos y zonas opcionales."""
    fig = make_subplots(
        rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.04,
        row_heights=[0.6, 0.2, 0.2],
        subplot_titles=(f"{ticker} — Precio, SMA y Bollinger", "MACD", "RSI (14)"),
    )

    # Fila 1: velas + medias + bandas
    fig.add_trace(go.Candlestick(
        x=df.index, open=df["Open"], high=df["High"], low=df["Low"], close=df["Close"],
        name="Precio", increasing_line_color="#5f9e78", decreasing_line_color="#d6472e",
    ), row=1, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df["SMA50"], name="SMA 50",
                             line=dict(color="#f6c744", width=1.2)), row=1, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df["SMA200"], name="SMA 200",
                             line=dict(color="#42a5f5", width=1.2)), row=1, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df["BB_sup"], name="Bollinger sup.",
                             line=dict(color="#7e57c2", width=0.8, dash="dot")), row=1, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df["BB_inf"], name="Bollinger inf.",
                             line=dict(color="#7e57c2", width=0.8, dash="dot"),
                             fill="tonexty", fillcolor="rgba(126,87,194,0.08)"), row=1, col=1)

    # Zonas de compra (verde) y venta (rojo) sombreadas en el panel de precio
    if zona_compra:
        fig.add_hrect(y0=zona_compra[0], y1=zona_compra[1], fillcolor="#5f9e78",
                      opacity=0.10, line_width=0, row=1, col=1)
    if zona_venta:
        fig.add_hrect(y0=zona_venta[0], y1=zona_venta[1], fillcolor="#d6472e",
                      opacity=0.10, line_width=0, row=1, col=1)

    # Líneas horizontales de objetivos de precio (si están definidas)
    if objetivo_compra and objetivo_compra > 0:
        fig.add_hline(y=objetivo_compra, line=dict(color="#26a69a", width=1.2, dash="dash"),
                      annotation_text=f"Obj. compra ${objetivo_compra:,.2f}",
                      annotation_position="bottom right", row=1, col=1)
    if objetivo_venta and objetivo_venta > 0:
        fig.add_hline(y=objetivo_venta, line=dict(color="#ef5350", width=1.2, dash="dash"),
                      annotation_text=f"Obj. venta ${objetivo_venta:,.2f}",
                      annotation_position="top right", row=1, col=1)

    # Fila 2: MACD
    colores_hist = np.where(df["MACD_hist"] >= 0, "#5f9e78", "#d6472e")
    fig.add_trace(go.Bar(x=df.index, y=df["MACD_hist"], name="Histograma",
                         marker_color=colores_hist), row=2, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df["MACD"], name="MACD",
                             line=dict(color="#42a5f5", width=1.2)), row=2, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df["MACD_signal"], name="Señal",
                             line=dict(color="#f6c744", width=1.2)), row=2, col=1)

    # Fila 3: RSI con zonas 30/70
    fig.add_trace(go.Scatter(x=df.index, y=df["RSI"], name="RSI",
                             line=dict(color="#26c6da", width=1.4)), row=3, col=1)
    fig.add_hline(y=70, line=dict(color="#d6472e", width=0.8, dash="dash"), row=3, col=1)
    fig.add_hline(y=30, line=dict(color="#5f9e78", width=0.8, dash="dash"), row=3, col=1)

    fig.update_layout(
        template="plotly_dark", height=760, margin=dict(l=10, r=10, t=50, b=10),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        xaxis_rangeslider_visible=False, hovermode="x unified",
    )
    fig.update_yaxes(range=[0, 100], row=3, col=1)
    return fig


def grafico_distribucion(tabla: pd.DataFrame) -> go.Figure | None:
    """Donut con el peso (por valor) de cada acción. None si no hay posiciones."""
    d = tabla.dropna(subset=["Valor Actual"])
    d = d[d["Valor Actual"] > 0]
    if d.empty:
        return None
    fig = go.Figure(go.Pie(
        labels=d["Ticker"], values=d["Valor Actual"], hole=0.55,
        textinfo="label+percent", textposition="outside",
        marker=dict(line=dict(color="#0e1117", width=2)),
    ))
    fig.update_layout(
        template="plotly_dark", height=400, margin=dict(l=10, r=10, t=20, b=10),
        showlegend=True, legend=dict(orientation="v"),
    )
    return fig


def periodo_descarga(meses: int) -> str:
    """Período a descargar para cubrir `meses` de análisis + margen para SMA200."""
    dias = meses * 31 + 320
    if dias <= 730:
        return "2y"
    if dias <= 1095:
        return "3y"
    return "5y"


def selector_horizonte(prefijo: str) -> int:
    """Control de horizonte (6m / 12m / personalizado). Devuelve meses."""
    opciones = {"6 meses": 6, "12 meses": 12, "Personalizado": None}
    sel = st.sidebar.radio("Horizonte de análisis", list(opciones), index=1,
                           key=f"{prefijo}_horizonte",
                           help="Compara el precio frente a máx/mín de este período.")
    if sel == "Personalizado":
        return st.sidebar.slider("Meses a analizar", 3, 60, 12, key=f"{prefijo}_meses")
    return opciones[sel]


# ---------------------------------------------------------------------------
# 3b. ANÁLISIS DE UNA LISTA DE TICKERS (reutilizado por ambas secciones)
# ---------------------------------------------------------------------------
def analizar_lista(df: pd.DataFrame, periodo: str, fuente: str, meses: int = 12,
                   con_progreso: bool = True):
    """
    Descarga y analiza una lista de posiciones. Espera columnas:
    Ticker, Cantidad, PrecioMedio, ObjetivoCompra, ObjetivoVenta.
    `meses` fija el horizonte del análisis de rango (máx/mín, zonas, puntajes).
    Devuelve (tabla, historicos, alertas, fuentes).
    """
    resultados, historicos, alertas, fuentes = [], {}, [], set()
    total = len(df)
    barra = (st.progress(0.0, text="Descargando datos de mercado…")
             if con_progreso and total else None)

    for i, fila in enumerate(df.itertuples(index=False), start=1):
        ticker = fila.Ticker
        df_hist, fuente_usada = descargar_historico(ticker, periodo, fuente)
        if not df_hist.empty:
            fuentes.add(fuente_usada)
        if barra:
            barra.progress(i / total, text=f"Analizando {ticker}…")

        if df_hist.empty or len(df_hist) < 30:
            resultados.append({
                "Ticker": ticker, "Veredicto": "SIN DATOS", "Score": np.nan,
                "Compra/100": np.nan, "Venta/100": np.nan,
                "Precio Actual": np.nan, "RSI": np.nan,
                "Máx período": np.nan, "Mín período": np.nan, "Pos. rango %": np.nan,
                "Cantidad": fila.Cantidad, "Precio Medio": fila.PrecioMedio,
                "Valor Actual": np.nan, "G/P $": np.nan, "P&L %": np.nan,
                "Obj. Compra": fila.ObjetivoCompra, "Obj. Venta": fila.ObjetivoVenta,
                "Justificación": "No se pudieron obtener datos suficientes de este ticker.",
            })
            continue

        df_ind = analysis.enriquecer_con_indicadores(df_hist)
        historicos[ticker] = df_ind
        an = analysis.analizar_accion(df_ind)
        rango = analysis.analizar_rango(df_ind, meses)

        precio_actual = an["precio"]
        tiene_pos = fila.PrecioMedio > 0 and fila.Cantidad > 0
        valor_actual = precio_actual * fila.Cantidad
        pnl_abs = (precio_actual - fila.PrecioMedio) * fila.Cantidad if tiene_pos else np.nan
        pnl_pct = ((precio_actual - fila.PrecioMedio) / fila.PrecioMedio * 100
                   if tiene_pos else np.nan)

        # Alertas por objetivo de precio + alertas por cercanía a máx/mín del período
        alertas.extend(analysis.evaluar_alerta(
            ticker, precio_actual, fila.ObjetivoCompra, fila.ObjetivoVenta))
        alertas.extend(analysis.evaluar_alerta_rango(ticker, rango))

        justificacion = (an["justificacion"] + " " + analysis.explicar_rango(rango)).strip()

        resultados.append({
            "Ticker": ticker, "Veredicto": an["veredicto"], "Score": an["puntuacion"],
            "Compra/100": rango.get("puntaje_compra", np.nan),
            "Venta/100": rango.get("puntaje_venta", np.nan),
            "Precio Actual": precio_actual, "RSI": an["rsi"],
            "Máx período": rango.get("max", np.nan), "Mín período": rango.get("min", np.nan),
            "Pos. rango %": rango.get("posicion_pct", np.nan),
            "Cantidad": fila.Cantidad, "Precio Medio": fila.PrecioMedio,
            "Valor Actual": valor_actual, "G/P $": pnl_abs, "P&L %": pnl_pct,
            "Obj. Compra": fila.ObjetivoCompra, "Obj. Venta": fila.ObjetivoVenta,
            "Justificación": justificacion,
        })

    if barra:
        barra.empty()
    return pd.DataFrame(resultados), historicos, alertas, fuentes


# ---------------------------------------------------------------------------
# 3c. PÁGINA "PROYECCIONES": descubrir oportunidades + seguimiento (watchlist)
# ---------------------------------------------------------------------------
def pagina_proyecciones() -> None:
    st.title("Proyecciones")
    st.caption("Descubre acciones interesantes para comprar y monitorea las que te "
               "interesan, con los mismos criterios técnicos del análisis.")

    st.sidebar.header("Análisis")
    meses = selector_horizonte("proy")
    periodo = periodo_descarga(meses)
    fuente = st.sidebar.selectbox(
        "Fuente de datos", options=list(_ETIQUETAS_FUENTE.keys()),
        format_func=lambda k: _ETIQUETAS_FUENTE[k], index=0, key="proy_fuente")

    tab_desc, tab_seg, tab_exp = st.tabs(
        ["Descubrir oportunidades", "Mi seguimiento", "Análisis experto (IA)"])

    # ---------------- Descubrir oportunidades ----------------
    with tab_desc:
        st.markdown("Analizo una lista de acciones y te muestro las que **hoy** salen "
                    "recomendadas para **comprar** (ordenadas por fuerza de la señal).")
        texto = st.text_area(
            "Acciones a escanear (separadas por comas):",
            value=", ".join(UNIVERSO_SUGERIDO), key="proy_universo",
            help="Edita la lista con las acciones que quieras vigilar.")
        tickers = [t.strip().upper() for t in texto.split(",") if t.strip()]

        if st.button("Escanear ahora", key="btn_escanear", type="primary"):
            if not tickers:
                st.info("Escribe al menos una acción para escanear.")
            else:
                df = pd.DataFrame({"Ticker": tickers, "Cantidad": 0.0, "PrecioMedio": 0.0,
                                   "ObjetivoCompra": 0.0, "ObjetivoVenta": 0.0})
                tabla, _, _, fuentes = analizar_lista(df, periodo, fuente, meses)
                if fuentes:
                    st.caption(f"Fuente: {', '.join(sorted(fuentes))} · "
                               f"horizonte {meses} meses")
                validos = tabla[tabla["Veredicto"] != "SIN DATOS"]

                col_a, col_b = st.columns(2)
                with col_a:
                    st.markdown("#### Mejores para comprar")
                    top_c = validos.sort_values("Compra/100", ascending=False).head(10)
                    st.dataframe(
                        top_c[["Ticker", "Compra/100", "Precio Actual", "Veredicto"]].style
                        .map(estilo_veredicto, subset=["Veredicto"])
                        .format({"Compra/100": "{:.0f}", "Precio Actual": "${:,.2f}"}, na_rep="—"),
                        use_container_width=True, hide_index=True)
                with col_b:
                    st.markdown("#### Mejores para vender")
                    top_v = validos.sort_values("Venta/100", ascending=False).head(10)
                    st.dataframe(
                        top_v[["Ticker", "Venta/100", "Precio Actual", "Veredicto"]].style
                        .map(estilo_veredicto, subset=["Veredicto"])
                        .format({"Venta/100": "{:.0f}", "Precio Actual": "${:,.2f}"}, na_rep="—"),
                        use_container_width=True, hide_index=True)

                with st.expander("Ver análisis completo de todas"):
                    cols = ["Ticker", "Compra/100", "Venta/100", "Precio Actual",
                            "Máx período", "Mín período", "Justificación"]
                    st.dataframe(
                        validos[cols].style.format({
                            "Compra/100": "{:.0f}", "Venta/100": "{:.0f}",
                            "Precio Actual": "${:,.2f}", "Máx período": "${:,.2f}",
                            "Mín período": "${:,.2f}"}, na_rep="—"),
                        use_container_width=True, hide_index=True)
                st.caption("Puntajes 0-100: posición en el rango (40%) + RSI (25%) + "
                           "MACD (20%) + Bollinger (15%).")

    # ---------------- Mi seguimiento (watchlist) ----------------
    with tab_seg:
        st.markdown("Añade acciones que te interesan y las monitoreo **hasta que sea "
                    "recomendable comprarlas** (veredicto COMPRAR, o precio ≤ tu objetivo).")
        usuario = st.session_state.get("usuario", "")
        cols_seg = ["Ticker", "ObjetivoCompra"]

        if "seguimiento_df" not in st.session_state:
            st.session_state["seguimiento_df"] = pd.DataFrame([
                {"Ticker": "NVDA", "ObjetivoCompra": 0.0},
                {"Ticker": "AMZN", "ObjetivoCompra": 0.0},
            ])
        editado = st.data_editor(
            st.session_state["seguimiento_df"], num_rows="dynamic",
            key="seguimiento_editor",
            hide_index=True, use_container_width=True,
            column_config={
                "Ticker": st.column_config.TextColumn("Ticker", help="Ej: NVDA, AMZN"),
                "ObjetivoCompra": st.column_config.NumberColumn(
                    "Precio objetivo de compra ($)", min_value=0.0, format="$%.2f",
                    help="Opcional: precio al que te gustaría comprar."),
            })

        if storage.configurado():
            sc1, sc2 = st.columns(2)
            if sc1.button("Guardar seguimiento", key="guardar_seg",
                          use_container_width=True):
                dfg = editado.copy()
                dfg["Ticker"] = dfg["Ticker"].astype(str).str.strip().str.upper()
                dfg["ObjetivoCompra"] = pd.to_numeric(dfg["ObjetivoCompra"], errors="coerce").fillna(0.0)
                dfg = dfg[~dfg["Ticker"].isin(["", "NAN", "NONE"])]
                with st.spinner("Guardando en Google Sheets…"):
                    ok, msg = storage.guardar(usuario, "seguimiento", cols_seg, dfg)
                (st.success if ok else st.error)(msg)
            if sc2.button("Cargar seguimiento", key="cargar_seg",
                          use_container_width=True):
                with st.spinner("Cargando desde Google Sheets…"):
                    df_nube, _ = storage.cargar(usuario, "seguimiento", cols_seg)
                if not df_nube.empty:
                    st.session_state["seguimiento_df"] = df_nube
                    st.session_state.pop("seguimiento_editor", None)  # fuerza recarga
                    st.rerun()
                else:
                    st.info("Aún no tienes seguimiento guardado para tu usuario.")
        edf = editado.copy()
        edf["Ticker"] = edf["Ticker"].astype(str).str.strip().str.upper()
        edf["ObjetivoCompra"] = pd.to_numeric(edf["ObjetivoCompra"], errors="coerce").fillna(0.0)
        edf = edf[~edf["Ticker"].isin(["", "NAN", "NONE"])]

        if edf.empty:
            st.info("Añade al menos una acción para seguir.")
        else:
            df = pd.DataFrame({
                "Ticker": edf["Ticker"].values, "Cantidad": 0.0, "PrecioMedio": 0.0,
                "ObjetivoCompra": edf["ObjetivoCompra"].values, "ObjetivoVenta": 0.0,
            })
            tabla, _, _, fuentes = analizar_lista(df, periodo, fuente, meses)
            if fuentes:
                st.caption(f"Fuente: {', '.join(sorted(fuentes))} · "
                           f"horizonte {meses} meses")

            def estado_compra(row: pd.Series) -> str:
                if row["Veredicto"] == "SIN DATOS":
                    return "—"
                if row["Veredicto"] == "COMPRAR" or (pd.notna(row["Compra/100"])
                                                     and row["Compra/100"] >= 70):
                    return "Comprar"
                if (row["Obj. Compra"] > 0 and pd.notna(row["Precio Actual"])
                        and row["Precio Actual"] <= row["Obj. Compra"]):
                    return "En tu objetivo"
                return "Esperar"

            tabla["¿Comprar?"] = tabla.apply(estado_compra, axis=1)
            cols = ["Ticker", "¿Comprar?", "Compra/100", "Venta/100", "Precio Actual",
                    "Obj. Compra", "Justificación"]
            st.dataframe(
                tabla[cols].style
                .format({"Compra/100": "{:.0f}", "Venta/100": "{:.0f}",
                         "Precio Actual": "${:,.2f}", "Obj. Compra": "${:,.2f}"}, na_rep="—"),
                use_container_width=True, hide_index=True)

            listos = tabla[tabla["¿Comprar?"].isin(["Comprar", "En tu objetivo"])]
            if not listos.empty:
                st.success(f"{len(listos)} acción(es) en zona de compra: "
                           f"{', '.join(listos['Ticker'])}.")
                for _, r in listos.iterrows():
                    st.info(esc(f"**{r['Ticker']}** — {r['Justificación']}"))
            else:
                st.caption("Ninguna está aún en zona de compra. Sigue monitoreando.")

    # ---------------- Análisis experto (IA) ----------------
    with tab_exp:
        st.markdown("Informe de un **analista senior de renta variable** (IA) sobre una "
                    "acción de EE. UU., apoyado en fundamentales, técnico y noticias.")
        if not ai_analyst.configurado():
            st.info("Para activar el análisis experto, añade `ANTHROPIC_API_KEY` en los "
                    "secrets (se obtiene en platform.claude.com). Tiene un pequeño coste por uso.")
        else:
            ec1, ec2 = st.columns([2, 1])
            tk = ec1.text_input("Ticker a analizar:", value="AAPL",
                                key="exp_ticker").strip().upper()
            modelo = ec2.selectbox(
                "Modelo:", ["claude-opus-4-8", "claude-sonnet-5"],
                format_func=lambda m: {"claude-opus-4-8": "Opus 4.8 (máxima calidad)",
                                       "claude-sonnet-5": "Sonnet 5 (más económico)"}[m],
                key="exp_modelo")
            if st.button("Generar análisis", type="primary", key="btn_exp") and tk:
                with st.spinner(f"Reuniendo datos de {tk}…"):
                    tabla_m = _tabla_metricas(tk, periodo, fuente, meses)
                    datos = _datos_para_analista(tk, periodo, fuente, meses)
                st.divider()
                st.markdown(f"#### {tk} · Ficha de datos clave")
                if not tabla_m.empty:
                    st.dataframe(tabla_m, hide_index=True, use_container_width=True)
                else:
                    st.caption("Sin fundamentales disponibles ahora mismo; el informe se "
                               "basará en el conocimiento del modelo y el técnico.")
                st.markdown("#### Informe del analista")
                try:
                    st.write_stream(_stream_sin_latex(ai_analyst.analizar_stream(tk, datos, modelo)))
                except Exception as exc:
                    st.error(f"No se pudo generar el análisis: {exc}")
            st.caption("El informe lo genera un modelo de IA a partir de datos públicos; "
                       "no es asesoramiento financiero.")


# ---------------------------------------------------------------------------
# 4. ROUTER DE SECCIONES + SIDEBAR
# ---------------------------------------------------------------------------
st.sidebar.header("Navegación")
seccion = st.sidebar.radio("Sección", ["Mi portafolio", "Proyecciones"],
                           label_visibility="collapsed")
st.sidebar.divider()

# La sección de Proyecciones se dibuja aparte y detiene aquí la ejecución.
if seccion == "Proyecciones":
    pagina_proyecciones()
    st.stop()

st.sidebar.header("Cartera")
modo = st.sidebar.radio(
    "Origen de los datos",
    ["Mi cartera (ingreso manual)", "Subir archivo CSV", "Solo tickers (sin posición)"],
    help="'Mi cartera' te permite escribir tus acciones, cantidad y precio de compra.",
)
st.sidebar.divider()

st.sidebar.header("Análisis")
meses = selector_horizonte("port")
periodo = periodo_descarga(meses)
fuente_datos = st.sidebar.selectbox(
    "Fuente de datos", options=list(_ETIQUETAS_FUENTE.keys()),
    format_func=lambda k: _ETIQUETAS_FUENTE[k], index=0,
    help="En 'Automática' se prueba una fuente tras otra hasta obtener datos.",
)
if fuente_datos in ("auto", "twelvedata") and not analysis._secret("TWELVEDATA_API_KEY"):
    st.sidebar.caption(
        "Para habilitar Twelve Data como respaldo, añade TWELVEDATA_API_KEY "
        "en los secrets (API key gratuita en twelvedata.com)."
    )
st.sidebar.divider()

st.sidebar.header("Capital")
efectivo_inicial = st.sidebar.number_input(
    "Efectivo inicial ($)", min_value=0.0, step=100.0,
    value=float(st.session_state.get("efectivo", 0.0)), key="efectivo",
    help="Dinero de partida. Tus compras lo restan y tus ventas lo suman "
         "según el registro de operaciones.")

# Columnas estándar del portafolio (las de objetivo son opcionales en el CSV).
COLS = ["Ticker", "Cantidad", "PrecioMedio", "ObjetivoCompra", "ObjetivoVenta"]


def _mapear_columna(nombre: str) -> str | None:
    c = nombre.strip().lower()
    if "ticker" in c or "símbolo" in c or "simbolo" in c:
        return "Ticker"
    if "cantidad" in c or "acciones" in c or "shares" in c:
        return "Cantidad"
    if "objetivo" in c and ("compra" in c or "buy" in c):
        return "ObjetivoCompra"
    if "objetivo" in c and ("venta" in c or "sell" in c):
        return "ObjetivoVenta"
    if "precio" in c or "medio" in c or "compra" in c or "cost" in c:
        return "PrecioMedio"
    return None


def _normalizar(df: pd.DataFrame) -> pd.DataFrame:
    """Deja el DataFrame con las columnas de COLS, tipos correctos y sin filas vacías."""
    for col in COLS:
        if col not in df.columns:
            df[col] = 0.0
    df = df[COLS].copy()
    df["Ticker"] = df["Ticker"].astype(str).str.strip().str.upper()
    for col in ["Cantidad", "PrecioMedio", "ObjetivoCompra", "ObjetivoVenta"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)
    df = df[~df["Ticker"].isin(["", "NAN", "NONE"])]
    return df.reset_index(drop=True)


def _leer_csv() -> pd.DataFrame:
    """Lee el portafolio desde un CSV subido en la barra lateral."""
    archivo = st.sidebar.file_uploader(
        "CSV (Ticker, Cantidad, Precio Medio, [Objetivo Compra], [Objetivo Venta])",
        type=["csv"],
    )
    if archivo is None:
        st.sidebar.info("Sube un CSV para continuar.")
        return pd.DataFrame(columns=COLS)

    df = pd.read_csv(archivo)
    df = df.rename(columns={c: _mapear_columna(c) for c in df.columns
                            if _mapear_columna(c)})
    if "Ticker" not in df.columns:
        st.sidebar.error("El CSV debe tener al menos una columna de Ticker.")
        return pd.DataFrame(columns=COLS)
    return _normalizar(df)


def _leer_tickers() -> pd.DataFrame:
    """Lee solo una lista de tickers (sin posición) desde la barra lateral."""
    texto = st.sidebar.text_area(
        "Tickers separados por comas:", value="ZM, MSFT, TSLA",
        help="Ejemplo: AAPL, GOOG, AMZN",
    )
    tickers = [t.strip().upper() for t in texto.split(",") if t.strip()]
    return pd.DataFrame({"Ticker": tickers, "Cantidad": 0.0, "PrecioMedio": 0.0,
                         "ObjetivoCompra": 0.0, "ObjetivoVenta": 0.0})


def _editor_mi_cartera() -> pd.DataFrame:
    """Tabla editable en el cuerpo principal para ingresar la cartera a mano."""
    st.subheader("Mi cartera")
    st.caption(
        "Escribe cada acción que compraste: su **ticker**, **cuántas** tienes y a "
        "**qué precio** las compraste. Los objetivos de compra/venta son opcionales. "
        "Usa la última fila para añadir; selecciona una fila y pulsa Supr para borrar."
    )
    usuario = st.session_state.get("usuario", "")
    cols_nube = ["Ticker", "Cantidad", "PrecioMedio", "ObjetivoCompra", "ObjetivoVenta"]

    # Arrancamos con el ejemplo (o lo que haya en la sesión). La carga desde la
    # nube es por botón, para no bloquear el arranque con la llamada a Google.
    if "cartera_df" not in st.session_state:
        st.session_state["cartera_df"] = pd.DataFrame([
            {"Ticker": "AAPL", "Cantidad": 10.0, "PrecioMedio": 180.0,
             "ObjetivoCompra": 0.0, "ObjetivoVenta": 0.0},
        ])

    # Usamos una `key` estable y NO reescribimos la tabla en cada recarga: así el
    # editor gestiona sus propias ediciones y no se "borra" el primer intento.
    editado = st.data_editor(
        st.session_state["cartera_df"], num_rows="dynamic",
        key="cartera_editor",
        hide_index=True, use_container_width=True,
        column_config={
            "Ticker": st.column_config.TextColumn("Ticker", help="Ej: AAPL, MSFT, TSLA"),
            "Cantidad": st.column_config.NumberColumn(
                "Nº de acciones", min_value=0.0, format="%.4f"),
            "PrecioMedio": st.column_config.NumberColumn(
                "Precio de compra ($)", min_value=0.0, format="$%.2f",
                help="Precio medio al que compraste cada acción."),
            "ObjetivoCompra": st.column_config.NumberColumn(
                "Obj. compra ($)", min_value=0.0, format="$%.2f"),
            "ObjetivoVenta": st.column_config.NumberColumn(
                "Obj. venta ($)", min_value=0.0, format="$%.2f"),
        },
    )
    cartera = _normalizar(editado.copy())

    # Guardado permanente en Google Sheets (si está configurado).
    if storage.configurado():
        st.caption("Tu cartera se guarda en Google Sheets. Pulsa Guardar al "
                   "terminar, y Cargar para traer tu cartera guardada.")
        bcol1, bcol2 = st.columns(2)
        if bcol1.button("Guardar en la nube", use_container_width=True):
            with st.spinner("Guardando en Google Sheets…"):
                ok, msg = storage.guardar(usuario, "cartera", cols_nube, cartera)
            (st.success if ok else st.error)(msg)
        if bcol2.button("Cargar guardado", use_container_width=True):
            with st.spinner("Cargando desde Google Sheets…"):
                df_nube, _ = storage.cargar(usuario, "cartera", cols_nube)
            if not df_nube.empty:
                st.session_state["cartera_df"] = _normalizar(df_nube)
                st.session_state.pop("cartera_editor", None)  # fuerza recarga del editor
                st.rerun()
            else:
                st.info("Aún no tienes una cartera guardada para tu usuario.")
    else:
        st.caption("Configura Google Sheets en los secrets para guardar tu "
                   "cartera de forma permanente (ver README).")

    return cartera


def obtener_cartera() -> pd.DataFrame:
    """Devuelve el portafolio según el modo elegido en la barra lateral."""
    if modo == "Subir archivo CSV":
        return _leer_csv()
    if modo == "Solo tickers (sin posición)":
        return _leer_tickers()
    return _editor_mi_cartera()  # "Mi cartera (ingreso manual)"


def seccion_operaciones(usuario: str) -> float:
    """
    Diario de compras/ventas. Cada COMPRA resta efectivo y cada VENTA lo suma.
    Devuelve el impacto neto en el efectivo (ventas − compras).
    """
    st.subheader("Registro de operaciones")
    st.caption("Anota cada compra y venta que hagas. **Comprar resta** efectivo y "
               "**vender suma**. Guarda en la nube para conservarlo.")
    cols_op = ["Fecha", "Tipo", "Ticker", "Cantidad", "Precio"]

    if "operaciones_df" not in st.session_state:
        st.session_state["operaciones_df"] = pd.DataFrame(columns=cols_op)

    editado = st.data_editor(
        st.session_state["operaciones_df"], num_rows="dynamic",
        key="operaciones_editor", hide_index=True, use_container_width=True,
        column_config={
            "Fecha": st.column_config.TextColumn("Fecha", help="Ej: 2026-08-06"),
            "Tipo": st.column_config.SelectboxColumn("Tipo", options=["Compra", "Venta"]),
            "Ticker": st.column_config.TextColumn("Ticker", help="Ej: WMT"),
            "Cantidad": st.column_config.NumberColumn("Nº acciones", min_value=0.0, format="%.4f"),
            "Precio": st.column_config.NumberColumn("Precio ($)", min_value=0.0, format="$%.2f"),
        })

    op = editado.copy()
    op["Tipo"] = op["Tipo"].astype(str).str.strip().str.capitalize()
    op["Ticker"] = op["Ticker"].astype(str).str.strip().str.upper()
    op["Cantidad"] = pd.to_numeric(op["Cantidad"], errors="coerce").fillna(0.0)
    op["Precio"] = pd.to_numeric(op["Precio"], errors="coerce").fillna(0.0)
    op = op[~op["Ticker"].isin(["", "NAN", "NONE"])]
    op["Monto"] = op["Cantidad"] * op["Precio"]

    total_compras = op.loc[op["Tipo"] == "Compra", "Monto"].sum()
    total_ventas = op.loc[op["Tipo"] == "Venta", "Monto"].sum()
    neto = float(total_ventas - total_compras)

    m1, m2, m3 = st.columns(3)
    m1.metric("Invertido en compras", f"${total_compras:,.2f}")
    m2.metric("Recibido en ventas", f"${total_ventas:,.2f}")
    m3.metric("Impacto neto en efectivo", f"{neto:+,.2f} $")

    if storage.configurado():
        oc1, oc2 = st.columns(2)
        if oc1.button("Guardar operaciones", key="guardar_op",
                      use_container_width=True):
            with st.spinner("Guardando en Google Sheets…"):
                ok, msg = storage.guardar(usuario, "operaciones", cols_op, op[cols_op])
            (st.success if ok else st.error)(msg)
        if oc2.button("Cargar operaciones", key="cargar_op",
                      use_container_width=True):
            with st.spinner("Cargando desde Google Sheets…"):
                df_nube, _ = storage.cargar(usuario, "operaciones", cols_op)
            if not df_nube.empty:
                st.session_state["operaciones_df"] = df_nube
                st.session_state.pop("operaciones_editor", None)
                st.rerun()
            else:
                st.info("Aún no tienes operaciones guardadas para tu usuario.")

    return neto


# Estado de la sesión para no reenviar la misma alerta varias veces por recarga.
if "notif_enviada_para" not in st.session_state:
    st.session_state.notif_enviada_para = set()


# ---------------------------------------------------------------------------
# 5. CUERPO PRINCIPAL
# ---------------------------------------------------------------------------
st.title("Dashboard de Portafolio")
st.caption(
    "Análisis técnico con datos de mercado en vivo · "
    f"Actualizado: {datetime.now():%Y-%m-%d %H:%M}"
)

# Cargamos la cartera (tabla editable, CSV o lista de tickers según el modo).
portafolio = obtener_cartera()

if portafolio.empty:
    st.warning("Añade al menos una acción para comenzar (tabla de arriba, "
               "o la barra lateral según el modo elegido).")
    st.stop()


# ---- 5a. Editor de objetivos de precio (solo si no se usó "Mi cartera") ----
# En el modo "Mi cartera" los objetivos ya se ingresan en la propia tabla, así
# que aquí solo mostramos este editor para los modos CSV y lista de tickers.
if modo != "Mi cartera (ingreso manual)":
    st.subheader("Objetivos de precio para alertas")
    st.caption(
        "Define un precio objetivo de compra y/o venta por acción. Al recargar, "
        "el dashboard te avisará (y opcionalmente por email) cuando el precio los cruce."
    )

    objetivos_editados = st.data_editor(
        portafolio[["Ticker", "ObjetivoCompra", "ObjetivoVenta"]].reset_index(drop=True),
        column_config={
            "Ticker": st.column_config.TextColumn("Ticker", disabled=True),
            "ObjetivoCompra": st.column_config.NumberColumn(
                "Objetivo compra ($)", min_value=0.0, format="$%.2f",
                help="Alerta cuando el precio caiga a este valor o menos."),
            "ObjetivoVenta": st.column_config.NumberColumn(
                "Objetivo venta ($)", min_value=0.0, format="$%.2f",
                help="Alerta cuando el precio suba a este valor o más."),
        },
        hide_index=True, use_container_width=True, key="editor_objetivos",
    )

    # Volcamos los objetivos editados al portafolio (por Ticker)
    mapa_compra = dict(zip(objetivos_editados["Ticker"], objetivos_editados["ObjetivoCompra"]))
    mapa_venta = dict(zip(objetivos_editados["Ticker"], objetivos_editados["ObjetivoVenta"]))
    portafolio["ObjetivoCompra"] = portafolio["Ticker"].map(mapa_compra).fillna(0.0)
    portafolio["ObjetivoVenta"] = portafolio["Ticker"].map(mapa_venta).fillna(0.0)

# ---- 5a-bis. Registro de operaciones (solo en modo "Mi cartera") ----------
impacto_op = 0.0
if modo == "Mi cartera (ingreso manual)":
    st.divider()
    impacto_op = seccion_operaciones(st.session_state.get("usuario", ""))
# Efectivo disponible = efectivo inicial ajustado por compras/ventas registradas.
efectivo = efectivo_inicial + impacto_op

st.divider()

# Toggle de notificaciones (email y/o Telegram, según lo que esté configurado)
enviar_notificacion = False
canales = notifications.canales_disponibles()
if canales:
    nombres = " y ".join("email" if c == "email" else "Telegram" for c in canales)
    enviar_notificacion = st.checkbox(
        f"Enviarme las alertas por {nombres}", value=False,
        help="Usa las credenciales configuradas en los secrets de la app.",
    )
else:
    st.caption(
        "Para recibir alertas por email o Telegram, configura las credenciales en "
        ".streamlit/secrets.toml (local) o en los Secrets de Streamlit Cloud. "
        "Para alertas aunque la app esté cerrada, usa alert_checker.py con GitHub Actions."
    )

st.divider()


# ---- 5b. Descarga de datos y análisis (función reutilizable) --------------
tabla, historicos, alertas_disparadas, fuentes_usadas = analizar_lista(
    portafolio, periodo, fuente_datos, meses)

# Indicamos de qué fuente(s) salieron los datos (útil cuando Yahoo falla).
if fuentes_usadas:
    st.caption(f"Fuente de datos: {', '.join(sorted(fuentes_usadas))}")
elif len(tabla):
    st.warning(
        "Ninguna fuente devolvió datos. Puede ser un límite temporal de las "
        "APIs; espera un momento y recarga, o añade una TWELVEDATA_API_KEY en "
        "los secrets para habilitar un respaldo fiable."
    )


# ---- 5b-bis. Noticias del portafolio y sus alertas ------------------------
noticias_portafolio: list[dict] = []
for _t in tabla.loc[tabla["Veredicto"] != "SIN DATOS", "Ticker"].tolist():
    _ns = obtener_noticias(_t)
    noticias_portafolio.extend(_ns)
    alertas_disparadas.extend(analysis.evaluar_alerta_noticia(_t, _ns))


# ---- 5c. Panel de alertas activas -----------------------------------------
if alertas_disparadas:
    st.subheader("Alertas activas")
    for a in alertas_disparadas:
        if a["tipo"] == "COMPRA":
            st.success(esc(a["mensaje"]))
        elif a["tipo"] == "VENTA":
            st.error(esc(a["mensaje"]))
        else:
            st.info(esc(a["mensaje"]))
        st.toast(esc(a["mensaje"]))

    # Envío de notificaciones (una sola vez por combinación de alertas en la sesión)
    if enviar_notificacion:
        firma = frozenset((a["ticker"], a["tipo"]) for a in alertas_disparadas)
        if firma not in st.session_state.notif_enviada_para:
            asunto = f"{len(alertas_disparadas)} alerta(s) de precio en tu portafolio"
            cuerpo = notifications.formatear_alertas(alertas_disparadas)
            resultados = notifications.notificar(asunto, cuerpo)
            for canal, ok, msg in resultados:
                (st.info if ok else st.warning)(f"{canal}: {msg}")
            # Marcamos como enviada si algún canal tuvo éxito
            if any(ok for _, ok, _ in resultados):
                st.session_state.notif_enviada_para.add(firma)
    st.divider()


# ---- 5d. Tarjetas resumen -------------------------------------------------
tiene_posiciones = (portafolio["Cantidad"] > 0).any()
valor_total = tabla["Valor Actual"].sum(skipna=True)
valor_num = valor_total if pd.notna(valor_total) else 0.0
coste_total = (portafolio["Cantidad"] * portafolio["PrecioMedio"]).sum()
rend_abs = valor_total - coste_total
rend_pct = (rend_abs / coste_total * 100) if coste_total > 0 else np.nan
patrimonio = valor_num + efectivo

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Valor del portafolio", f"${valor_total:,.2f}" if tiene_posiciones else "—")
c2.metric("Efectivo disponible", f"${efectivo:,.2f}",
          help="Efectivo inicial ajustado por tus compras y ventas registradas.")
c3.metric("Patrimonio total", f"${patrimonio:,.2f}",
          help="Valor del portafolio + efectivo disponible.")
c4.metric("Rendimiento", f"${rend_abs:,.2f}" if tiene_posiciones else "—",
          f"{rend_pct:+.2f}%" if pd.notna(rend_pct) else None)
n_compra = (tabla["Veredicto"] == "COMPRAR").sum()
n_venta = (tabla["Veredicto"] == "VENDER").sum()
c5.metric("Señales", f"{n_compra} compra / {n_venta} venta")

st.divider()


# ---- 5d-bis. Distribución del portafolio (peso por acción) ----------------
if tiene_posiciones:
    fig_dist = grafico_distribucion(tabla)
    if fig_dist is not None:
        st.subheader("Distribución del portafolio")
        st.caption("Peso de cada acción sobre el valor total de tu cartera.")
        st.plotly_chart(fig_dist, use_container_width=True)
        st.divider()


# ---- 5e. Tabla de recomendaciones -----------------------------------------
st.subheader("Recomendaciones por acción")


cols_mostrar = ["Ticker", "Veredicto", "Compra/100", "Venta/100", "Precio Actual",
                "RSI", "Cantidad", "Precio Medio", "Valor Actual", "G/P $", "P&L %",
                "Obj. Compra", "Obj. Venta", "Justificación"]

tabla_estilizada = (
    tabla[cols_mostrar].style
    .map(estilo_veredicto, subset=["Veredicto"])
    .map(estilo_gp, subset=["G/P $", "P&L %"])
    .format({
        "Compra/100": "{:.0f}", "Venta/100": "{:.0f}",
        "Precio Actual": "${:,.2f}", "RSI": "{:.0f}", "Cantidad": "{:,.0f}",
        "Precio Medio": "${:,.2f}", "Valor Actual": "${:,.2f}",
        "G/P $": "{:+,.2f}", "P&L %": "{:+.2f}%",
        "Obj. Compra": "${:,.2f}", "Obj. Venta": "${:,.2f}",
    }, na_rep="—")
)
st.dataframe(tabla_estilizada, use_container_width=True, hide_index=True)
st.caption(
    f"Puntajes 0-100 (horizonte {meses} meses): Compra alto = cerca de mínimos + "
    "señales alcistas; Venta alto = cerca de máximos + señales bajistas. "
    "El veredicto usa el sistema de 4 criterios (≥ +2 → COMPRAR · ≤ −2 → VENDER)."
)
st.divider()


# ---- 5f. Gráficos al seleccionar un ticker --------------------------------
st.subheader("Análisis técnico detallado")
tickers_validos = list(historicos.keys())
if not tickers_validos:
    st.info("No hay tickers con datos suficientes para graficar.")
else:
    ticker_sel = st.selectbox("Selecciona un ticker:", tickers_validos)
    info = obtener_info_fundamental(ticker_sel)
    fila_sel = tabla.loc[tabla["Ticker"] == ticker_sel].iloc[0]

    st.markdown(f"### {info['nombre']}  ·  *{info['sector']}*")

    # Resumen de tu posición (solo si ingresaste cantidad y precio de compra)
    if pd.notna(fila_sel["G/P $"]):
        p1, p2, p3, p4 = st.columns(4)
        p1.metric("Precio de compra", f"${fila_sel['Precio Medio']:,.2f}")
        p2.metric("Precio actual", f"${fila_sel['Precio Actual']:,.2f}")
        p3.metric("Ganancia / Pérdida", f"{fila_sel['G/P $']:+,.2f} $",
                  f"{fila_sel['P&L %']:+.2f}%")
        p4.metric("Valor de la posición", f"${fila_sel['Valor Actual']:,.2f}")

    # Puntajes 0-100, máx/mín y zonas del horizonte seleccionado
    r_sel = analysis.analizar_rango(historicos[ticker_sel], meses)
    if r_sel:
        s1, s2, s3, s4 = st.columns(4)
        s1.metric("Puntaje de compra", f"{r_sel['puntaje_compra']}/100")
        s2.metric("Puntaje de venta", f"{r_sel['puntaje_venta']}/100")
        s3.metric(f"Máximo {meses}m", f"${r_sel['max']:,.2f}",
                  f"-{r_sel['dist_max_pct']:.1f}% hasta ahí", delta_color="off")
        s4.metric(f"Mínimo {meses}m", f"${r_sel['min']:,.2f}",
                  f"+{r_sel['dist_min_pct']:.1f}% desde ahí", delta_color="off")
        st.caption(esc(
            f"**Zona de compra:** ${r_sel['zona_compra'][0]:,.2f} – ${r_sel['zona_compra'][1]:,.2f}"
            f"   ·   **Zona de venta:** ${r_sel['zona_venta'][0]:,.2f} – ${r_sel['zona_venta'][1]:,.2f}"))

    d1, d2, d3 = st.columns([1, 1, 2])
    color = COLOR_VEREDICTO.get(fila_sel["Veredicto"], "#78909c")
    d1.markdown(
        f"<div style='background:{color};padding:14px;border-radius:12px;"
        f"text-align:center;color:#0e1117;font-weight:800;font-size:1.3rem;'>"
        f"{fila_sel['Veredicto']}</div>", unsafe_allow_html=True)
    d2.metric("RSI (14)", f"{fila_sel['RSI']:.0f}" if pd.notna(fila_sel['RSI']) else "—")
    d3.info(esc(f"Recomendación: {fila_sel['Justificación']}"))

    fig = construir_grafico(
        historicos[ticker_sel], ticker_sel,
        objetivo_compra=fila_sel["Obj. Compra"], objetivo_venta=fila_sel["Obj. Venta"],
        zona_compra=r_sel.get("zona_compra") if r_sel else None,
        zona_venta=r_sel.get("zona_venta") if r_sel else None)
    st.plotly_chart(fig, use_container_width=True)


# ---- 5g. Noticias del mercado ---------------------------------------------
st.divider()
st.subheader("Noticias del mercado")
st.caption("Titulares recientes que pueden mover el precio de tus acciones. "
           "El sentimiento es una estimación por palabras clave, no una recomendación.")

tickers_con_noticias = sorted({n["ticker"] for n in noticias_portafolio})
if tickers_con_noticias:
    filtro = st.multiselect("Filtrar por acción:", tickers_con_noticias,
                            default=tickers_con_noticias)
    mostrar_noticias([n for n in noticias_portafolio if n["ticker"] in filtro])
else:
    mostrar_noticias([])


# ---------------------------------------------------------------------------
# 6. DESCARGA DEL INFORME Y AVISO LEGAL
# ---------------------------------------------------------------------------
st.divider()

# Descargar la tabla de recomendaciones
buf_rec = io.StringIO()
tabla[cols_mostrar].to_csv(buf_rec, index=False)

# Descargar un CSV de portafolio con los objetivos (listo para reutilizar/vigilante)
buf_port = io.StringIO()
portafolio.rename(columns={
    "Cantidad": "Cantidad de Acciones", "PrecioMedio": "Precio Medio de Compra",
    "ObjetivoCompra": "Objetivo Compra", "ObjetivoVenta": "Objetivo Venta",
}).to_csv(buf_port, index=False)

dcol1, dcol2 = st.columns(2)
dcol1.download_button(
    "Descargar recomendaciones (CSV)", data=buf_rec.getvalue(),
    file_name=f"recomendaciones_{datetime.now():%Y%m%d}.csv", mime="text/csv")
dcol2.download_button(
    "Descargar portafolio con objetivos (CSV)", data=buf_port.getvalue(),
    file_name="portfolio_con_objetivos.csv", mime="text/csv",
    help="Úsalo con alert_checker.py para recibir alertas aunque la app esté cerrada.")

st.caption(
    "Aviso: herramienta educativa de análisis técnico. No constituye asesoramiento "
    "financiero ni recomendación de inversión. Haz tu propia investigación antes de operar."
)
