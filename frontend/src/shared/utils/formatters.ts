/**
 * Formatting utilities for bioprocess data display.
 *
 * Handles dates, numbers (titer, VCD, percentages, temperature),
 * and duration formatting.
 */

// ---------------------------------------------------------------------------
// Date formatting
// ---------------------------------------------------------------------------

/** Format an ISO date string to a readable locale date (e.g. "Mar 14, 2026"). */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (isNaN(d.getTime())) return '—';
  return d.toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric' });
}

/** Format an ISO date string to date + time (e.g. "Mar 14, 2026, 09:30 AM"). */
export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (isNaN(d.getTime())) return d.toString();
  return d.toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

// ---------------------------------------------------------------------------
// Number formatting
// ---------------------------------------------------------------------------

/** Format a titer value in g/L with 2 decimal places. */
export function formatTiter(value: number | null | undefined): string {
  if (value == null || isNaN(value)) return '—';
  return `${value.toFixed(2)} g/L`;
}

/** Format VCD in millions cells/mL with 2 decimal places. */
export function formatVCD(value: number | null | undefined): string {
  if (value == null || isNaN(value)) return '—';
  return `${value.toFixed(2)} M cells/mL`;
}

/** Format a percentage value with 1 decimal place. */
export function formatPercentage(value: number | null | undefined): string {
  if (value == null || isNaN(value)) return '—';
  return `${value.toFixed(1)}%`;
}

/** Format a temperature value in °C with 1 decimal place. */
export function formatTemperature(value: number | null | undefined): string {
  if (value == null || isNaN(value)) return '—';
  return `${value.toFixed(1)} °C`;
}

/** Format a generic number with specified decimal places. */
export function formatNumber(
  value: number | null | undefined,
  decimals = 2,
): string {
  if (value == null || isNaN(value)) return '—';
  return value.toFixed(decimals);
}

// ---------------------------------------------------------------------------
// Duration formatting
// ---------------------------------------------------------------------------

/** Format a duration in hours to a human-readable string (e.g. "14d 6h"). */
export function formatDuration(hours: number | null | undefined): string {
  if (hours == null || isNaN(hours) || hours < 0) return '—';
  const days = Math.floor(hours / 24);
  const remainingHours = Math.round(hours % 24);
  if (days === 0) return `${remainingHours}h`;
  if (remainingHours === 0) return `${days}d`;
  return `${days}d ${remainingHours}h`;
}
