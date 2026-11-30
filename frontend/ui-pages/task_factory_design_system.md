---
name: "Task Factory"
description: "Precise, technical, dark-mode engineering dashboard system with crisp rounded corners, 1px borders, Electric Blue focus, and Sunset Orange primary actions."
---

## Overview

Task Factory is an engineering dashboard for generating, validating, and inspecting AI coding tasks. The visual language is precise, technical, and energetic—closer to Linear or Vercel dashboards than a marketing site. Every surface is flat, crisp, and structured with modern rounded corners, 1px hairline borders, no drop shadows, no gradients, and no illustrations.

## Colors

The color system follows a strict 60 / 30 / 10 distribution anchored in Midnight Black, Electric Blue, and Sunset Orange:

- **60% Neutral Surfaces:** Midnight Black page background (`#090A10`), deep obsidian cards (`#11131C`), elevated wells and table headers (`#181B26`), and row hover states (`#1F2433`). Borders use white at 10% opacity (`rgba(255, 255, 255, 0.10)`). Primary text is `#FFFFFF` and muted text is `#A1A8BD`.
- **30% Electric Blue (`#2F6BFF`):** Active sidebar item, selected tab, featured sections, links, and primary chart series, paired with lighter blue (`#779EFF`) for bars and lines.
- **10% Sunset Orange (`#FF7A1A`):** Reserved exclusively for the single primary button on a screen, paired with dark text (`#0A0F0D`). Never use orange for text, badges, icons, or status indicators.
- **Status Colors:** Always paired with an icon plus a text label, never color alone. Success (`#6DAE91`), warning (`#CC9C55`), error (`#E08897`), info (`#75A5CC`).
- **Extra Chart Series:** Lavender (`#AA99B8`), ice (`#F3F6FF`), and peach (`#FFAF76`).

```yaml
colors:
  background: "#090A10"
  on-background: "#FFFFFF"
  surface: "#11131C"
  on-surface: "#FFFFFF"
  on-surface-muted: "#A1A8BD"
  surface-well: "#181B26"
  on-surface-well: "#FFFFFF"
  surface-hover: "#1F2433"
  on-surface-hover: "#FFFFFF"
  primary: "#2F6BFF"
  on-primary: "#060606"
  primary-light: "#779EFF"
  link: "#AFC4FF"
  accent: "#FF7A1A"
  on-accent: "#0A0F0D"
  success: "#6DAE91"
  warning: "#CC9C55"
  error: "#E08897"
  info: "#75A5CC"
  chart-lavender: "#AA99B8"
  chart-ice: "#F3F6FF"
  chart-peach: "#FFAF76"
```

## Typography

**Inter** handles all UI headings, navigation, labels, and body copy. **JetBrains Mono** is used exclusively for IDs, commit hashes, repository refs, reason codes, and tabular technical metadata. Numeric values carry `tabular-nums` for vertical alignment in stat cards and tables.

```yaml
typography:
  display-md:
    fontFamily: "Inter"
    fontSize: 28px
    fontWeight: 600
    lineHeight: 34px
    letterSpacing: -0.4px
  headline-lg:
    fontFamily: "Inter"
    fontSize: 20px
    fontWeight: 600
    lineHeight: 28px
    letterSpacing: -0.2px
  headline-md:
    fontFamily: "Inter"
    fontSize: 16px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: -0.1px
  title-sm:
    fontFamily: "Inter"
    fontSize: 14px
    fontWeight: 600
    lineHeight: 20px
    letterSpacing: 0px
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
    fontSize: 14px
    fontWeight: 500
    lineHeight: 20px
    letterSpacing: 0px
  label-md:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 500
    lineHeight: 18px
    letterSpacing: 0px
  label-sm:
    fontFamily: "Inter"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0.2px
  mono-md:
    fontFamily: "JetBrains Mono"
    fontSize: 13px
    fontWeight: 500
    lineHeight: 18px
    letterSpacing: 0px
  mono-sm:
    fontFamily: "JetBrains Mono"
    fontSize: 12px
    fontWeight: 400
    lineHeight: 16px
    letterSpacing: 0px
```

## Layout & Spacing

Desktop-first 1440px dashboard layout with a fixed `240px` left sidebar and a fluid main content column. Content inside `<main>` uses a 12-column CSS grid with `16px` gutters and `24px` page padding. All spacing values sit on a 4px/8px grid.

```yaml
spacing:
  xs: 4px
  sm: 8px
  md: 12px
  lg: 16px
  xl: 24px
  2xl: 32px
  sidebar: 240px
```

## Elevation & Depth

Elevation is strictly flat—no drop shadows, no box-shadow glows, and no gradients. Hierarchy is established by stepping surface tones (`#090A10` canvas → `#11131C` card → `#181B26` well/header → `#1F2433` hover) separated by crisp `1px` borders in white at 10% opacity (`border-white/10`).

## Shapes

Containers and interactive controls use crisp, modern corner radii: `12px` (`rounded-lg`) for cards and table frames, `8px` (`rounded-md`) for wells and diff panels, `6px` (`rounded`) for buttons, inputs, selects, and navigation items, and `4px` (`rounded-sm`) for compact badges, chart bars, and heatmap cells.

```yaml
rounded:
  none: 0px
  sm: 4px
  DEFAULT: 6px
  md: 8px
  lg: 12px
  full: 9999px
```

## Motion & Micro-interaction

State transitions are immediate and mechanical. Hover, focus, and row-highlight transitions complete within `100ms` using `ease-out` on color and border properties only. Nothing bounces, pulses decoratively, or animates layout geometry.

```yaml
motion:
  state-change:
    duration: 100ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 150ms
    delay: 0ms
    timingFunction: ease-out
```

## Voice & Content Strategy

- **Tone:** Direct, factual, engineering-first. No marketing adjectives or filler.
- **Capitalisation:** Sentence case for headings, labels, and buttons (`Replay run`, `Export report`, `Rejections by reason code`). Uppercase monospace only for reason codes (`G4_UNSPECIFIED_ASSERTION`).
- **Action labels:** Verb + noun (`Replay run`, `Export report`).
- **Numbers & IDs:** Always `tabular-nums` for counts, percentages, and attempts; `JetBrains Mono` for run IDs, commit hashes, file paths, and gate reason codes.

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Badge** → `@components/badge.html` — `badge-numeric`, `badge-dot`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Select** → `@components/select.html` — `select-native`, `select-custom`
- **Table** → `@components/table.html` — `table-standard`, `table-interactive`, `table-selectable`
