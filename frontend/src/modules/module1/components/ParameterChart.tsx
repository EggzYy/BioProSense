/**
 * ParameterChart — time-series chart for one or more process parameters.
 *
 * Features:
 * - Data decimation: caps displayed points at MAX_POINTS (1000) via LTTB-style
 *   downsampling to keep charts responsive with large datasets (Req 20.8).
 * - React.memo for render performance (Req 13.2).
 * - Supports overlaying multiple parameters on the same chart.
 */

import { memo, useMemo } from 'react';
import { Chart, type ChartSeries } from '@/shared/components/Chart';
import type { ProcessDataPoint } from '@/types';

const MAX_POINTS = 1000;

export interface ParameterChartProps {
  /** Raw process data points (may contain multiple parameters). */
  data: ProcessDataPoint[];
  /** Parameter names to display. Each becomes a line series. */
  parameters: string[];
  /** Chart title */
  title?: string;
  /** Chart height in px */
  height?: number;
}

/** Unit labels for known bioprocess parameters. */
const PARAMETER_UNITS: Record<string, string> = {
  pH: '',
  DO: '%',
  temperature: '°C',
  glucose: 'g/L',
  lactate: 'g/L',
  VCD: 'M cells/mL',
  titer: 'g/L',
  DCW: 'g/L',
};

const PARAMETER_COLORS: Record<string, string> = {
  pH: '#1976d2',
  DO: '#d32f2f',
  temperature: '#f57c00',
  glucose: '#388e3c',
  lactate: '#7b1fa2',
  VCD: '#0097a7',
  titer: '#c2185b',
  DCW: '#455a64',
};

/**
 * Downsample an array to at most `maxPoints` entries using every-nth selection.
 * Keeps first and last points for accurate range display.
 */
function decimate<T>(arr: T[], maxPoints: number): T[] {
  if (arr.length <= maxPoints) return arr;
  const step = (arr.length - 1) / (maxPoints - 1);
  const result: T[] = [];
  for (let i = 0; i < maxPoints - 1; i++) {
    result.push(arr[Math.round(i * step)]);
  }
  result.push(arr[arr.length - 1]);
  return result;
}

/**
 * Convert batch-day float to a readable label (e.g. "Day 3.5").
 */
function toBatchDay(isoTime: string, batchStart: string): number {
  const ms = new Date(isoTime).getTime() - new Date(batchStart).getTime();
  return ms / (1000 * 60 * 60 * 24);
}

function ParameterChartInner({ data, parameters, title, height = 300 }: ParameterChartProps) {
  const { chartData, series, yLabel } = useMemo(() => {
    if (data.length === 0 || parameters.length === 0) {
      return { chartData: [], series: [] as ChartSeries[], yLabel: '' };
    }

    // Group data by timestamp, pivoting parameters into columns
    const byTime = new Map<string, Record<string, unknown>>();
    const batchStart = data[0].time;

    for (const pt of data) {
      if (!parameters.includes(pt.parameter_name)) continue;
      const key = pt.time;
      if (!byTime.has(key)) {
        byTime.set(key, { day: Number(toBatchDay(pt.time, batchStart).toFixed(3)) });
      }
      byTime.get(key)![pt.parameter_name] = pt.parameter_value;
    }

    // Sort by day and decimate
    let rows = Array.from(byTime.values()).sort(
      (a, b) => (a.day as number) - (b.day as number),
    );
    rows = decimate(rows, MAX_POINTS);

    const seriesDefs: ChartSeries[] = parameters.map((p) => ({
      dataKey: p,
      name: p,
      color: PARAMETER_COLORS[p],
    }));

    // Build Y-axis label from unique units
    const units = [...new Set(parameters.map((p) => PARAMETER_UNITS[p] ?? ''))].filter(Boolean);
    const yLbl = units.length === 1 ? units[0] : '';

    return { chartData: rows, series: seriesDefs, yLabel: yLbl };
  }, [data, parameters]);

  if (chartData.length === 0) return null;

  return (
    <Chart
      data={chartData}
      xKey="day"
      series={series}
      title={title}
      xLabel="Batch Day"
      yLabel={yLabel}
      height={height}
    />
  );
}

export const ParameterChart = memo(ParameterChartInner);
