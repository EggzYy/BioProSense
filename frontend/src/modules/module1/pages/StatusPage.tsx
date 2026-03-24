/**
 * StatusPage — backend service health monitoring dashboard.
 *
 * Displays overall system status, individual service health,
 * API error rates, and backend uptime/version info.
 * Auto-refreshes every 30 seconds via useHealthStatus hook.
 *
 * Req 29.9, 29.10
 */

import { useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  CircularProgress,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from '@mui/material';
import RefreshIcon from '@mui/icons-material/Refresh';
import { useHealthStatus } from '@/core/monitoring/useHealthStatus';
import type { ServiceHealth } from '@/core/api/endpoints/health';

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function statusColor(status: string): 'success' | 'warning' | 'error' {
  if (status === 'healthy') return 'success';
  if (status === 'degraded') return 'warning';
  return 'error';
}

function formatUptime(seconds: number): string {
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const mins = Math.floor((seconds % 3600) / 60);
  if (days > 0) return `${days}d ${hours}h ${mins}m`;
  if (hours > 0) return `${hours}h ${mins}m`;
  return `${mins}m`;
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

export default function StatusPage() {
  const { health, isLoading, isError, apiErrorRate, refetch } = useHealthStatus();
  const [lastRefresh, setLastRefresh] = useState<Date>(new Date());

  const handleRefresh = () => {
    refetch();
    setLastRefresh(new Date());
  };

  if (isLoading && !health) {
    return (
      <Box sx={{ display: 'flex', justifyContent: 'center', py: 8 }}>
        <CircularProgress />
      </Box>
    );
  }

  return (
    <Box sx={{ p: 3, maxWidth: 900 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 3 }}>
        <Typography variant="h5" component="h1">
          System Status
        </Typography>
        <Button
          variant="outlined"
          startIcon={<RefreshIcon />}
          onClick={handleRefresh}
          size="small"
        >
          Refresh
        </Button>
      </Box>

      {isError && !health && (
        <Alert severity="error" sx={{ mb: 2 }}>
          Unable to reach the backend. The service may be down.
        </Alert>
      )}

      {/* Overall status */}
      {health && (
        <Card sx={{ mb: 3 }}>
          <CardContent>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, mb: 2 }}>
              <Typography variant="h6">Overall Status</Typography>
              <Chip
                label={health.status.toUpperCase()}
                color={statusColor(health.status)}
                size="small"
              />
            </Box>
            <Box sx={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
              <Typography variant="body2" color="text.secondary">
                Uptime: {formatUptime(health.uptime_seconds)}
              </Typography>
              <Typography variant="body2" color="text.secondary">
                Version: {health.version}
              </Typography>
              <Typography variant="body2" color="text.secondary">
                Last checked: {lastRefresh.toLocaleTimeString()}
              </Typography>
            </Box>
          </CardContent>
        </Card>
      )}

      {/* API Error Rate */}
      <Card sx={{ mb: 3 }}>
        <CardContent>
          <Typography variant="h6" sx={{ mb: 1 }}>API Error Rate (Last 5 min)</Typography>
          <Box sx={{ display: 'flex', gap: 4, alignItems: 'center', flexWrap: 'wrap' }}>
            <Typography variant="body2">
              Errors: {apiErrorRate.errorCount} / {apiErrorRate.totalCount} requests
            </Typography>
            <Typography variant="body2">
              Rate: {apiErrorRate.rate.toFixed(1)}%
            </Typography>
          </Box>
          {apiErrorRate.rate > 5 && (
            <Alert severity="warning" sx={{ mt: 1 }}>
              API error rate exceeds 5% threshold. Some requests are failing.
            </Alert>
          )}
        </CardContent>
      </Card>

      {/* Service details table */}
      {health && Object.keys(health.services).length > 0 && (
        <Card>
          <CardContent>
            <Typography variant="h6" sx={{ mb: 1 }}>Backend Services</Typography>
            <TableContainer>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Service</TableCell>
                    <TableCell>Status</TableCell>
                    <TableCell align="right">Latency</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {Object.entries(health.services).map(([name, svc]: [string, ServiceHealth]) => (
                    <TableRow key={name}>
                      <TableCell sx={{ textTransform: 'capitalize' }}>{name}</TableCell>
                      <TableCell>
                        <Chip
                          label={svc.status}
                          color={statusColor(svc.status)}
                          size="small"
                          variant="outlined"
                        />
                      </TableCell>
                      <TableCell align="right">{svc.latency_ms} ms</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          </CardContent>
        </Card>
      )}
    </Box>
  );
}
