"""
branding.py — Logo e identidad visual de V&S Invest
===================================================

Recrea el logo como SVG (nítido a cualquier tamaño) y lo incrusta como imagen
(data URI) para que Streamlit lo renderice de forma fiable. Expone también la
paleta de marca para reutilizarla en el resto de la app.
"""

from __future__ import annotations

import base64

import streamlit as st

# Paleta de marca (tomada del logo).
ROJO = "#d6472e"
CREMA = "#f0ede8"
CARBON = "#201f1e"
SUPERFICIE = "#2b2a29"
BORDE = "#45413c"
APAGADO = "#9c948b"


def _svg_login() -> str:
    """Logo vertical con recuadro (para la pantalla de acceso)."""
    return f"""
<svg viewBox="0 0 260 372" xmlns="http://www.w3.org/2000/svg">
  <rect x="6" y="6" width="248" height="250" fill="none" stroke="{BORDE}" stroke-width="1.5"/>
  <text x="140" y="205" text-anchor="middle" font-family="Arial Black, Arial, sans-serif"
        font-weight="900" font-size="190" letter-spacing="-10">
    <tspan fill="{CREMA}">V</tspan><tspan fill="{ROJO}" dx="-36">S</tspan>
  </text>
  <text x="130" y="312" text-anchor="middle" font-family="Arial, sans-serif"
        font-weight="800" font-size="42" letter-spacing="3">
    <tspan fill="{CREMA}">V</tspan><tspan fill="{ROJO}" font-style="italic" dx="3">&amp;</tspan><tspan fill="{CREMA}" dx="3">S</tspan>
  </text>
  <text x="130" y="352" text-anchor="middle" font-family="Arial, sans-serif"
        font-weight="700" font-size="19" letter-spacing="7" fill="{ROJO}">INVEST</text>
</svg>"""


def _svg_compacto() -> str:
    """Logo horizontal compacto (para la barra lateral)."""
    return f"""
<svg viewBox="0 0 210 60" xmlns="http://www.w3.org/2000/svg">
  <text x="2" y="46" font-family="Arial Black, Arial, sans-serif" font-weight="900"
        font-size="50" letter-spacing="-7">
    <tspan fill="{CREMA}">V</tspan><tspan fill="{ROJO}" dx="-11">S</tspan>
  </text>
  <text x="104" y="30" font-family="Arial, sans-serif" font-weight="800" font-size="24" letter-spacing="2">
    <tspan fill="{CREMA}">V</tspan><tspan fill="{ROJO}" font-style="italic">&amp;</tspan><tspan fill="{CREMA}">S</tspan>
  </text>
  <text x="105" y="50" font-family="Arial, sans-serif" font-weight="700" font-size="12"
        letter-spacing="5" fill="{ROJO}">INVEST</text>
</svg>"""


def _img(svg: str, width: int) -> str:
    b64 = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f"<img src='data:image/svg+xml;base64,{b64}' width='{width}' alt='V&amp;S Invest'/>"


def logo_login(width: int = 210) -> None:
    """Muestra el logo centrado en la pantalla de acceso."""
    st.markdown(
        f"<div style='text-align:center;margin-bottom:10px'>{_img(_svg_login(), width)}</div>",
        unsafe_allow_html=True)


def logo_sidebar(width: int = 172) -> None:
    """Muestra el logo compacto en la parte superior de la barra lateral."""
    st.sidebar.markdown(
        f"<div style='padding:2px 0 12px'>{_img(_svg_compacto(), width)}</div>",
        unsafe_allow_html=True)
