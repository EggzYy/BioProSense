/**
 * Training page — trigger and monitor ML model training jobs.
 *
 * Three training modes:
 * - Synthetic: train on synthetic batches, optionally filtered by scenario
 * - Real: train on real (non-synthetic) batch data
 * - Scenario-Aware: train with scenario one-hot features for multi-class awareness
 *
 * Users can select specific batches, choose scenarios, set a custom model name,
 * and configure Optuna trials.
 */

import { useState, useCallback, useMemo } from 'react';
import {
  Box,
  Typography,
  Paper,
  Button,
  Chip,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Card,
  CardContent,
  CardActions,
  Slider,
  Switch,
  FormControlLabel,
  Alert,
  CircularProgress,
  Tooltip,
  ToggleButtonGroup,
  ToggleButton,
  TextField,
  Checkbox,
  FormGroup,
  Autocomplete,
} from '@mui/material';
import {
  PlayArrow as PlayIcon,
  Refresh as RefreshIcon,
} from '@mui/icons-material';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  listModelInfo,
  listTrainingJobs,
  listTrainingBatches,
  startTrainingJob,
  getMlflowStatus,
} from '@/core/api/endpoints/training';
import { LoadingSpinner } from '@/shared/components/LoadingSpinner';
import { ErrorAlert } from '@/shared/components/ErrorAlert';
import type {
  ModelInfo,
  ModelType,
  DataSource,
  TrainingJob,
  TrainingJobStatus,
} from '@/types';

const STATUS_COLORS: Record<TrainingJobStatus, 'default' | 'info' | 'success' | 'error'> = {
  pending: 'default',
  running: 'info',
  completed: 'success',
  failed: 'error',
};

const SCENARIOS = [
  { value: 'normal', label: 'Normal Operation' },
  { value: 'spc_violation', label: 'SPC Violation' },
  { value: 'equipment_failure', label: 'Equipment Failure' },
  { value: 'contamination', label: 'Contamination Event' },
  { value: 'process_optimization', label: 'Process Optimization' },
  { value: 'golden_batch', label: 'Golden Batch' },
];

function formatDuration(start: string | null, end: string | null): string {
  if (!start) return '—';
  const s = new Date(start).getTime();
  const e = end ? new Date(end).getTime() : Date.now();
  const sec = Math.round((e - s) / 1000);
  if (sec < 60) return `${sec}s`;
  return `${Math.floor(sec / 60)}m ${sec % 60}s`;
}

export default function Training() {
  const queryClient = useQueryClient();

  // Config state
  const [dataSource, setDataSource] = useState<DataSource>('synthetic');
  const [selectedScenarios, setSelectedScenarios] = useState<string[]>([]);
  const [selectedBatchIds, setSelectedBatchIds] = useState<string[]>([]);
  const [modelName, setModelName] = useState('');
  const [nTrials, setNTrials] = useState(10);
  const [registerModel, setRegisterModel] = useState(true);

  // Queries
  const { data: models, isLoading: modelsLoading, error: modelsError } = useQuery({
    queryKey: ['training', 'models'],
    queryFn: listModelInfo,
  });

  const { data: jobs, isLoading: jobsLoading, error: jobsError, refetch: refetchJobs } = useQuery({
    queryKey: ['training', 'jobs'],
    queryFn: listTrainingJobs,
    refetchInterval: 5000,
  });

  const { data: batches } = useQuery({
    queryKey: ['training', 'batches', dataSource],
    queryFn: () => listTrainingBatches(dataSource === 'scenario_aware' ? 'synthetic' : dataSource),
  });

  const { data: mlflowStatus } = useQuery({
    queryKey: ['training', 'mlflow-status'],
    queryFn: getMlflowStatus,
    refetchInterval: 30_000,
  });
  const mlflowDown = mlflowStatus !== undefined && !mlflowStatus.reachable;

  const trainMutation = useMutation({
    mutationFn: startTrainingJob,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['training', 'jobs'] }),
  });

  // Derived
  const scenarioCounts = useMemo(() => {
    if (!batches) return {};
    const counts: Record<string, number> = {};
    for (const b of batches) {
      counts[b.scenario] = (counts[b.scenario] || 0) + 1;
    }
    return counts;
  }, [batches]);

  const filteredBatches = useMemo(() => {
    if (!batches) return [];
    if (dataSource !== 'synthetic' && dataSource !== 'scenario_aware') return batches;
    if (selectedScenarios.length === 0) return batches;
    return batches.filter((b) => selectedScenarios.includes(b.scenario));
  }, [batches, dataSource, selectedScenarios]);

  const MIN_TRAINING_BATCHES = 5;

  /** The number of batches that will actually be used for training. */
  const effectiveBatchCount = selectedBatchIds.length > 0 ? selectedBatchIds.length : filteredBatches.length;
  const insufficientBatches = effectiveBatchCount > 0 && effectiveBatchCount < MIN_TRAINING_BATCHES;

  const handleTrain = useCallback(
    (modelType: ModelType) => {
      trainMutation.mutate({
        model_type: modelType,
        data_source: dataSource,
        batch_ids: selectedBatchIds.length > 0 ? selectedBatchIds : undefined,
        scenarios: selectedScenarios.length > 0 ? selectedScenarios : undefined,
        model_name: modelName.trim() || undefined,
        n_trials: nTrials,
        register_model: registerModel,
      });
    },
    [dataSource, selectedBatchIds, selectedScenarios, modelName, nTrials, registerModel, trainMutation],
  );

  const isModelRunning = useCallback(
    (modelType: ModelType) =>
      jobs?.some(
        (j) => j.model_type === modelType && (j.status === 'pending' || j.status === 'running'),
      ) ?? false,
    [jobs],
  );

  // Reset batch selection when data source changes
  const handleDataSourceChange = useCallback(
    (_: React.MouseEvent<HTMLElement>, value: DataSource | null) => {
      if (value) {
        setDataSource(value);
        setSelectedBatchIds([]);
        setSelectedScenarios([]);
      }
    },
    [],
  );

  if (modelsLoading) return <LoadingSpinner message="Loading model info…" fullPage />;
  if (modelsError) {
    return (
      <ErrorAlert
        title="Failed to load models"
        message={modelsError instanceof Error ? modelsError.message : 'Unknown error'}
      />
    );
  }

  return (
    <Box sx={{ p: 2, display: 'flex', flexDirection: 'column', gap: 3 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <Typography variant="h5">Model Training</Typography>
        <Button startIcon={<RefreshIcon />} onClick={() => refetchJobs()} size="small">
          Refresh
        </Button>
      </Box>

      {mlflowDown && (
        <Alert severity="warning">
          MLflow tracking server is not reachable at {mlflowStatus?.tracking_uri ?? 'localhost:5000'}.
          Training jobs will fail. Start it with: <code>docker compose -f docker/docker-compose.yml up -d mlflow</code>
        </Alert>
      )}

      {trainMutation.error && (
        <Alert severity="error" onClose={() => trainMutation.reset()}>
          {trainMutation.error instanceof Error
            ? trainMutation.error.message
            : 'Failed to start training'}
        </Alert>
      )}

      {/* Data source selector */}
      <Paper variant="outlined" sx={{ p: 2 }}>
        <Typography variant="subtitle2" gutterBottom>
          Data Source
        </Typography>
        <ToggleButtonGroup
          value={dataSource}
          exclusive
          onChange={handleDataSourceChange}
          size="small"
          aria-label="Training data source"
        >
          <ToggleButton value="synthetic">Synthetic Data</ToggleButton>
          <ToggleButton value="real">Real Data</ToggleButton>
          <ToggleButton value="scenario_aware">Scenario-Aware</ToggleButton>
        </ToggleButtonGroup>

        <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
          {dataSource === 'synthetic' && 'Train on synthetic batches. Filter by scenario or pick specific batches.'}
          {dataSource === 'real' && 'Train on real (non-synthetic) batch data from production runs.'}
          {dataSource === 'scenario_aware' &&
            'Train with scenario metadata as features. The model learns to distinguish normal, SPC violation, equipment failure, contamination, and optimization batches.'}
        </Typography>
      </Paper>

      {/* Scenario filter (synthetic / scenario_aware) */}
      {(dataSource === 'synthetic' || dataSource === 'scenario_aware') && (
        <Paper variant="outlined" sx={{ p: 2 }}>
          <Typography variant="subtitle2" gutterBottom>
            Scenario Filter
          </Typography>
          <FormGroup row>
            {SCENARIOS.map((s) => (
              <FormControlLabel
                key={s.value}
                control={
                  <Checkbox
                    checked={selectedScenarios.includes(s.value)}
                    onChange={(e) => {
                      setSelectedScenarios((prev) =>
                        e.target.checked ? [...prev, s.value] : prev.filter((v) => v !== s.value),
                      );
                      setSelectedBatchIds([]);
                    }}
                    size="small"
                  />
                }
                label={
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                    {s.label}
                    <Chip label={scenarioCounts[s.value] ?? 0} size="small" variant="outlined" />
                  </Box>
                }
              />
            ))}
          </FormGroup>
          {selectedScenarios.length === 0 && (
            <Typography variant="caption" color="text.secondary">
              No filter — all scenarios included
            </Typography>
          )}
        </Paper>
      )}

      {/* Batch picker */}
      <Paper variant="outlined" sx={{ p: 2 }}>
        <Typography variant="subtitle2" gutterBottom>
          Batch Selection ({filteredBatches.length} available)
        </Typography>
        <Autocomplete
          multiple
          options={filteredBatches}
          getOptionLabel={(b) => `${b.batch_id} (${b.scenario})`}
          value={filteredBatches.filter((b) => selectedBatchIds.includes(b.batch_id))}
          onChange={(_, value) => setSelectedBatchIds(value.map((b) => b.batch_id))}
          renderInput={(params) => (
            <TextField {...params} placeholder="Pick specific batches or leave empty for all" size="small" />
          )}
          renderTags={(value, getTagProps) =>
            value.map((b, index) => (
              <Chip {...getTagProps({ index })} key={b.batch_id} label={b.batch_id} size="small" />
            ))
          }
          size="small"
          limitTags={5}
        />
        {selectedBatchIds.length === 0 && (
          <Typography variant="caption" color="text.secondary">
            All matching batches will be used for training
          </Typography>
        )}
      </Paper>

      {/* Training config */}
      <Paper variant="outlined" sx={{ p: 2 }}>
        <Typography variant="subtitle2" gutterBottom>
          Training Configuration
        </Typography>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 4, flexWrap: 'wrap' }}>
          <TextField
            label="Custom Model Name"
            value={modelName}
            onChange={(e) => setModelName(e.target.value)}
            size="small"
            placeholder="e.g. titer-spc-only-v2"
            sx={{ minWidth: 220 }}
            helperText="Used in MLflow experiment name"
          />
          <Box sx={{ minWidth: 200 }}>
            <Typography variant="body2" color="text.secondary">
              Optuna Trials: {nTrials}
            </Typography>
            <Slider
              value={nTrials}
              onChange={(_, v) => setNTrials(v as number)}
              min={5}
              max={100}
              step={5}
              size="small"
              aria-label="Number of Optuna trials"
            />
          </Box>
          <FormControlLabel
            control={
              <Switch checked={registerModel} onChange={(e) => setRegisterModel(e.target.checked)} />
            }
            label="Auto-register if threshold met"
          />
        </Box>
      </Paper>

      {/* Insufficient batch warning */}
      {insufficientBatches && (
        <Alert severity="warning">
          Training requires at least {MIN_TRAINING_BATCHES} batches, but only {effectiveBatchCount} match
          your current selection. Generate more synthetic batches or broaden your filters.
        </Alert>
      )}

      {/* Model cards */}
      <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: 2 }}>
        {models?.map((m) => (
          <ModelCard
            key={m.model_type}
            model={m}
            running={isModelRunning(m.model_type)}
            onTrain={() => handleTrain(m.model_type)}
            disabled={trainMutation.isPending || insufficientBatches || mlflowDown}
          />
        ))}
      </Box>

      {/* Job history */}
      <Typography variant="h6">Training History</Typography>
      {jobsLoading && !jobs ? (
        <LoadingSpinner message="Loading jobs…" />
      ) : jobsError ? (
        <ErrorAlert
          title="Failed to load jobs"
          message={jobsError instanceof Error ? jobsError.message : 'Unknown error'}
          onRetry={() => refetchJobs()}
        />
      ) : jobs && jobs.length > 0 ? (
        <JobsTable jobs={jobs} />
      ) : (
        <Typography variant="body2" color="text.secondary">
          No training jobs yet. Select a model above to start training.
        </Typography>
      )}
    </Box>
  );
}

/* ------------------------------------------------------------------ */
/*  Model card                                                         */
/* ------------------------------------------------------------------ */

interface ModelCardProps {
  model: ModelInfo;
  running: boolean;
  onTrain: () => void;
  disabled: boolean;
}

function ModelCard({ model, running, onTrain, disabled }: ModelCardProps) {
  return (
    <Card variant="outlined">
      <CardContent sx={{ pb: 1 }}>
        <Typography variant="subtitle1">{model.name}</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
          {model.description}
        </Typography>
        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
          <Chip label={model.algorithm} size="small" variant="outlined" />
          <Chip
            label={`${model.metric} ≥ ${model.threshold}`}
            size="small"
            color="primary"
            variant="outlined"
          />
        </Box>
      </CardContent>
      <CardActions>
        <Tooltip title={running ? 'Training in progress' : 'Start training'}>
          <span>
            <Button
              size="small"
              variant="contained"
              startIcon={running ? <CircularProgress size={16} /> : <PlayIcon />}
              onClick={onTrain}
              disabled={disabled || running}
            >
              {running ? 'Training…' : 'Train'}
            </Button>
          </span>
        </Tooltip>
      </CardActions>
    </Card>
  );
}

/* ------------------------------------------------------------------ */
/*  Jobs table                                                         */
/* ------------------------------------------------------------------ */

function JobsTable({ jobs }: { jobs: TrainingJob[] }) {
  return (
    <TableContainer component={Paper} variant="outlined">
      <Table size="small">
        <TableHead>
          <TableRow>
            <TableCell>Model</TableCell>
            <TableCell>Source</TableCell>
            <TableCell>Status</TableCell>
            <TableCell>Batches</TableCell>
            <TableCell>Duration</TableCell>
            <TableCell>Result</TableCell>
            <TableCell>Started</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {jobs.map((job) => (
            <TableRow key={job.job_id}>
              <TableCell>
                <Box>
                  <Typography variant="body2">{job.model_type}</Typography>
                  {typeof job.config.model_name === 'string' && job.config.model_name && (
                    <Typography variant="caption" color="text.secondary">
                      {job.config.model_name}
                    </Typography>
                  )}
                </Box>
              </TableCell>
              <TableCell>
                <Chip
                  label={String(job.config.data_source ?? 'synthetic')}
                  size="small"
                  variant="outlined"
                />
              </TableCell>
              <TableCell>
                <Chip label={job.status} size="small" color={STATUS_COLORS[job.status]} />
              </TableCell>
              <TableCell>{(job.config.training_batches as number) ?? '—'}</TableCell>
              <TableCell>{formatDuration(job.started_at, job.completed_at)}</TableCell>
              <TableCell><JobResult job={job} /></TableCell>
              <TableCell>
                {job.started_at ? new Date(job.started_at).toLocaleString() : '—'}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </TableContainer>
  );
}

function JobResult({ job }: { job: TrainingJob }) {
  if (job.status === 'failed') {
    return (
      <Tooltip title={job.error ?? 'Unknown error'}>
        <Typography variant="body2" color="error" noWrap sx={{ maxWidth: 200 }}>
          {job.error ?? 'Failed'}
        </Typography>
      </Tooltip>
    );
  }
  if (!job.result) return <Typography variant="body2" color="text.secondary">—</Typography>;

  const r2 = job.result.r2 as number | undefined;
  const rmse = job.result.rmse as number | undefined;
  const registered = job.result.registered as boolean | undefined;

  return (
    <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
      {r2 != null && <Chip label={`R² ${r2.toFixed(4)}`} size="small" color="primary" variant="outlined" />}
      {rmse != null && <Chip label={`RMSE ${rmse.toFixed(4)}`} size="small" variant="outlined" />}
      {registered && <Chip label="Registered" size="small" color="success" />}
    </Box>
  );
}
