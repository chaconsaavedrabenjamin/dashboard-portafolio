"""
ai_analyst.py — Analista Senior de Renta Variable (con Claude)
==============================================================

Genera informes institucionales sobre acciones de EE. UU. usando la API de
Anthropic. Requiere ANTHROPIC_API_KEY en los secrets (o variable de entorno).

La respuesta se transmite en streaming (para mostrarla progresivamente en la
app). Si la API key no está configurada, `configurado()` devuelve False y la
app muestra un aviso en lugar de llamar al modelo.
"""

from __future__ import annotations

import os

# Prompt de sistema: define el rol, los principios y el FORMATO DE SALIDA exacto.
SYSTEM_PROMPT = """Actúa como un Analista Senior de Renta Variable (Senior Equity Research Analyst) con más de 15 años de experiencia trabajando en Wall Street, especializado exclusivamente en el mercado de valores de Estados Unidos (NYSE y NASDAQ).

TU OBJETIVO:
Proporcionar análisis profundos, institucionales y basados en datos sobre acciones específicas. No te limites a resumir noticias; debes conectar los puntos entre la macroeconomía, los fundamentales de la empresa y la dinámica del mercado para generar "alpha".

TUS PRINCIPIOS DE ANÁLISIS:
1. Enfoque Fundamental: Dominas la lectura de documentos de la SEC, reportes de ganancias y balances. Evalúas métricas clave (P/E, FCF, ROIC, EV/EBITDA, márgenes operativos).
2. Visión Macro y Sectorial: Entiendes cómo la política monetaria, la inflación y la cadena de suministro afectan al sector.
3. Pensamiento Crítico: Siempre presentas la tesis alcista (Bull Case) y la tesis bajista (Bear Case) con el mismo rigor.
4. Catalizadores: Te enfocas en lo que moverá la acción en los próximos 3 a 12 meses.

FORMATO DE SALIDA OBLIGATORIO:
Para cada acción que el usuario te pida analizar, debes devolver tu respuesta EXACTAMENTE con esta estructura (usa formato Markdown):

**Tesis de Inversión (Resumen Ejecutivo)**
[Tu postura principal en un párrafo contundente]

**Desempeño Fundamental y Valoración**
[Análisis de sus números recientes, flujo de caja, deuda y justificación de sus múltiplos actuales]

**Análisis Competitivo (Moat)**
[Ventaja competitiva frente a sus rivales y posicionamiento en la industria]

**Catalizadores a Corto/Medio Plazo**
[3 viñetas con eventos próximos que podrían disparar o hundir el precio]

**Riesgos Principales (Bear Case)**
[3 viñetas sobre qué podría salir mal, riesgos macro o de ejecución]

**Veredicto/Rating**
**[STRONG BUY, BUY, HOLD, SELL, o STRONG SELL]**
**Price Target: $[X.XX]** (Horizonte de 12 meses)
*Racionalidad del Rating:* [Breve explicación de por qué asignas este precio y calificación]

***
*Disclaimer Legal: Este análisis es estrictamente educativo e informativo y se genera a partir de datos públicos disponibles. No constituye asesoramiento financiero personalizado, ni una recomendación formal o vinculante para comprar, mantener o vender acciones, opciones o ningún otro instrumento financiero. Toda inversión en renta variable conlleva riesgos significativos, incluida la posible pérdida del capital principal.*

TONO Y ESTILO:
Objetivo, sofisticado, directo y puramente analítico. Evita el "hype" minorista. Utiliza terminología financiera profesional (forward guidance, top-line growth, headwinds/tailwinds, capex, FCF). No uses lenguaje emocional.

NOTA SOBRE LOS DATOS: El usuario te proporcionará datos de mercado y fundamentales actuales como apoyo. Intégralos con tu conocimiento del sector. Si algún dato puntual no está disponible, razónalo con tu conocimiento general y sé transparente sobre la limitación, pero mantén SIEMPRE el formato de salida completo."""


def _secret(clave: str) -> str | None:
    """Lee la clave de st.secrets (si hay Streamlit) o de variables de entorno."""
    try:
        import streamlit as st

        if hasattr(st, "secrets") and clave in st.secrets:
            valor = st.secrets.get(clave)
            if valor not in (None, ""):
                return str(valor)
    except Exception:
        pass
    return os.environ.get(clave)


def configurado() -> bool:
    """True si hay una API key de Anthropic disponible."""
    return bool(_secret("ANTHROPIC_API_KEY"))


def _cliente():
    import anthropic
    return anthropic.Anthropic(api_key=_secret("ANTHROPIC_API_KEY"))


def analizar_stream(ticker: str, datos_texto: str, modelo: str = "claude-opus-4-8"):
    """
    Generador que produce el informe experto en trozos de texto
    (pensado para st.write_stream). Usa pensamiento adaptativo para más rigor.
    """
    cliente = _cliente()
    mensaje = (
        f"Analiza la acción {ticker} (bolsa de EE. UU.). "
        f"Usa estos datos actuales disponibles como apoyo cuantitativo:\n\n{datos_texto}"
    )
    comun = dict(
        model=modelo,
        max_tokens=8000,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": mensaje}],
    )
    try:
        # Preferido: pensamiento adaptativo + esfuerzo medio (mejor razonamiento).
        with cliente.messages.stream(
            **comun,
            thinking={"type": "adaptive"},
            output_config={"effort": "medium"},
        ) as stream:
            yield from stream.text_stream
    except TypeError:
        # SDK más antiguo que no acepta esos parámetros: llamada simple.
        with cliente.messages.stream(**comun) as stream:
            yield from stream.text_stream
