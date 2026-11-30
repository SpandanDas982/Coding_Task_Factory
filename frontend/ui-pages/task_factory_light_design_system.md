---
name: "Task Factory Light"
description: "Light-mode counterpart to Task Factory using crisp white cards, ice-blue surfaces (#F3F6FF / #E0E9FF), Electric Blue focus, Sunset Orange primary actions, and modern rounded corners."
---

## Overview

Task Factory Light is the light-mode engineering dashboard theme for generating, validating, and inspecting AI coding tasks. Derived from the Midnight Black / Electric Blue / Sunset Orange color families, it pairs crisp `#FFFFFF` cards and `#F3F6FF` canvas surfaces with `1px` neutral borders, modern rounded corners, and zero drop shadows or gradients.

## Colors

The light-mode palette preserves the 60 / 30 / 10 distribution:

- **60% Light Electric Blue Surfaces:** Cool ice-blue canvas (`#E6EDFF`) and periwinkle wells, sidebar, featured containers, and table headers (`#D6E2FF`), with hover tint (`#C5D7FF`) and `1px` cool-slate borders (`#B8C7E8`). Primary text is Midnight Black (`#090A10`) and muted text is `#4B5263`.
- **30% White Focal Surfaces (`#FAFCFF`):** Reserved strictly for top stat cards, secondary actions, inputs, and status pills (~30% of the viewport) so white never overwhelms the screen.
- **10% Accent & Focus:** Electric Blue (`#2F6BFF`) for active navigation and primary bars (with `#1E4EC2` for accessible links), and Sunset Orange (`#FF7A1A`) exclusively for the single primary CTA button with `#0A0F0D` dark text.
- **Status Colors:** Exact light-mode status tokens paired with an icon and text label: success (`#2E8A62`), warning (`#B97816`), error (`#CB3851`), info (`#397EB6`).
- **Chart Series:** Amber (`#AB5211`), sky blue (`#5B8BFF`), midnight ink (`#090D1B`), plum (`#95728F`), and espresso (`#492307`).

```yaml
colors:
  background: "#E6EDFF"
  on-background: "#090A10"
  surface: "#FAFCFF"
  on-surface: "#090A10"
  on-surface-muted: "#4B5263"
  surface-well: "#D6E2FF"
  on-surface-well: "#090A10"
  surface-hover: "#C5D7FF"
  on-surface-hover: "#090A10"
  border-subtle: "#B8C7E8"
  primary: "#2F6BFF"
  on-primary: "#060606"
  primary-light: "#1E4EC2"
  accent: "#FF7A1A"
  on-accent: "#0A0F0D"
  success: "#2E8A62"
  warning: "#B97816"
  error: "#CB3851"
  info: "#397EB6"
  chart-lavender: "#95728F"
  chart-ice: "#090D1B"
  chart-peach: "#AB5211"
  chart-sky: "#5B8BFF"
  chart-espresso: "#492307"
```

## Typography

**Inter** handles all UI headings, navigation, labels, and body copy. **JetBrains Mono** is used exclusively for IDs, commit hashes, repository refs, reason codes, and tabular technical metadata.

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

Desktop-first 1440px dashboard layout with a fixed `240px` left sidebar and a fluid main content column.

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

Elevation is flat with zero drop shadows or gradients. Hierarchy is established by stepping soft ice-blue surfaces (`#DCE6FF` canvas → `#EDF2FF` card → `#D0DEFF` well/header → `#BDD0FC` hover) separated by `1px` `#B8C7E8` borders.

## Shapes

Containers and interactive controls use crisp, modern corner radii (`4px`–`12px`) matching the dark-mode system.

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

State transitions complete within `100ms` using `ease-out` on color and border properties only.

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

Direct, factual, engineering-first copy using sentence case for headings and buttons, `tabular-nums` for metrics, and `JetBrains Mono` for IDs, hashes, and gate reason codes.
