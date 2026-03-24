/**
 * Predictions page — tabbed interface for on-demand ML predictions.
 *
 * Supports titer, viability, impurity, and downstream yield predictions
 * for a selected batch. Reads batch from URL query param.
 *
 * Req 14.1 (predict titer button), 14.7 (all prediction types), 14.9 (audit trail).
 */

import { useState, useCallback } from 'react';
import { useSearchParams, useNavigate } from 'react-router-dom';
import {
  Box,
  Typography,
  Paper,
  Chip,
  Button,
  Tabs,
  Tab,
  Autocomplete,
  TextField,
} from '@mui/material';
import ArrowBackIcon from '@mui/icons-material/ArrowBack';
import { LoadingSpinner } from '@/shared/components/LoadingSpinner';
import { ErrorAlert } from '@/shared/components/ErrorAlert';
import { PredictionForm, type PredictionType } from '../components/PredictionForm';
import { useBatch, useBatches } from '../hooks/useBatches';

const PREDICTION_TABS: { label: string; type: PredictionType }[] = [
  { label: 'Titer', type: 'titer' },
  { label: 'Viability', type: 'viability' },
  { label: 'Impurity', type: 'impurity' },
  { label: 'Downstream Yield', type: 'yield' },
];

export default function Predictions() {
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const batchId = searchParams.get('batch') ?? undefined;

  const [tabIndex, setTabIndex] = useState(0);

  const {
    data: batch,
    isLoading: batchLoading,
    isError: batchError,
    error: batchErr,
    refetch: refetchBatch,
  } = useBatch(batchId);

  const handleTabChange = useCallback((_: React.SyntheticEvent, newValue: number) => {
    setTabIndex(newValue);
  }, []);

  const handleBatchSelect = useCallback(
    (selectedBatchId: string) => {
      setSearchParams({ batch: selectedBatchId });
    },
    [setSearchParams],
  );

  // No batch selected — show batch selector
  if (!batchId) {
    return (
      <Box sx={{ p: 2, display: 'flex', flexDirection: 'column', gap: 3 }}>
        <Typography variant="h5">Predictions</Typography>
        <BatchSelector onSelect={handleBatchSelect} />
      </Box>
    );
  }

  // Loading batch data
  if (batchLoading && !batch) {
    return <LoadingSpinner message="Loading batch details…" fullPage />;
  }

  // Error loading batch
  if (batchError) {
    return (
      <ErrorAlert
        title="Failed to load batch"
        message={
          batchErr instanceof Error
            ? batchErr.message
            : 'An unexpected error occurred'
        }
        onRetry={() => refetchBatch()}
      />
    );
  }

  // Batch not found
  if (!batch) {
    return (
      <ErrorAlert
        title="Batch not found"
        message={`No batch found with ID "${batchId}".`}
      />
    );
  }

  const currentType = PREDICTION_TABS[tabIndex].type;

  return (
    <Box sx={{ p: 2, display: 'flex', flexDirection: 'column', gap: 3 }}>
      {/* Header */}
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>
        <Button
          startIcon={<ArrowBackIcon />}
          onClick={() => navigate(`/bioprocess/batches/${batch.batch_id}`)}
          size="small"
        >
          Batch Detail
        </Button>
        <Typography variant="h5" sx={{ flexGrow: 1 }}>
          Predictions — {batch.batch_id}
        </Typography>
        <Chip label={batch.product} size="small" variant="outlined" />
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
      </Box>

      {/* Prediction type tabs (Req 14.7) */}
      <Paper variant="outlined">
        <Tabs
          value={tabIndex}
          onChange={handleTabChange}
          aria-label="Prediction type tabs"
          variant="scrollable"
          scrollButtons="auto"
        >
          {PREDICTION_TABS.map((tab) => (
            <Tab key={tab.type} label={tab.label} />
          ))}
        </Tabs>
      </Paper>

      {/* Active prediction form */}
      <PredictionForm batchId={batch.batch_id} predictionType={currentType} />
    </Box>
  );
}

/* ------------------------------------------------------------------ */
/*  Batch selector for when no batch query param is provided           */
/* ------------------------------------------------------------------ */

interface BatchSelectorProps {
  onSelect: (batchId: string) => void;
}

function BatchSelector({ onSelect }: BatchSelectorProps) {
  const { data, isLoading } = useBatches({ limit: 100 });
  const batches = data?.batches ?? [];

  return (
    <Paper variant="outlined" sx={{ p: 3, maxWidth: 500 }}>
      <Typography variant="h6" gutterBottom>
        Select a Batch
      </Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        Choose a batch to run predictions on. You can also navigate here from a
        batch detail page using the "Predict Titer" button.
      </Typography>
      <Autocomplete
        options={batches}
        getOptionLabel={(b) => `${b.batch_id} — ${b.product}`}
        loading={isLoading}
        onChange={(_, value) => {
          if (value) onSelect(value.batch_id);
        }}
        renderInput={(params) => (
          <TextField {...params} label="Batch" placeholder="Search batches…" />
        )}
      />
    </Paper>
  );
}
