/**
 * BatchComparison page — displays aligned time-series charts for selected
 * batches, deviation scores vs golden batch, and parameter toggle controls.
 *
 * Req 13.4 (aligned time-series), 13.5 (deviation scores), 13.6 (parameter toggle),
 * Req 13.8 (align by batch day), 13.9 (golden batch indicator),
 * Req 13.10 (export charts as PNG), 30.3 (PNG), 30.4 (SVG), 30.5 (PDF).
 */

import { useState, useMemo, useCallback, useRef } from 'react';
import { useSearchParams, useNavigate } from 'react-router-dom';
import {
  Box,
  Typography,
  Paper,
  Button,
  Chip,
  FormGroup,
  FormControlLabel,
  Checkbox,
  Select,
  MenuItem,
  InputLabel,
  FormControl,
  Grid,
  Alert,
  Divider,
} from '@mui/material';
import ArrowBackIcon from '@mui/icons-material/ArrowBack';
import DownloadIcon from '@mui/icons-material/Download';
import StarIcon from '@mui/icons-material/Star';
import { LoadingSpinner } from '@/shared/components/LoadingSpinner';
import { ErrorAlert } from '@/shared/components/ErrorAlert';
import { PrintButton } from '@/shared/components/PrintButton';
import { Chart, type ChartSeries } from '@/shared/components/Chart';
import { useQueries } from '@tanstack/react-query';
import { getBatch, getProcessData } from '@/core/api/endpoints/batches';
import { formatNumber } from '@/shared/utils/formatters';
import { exportComparisonToExcel } from '@/shared/utils/exportUtils';
import { useAuth } from '@/core/auth/useAuth';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { logAuditEvent } from '@/core/api/endpoints/audit';
import { ExportChartButton } from '../components/ExportChartButton';
import type { ProcessDataPoint, BatchDetailResponse } from '@/types';

/** All chartable parameters. */
const ALL_PARAMETERS = ['pH', 'DO', 'temperature', 'glucose', 'lactate', 'VCD', 'titer'] as const;
type Parameter = (typeof ALL_PARAMETERS)[number];

/** Colors assigned per batch (up to 5). */
const BATCH_COLORS = ['#1976d2', '#d32f2f', '#388e3c', '#f57c00', '#7b1fa2'];

/** Golden batch gets a special gold color. */
const GOLDEN_COLOR = '#FFD700';

const MAX_POINTS = 500;

/** Unit labels for known bioprocess parameters. */
const PARAMETER_UNITS: Record<string, string> = {
  pH: '',
  DO: '%',
  temperature: '°C',
  glucose: 'g/L',
  lactate: 'g/L',
  VCD: 'M cells/mL',
  titer: 'g/L',
};

/**
 * Downsample an array to at most `maxPoints` entries.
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

/** Convert an ISO timestamp to batch day relative to batch start. */
function toBatchDay(isoTime: string, batchStart: string): number {
  const ms = new Date(isoTime).getTime() - new Date(batchStart).getTime();
  return ms / (1000 * 60 * 60 * 24);
}

/** Calculate deviation score: RMSE between a batch's parameter and the golden batch. */
function calculateDeviation(
  batchData: Map<number, number>,
  goldenData: Map<number, number>,
): number {
  const commonDays = [...batchData.keys()].filter((d) => goldenData.has(d));
  if (commonDays.length === 0) return NaN;

  let sumSqDiff = 0;
  for (const day of commonDays) {
    const diff = batchData.get(day)! - goldenData.get(day)!;
    sumSqDiff += diff * diff;
  }
  return Math.sqrt(sumSqDiff / commonDays.length);
}

export default function BatchComparison() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { user } = useAuth();
  const { canExportData } = usePermissions();

  // Parse batch IDs from URL query string (e.g. ?batches=B001,B002,B003)
  const batchIds = useMemo(() => {
    const raw = searchParams.get('batches') ?? '';
    return raw
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
  }, [searchParams]);

  // State: which parameters are visible
  const [visibleParams, setVisibleParams] = useState<Set<Parameter>>(
    () => new Set(ALL_PARAMETERS),
  );

  // State: which batch is the golden/reference batch
  const [goldenBatchId, setGoldenBatchId] = useState<string>('');

  // Fetch batch metadata for all selected batches
  const batchQueries = useQueries({
    queries: batchIds.map((id) => ({
      queryKey: ['batch', id],
      queryFn: () => getBatch(id),
      staleTime: 60_000,
      gcTime: 5 * 60_000,
    })),
  });

  // Fetch process data for all selected batches
  const processQueries = useQueries({
    queries: batchIds.map((id) => ({
      queryKey: ['processData', id, undefined],
      queryFn: () => getProcessData(id),
      staleTime: 60_000,
      gcTime: 5 * 60_000,
    })),
  });

  const isLoading =
    batchQueries.some((q) => q.isLoading) || processQueries.some((q) => q.isLoading);
  const hasError =
    batchQueries.some((q) => q.isError) || processQueries.some((q) => q.isError);
  const errorMsg = [...batchQueries, ...processQueries]
    .filter((q) => q.isError)
    .map((q) => (q.error instanceof Error ? q.error.message : 'Unknown error'))
    .join('; ');

  // Collect loaded batch metadata
  const batches: BatchDetailResponse[] = useMemo(
    () => batchQueries.filter((q) => q.data).map((q) => q.data!),
    [batchQueries],
  );

  // Collect loaded process data keyed by batch_id
  const processDataByBatch: Map<string, ProcessDataPoint[]> = useMemo(() => {
    const map = new Map<string, ProcessDataPoint[]>();
    processQueries.forEach((q, i) => {
      if (q.data) map.set(batchIds[i], q.data);
    });
    return map;
  }, [processQueries, batchIds]);

  // Auto-select first batch as golden if not set
  const effectiveGoldenId = goldenBatchId || batchIds[0] || '';

  const toggleParam = useCallback((param: Parameter) => {
    setVisibleParams((prev) => {
      const next = new Set(prev);
      if (next.has(param)) {
        next.delete(param);
      } else {
        next.add(param);
      }
      return next;
    });
  }, []);

  /**
   * Build aligned chart data for a single parameter.
   * Each batch becomes a separate series, aligned by batch day (Req 13.8).
   */
  const buildParameterChartData = useCallback(
    (param: Parameter) => {
      const rows: Record<string, unknown>[] = [];
      const daySet = new Set<number>();

      // Collect all batch days across all batches for this parameter
      const batchDayMaps: Map<string, Map<number, number>> = new Map();

      for (const batchId of batchIds) {
        const pd = processDataByBatch.get(batchId);
        const batch = batches.find((b) => b.batch_id === batchId);
        if (!pd || !batch) continue;

        const dayMap = new Map<number, number>();
        for (const pt of pd) {
          if (pt.parameter_name !== param) continue;
          const day = Number(toBatchDay(pt.time, batch.start_date).toFixed(2));
          dayMap.set(day, pt.parameter_value);
          daySet.add(day);
        }
        batchDayMaps.set(batchId, dayMap);
      }

      // Sort days and build rows
      const sortedDays = [...daySet].sort((a, b) => a - b);
      const decimatedDays = decimate(sortedDays, MAX_POINTS);

      for (const day of decimatedDays) {
        const row: Record<string, unknown> = { day };
        for (const batchId of batchIds) {
          const dayMap = batchDayMaps.get(batchId);
          if (dayMap?.has(day)) {
            row[batchId] = dayMap.get(day);
          }
        }
        rows.push(row);
      }

      // Build series definitions
      const series: ChartSeries[] = batchIds.map((id, i) => {
        const isGolden = id === effectiveGoldenId;
        return {
          dataKey: id,
          name: isGolden ? `★ ${id} (Golden)` : id,
          color: isGolden ? GOLDEN_COLOR : BATCH_COLORS[i % BATCH_COLORS.length],
        };
      });

      return { chartData: rows, series, batchDayMaps };
    },
    [batchIds, processDataByBatch, batches, effectiveGoldenId],
  );

  /**
   * Calculate deviation scores for each batch vs golden batch (Req 13.5).
   * Returns a map of batchId → { param → deviation score }.
   */
  const deviationScores: Map<string, Map<string, number>> = useMemo(() => {
    const scores = new Map<string, Map<string, number>>();
    const goldenBatch = batches.find((b) => b.batch_id === effectiveGoldenId);
    if (!goldenBatch) return scores;

    const goldenPd = processDataByBatch.get(effectiveGoldenId);
    if (!goldenPd) return scores;

    // Build golden day maps per parameter
    const goldenMaps = new Map<string, Map<number, number>>();
    for (const param of ALL_PARAMETERS) {
      const dayMap = new Map<number, number>();
      for (const pt of goldenPd) {
        if (pt.parameter_name !== param) continue;
        const day = Number(toBatchDay(pt.time, goldenBatch.start_date).toFixed(2));
        dayMap.set(day, pt.parameter_value);
      }
      goldenMaps.set(param, dayMap);
    }

    for (const batchId of batchIds) {
      if (batchId === effectiveGoldenId) continue;
      const batch = batches.find((b) => b.batch_id === batchId);
      const pd = processDataByBatch.get(batchId);
      if (!batch || !pd) continue;

      const paramScores = new Map<string, number>();
      for (const param of ALL_PARAMETERS) {
        const batchDayMap = new Map<number, number>();
        for (const pt of pd) {
          if (pt.parameter_name !== param) continue;
          const day = Number(toBatchDay(pt.time, batch.start_date).toFixed(2));
          batchDayMap.set(day, pt.parameter_value);
        }
        const goldenDayMap = goldenMaps.get(param);
        if (goldenDayMap && goldenDayMap.size > 0) {
          paramScores.set(param, calculateDeviation(batchDayMap, goldenDayMap));
        }
      }
      scores.set(batchId, paramScores);
    }

    return scores;
  }, [batchIds, batches, processDataByBatch, effectiveGoldenId]);

  // Refs for chart containers (for export)
  const chartRefs = useRef<Map<string, HTMLDivElement>>(new Map());
  const setChartRef = useCallback((param: string, el: HTMLDivElement | null) => {
    if (el) {
      chartRefs.current.set(param, el);
    } else {
      chartRefs.current.delete(param);
    }
  }, []);

  const handleExportExcel = useCallback(() => {
    exportComparisonToExcel({
      batches,
      processDataByBatch,
      deviationScores,
      goldenBatchId: effectiveGoldenId,
      visibleParameters: visibleParams as Set<string>,
      username: user?.username ?? 'unknown',
    });
    logAuditEvent({
      action: 'export_excel',
      entity_type: 'batch_comparison',
      details: {
        batch_ids: batchIds,
        golden_batch_id: effectiveGoldenId,
        visible_parameters: [...visibleParams],
      },
    });
  }, [batches, processDataByBatch, deviationScores, effectiveGoldenId, visibleParams, user, batchIds]);

  // --- Validation ---
  if (batchIds.length < 2) {
    return (
      <Box sx={{ p: 2 }}>
        <Button startIcon={<ArrowBackIcon />} onClick={() => navigate('/bioprocess/batches')}>
          Back to Batches
        </Button>
        <Alert severity="warning" sx={{ mt: 2 }}>
          Select at least 2 batches to compare. Go back to the batch list and select batches using
          the checkboxes.
        </Alert>
      </Box>
    );
  }

  if (batchIds.length > 5) {
    return (
      <Box sx={{ p: 2 }}>
        <Button startIcon={<ArrowBackIcon />} onClick={() => navigate('/bioprocess/batches')}>
          Back to Batches
        </Button>
        <Alert severity="warning" sx={{ mt: 2 }}>
          You can compare up to 5 batches at a time. Please reduce your selection.
        </Alert>
      </Box>
    );
  }

  if (isLoading && batches.length === 0) {
    return <LoadingSpinner message="Loading batch comparison data…" fullPage />;
  }

  if (hasError) {
    return (
      <ErrorAlert
        title="Failed to load comparison data"
        message={errorMsg || 'An unexpected error occurred'}
        onRetry={() => {
          batchQueries.forEach((q) => q.refetch());
          processQueries.forEach((q) => q.refetch());
        }}
      />
    );
  }

  return (
    <Box sx={{ p: 2, display: 'flex', flexDirection: 'column', gap: 3 }}>
      {/* Header */}
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>
        <Button
          startIcon={<ArrowBackIcon />}
          onClick={() => navigate('/bioprocess/batches')}
          size="small"
          className="no-print"
        >
          Batches
        </Button>
        <Typography variant="h5" sx={{ flexGrow: 1 }}>
          Batch Comparison
        </Typography>
        {canExportData && (
          <Button
            variant="outlined"
            startIcon={<DownloadIcon />}
            onClick={handleExportExcel}
            disabled={isLoading || batches.length === 0}
            size="small"
            className="no-print"
          >
            Export to Excel
          </Button>
        )}
        {canExportData && (
          <PrintButton
            onPrint={() => {
              logAuditEvent({
                action: 'print_view',
                entity_type: 'batch_comparison',
                details: {
                  batch_ids: batchIds,
                  golden_batch_id: effectiveGoldenId,
                },
              });
            }}
          />
        )}
      </Box>

      {/* Batch chips with golden indicator */}
      <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
        <Typography variant="body2" color="text.secondary">
          Comparing:
        </Typography>
        {batchIds.map((id, i) => {
          const isGolden = id === effectiveGoldenId;
          return (
            <Chip
              key={id}
              label={id}
              icon={isGolden ? <StarIcon sx={{ color: GOLDEN_COLOR }} /> : undefined}
              sx={{
                borderColor: isGolden ? GOLDEN_COLOR : BATCH_COLORS[i % BATCH_COLORS.length],
                borderWidth: isGolden ? 2 : 1,
                fontWeight: isGolden ? 700 : 400,
              }}
              variant="outlined"
              size="small"
            />
          );
        })}
      </Box>

      {/* Controls: golden batch selector + parameter toggles */}
      <Paper variant="outlined" sx={{ p: 2 }} className="no-print">
        <Grid container spacing={2} alignItems="flex-start">
          {/* Golden batch selector */}
          <Grid size={{ xs: 12, sm: 4 }}>
            <FormControl size="small" fullWidth>
              <InputLabel id="golden-batch-label">Golden Batch (Reference)</InputLabel>
              <Select
                labelId="golden-batch-label"
                value={effectiveGoldenId}
                label="Golden Batch (Reference)"
                onChange={(e) => setGoldenBatchId(e.target.value)}
              >
                {batchIds.map((id) => (
                  <MenuItem key={id} value={id}>
                    {id}
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>

          {/* Parameter toggles (Req 13.6) */}
          <Grid size={{ xs: 12, sm: 8 }}>
            <Typography variant="body2" color="text.secondary" gutterBottom>
              Parameters
            </Typography>
            <FormGroup row>
              {ALL_PARAMETERS.map((param) => (
                <FormControlLabel
                  key={param}
                  control={
                    <Checkbox
                      checked={visibleParams.has(param)}
                      onChange={() => toggleParam(param)}
                      size="small"
                    />
                  }
                  label={`${param}${PARAMETER_UNITS[param] ? ` (${PARAMETER_UNITS[param]})` : ''}`}
                />
              ))}
            </FormGroup>
          </Grid>
        </Grid>
      </Paper>

      {/* Deviation scores table (Req 13.5) */}
      {deviationScores.size > 0 && (
        <Paper variant="outlined" sx={{ p: 2 }}>
          <Typography variant="h6" gutterBottom>
            Deviation Scores vs Golden Batch ({effectiveGoldenId})
          </Typography>
          <Typography variant="body2" color="text.secondary" gutterBottom>
            RMSE deviation — lower is closer to the golden batch.
          </Typography>
          <Box sx={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
              <thead>
                <tr>
                  <th style={{ textAlign: 'left', padding: '8px', borderBottom: '1px solid #ddd' }}>
                    Batch
                  </th>
                  {ALL_PARAMETERS.filter((p) => visibleParams.has(p)).map((param) => (
                    <th
                      key={param}
                      style={{ textAlign: 'right', padding: '8px', borderBottom: '1px solid #ddd' }}
                    >
                      {param}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {[...deviationScores.entries()].map(([batchId, paramScores]) => (
                  <tr key={batchId}>
                    <td style={{ padding: '8px', borderBottom: '1px solid #eee' }}>{batchId}</td>
                    {ALL_PARAMETERS.filter((p) => visibleParams.has(p)).map((param) => {
                      const score = paramScores.get(param);
                      return (
                        <td
                          key={param}
                          style={{
                            textAlign: 'right',
                            padding: '8px',
                            borderBottom: '1px solid #eee',
                          }}
                        >
                          {score != null && !isNaN(score) ? formatNumber(score, 3) : '—'}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </Box>
        </Paper>
      )}

      <Divider />

      {/* Aligned time-series charts (Req 13.4, 13.8) */}
      <Typography variant="h6">Parameter Charts (aligned by batch day)</Typography>

      {ALL_PARAMETERS.filter((p) => visibleParams.has(p)).map((param) => {
        const { chartData, series } = buildParameterChartData(param);
        if (chartData.length === 0) return null;

        const unit = PARAMETER_UNITS[param];
        return (
          <Paper
            key={param}
            variant="outlined"
            sx={{ p: 2 }}
            ref={(el: HTMLDivElement | null) => setChartRef(param, el)}
          >
            <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1 }}>
              <Typography variant="subtitle1">
                {param}{unit ? ` (${unit})` : ''}
              </Typography>
              <ExportChartButton
                chartRef={() => chartRefs.current.get(param) ?? null}
                filename={`comparison-${param}`}
              />
            </Box>
            <Chart
              data={chartData}
              xKey="day"
              series={series}
              xLabel="Batch Day"
              yLabel={unit}
              height={300}
            />
          </Paper>
        );
      })}

      {visibleParams.size === 0 && (
        <Alert severity="info">
          No parameters selected. Use the checkboxes above to toggle parameter visibility.
        </Alert>
      )}
    </Box>
  );
}
