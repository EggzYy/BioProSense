import { Component, useMemo, type ReactNode, type ErrorInfo } from 'react';
import { Box, Typography, useTheme } from '@mui/material';
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from 'recharts';
import { ChartTextFallback } from './ChartTextFallback';

export interface ChartSeries {
  /** Key in the data objects for this series */
  dataKey: string;
  /** Display name in legend / tooltip */
  name: string;
  /** Line color (defaults to theme palette) */
  color?: string;
}

export interface ChartProps {
  /** Array of data points — each object should have the xKey and all series dataKeys */
  data: Record<string, unknown>[];
  /** Key used for the X axis */
  xKey: string;
  /** Series definitions */
  series: ChartSeries[];
  /** Chart title */
  title?: string;
  /** X axis label */
  xLabel?: string;
  /** Y axis label */
  yLabel?: string;
  /** Chart height in px */
  height?: number;
  /** Optional extra content rendered below the chart */
  children?: ReactNode;
}

const DEFAULT_COLORS = [
  '#1976d2',
  '#d32f2f',
  '#388e3c',
  '#f57c00',
  '#7b1fa2',
  '#0097a7',
  '#c2185b',
  '#455a64',
];

// ---------------------------------------------------------------------------
// Chart Error Boundary — catches render errors and falls back to text table
// Requirement: 28.8
// ---------------------------------------------------------------------------

interface ChartErrorBoundaryProps {
  data: Record<string, unknown>[];
  xKey: string;
  series: ChartSeries[];
  title?: string;
  children: ReactNode;
}

interface ChartErrorBoundaryState {
  hasError: boolean;
}

class ChartErrorBoundary extends Component<ChartErrorBoundaryProps, ChartErrorBoundaryState> {
  constructor(props: ChartErrorBoundaryProps) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError(): ChartErrorBoundaryState {
    return { hasError: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error('[Chart] Rendering failed, showing text fallback:', error, info);
  }

  render() {
    if (this.state.hasError) {
      return (
        <ChartTextFallback
          data={this.props.data}
          xKey={this.props.xKey}
          series={this.props.series}
          title={this.props.title}
        />
      );
    }
    return this.props.children;
  }
}

// ---------------------------------------------------------------------------
// Chart component
// ---------------------------------------------------------------------------

export function Chart({
  data,
  xKey,
  series,
  title,
  xLabel,
  yLabel,
  height = 300,
  children,
}: ChartProps) {
  const theme = useTheme();

  const coloredSeries = useMemo(
    () =>
      series.map((s, i) => ({
        ...s,
        color: s.color ?? DEFAULT_COLORS[i % DEFAULT_COLORS.length],
      })),
    [series],
  );

  const chartDescription = title
    ? `${title} line chart showing ${series.map((s) => s.name).join(', ')}`
    : `Line chart showing ${series.map((s) => s.name).join(', ')}`;

  return (
    <Box>
      {title && (
        <Typography variant="subtitle1" gutterBottom>
          {title}
        </Typography>
      )}
      <ChartErrorBoundary data={data} xKey={xKey} series={series} title={title}>
        <Box role="img" aria-label={chartDescription}>
          <ResponsiveContainer width="100%" height={height}>
            <LineChart data={data} margin={{ top: 5, right: 20, bottom: 25, left: 10 }}>
              <CartesianGrid strokeDasharray="3 3" stroke={theme.palette.divider} />
              <XAxis
                dataKey={xKey}
                label={xLabel ? { value: xLabel, position: 'insideBottom', offset: -15 } : undefined}
                tick={{ fontSize: 12 }}
              />
              <YAxis
                label={yLabel ? { value: yLabel, angle: -90, position: 'insideLeft', offset: 5 } : undefined}
                tick={{ fontSize: 12 }}
              />
              <Tooltip />
              <Legend verticalAlign="top" />
              {coloredSeries.map((s) => (
                <Line
                  key={s.dataKey}
                  type="monotone"
                  dataKey={s.dataKey}
                  name={s.name}
                  stroke={s.color}
                  dot={false}
                  strokeWidth={1.5}
                />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </Box>
      </ChartErrorBoundary>
      {children}
    </Box>
  );
}
