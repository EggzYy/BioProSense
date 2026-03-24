/**
 * BatchDetail page — displays batch summary stats and time-series charts
 * for all critical process parameters.
 *
 * Req 13.1 (summary stats), 13.2 (time-series charts), 14.1 (predict titer button).
 */

import { useMemo } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import {
  Box,
  Typography,
  Paper,
  Grid,
  Chip,
  Button,
  Divider,
} from '@mui/material';
import ArrowBackIcon from '@mui/icons-material/ArrowBack';
import TrendingUpIcon from '@mui/icons-material/TrendingUp';
import { LoadingSpinner } from '@/shared/components/LoadingSpinner';
import { ErrorAlert } from '@/shared/components/ErrorAlert';
import { PrintButton } from '@/shared/components/PrintButton';
import { ParameterChart } from '../components/ParameterChart';
import { useBatch, useProcessData } from '../hooks/useBatches';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { logAuditEvent } from '@/core/api/endpoints/audit';
import { formatDate, formatTiter, formatVCD, formatPercentage } from '@/shared/utils/formatters';

/** The critical parameters we chart on the detail page. */
const CHART_GROUPS: { title: string; params: string[] }[] = [
  { title: 'Cell Growth', params: ['VCD', 'titer'] },
  { title: 'Environment', params: ['pH', 'DO', 'temperature'] },
  { title: 'Nutrients & Metabolites', params: ['glucose', 'lactate'] },
];

export default function BatchDetail() {
  const { batchId } = useParams<{ batchId: string }>();
  const navigate = useNavigate();
  const { canExportData } = usePermissions();

  const {
    data: batch,
    isLoading: batchLoading,
    isError: batchError,
    error: batchErr,
    refetch: refetchBatch,
  } = useBatch(batchId);

  const {
    data: processData,
    isLoading: pdLoading,
    isError: pdError,
    error: pdErr,
    refetch: refetchPD,
  } = useProcessData(batchId);

  const isLoading = batchLoading || pdLoading;

  // Derive summary metrics from batch metadata
  const summary = useMemo(() => {
    if (!batch) return null;

    const start = new Date(batch.start_date);
    const end = batch.end_date ? new Date(batch.end_date) : null;
    const durationDays = end
      ? Math.round((end.getTime() - start.getTime()) / (1000 * 60 * 60 * 24))
      : null;

    // Peak VCD from parameter_stats if available
    const peakVCD = batch.parameter_stats?.VCD?.max ?? null;

    return { durationDays, peakVCD };
  }, [batch]);

  const isInProgress = batch?.quality_status === 'pending' || !batch?.end_date;

  if (isLoading && !batch) {
    return <LoadingSpinner message="Loading batch details…" fullPage />;
  }

  if (batchError) {
    return (
      <ErrorAlert
        title="Failed to load batch"
        message={batchErr instanceof Error ? batchErr.message : 'An unexpected error occurred'}
        onRetry={() => refetchBatch()}
      />
    );
  }

  if (!batch) {
    return <ErrorAlert title="Batch not found" message={`No batch found with ID "${batchId}".`} />;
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
          {batch.batch_id}
        </Typography>
        <Chip
          label={batch.quality_status}
          color={
            batch.quality_status === 'released'
              ? 'success'
              : batch.quality_status === 'rejected'
                ? 'error'
                : 'default'
          }
          size="small"
        />
        {batch.is_synthetic && (
          <Chip label="Synthetic" size="small" variant="outlined" color="info" />
        )}
        {canExportData && (
          <PrintButton
            onPrint={() => {
              logAuditEvent({
                action: 'print_view',
                entity_type: 'batch_detail',
                entity_id: batch.batch_id,
              });
            }}
          />
        )}
      </Box>

      {/* Summary cards */}
      <Grid container spacing={2}>
        <SummaryCard label="Product" value={batch.product} />
        <SummaryCard label="Facility" value={batch.facility} />
        <SummaryCard label="Start Date" value={formatDate(batch.start_date)} />
        <SummaryCard
          label="Duration"
          value={summary?.durationDays != null ? `${summary.durationDays} days` : 'In progress'}
        />
        <SummaryCard label="Final Titer" value={formatTiter(batch.final_titer_g_l)} />
        <SummaryCard
          label="Peak VCD"
          value={summary?.peakVCD != null ? formatVCD(summary.peakVCD) : '—'}
        />
        <SummaryCard
          label="Viability"
          value={formatPercentage(batch.final_viability_pct)}
        />
        <SummaryCard label="Quality" value={batch.quality_status} />
      </Grid>

      {/* Predict Titer button for in-progress batches (Req 14.1) */}
      {isInProgress && (
        <Box className="no-print">
          <Button
            variant="contained"
            startIcon={<TrendingUpIcon />}
            onClick={() => navigate(`/bioprocess/predictions?batch=${batch.batch_id}`)}
          >
            Predict Titer
          </Button>
        </Box>
      )}

      <Divider />

      {/* Time-series charts */}
      {pdError && (
        <ErrorAlert
          title="Failed to load process data"
          message={pdErr instanceof Error ? pdErr.message : 'Could not load time-series data'}
          onRetry={() => refetchPD()}
        />
      )}

      {processData && processData.length > 0 && (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
          <Typography variant="h6">Process Parameters</Typography>
          {CHART_GROUPS.map((group) => (
            <Paper key={group.title} variant="outlined" sx={{ p: 2 }}>
              <ParameterChart
                data={processData}
                parameters={group.params}
                title={group.title}
                height={280}
              />
            </Paper>
          ))}
        </Box>
      )}

      {processData && processData.length === 0 && !pdLoading && (
        <Typography color="text.secondary">No process data available for this batch.</Typography>
      )}
    </Box>
  );
}

/** Small summary stat card. */
function SummaryCard({ label, value }: { label: string; value: string }) {
  return (
    <Grid size={{ xs: 6, sm: 3 }}>
      <Paper variant="outlined" sx={{ p: 1.5 }}>
        <Typography variant="caption" color="text.secondary">
          {label}
        </Typography>
        <Typography variant="body1" fontWeight={500}>
          {value}
        </Typography>
      </Paper>
    </Grid>
  );
}
