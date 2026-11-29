---
name: "KÓRTEX Design System"
description: "Crisp light-mode B2B executive analytics design system for hardware stores and technology distributors connected to Odoo ERP."
---

## Overview

**Claridad en tus datos.**

KÓRTEX is an executive business intelligence platform built for general managers, finance leads, and operations directors at industrial hardware stores and technology distributors. The interface prioritizes immediate scannability, financial precision, and calm authority over decorative flair.

The design style is **Corporate / Modern Minimalism**: a cool-tinted slate canvas (`#F8FAFC`) paired with crisp white bento cards (`#FFFFFF`), hairline borders (`#E2E8F0`), and generous `16px` corner radii. Purple and neon AI gradients are strictly avoided. Executive Cobalt Blue (`#0F4C81`) anchors primary navigation and core revenue metrics, while Financial Teal (`#0D9488`), Warm Amber (`#D97706`), and Crimson (`#E11D48`) carry strict semantic meaning for margins, stock alerts, and overdue receivables.

## Colors

The palette preserves KÓRTEX's exact brand and semantic hexes alongside tonal container steps for soft-tinted badges, active navigation states, and high-contrast text pairs.

- **Executive Cobalt (`#0F4C81`):** Primary brand anchor, active sidebar state, primary chart series, and executive dark card gradient end-stop.
- **Financial Teal (`#0D9488`):** Positive margin growth, healthy stock status, and secondary comparison series.
- **Warm Amber (`#D97706`):** Low-stock alerts and warning states.
- **Crimson (`#E11D48`):** Overdue receivables (+30d) and urgent invoice alerts.
- **Executive Navy (`#0F172A`):** Deep slate-navy anchor for primary typography and the featured dark executive card gradient start-stop.

```yaml
colors:
  executive-cobalt: "#0F4C81"
  executive-navy: "#0F172A"
  financial-teal: "#0D9488"
  warm-amber: "#D97706"
  crimson: "#E11D48"
  sky-accent: "#38BDF8"
  primary-soft: "#EAF1FF"
  teal-soft: "#E6F7F5"
  teal-text: "#005049"
  amber-soft: "#FFEDE3"
  amber-text: "#6E3900"
  crimson-soft: "#FFEDEC"
  crimson-text: "#920028"
  light:
    primary: "#0F4C81"
    on-primary: "#FFFFFF"
    primary-container: "#EAF1FF"
    on-primary-container: "#001C37"
    secondary: "#006A61"
    on-secondary: "#FFFFFF"
    secondary-container: "#E6F7F5"
    on-secondary-container: "#003732"
    tertiary: "#904D00"
    on-tertiary: "#FFFFFF"
    tertiary-container: "#FFEDE3"
    on-tertiary-container: "#4D2600"
    error: "#BE0037"
    on-error: "#FFFFFF"
    error-container: "#FFEDEC"
    on-error-container: "#68001A"
    surface: "#F8FAFC"
    surface-container-lowest: "#FFFFFF"
    surface-container-low: "#F1F5F9"
    surface-container: "#FFFFFF"
    surface-container-high: "#F8FAFC"
    on-surface: "#0F172A"
    on-surface-variant: "#475569"
    outline: "#94A3B8"
    outline-variant: "#E2E8F0"
    inverse-surface: "#0F172A"
    inverse-on-surface: "#FFFFFF"
  dark:
    primary: "#A0C9FF"
    on-primary: "#00325A"
    primary-container: "#07497D"
    on-primary-container: "#D2E4FF"
    secondary: "#4CBCAF"
    on-secondary: "#00201D"
    secondary-container: "#005049"
    on-secondary-container: "#B3FFF3"
    tertiary: "#FFB77D"
    on-tertiary: "#4D2600"
    tertiary-container: "#6E3900"
    on-tertiary-container: "#FFDCC3"
    error: "#FF8890"
    on-error: "#68001A"
    error-container: "#920028"
    on-error-container: "#FFDADA"
    surface: "#0F172A"
    surface-container-lowest: "#0B1120"
    surface-container-low: "#1E293B"
    surface-container: "#1E293B"
    surface-container-high: "#334155"
    on-surface: "#F8FAFC"
    on-surface-variant: "#CBD5E1"
    outline: "#64748B"
    outline-variant: "#334155"
    inverse-surface: "#F8FAFC"
    inverse-on-surface: "#0F172A"
```

## Typography

KÓRTEX uses **Inter** across all headlines, KPI figures, navigation, and table cells, paired with **JetBrains Mono** for SKU identifiers and ERP sync timestamps. All numeric metrics, currency amounts, percentages, and table columns must apply `tabular-nums` so figures align vertically across rows and cards.

```yaml
typography:
  display-lg:
    fontFamily: "Inter"
    fontSize: 32px
    fontWeight: 700
    lineHeight: 38px
    letterSpacing: -0.5px
  display-lg-mobile:
    fontFamily: "Inter"
    fontSize: 28px
    fontWeight: 700
    lineHeight: 34px
    letterSpacing: -0.4px
  headline-lg:
    fontFamily: "Inter"
    fontSize: 24px
    fontWeight: 700
    lineHeight: 32px
    letterSpacing: -0.3px
  headline-md:
    fontFamily: "Inter"
    fontSize: 18px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: -0.2px
  title-md:
    fontFamily: "Inter"
    fontSize: 15px
    fontWeight: 600
    lineHeight: 20px
    letterSpacing: -0.1px
  body-md:
    fontFamily: "Inter"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 20px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0px
  label-lg:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 600
    lineHeight: 18px
    letterSpacing: 0px
  label-md:
    fontFamily: "Inter"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0.1px
  label-sm:
    fontFamily: "Inter"
    fontSize: 11px
    fontWeight: 600
    lineHeight: 14px
    letterSpacing: 0.3px
  mono-sm:
    fontFamily: "JetBrains Mono"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0px
```

## Layout & Spacing

The desktop application shell pairs a fixed `260px` left white navigation sidebar with a fluid main workspace (`#F8FAFC`) capped at `1440px` for comfortable reading on ultra-wide monitors. Content is organized into a 12-column bento grid with consistent `20px`–`24px` gutters and `24px` outer padding. On tablet and mobile viewports, the sidebar collapses into a slide-over drawer and multi-column bento rows stack cleanly to 2 or 1 columns.

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 12px
  gutter-lg: 16px
  gutter-xl: 20px
  gutter-2xl: 24px
  section: 24px
  page-margin: 24px
```

## Elevation & Depth

Hierarchy relies on **Low-contrast outlines and subtle tonal contrast** rather than heavy drop shadows. Cards sit on `#FFFFFF` against the `#F8FAFC` canvas with a `1px` `#E2E8F0` border and a barely perceptible ambient shadow (`0 1px 2px rgba(15, 23, 42, 0.04)`). Floating tooltips and popovers use a crisp `1px` `#E2E8F0` border with a soft diffused shadow (`0 8px 24px -4px rgba(15, 23, 42, 0.08)`).

## Shapes

Generous `16px` (`rounded-lg`) corners define all bento cards, chart containers, and the featured dark executive card. Nested icon boxes, table row highlights, and sidebar items step down to `12px` (`rounded-md`) or `8px` (`rounded`), while status pills, industry switchers, and tier badges use `9999px` (`rounded-full`).

```yaml
rounded:
  sm: 6px
  DEFAULT: 8px
  md: 12px
  lg: 16px
  xl: 20px
  full: 9999px
```

## Motion & Micro-interaction

Transitions are crisp, mechanical, and understated. Hover states on sidebar items, table rows, and pill switches respond within `120ms` using `ease-out` on color and opacity only. Nothing bounces, loops, or animates purely for decoration.

```yaml
motion:
  state-change:
    duration: 120ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 200ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
```

## Voice & Content Strategy

- **Tone of voice:** Direct, analytical, and executive—written in clear Spanish tailored to Latin American B2B distribution and hardware retail ("Pulso Ejecutivo", "Cartera Vencida", "Capital Inmovilizado").
- **Capitalisation:** Title Case for navigation items, card titles, and badges; Sentence case for operational alert descriptions and tooltips.
- **Numbers, dates, and units:** USD formatting with two decimal places on KPIs (`$148,520.00`) and compact notation on chart axes (`$148.5K`), percentages with one decimal (`28.4%`, `+14.2%`), and relative sync timestamps (`hace 5m`).

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Badge** → `@components/badge.html` — `badge-numeric`, `badge-dot`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **List** → `@components/list.html` — `list-single`, `list-two-line`, `list-leading-icon`, `list-trailing-action`, `list-interactive`, `list-interactive-2`
- **Table** → `@components/table.html` — `table-standard`, `table-interactive`, `table-selectable`
- **Tabs** → `@components/tabs.html` — `tabs-horizontal`, `tabs-with-icon`
