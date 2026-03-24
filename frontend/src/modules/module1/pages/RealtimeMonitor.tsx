/**
 * RealtimeMonitor — live process parameter monitoring page.
 *
 * Features:
 * - WebSocket connection on mount with status indicator (Req 11.1, 11.4)
 * - Live charts for pH, DO, temp, glucose, lactate, VCD, titer at 1Hz (Req 11.2)
 * - Latest numeric values per parameter (Req 11.3)
 * - Time window selection: 1h, 6h, 24h, full batch (Req 11.6)
 * - Visual alert for out-of-spec parameters (Req 11.7)
 * - Multiple bioreactor selection (Req 11.8)
 * - Stale data warning after 10s silence (Req 11.9)
 * - Pause/resume controls (Req 11.10)
 */

import { useState, useEffect, useRef, useCallback, useMemo } from 'react';
import {
  Box,
  Typography,
  Chip,
  Select,
  MenuItem,
  FormControl,
  InputLabel,
  Button,
  Alert,
  Grid,
  Paper,
  Stack,
  type SelectChangeEvent,
} from '@mui/material';
import {
  FiberManualRecord as DotIcon,
  Pause as PauseIcon,
  PlayArrow as PlayIcon,
} from '@mui/icons-material';
import { Chart, type ChartSeries } from '@/shared/components/Chart';
import { useWebSocket } from '@/modules/module1/hooks/useWebSocket';
import { ConnectionStatus } from '@/core/api/websocket';

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

const PARAMETERS = ['pH', 'DO', 'temperature', 'glucose', 'lactate', 'VCD', 'titer'] as const;
type Parameter = (typeof PARAMETERS)[number];

const PARAMETER_UNITS: Record<Parameter, string> = {
  pH: '',
  DO: '%',
  temperature: '°C',
  glucose: 'g/L',
  lactate: 'g/L',
  VCD: 'M cells/mL',
  titer: 'g/L',
};

const PARAMETER_LIMITS: Record<Parameter, { min: number; max: number }> = {
  pH: { min: 6.5, max: 7.5 },
  DO: { min: 20, max: 80 },
  temperature: { min: 35, max: 38 },
  glucose: { min: 0, max: 10 },
  lactate: { min: 0, max: 3 },
  VCD: { min: 0, max: 20 },
  titer: { min: 0, max: 8 },
};

const PARAMETER_COLORS: Record<Parameter, string> = {
  pH: '#1976d2',
  DO: '#d32f2f',
  temperature: '#f57c00',
  glucose: '#388e3c',
  lactate: '#7b1fa2',
  VCD: '#0097a7',
  titer: '#c2185b',
};

const TIME_WINDOWS = [
  { label: '1 Hour', value: 3600 },
  { label: '6 Hours', value: 21600 },
  { label: '24 Hours', value: 86400 },
  { label: 'Full Batch', value: 0 },
] as const;

const STALE_THRESHOLD_MS = 10_000;
const MAX_CHART_POINTS = 500;

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

interface SensorReading {
  timestamp: string;
  bioreactor_id: string;
  parameter_name: string;
  parameter_value: number;
}

interface DataPoint {
  timestamp: string;
  [param: string]: number | string;
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function statusColor(status: string): 'success' | 'error' | 'warning' | 'default' {
  switch (status) {
    case ConnectionStatus.CONNECTED:
      return 'success';
    case ConnectionStatus.RECONNECTING:
      return 'warning';
    case ConnectionStatus.ERROR:
      return 'error';
    default:
      return 'default';
  }
}

function isOutOfSpec(param: Parameter, value: number): boolean {
  const limits = PARAMETER_LIMITS[param];
  return value < limits.min || value > limits.max;
}

/** Decimate array to at most maxPoints keeping first and last. */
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

function formatTime(iso: string): string {
  const d = new Date(iso);
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

export default function RealtimeMonitor() {
  // State
  const [bioreactors] = useState<string[]>(['BR-001', 'BR-002', 'BR-003']);
  const [selectedBioreactor, setSelectedBioreactor] = useState('BR-001');
  const [timeWindow, setTimeWindow] = useState<number>(3600);
  const [paused, setPaused] = useState(false);
  const [staleData, setStaleData] = useState(false);

  // Data buffer keyed by bioreactor_id
  const dataBufferRef = useRef<Map<string, DataPoint[]>>(new Map());
  const latestValuesRef = useRef<Map<string, Record<string, number>>>(new Map());
  const lastReceivedRef = useRef<number>(0);

  // Force re-render counter (avoids storing large arrays in state)
  const [renderTick, setRenderTick] = useState(0);

  const { status, isConnected, subscribe } = useWebSocket();

  // Initialize lastReceived timestamp on mount
  useEffect(() => {
    lastReceivedRef.current = Date.now();
  }, []);

  // -----------------------------------------------------------------------
  // Stale data detection
  // -----------------------------------------------------------------------
  useEffect(() => {
    const interval = setInterval(() => {
      const elapsed = Date.now() - lastReceivedRef.current;
      setStaleData(isConnected && elapsed > STALE_THRESHOLD_MS);
    }, 1_000);
    return () => clearInterval(interval);
  }, [isConnected]);

  // -----------------------------------------------------------------------
  // Subscribe to sensor readings
  // -----------------------------------------------------------------------
  const handleSensorReading = useCallback(
    (raw: unknown) => {
      if (paused) return;
      const reading = raw as SensorReading;
      lastReceivedRef.current = Date.now();
      setStaleData(false);

      const brId = reading.bioreactor_id;

      // Update latest values
      if (!latestValuesRef.current.has(brId)) {
        latestValuesRef.current.set(brId, {});
      }
      latestValuesRef.current.get(brId)![reading.parameter_name] = reading.parameter_value;

      // Append to buffer
      if (!dataBufferRef.current.has(brId)) {
        dataBufferRef.current.set(brId, []);
      }
      const buffer = dataBufferRef.current.get(brId)!;

      // Merge into existing point if same timestamp, else create new
      const last = buffer[buffer.length - 1];
      if (last && last.timestamp === reading.timestamp) {
        last[reading.parameter_name] = reading.parameter_value;
      } else {
        const point: DataPoint = {
          timestamp: reading.timestamp,
          [reading.parameter_name]: reading.parameter_value,
        };
        buffer.push(point);
      }

      // Cap buffer size to avoid memory growth
      if (buffer.length > 50_000) {
        buffer.splice(0, buffer.length - 50_000);
      }

      setRenderTick((t) => t + 1);
    },
    [paused],
  );

  useEffect(() => {
    const unsub = subscribe('sensor_reading', handleSensorReading);
    return unsub;
  }, [subscribe, handleSensorReading]);

  // -----------------------------------------------------------------------
  // Derived chart data
  // -----------------------------------------------------------------------
  const chartData = useMemo(() => {
    void renderTick; // dependency for reactivity
    const buffer = dataBufferRef.current.get(selectedBioreactor) ?? [];
    if (buffer.length === 0) return [];

    let filtered = buffer;
    if (timeWindow > 0) {
      // Use lastReceivedRef as a proxy for "now" to avoid impure Date.now() call
      const now = lastReceivedRef.current || 0;
      const cutoff = new Date(now - timeWindow * 1000).toISOString();
      filtered = buffer.filter((p) => p.timestamp >= cutoff);
    }

    return decimate(
      filtered.map((p) => ({ ...p, time: formatTime(p.timestamp) })),
      MAX_CHART_POINTS,
    );
  }, [selectedBioreactor, timeWindow, renderTick]);

  const latestValues = useMemo(() => {
    void renderTick;
    return latestValuesRef.current.get(selectedBioreactor) ?? {};
  }, [selectedBioreactor, renderTick]);

  // -----------------------------------------------------------------------
  // Alerts for out-of-spec parameters
  // -----------------------------------------------------------------------
  const alerts = useMemo(() => {
    const result: { param: Parameter; value: number }[] = [];
    for (const param of PARAMETERS) {
      const val = latestValues[param];
      if (val !== undefined && isOutOfSpec(param, val)) {
        result.push({ param, value: val });
      }
    }
    return result;
  }, [latestValues]);

  // -----------------------------------------------------------------------
  // Handlers
  // -----------------------------------------------------------------------
  const handleBioreactorChange = (e: SelectChangeEvent) => {
    setSelectedBioreactor(e.target.value);
  };

  const handleTimeWindowChange = (e: SelectChangeEvent<number>) => {
    setTimeWindow(e.target.value as number);
  };

  // -----------------------------------------------------------------------
  // Render
  // -----------------------------------------------------------------------
  return (
    <Box sx={{ p: 3 }}>
      {/* Header row */}
      <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 2 }} flexWrap="wrap" gap={1}>
        <Typography variant="h5">Real-time Monitoring</Typography>
        <Stack direction="row" alignItems="center" gap={2} flexWrap="wrap">
          {/* Connection status */}
          <Chip
            icon={<DotIcon sx={{ fontSize: 12 }} />}
            label={status}
            color={statusColor(status)}
            size="small"
            variant="outlined"
            aria-label={`Connection status: ${status}`}
          />

          {/* Bioreactor selector */}
          <FormControl size="small" sx={{ minWidth: 140 }}>
            <InputLabel id="br-select-label">Bioreactor</InputLabel>
            <Select
              labelId="br-select-label"
              value={selectedBioreactor}
              label="Bioreactor"
              onChange={handleBioreactorChange}
            >
              {bioreactors.map((br) => (
                <MenuItem key={br} value={br}>{br}</MenuItem>
              ))}
            </Select>
          </FormControl>

          {/* Time window selector */}
          <FormControl size="small" sx={{ minWidth: 140 }}>
            <InputLabel id="tw-select-label">Time Window</InputLabel>
            <Select
              labelId="tw-select-label"
              value={timeWindow}
              label="Time Window"
              onChange={handleTimeWindowChange}
            >
              {TIME_WINDOWS.map((tw) => (
                <MenuItem key={tw.value} value={tw.value}>{tw.label}</MenuItem>
              ))}
            </Select>
          </FormControl>

          {/* Pause / Resume */}
          <Button
            variant="outlined"
            size="small"
            startIcon={paused ? <PlayIcon /> : <PauseIcon />}
            onClick={() => setPaused((p) => !p)}
            aria-label={paused ? 'Resume live updates' : 'Pause live updates'}
          >
            {paused ? 'Resume' : 'Pause'}
          </Button>
        </Stack>
      </Stack>

      {/* Stale data warning */}
      {staleData && (
        <Alert severity="warning" sx={{ mb: 2 }} role="alert">
          No data received for over 10 seconds — data may be stale.
        </Alert>
      )}

      {/* Out-of-spec alerts */}
      {alerts.length > 0 && (
        <Alert severity="error" sx={{ mb: 2 }} role="alert">
          Parameters out of specification:{' '}
          {alerts.map((a) => `${a.param} = ${a.value.toFixed(2)}`).join(', ')}
        </Alert>
      )}

      {/* Latest values cards */}
      <Grid container spacing={1} sx={{ mb: 3 }} aria-live="polite" aria-label="Live parameter values">
        {PARAMETERS.map((param) => {
          const val = latestValues[param];
          const outOfSpec = val !== undefined && isOutOfSpec(param, val);
          return (
            <Grid size={{ xs: 6, sm: 4, md: 'grow' }} key={param}>
              <Paper
                sx={{
                  p: 1.5,
                  textAlign: 'center',
                  borderLeft: 3,
                  borderColor: outOfSpec ? 'error.main' : PARAMETER_COLORS[param],
                }}
                role="status"
                aria-label={`${param}: ${val !== undefined ? val.toFixed(2) : 'N/A'}`}
              >
                <Typography variant="caption" color="text.secondary">
                  {param} {PARAMETER_UNITS[param] ? `(${PARAMETER_UNITS[param]})` : ''}
                </Typography>
                <Typography
                  variant="h6"
                  color={outOfSpec ? 'error.main' : 'text.primary'}
                  sx={{ fontWeight: 600 }}
                >
                  {val !== undefined ? val.toFixed(2) : '—'}
                </Typography>
              </Paper>
            </Grid>
          );
        })}
      </Grid>

      {/* Live charts — one per parameter for clarity */}
      {chartData.length === 0 ? (
        <Typography color="text.secondary" sx={{ textAlign: 'center', py: 6 }}>
          {isConnected ? 'Waiting for data…' : 'Connect to start receiving data.'}
        </Typography>
      ) : (
        <Grid container spacing={2}>
          {PARAMETERS.map((param) => {
            const series: ChartSeries[] = [
              { dataKey: param, name: param, color: PARAMETER_COLORS[param] },
            ];
            return (
              <Grid size={{ xs: 12, md: 6 }} key={param}>
                <Paper sx={{ p: 2 }}>
                  <Chart
                    data={chartData}
                    xKey="time"
                    series={series}
                    title={`${param}${PARAMETER_UNITS[param] ? ` (${PARAMETER_UNITS[param]})` : ''}`}
                    xLabel="Time"
                    yLabel={PARAMETER_UNITS[param]}
                    height={220}
                  />
                </Paper>
              </Grid>
            );
          })}
        </Grid>
      )}
    </Box>
  );
}
