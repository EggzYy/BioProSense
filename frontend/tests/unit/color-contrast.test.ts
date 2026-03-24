/**
 * Color Contrast Verification — WCAG 2.1 Level AA
 *
 * Validates Requirement 18.7:
 * - THE Frontend_Dashboard SHALL maintain color contrast ratios
 *   meeting WCAG 2.1 Level AA standards.
 *
 * WCAG 2.1 Level AA minimum contrast ratios:
 *   - Normal text (< 18pt / < 14pt bold): 4.5:1
 *   - Large text  (≥ 18pt / ≥ 14pt bold): 3:1
 *
 * Contrast ratio formula per WCAG 2.1:
 *   ratio = (L1 + 0.05) / (L2 + 0.05)
 *   where L1 = lighter luminance, L2 = darker luminance
 *
 * Relative luminance:
 *   L = 0.2126 * R + 0.7152 * G + 0.0722 * B
 *   where each channel is linearized via sRGB transfer function.
 */

import { describe, it, expect } from 'vitest';

// ---------------------------------------------------------------------------
// WCAG 2.1 helpers
// ---------------------------------------------------------------------------

/** Parse a hex color string (#RRGGBB) into [r, g, b] in 0-255. */
function hexToRgb(hex: string): [number, number, number] {
  const h = hex.replace('#', '');
  return [
    parseInt(h.substring(0, 2), 16),
    parseInt(h.substring(2, 4), 16),
    parseInt(h.substring(4, 6), 16),
  ];
}

/**
 * Linearize an 8-bit sRGB channel value per WCAG 2.1 spec.
 * https://www.w3.org/TR/WCAG21/#dfn-relative-luminance
 */
function linearize(channel: number): number {
  const s = channel / 255;
  return s <= 0.04045 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
}

/** Compute relative luminance of a hex color. */
function relativeLuminance(hex: string): number {
  const [r, g, b] = hexToRgb(hex);
  return 0.2126 * linearize(r) + 0.7152 * linearize(g) + 0.0722 * linearize(b);
}

/** Compute WCAG contrast ratio between two hex colors. */
function contrastRatio(fg: string, bg: string): number {
  const l1 = relativeLuminance(fg);
  const l2 = relativeLuminance(bg);
  const lighter = Math.max(l1, l2);
  const darker = Math.min(l1, l2);
  return (lighter + 0.05) / (darker + 0.05);
}

// ---------------------------------------------------------------------------
// Theme colors (mirrored from frontend/src/core/theme/theme.ts)
// ---------------------------------------------------------------------------

const THEME = {
  primary: {
    main: '#00695c',
    light: '#439889',
    dark: '#003d33',
    contrastText: '#ffffff',
  },
  secondary: {
    main: '#c17900',
    light: '#f9a825',
    dark: '#8a5600',
    contrastText: '#000000',
  },
  error: { main: '#d32f2f' },
  warning: { main: '#ed6c02' },
  success: { main: '#2e7d32' },
  background: { default: '#f5f5f5', paper: '#ffffff' },
  text: { primary: 'rgba(0,0,0,0.87)' }, // MUI default
};

/** MUI default text.primary as an effective hex (87% black on white ≈ #212121). */
const TEXT_PRIMARY_ON_WHITE = '#212121';

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe('WCAG 2.1 Level AA — Color Contrast', () => {
  // --- Normal text: minimum 4.5:1 -------------------------------------------

  it('primary.main on white meets 4.5:1 (normal text)', () => {
    const ratio = contrastRatio(THEME.primary.main, THEME.background.paper);
    expect(ratio).toBeGreaterThanOrEqual(4.5);
  });

  it('primary.dark on white meets 4.5:1 (normal text)', () => {
    const ratio = contrastRatio(THEME.primary.dark, THEME.background.paper);
    expect(ratio).toBeGreaterThanOrEqual(4.5);
  });

  it('error.main on white meets 4.5:1 (normal text)', () => {
    const ratio = contrastRatio(THEME.error.main, THEME.background.paper);
    expect(ratio).toBeGreaterThanOrEqual(4.5);
  });

  it('success.main on white meets 4.5:1 (normal text)', () => {
    const ratio = contrastRatio(THEME.success.main, THEME.background.paper);
    expect(ratio).toBeGreaterThanOrEqual(4.5);
  });

  it('primary.contrastText on primary.main meets 4.5:1', () => {
    const ratio = contrastRatio(THEME.primary.contrastText, THEME.primary.main);
    expect(ratio).toBeGreaterThanOrEqual(4.5);
  });

  it('secondary.contrastText on secondary.main meets 4.5:1', () => {
    const ratio = contrastRatio(THEME.secondary.contrastText, THEME.secondary.main);
    expect(ratio).toBeGreaterThanOrEqual(4.5);
  });

  it('text.primary on background.default meets 4.5:1', () => {
    const ratio = contrastRatio(TEXT_PRIMARY_ON_WHITE, THEME.background.default);
    expect(ratio).toBeGreaterThanOrEqual(4.5);
  });

  // --- Large text: minimum 3:1 -----------------------------------------------

  it('secondary.main on white meets 3:1 (large text only)', () => {
    const ratio = contrastRatio(THEME.secondary.main, THEME.background.paper);
    expect(ratio).toBeGreaterThanOrEqual(3.0);
  });

  it('warning.main on white meets 3:1 (large text only)', () => {
    const ratio = contrastRatio(THEME.warning.main, THEME.background.paper);
    expect(ratio).toBeGreaterThanOrEqual(3.0);
  });

  it('primary.light on white meets 3:1 (large text only)', () => {
    const ratio = contrastRatio(THEME.primary.light, THEME.background.paper);
    expect(ratio).toBeGreaterThanOrEqual(3.0);
  });

  // --- Utility function sanity checks ----------------------------------------

  it('contrastRatio of white on white is 1:1', () => {
    expect(contrastRatio('#ffffff', '#ffffff')).toBeCloseTo(1.0, 2);
  });

  it('contrastRatio of black on white is 21:1', () => {
    expect(contrastRatio('#000000', '#ffffff')).toBeCloseTo(21.0, 1);
  });
});
