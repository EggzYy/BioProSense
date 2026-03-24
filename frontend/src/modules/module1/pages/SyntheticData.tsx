/**
 * SyntheticData page — UI for generating synthetic batch data.
 *
 * Displays the SyntheticDataForm, shows progress during generation,
 * success messages with batch links, and error handling with retry.
 *
 * Req 16.1, 16.6, 16.7, 16.8, 16.9, 16.11, 16.13
 */

import { useState, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Box,
  Typography,
  Alert,
  AlertTitle,
  Button,
  LinearProgress,
  Chip,
  Paper,
  Stack,
} from '@mui/material';
import CheckCircleIcon from '@mui/icons-material/CheckCircle';
import OpenInNewIcon from '@mui/icons-material/OpenInNew';
import { ErrorAlert } from '@/shared/components/ErrorAlert';
import SyntheticDataForm from '../components/SyntheticDataForm';
import { useGenerateSynthetic } from '../hooks/useBatches';
import type { SyntheticBatchConfig, BatchGenerationResponse } from '@/types';

export default function SyntheticData() {
  const navigate = useNavigate();
  const { single, bulk } = useGenerateSynthetic();

  const [lastResults, setLastResults] = useState<BatchGenerationResponse[] | null>(null);
  const [lastError, setLastError] = useState<string | null>(null);
  const [lastConfig, setLastConfig] = useState<{
    config: SyntheticBatchConfig;
    count: number;
  } | null>(null);

  const isLoading = single.isPending || bulk.isPending;

  const handleSubmit = useCallback(
    (config: SyntheticBatchConfig, count: number) => {
      setLastResults(null);
      setLastError(null);
      setLastConfig({ config, count });

      if (count === 1) {
        single.mutate(config, {
          onSuccess: (result) => setLastResults([result]),
          onError: (err) => setLastError(err.message),
        });
      } else {
        bulk.mutate(
          { config, count },
          {
            onSuccess: (result) => setLastResults(result.batches),
            onError: (err) => setLastError(err.message),
          },
        );
      }
    },
    [single, bulk],
  );

  const handleRetry = useCallback(() => {
    if (lastConfig) {
      handleSubmit(lastConfig.config, lastConfig.count);
    }
  }, [lastConfig, handleSubmit]);

  return (
    <Box sx={{ p: 2, display: 'flex', flexDirection: 'column', gap: 3 }}>
      <Typography variant="h5">Synthetic Data Generation</Typography>
      <Typography variant="body2" color="text.secondary">
        Generate realistic bioprocess batch data for testing, ML training, and
        demonstrations.
      </Typography>

      <SyntheticDataForm onSubmit={handleSubmit} isLoading={isLoading} />

      {/* Progress indicator (Req 16.7, 16.11) */}
      {isLoading && (
        <Paper variant="outlined" sx={{ p: 2 }}>
          <Typography variant="body2" gutterBottom>
            {lastConfig && lastConfig.count > 1
              ? `Generating ${lastConfig.count} batches…`
              : 'Generating batch…'}
          </Typography>
          <LinearProgress />
        </Paper>
      )}

      {/* Error with retry (Req 16.13) */}
      {lastError && !isLoading && (
        <ErrorAlert
          title="Generation failed"
          message={lastError}
          onRetry={handleRetry}
        />
      )}

      {/* Success results (Req 16.8, 16.9) */}
      {lastResults && !isLoading && (
        <Alert
          severity="success"
          icon={<CheckCircleIcon />}
          sx={{ alignItems: 'flex-start' }}
        >
          <AlertTitle>
            {lastResults.length === 1
              ? 'Batch generated successfully'
              : `${lastResults.length} batches generated successfully`}
          </AlertTitle>

          <Stack spacing={1} sx={{ mt: 1 }}>
            {lastResults.map((r) => (
              <Box
                key={r.batch_id}
                sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}
              >
                <Chip label={r.batch_id} size="small" variant="outlined" />
                <Typography variant="caption" color="text.secondary">
                  {r.record_count.toLocaleString()} records · {r.generation_time_seconds.toFixed(1)}s
                  · seed {r.seed_used}
                </Typography>
                <Button
                  size="small"
                  endIcon={<OpenInNewIcon />}
                  onClick={() => navigate(`/bioprocess/batches/${r.batch_id}`)}
                  sx={{ textTransform: 'none' }}
                >
                  View Batch
                </Button>
              </Box>
            ))}
          </Stack>
        </Alert>
      )}
    </Box>
  );
}
