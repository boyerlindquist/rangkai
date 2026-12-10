---
name: Rangkai.click
description: Soft Tactile Bento wedding planning workspace (Emerald Edition) — pure white sidebar and pillowy 20px elevated white Bento cards resting on a soft mist tray, dimensional Imperial Emerald primary CTAs, Plus Jakarta Sans typography, and rich visual widgets.
colors:
  canvas-light: "#f5f7f6"
  card-light: "#ffffff"
  sidebar-light: "#ffffff"
  muted-light: "#f3f6f5"
  foreground-light: "#11181c"
  muted-foreground-light: "#687370"
  border-light: "rgba(17, 24, 28, 0.075)"
  primary-light: "#107a57"
  primary-hover-light: "#0c6346"
  primary-foreground-light: "#ffffff"
  canvas-dark: "#0d1012"
  card-dark: "#15191c"
  popover-dark: "#1b2024"
  sidebar-dark: "#111518"
  muted-dark: "#191e22"
  foreground-dark: "#f2f5f4"
  muted-foreground-dark: "#96a29e"
  border-dark: "rgba(255, 255, 255, 0.08)"
  primary-dark: "#22a87b"
  primary-hover-dark: "#2bbd8c"
  primary-foreground-dark: "#041b13"
  destructive-light: "#dc2626"
  destructive-dark: "#f87171"
  warning-light: "#c26a0a"
  warning-dark: "#fbbf24"
typography:
  display:
    fontFamily: "Plus Jakarta Sans, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "1.5rem"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.028em"
  kpi:
    fontFamily: "Plus Jakarta Sans, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "1.65rem"
    fontWeight: 700
    lineHeight: 1.12
    letterSpacing: "-0.032em"
  title:
    fontFamily: "Plus Jakarta Sans, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "0.95rem"
    fontWeight: 650
    lineHeight: 1.35
    letterSpacing: "-0.015em"
  body:
    fontFamily: "Plus Jakarta Sans, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: "Plus Jakarta Sans, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "0.8rem"
    fontWeight: 500
    lineHeight: 1.3
  mono:
    fontFamily: "JetBrains Mono, ui-monospace, SFMono-Regular, Menlo, monospace"
    fontSize: "0.82rem"
    fontWeight: 600
    lineHeight: 1.4
rounded:
  xs: "6px"
  sm: "9px"
  md: "11px"
  lg: "14px"
  xl: "20px"
  full: "9999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "16px"
  lg: "20px"
  xl: "24px"
components:
  button-primary:
    backgroundColor: "{colors.primary-light}"
    textColor: "{colors.primary-foreground-light}"
    rounded: "{rounded.md}"
    height: "36px"
    padding: "0 14px"
  button-primary-hover:
    backgroundColor: "{colors.primary-hover-light}"
    textColor: "{colors.primary-foreground-light}"
  button-outline:
    backgroundColor: "{colors.card-light}"
    textColor: "{colors.foreground-light}"
    rounded: "{rounded.md}"
    height: "36px"
    padding: "0 14px"
  card-light:
    backgroundColor: "{colors.card-light}"
    textColor: "{colors.foreground-light}"
    rounded: "{rounded.xl}"
    padding: "22px"
  card-dark:
    backgroundColor: "{colors.card-dark}"
    textColor: "{colors.foreground-dark}"
    rounded: "{rounded.xl}"
    padding: "22px"
  input-light:
    backgroundColor: "{colors.card-light}"
    textColor: "{colors.foreground-light}"
    rounded: "{rounded.md}"
    height: "36px"
    padding: "0 12px"
---

## Overview

Rangkai (`rangkai.click`) is a multi-tenant Indonesian wedding planning workspace built on Django 5.1, HTMX, Alpine.js, and pure Vanilla CSS. Its visual system is **Soft Tactile Bento (Emerald Edition)** — friendly, generously rounded, tactile, and modern without losing operational calm or precision.

Source of truth files:
- Tokens: `static/css/design-tokens.css`
- Primitives & Bento system: `static/css/shadcn-ui.css`
- App shell: `templates/base.html`

## Core Visual Grammar

1. **Pure White Chrome + Soft Mist Tray:** The left sidebar and sticky top bar are pure white (`#ffffff`), while the content workspace sits in a gentle mist tray (`#f5f7f6`) where `20px` pillowy white Bento cards lift cleanly via whisper micro-shadows (`--shadow-bento`) instead of harsh gray wireframe borders.
2. **Dimensional Imperial Emerald CTAs:** Primary action buttons carry a subtle top-to-bottom emerald sheen (`--primary-gradient`), crisp `1px` top inner highlight, and soft emerald drop shadow (`--primary-shadow`) with `11px` generous rounding.
3. **Active Left-Rail Indicator:** Active sidebar links combine a soft emerald tint (`rgba(16, 122, 87, 0.09)`) with a crisp `3px` vertical emerald indicator bar on the left edge.
4. **Asymmetric Bento & Visual Widgets:** Overview and financial pages pair spacious `20px` KPI cards (title top-left, soft `32px` tinted icon top-right, bold numeral + inline delta pill) with purpose-built tactile visualizations: **24-Segment Radial Readiness Arc Gauge**, **Rounded Capsule Vertical Bar Chart**, **Interactive 3-Layer Sankey**, and **Vertical Timeline Run Sheet**.
5. **Spacious Tables & Zero Pill Fatigue:** Data rows breathe (`48px–52px` row height) with whisper horizontal dividers and zero vertical gridlines. Static metadata renders as clean plain typography; borderless full-pill badges (`9999px`) are reserved strictly for live statuses and delta indicators.
6. **Zero Regressions:** Preserve all HTMX `.main-content` swaps, OOB IDs, Alpine.js state, role isolation (`is_crew`, WO privacy), and Driver.js `#guide-*` selectors.
