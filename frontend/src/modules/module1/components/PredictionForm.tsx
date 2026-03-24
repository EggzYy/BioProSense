/**
 * PredictionForm — on-demand prediction trigger with results display.
 *
 * Supports titer (with day selector), viability, impurity, and yield predictions.
 * Displays predicted values, confidence intervals, feature importance, and model version.
 *
 * Req 14.2 (day selector), 14.3 (call prediction API), 14.4 (confidence interval),
 * 14.5 (feature importance), 14.6 (model version), 14.8 (error handling).
 */

import React, { useState, useMemo, useCallback } from 'react';
import {
  Box,
  Paper,
  Typography,
  Button,
  Select,
  MenuItem,
  FormControl,
  InputLabel,
  LinearProgress,
  Chip,
  Tooltip,
  type SelectChangeEvent,
} from '@mui/material';
import ScienceIcon from '@mui/icons-material/Science';
import {
  useTiterPredictionMutation,
  useViabilityPredictionMutation,
  useImpurityClassificationMutation,
  useDownstreamYieldPredictionMutation,
} from '../hooks/usePredictions';
import { LoadingSpinner } from '@/shared/components/LoadingSpinner';
import { ErrorAlert } from '@/shared/components/ErrorAlert';
import { formatTiter, formatPercentage, formatNumber } from '@/shared/utils/formatters';
import type {
  TiterPredictionResponse,
  ViabilityForecastResponse,
  ImpurityClassificationResponse,
  DownstreamYieldResponse,
} from '@/types';

export type PredictionType = 'titer' | 'viability' | 'impurity' | 'yield';

export interface PredictionFormProps {
  batchId: string;
  predictionType: PredictionType;
}

/** Day range for titer prediction. */
const PREDICTION_DAYS = Array.from({ length: 12 }, (_, i) => i + 3); // 3–14

type PredictionResult =
  | TiterPredictionResponse
  | ViabilityForecastResponse
  | ImpurityClassificationResponse
  | DownstreamYieldResponse;

const PREDICTION_LABELS: Record<PredictionType, string> = {
  titer: 'Titer Prediction',
  viability: 'Viability Forecast',
  impurity: 'Impurity Classification',
  yield: 'Downstream Yield Prediction',
};

function PredictionFormInner({ batchId, predictionType }: PredictionFormProps) {
  const [predictionDay, setPredictionDay] = useState<number>(7);
  const [result, setResult] = useState<PredictionResult | null>(null);

  const titerMutation = useTiterPredictionMutation();
  const viabilityMutation = useViabilityPredictionMutation();
  const impurityMutation = useImpurityClassificationMutation();
  const yieldMutation = useDownstreamYieldPredictionMutation();

  const activeMutation = useMemo(() => {
    switch (predictionType) {
      case 'titer':
        return titerMutation;
      case 'viability':
        return viabilityMutation;
      case 'impurity':
        return impurityMutation;
      case 'yield':
        return yieldMutation;
    }
  }, [predictionType, titerMutation, viabilityMutation, impurityMutation, yieldMutation]);

  const isLoading = activeMutation.isPending;
  const error = activeMutation.error;

  const handleDayChange = useCallback((e: SelectChangeEvent<number>) => {
    setPredictionDay(Number(e.target.value));
  }, []);

  const handlePredict = useCallback(() => {
    setResult(null);

    if (predictionType === 'titer') {
      titerMutation.mutate(
        { batchId, predictionDay },
        { onSuccess: (data) => setResult(data) },
      );
    } else if (predictionType === 'viability') {
      viabilityMutation.mutate(
        { batchId, currentDay: predictionDay },
        { onSuccess: (data) => setResult(data) },
      );
    } else if (predictionType === 'impurity') {
      impurityMutation.mutate(
        { batchId, predictionDay },
        { onSuccess: (data) => setResult(data) },
      );
    } else {
      yieldMutation.mutate(
        { batchId, predictionDay },
        { onSuccess: (data) => setResult(data) },
      );
    }
  }, [batchId, predictionDay, predictionType, titerMutation, viabilityMutation, impurityMutation, yieldMutation]);

  return (
    <Paper variant="outlined" sx={{ p: 2, display: 'flex', flexDirection: 'column', gap: 2 }}>
      <Typography variant="h6">{PREDICTION_LABELS[predictionType]}</Typography>

      {/* Controls */}
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>
        <FormControl size="small" sx={{ minWidth: 140 }}>
          <InputLabel id="prediction-day-label">
            {predictionType === 'viability' ? 'Current Day' : 'Prediction Day'}
          </InputLabel>
          <Select
            labelId="prediction-day-label"
            id="prediction-day-select"
            value={predictionDay}
            label={predictionType === 'viability' ? 'Current Day' : 'Prediction Day'}
            onChange={handleDayChange}
          >
            {PREDICTION_DAYS.map((d) => (
              <MenuItem key={d} value={d}>
                Day {d}
              </MenuItem>
            ))}
          </Select>
        </FormControl>
        <Button
          variant="contained"
          startIcon={<ScienceIcon />}
          onClick={handlePredict}
          disabled={isLoading}
        >
          {isLoading ? 'Predicting…' : 'Predict'}
        </Button>
      </Box>

      {/* Loading */}
      {isLoading && <LoadingSpinner message="Running prediction model…" />}

      {/* Error */}
      {error && (
        <ErrorAlert
          title="Prediction failed"
          message={error instanceof Error ? error.message : 'An unexpected error occurred. Please check your inputs and try again.'}
          onRetry={handlePredict}
        />
      )}

      {/* Results */}
      {result && !isLoading && <PredictionResults type={predictionType} result={result} />}
    </Paper>
  );
}

export const PredictionForm = React.memo(PredictionFormInner);

/* ------------------------------------------------------------------ */
/*  Result renderers                                                   */
/* ------------------------------------------------------------------ */

interface PredictionResultsProps {
  type: PredictionType;
  result: PredictionResult;
}

function PredictionResults({ type, result }: PredictionResultsProps) {
  switch (type) {
    case 'titer':
      return <TiterResults data={result as TiterPredictionResponse} />;
    case 'viability':
      return <ViabilityResults data={result as ViabilityForecastResponse} />;
    case 'impurity':
      return <ImpurityResults data={result as ImpurityClassificationResponse} />;
    case 'yield':
      return <YieldResults data={result as DownstreamYieldResponse} />;
  }
}

function TiterResults({ data }: { data: TiterPredictionResponse }) {
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
      <ResultRow label="Predicted Titer" value={formatTiter(data.predicted_titer_g_l)} />
      <ResultRow
        label="90% Confidence Interval"
        value={`${formatTiter(data.confidence_interval_90[0])} – ${formatTiter(data.confidence_interval_90[1])}`}
      />
      <ModelVersionChip version={data.model_version} />
      {data.feature_importances && (
        <FeatureImportanceChart importances={data.feature_importances} />
      )}
    </Box>
  );
}

function ViabilityResults({ data }: { data: ViabilityForecastResponse }) {
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
      <Typography variant="subtitle2">Viability Forecast</Typography>
      <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap' }}>
        {data.forecast_days.map((day, i) => (
          <Paper key={day} variant="outlined" sx={{ p: 1, minWidth: 100, textAlign: 'center' }}>
            <Typography variant="caption" color="text.secondary">Day {day}</Typography>
            <Typography variant="body2" fontWeight={500}>
              {formatPercentage(data.predicted_viability_pct[i])}
            </Typography>
            <Typography variant="caption" color="text.secondary">
              {formatPercentage(data.lower_bound[i])} – {formatPercentage(data.upper_bound[i])}
            </Typography>
          </Paper>
        ))}
      </Box>
      <ModelVersionChip version={data.model_version} />
    </Box>
  );
}

function ImpurityResults({ data }: { data: ImpurityClassificationResponse }) {
  const riskColor =
    data.risk_class === 'low' ? 'success' : data.risk_class === 'medium' ? 'warning' : 'error';

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
      <ResultRow label="Risk Class">
        <Chip label={data.risk_class} color={riskColor} size="small" />
      </ResultRow>
      <ResultRow label="Probability" value={formatPercentage(data.probability * 100)} />
      <ResultRow label="HCP Predicted" value={`${formatNumber(data.hcp_predicted_ppm)} ppm`} />
      <ResultRow
        label="Aggregates Predicted"
        value={formatPercentage(data.aggregates_predicted_pct)}
      />
      <ModelVersionChip version={data.model_version} />
    </Box>
  );
}

function YieldResults({ data }: { data: DownstreamYieldResponse }) {
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
      <ResultRow label="Predicted Yield" value={formatPercentage(data.predicted_yield_pct)} />
      <ResultRow
        label="90% Confidence Interval"
        value={`${formatPercentage(data.confidence_interval_90[0])} – ${formatPercentage(data.confidence_interval_90[1])}`}
      />
      <ResultRow label="Bottleneck Step" value={data.bottleneck_step} />
      <ModelVersionChip version={data.model_version} />
    </Box>
  );
}

/* ------------------------------------------------------------------ */
/*  Shared sub-components                                              */
/* ------------------------------------------------------------------ */

/** Key-value row for displaying a single result metric. */
function ResultRow({
  label,
  value,
  children,
}: {
  label: string;
  value?: string;
  children?: React.ReactNode;
}) {
  return (
    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
      <Typography variant="body2" color="text.secondary" sx={{ minWidth: 180 }}>
        {label}
      </Typography>
      {children ?? (
        <Typography variant="body2" fontWeight={500}>
          {value}
        </Typography>
      )}
    </Box>
  );
}

/** Small chip showing the model version. */
function ModelVersionChip({ version }: { version: string }) {
  return (
    <Box sx={{ pt: 0.5 }}>
      <Tooltip title="Model version used for this prediction">
        <Chip label={`Model: ${version}`} size="small" variant="outlined" />
      </Tooltip>
    </Box>
  );
}

/** Horizontal bar chart for feature importance scores. */
function FeatureImportanceChart({ importances }: { importances: Record<string, number> }) {
  const sorted = useMemo(
    () =>
      Object.entries(importances)
        .sort(([, a], [, b]) => b - a)
        .slice(0, 10),
    [importances],
  );

  const maxValue = sorted.length > 0 ? sorted[0][1] : 1;

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.5 }}>
      <Typography variant="subtitle2" sx={{ mt: 1 }}>
        Feature Importance
      </Typography>
      {sorted.map(([feature, score]) => (
        <Box key={feature} sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <Typography
            variant="caption"
            sx={{ minWidth: 140, textAlign: 'right', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
            title={feature}
          >
            {feature}
          </Typography>
          <LinearProgress
            variant="determinate"
            value={(score / maxValue) * 100}
            sx={{ flexGrow: 1, height: 8, borderRadius: 1 }}
          />
          <Typography variant="caption" sx={{ minWidth: 40, textAlign: 'right' }}>
            {formatNumber(score, 3)}
          </Typography>
        </Box>
      ))}
    </Box>
  );
}
