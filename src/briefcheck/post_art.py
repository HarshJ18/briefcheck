"""Generate self-contained SVG post preview thumbnails as data URIs for the dashboard."""

from __future__ import annotations

import base64
from dataclasses import dataclass


@dataclass(frozen=True)
class _BrandTheme:
    brand: str
    product: str
    bg_start: str
    bg_end: str
    accent: str
    accent_soft: str
    motif: str


_THEMES: dict[str, _BrandTheme] = {
    "B1": _BrandTheme(
        brand="Lumen Skincare",
        product="Hydration Serum",
        bg_start="#fff1e6",
        bg_end="#ffd6ba",
        accent="#d97706",
        accent_soft="#fef3c7",
        motif="serum",
    ),
    "B2": _BrandTheme(
        brand="Aura Botanics",
        product="Calm Mist",
        bg_start="#ecfdf5",
        bg_end="#bbf7d0",
        accent="#059669",
        accent_soft="#d1fae5",
        motif="mist",
    ),
    "B3": _BrandTheme(
        brand="VedaPure",
        product="Barrier Cream",
        bg_start="#eef2ff",
        bg_end="#c7d2fe",
        accent="#4f46e5",
        accent_soft="#e0e7ff",
        motif="cream",
    ),
    "B4": _BrandTheme(
        brand="TerraRoast",
        product="Cold Brew Ritual",
        bg_start="#fef3c7",
        bg_end="#deb887",
        accent="#78350f",
        accent_soft="#fde68a",
        motif="coffee",
    ),
    "B5": _BrandTheme(
        brand="AeroHydrate",
        product="Electrolyte Series",
        bg_start="#ecfeff",
        bg_end="#a5f3fc",
        accent="#0284c7",
        accent_soft="#cffafe",
        motif="bottle",
    ),
}

_DEFAULT_THEME = _BrandTheme(
    brand="Creator Campaign",
    product="Sponsored Asset",
    bg_start="#f1f5f9",
    bg_end="#cbd5e1",
    accent="#334155",
    accent_soft="#e2e8f0",
    motif="bottle",
)


def _motif_svg(motif: str, accent: str, accent_soft: str) -> str:
    if motif == "serum":
        return f"""
        <rect x="132" y="88" width="56" height="84" rx="12" fill="#ffffff" fill-opacity="0.88" stroke="{accent}" stroke-width="2.5"/>
        <rect x="147" y="64" width="26" height="24" rx="4" fill="{accent}" />
        <path d="M156 44 h8 l2 20 h-12 z" fill="#475569"/>
        <circle cx="160" cy="130" r="16" fill="{accent_soft}" />
        <path d="M160 118 c6 8 9 13 9 17 a9 9 0 0 1 -18 0 c0 -4 3 -9 9 -17 z" fill="{accent}"/>
        """
    if motif == "mist":
        return f"""
        <rect x="134" y="84" width="52" height="90" rx="16" fill="#ffffff" fill-opacity="0.88" stroke="{accent}" stroke-width="2.5"/>
        <rect x="148" y="60" width="24" height="24" rx="5" fill="{accent}" />
        <circle cx="204" cy="72" r="5" fill="#ffffff" fill-opacity="0.85"/>
        <circle cx="218" cy="60" r="3.5" fill="#ffffff" fill-opacity="0.7"/>
        <circle cx="218" cy="84" r="3" fill="#ffffff" fill-opacity="0.7"/>
        <path d="M148 134 q12 -18 24 0 q-12 18 -24 0 z" fill="{accent_soft}" stroke="{accent}" stroke-width="1.8"/>
        """
    if motif == "cream":
        return f"""
        <rect x="118" y="106" width="84" height="58" rx="14" fill="#ffffff" fill-opacity="0.92" stroke="{accent}" stroke-width="2.5"/>
        <rect x="122" y="88" width="76" height="20" rx="8" fill="{accent}" />
        <rect x="134" y="124" width="52" height="22" rx="6" fill="{accent_soft}"/>
        """
    if motif == "coffee":
        return f"""
        <path d="M128 76 h64 l-8 96 h-48 z" fill="#ffffff" fill-opacity="0.55" stroke="{accent}" stroke-width="2.5"/>
        <path d="M132 104 h56 l-6 64 h-44 z" fill="{accent}" fill-opacity="0.82"/>
        <rect x="142" y="112" width="16" height="16" rx="3" transform="rotate(14 150 120)" fill="#fef3c7" fill-opacity="0.75"/>
        <rect x="162" y="122" width="14" height="14" rx="3" transform="rotate(-10 169 129)" fill="#fef3c7" fill-opacity="0.75"/>
        <line x1="176" y1="50" x2="162" y2="104" stroke="#334155" stroke-width="4" stroke-linecap="round"/>
        """
    return f"""
    <rect x="136" y="76" width="48" height="96" rx="14" fill="#ffffff" fill-opacity="0.88" stroke="{accent}" stroke-width="2.5"/>
    <rect x="146" y="58" width="28" height="18" rx="5" fill="{accent}" />
    <path d="M146 118 l14 -16 l14 16 l-14 18 z" fill="{accent_soft}" stroke="{accent}" stroke-width="2"/>
    """


def post_thumbnail_data_uri(brief_id: str, post_id: str, post_format: str) -> str:
    """Return a crisp, self-contained data-URI SVG thumbnail for a creator post."""
    theme = _THEMES.get(brief_id, _DEFAULT_THEME)
    fmt_label = post_format.upper()
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 210" width="320" height="210">
  <defs>
    <linearGradient id="g_{post_id}" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{theme.bg_start}"/>
      <stop offset="100%" stop-color="{theme.bg_end}"/>
    </linearGradient>
  </defs>
  <rect width="320" height="210" rx="16" fill="url(#g_{post_id})"/>
  <circle cx="275" cy="40" r="56" fill="#ffffff" fill-opacity="0.32"/>
  <circle cx="42" cy="180" r="48" fill="{theme.accent}" fill-opacity="0.10"/>
  {_motif_svg(theme.motif, theme.accent, theme.accent_soft)}
  <rect x="14" y="14" width="68" height="24" rx="12" fill="#0f172a" fill-opacity="0.78"/>
  <text x="48" y="30" text-anchor="middle" font-family="system-ui, sans-serif" font-size="11" font-weight="700" fill="#ffffff">{fmt_label}</text>
  <rect x="250" y="14" width="56" height="24" rx="12" fill="#ffffff" fill-opacity="0.88"/>
  <text x="278" y="30" text-anchor="middle" font-family="system-ui, sans-serif" font-size="11" font-weight="700" fill="#0f172a">{post_id}</text>
  <text x="160" y="192" text-anchor="middle" font-family="system-ui, sans-serif" font-size="12" font-weight="700" fill="#0f172a">{theme.brand} · {theme.product}</text>
</svg>"""
    encoded = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"

