/**
 * Reports page — paginated report list with role-based actions.
 *
 * Displays reports with filters for batch_id, report_type, status, and date range.
 * Actions are gated by user role:
 * - analyst/admin: Generate Report
 * - approver/admin: Sign Report (on pending reports)
 * - all authenticated: Download PDF (on completed/signed reports)
 *
 * Req 15.1, 15.2, 15.3, 15.4, 15.5, 15.6, 15.10, 15.11
 */

import { useState, useCallback } from 'react';
import {
  Box,
  Typography,
  Button,
  Chip,
  TextField,
  MenuItem,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Alert,
  CircularProgress,
} from '@mui/material';
import AddIcon from '@mui/icons-material/Add';
import DownloadIcon from '@mui/icons-material/Download';
import { DataTable, type Column } from '@/shared/components/DataTable';
import { LoadingSpinner } from '@/shared/components/LoadingSpinner';
import { ErrorAlert } from '@/shared/components/ErrorAlert';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { useDebounce } from '@/shared/hooks/useDebounce';
import { ReportSignature } from '../components/ReportSignature';
import {
  useReports,
  useReport,
  useGenerateReport,
  useDownloadReport,
} from '../hooks/useReports';
import type { ReportListParams } from '@/core/api/endpoints/reports';
import type { ReportSummary, ReportStatus, ReportType } from '@/types';

const STATUS_OPTIONS: { value: string; label: string }[] = [
  { value: '', label: 'All Statuses' },
  { value: 'pending', label: 'Pending' },
  { value: 'generating', label: 'Generating' },
  { value: 'completed', label: 'Completed' },
  { value: 'signed', label: 'Signed' },
  { value: 'failed', label: 'Failed' },
];

const TYPE_OPTIONS: { value: string; label: string }[] = [
  { value: '', label: 'All Types' },
  { value: 'batch', label: 'Batch Report' },
  { value: 'weekly_trend', label: 'Weekly Trend' },
  { value: 'monthly_dashboard', label: 'Monthly Dashboard' },
];

function statusColor(status: ReportStatus): 'default' | 'warning' | 'info' | 'success' | 'error' {
  switch (status) {
    case 'pending': return 'warning';
    case 'generating': return 'info';
    case 'completed': return 'success';
    case 'signed': return 'success';
    case 'failed': return 'error';
    default: return 'default';
  }
}

export default function Reports() {
  const { canGenerateReports, canSignReports } = usePermissions();

  // Filter state
  const [batchIdInput, setBatchIdInput] = useState('');
  const [reportType, setReportType] = useState('');
  const [status, setStatus] = useState('');
  const [page, setPage] = useState(0);
  const [rowsPerPage, setRowsPerPage] = useState(25);

  const debouncedBatchId = useDebounce(batchIdInput, 400);

  const filters: ReportListParams = {
    page: page + 1, // API is 1-indexed
    limit: rowsPerPage,
    ...(debouncedBatchId && { batch_id: debouncedBatchId }),
    ...(reportType && { report_type: reportType }),
    ...(status && { status }),
  };

  const { data, isLoading, isError, error, refetch } = useReports(filters);
  const reports = data?.reports ?? [];
  const totalCount = data?.meta?.total ?? 0;

  // Generate report dialog state
  const [generateOpen, setGenerateOpen] = useState(false);
  const [genBatchId, setGenBatchId] = useState('');
  const [genType, setGenType] = useState<string>('batch');
  const generateMutation = useGenerateReport();

  // Sign report dialog state
  const [signReportId, setSignReportId] = useState<string | null>(null);
  const { data: signReportDetail } = useReport(signReportId ?? undefined);

  // Download mutation
  const downloadMutation = useDownloadReport();

  const handleGenerate = useCallback(() => {
    if (!genBatchId.trim()) return;
    generateMutation.mutate(
      { batchId: genBatchId.trim(), reportType: genType },
      {
        onSuccess: () => {
          setGenerateOpen(false);
          setGenBatchId('');
        },
      },
    );
  }, [genBatchId, genType, generateMutation]);

  const handleDownload = useCallback(
    (reportId: string) => {
      downloadMutation.mutate({ reportId });
    },
    [downloadMutation],
  );

  const columns: Column<ReportSummary>[] = [
    { id: 'id', label: 'Report ID', minWidth: 100 },
    {
      id: 'report_type',
      label: 'Type',
      render: (row) => {
        const labels: Record<ReportType, string> = {
          batch: 'Batch',
          weekly_trend: 'Weekly Trend',
          monthly_dashboard: 'Monthly Dashboard',
        };
        return labels[row.report_type] ?? row.report_type;
      },
    },
    { id: 'batch_id', label: 'Batch', render: (row) => row.batch_id ?? '—' },
    { id: 'title', label: 'Title', minWidth: 160 },
    {
      id: 'status',
      label: 'Status',
      render: (row) => (
        <Chip label={row.status} color={statusColor(row.status)} size="small" />
      ),
    },
    {
      id: 'generated_at',
      label: 'Generated',
      render: (row) => new Date(row.generated_at).toLocaleDateString(),
    },
    {
      id: 'generated_by',
      label: 'Actions',
      sortable: false,
      render: (row) => (
        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
          {/* Download PDF — Req 15.5 */}
          {(row.status === 'completed' || row.status === 'signed') && (
            <Button
              size="small"
              startIcon={<DownloadIcon />}
              onClick={(e) => {
                e.stopPropagation();
                handleDownload(row.id);
              }}
              disabled={downloadMutation.isPending}
            >
              PDF
            </Button>
          )}
          {/* Sign Report — Req 15.6, 15.11 */}
          {canSignReports && row.status === 'completed' && (
            <Button
              size="small"
              variant="outlined"
              onClick={(e) => {
                e.stopPropagation();
                setSignReportId(row.id);
              }}
            >
              Sign
            </Button>
          )}
        </Box>
      ),
    },
  ];

  if (isLoading && reports.length === 0) {
    return <LoadingSpinner message="Loading reports…" fullPage />;
  }

  if (isError) {
    return (
      <ErrorAlert
        title="Failed to load reports"
        message={error instanceof Error ? error.message : 'An unexpected error occurred'}
        onRetry={() => refetch()}
      />
    );
  }

  return (
    <Box sx={{ p: 2, display: 'flex', flexDirection: 'column', gap: 2 }}>
      {/* Header */}
      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 1 }}>
        <Typography variant="h5">Reports</Typography>
        {canGenerateReports && (
          <Button
            variant="contained"
            startIcon={<AddIcon />}
            onClick={() => {
              generateMutation.reset();
              setGenerateOpen(true);
            }}
          >
            Generate Report
          </Button>
        )}
      </Box>

      {/* Filters */}
      <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap' }}>
        <TextField
          label="Batch ID"
          size="small"
          value={batchIdInput}
          onChange={(e) => { setBatchIdInput(e.target.value); setPage(0); }}
          sx={{ minWidth: 180 }}
        />
        <TextField
          select
          label="Report Type"
          size="small"
          value={reportType}
          onChange={(e) => { setReportType(e.target.value); setPage(0); }}
          sx={{ minWidth: 160 }}
        >
          {TYPE_OPTIONS.map((o) => (
            <MenuItem key={o.value} value={o.value}>{o.label}</MenuItem>
          ))}
        </TextField>
        <TextField
          select
          label="Status"
          size="small"
          value={status}
          onChange={(e) => { setStatus(e.target.value); setPage(0); }}
          sx={{ minWidth: 150 }}
        >
          {STATUS_OPTIONS.map((o) => (
            <MenuItem key={o.value} value={o.value}>{o.label}</MenuItem>
          ))}
        </TextField>
      </Box>

      {/* Report table */}
      <DataTable<ReportSummary>
        columns={columns}
        rows={reports}
        getRowKey={(r) => r.id}
        serverSide
        totalCount={totalCount}
        page={page}
        rowsPerPage={rowsPerPage}
        onPageChange={setPage}
        onRowsPerPageChange={(rpp) => { setRowsPerPage(rpp); setPage(0); }}
      />

      {/* Generate Report Dialog — Req 15.2, 15.3 */}
      <Dialog open={generateOpen} onClose={() => !generateMutation.isPending && setGenerateOpen(false)} maxWidth="xs" fullWidth>
        <DialogTitle>Generate Report</DialogTitle>
        <DialogContent>
          {generateMutation.isError && (
            <Alert severity="error" sx={{ mb: 2 }}>
              {generateMutation.error.message}
            </Alert>
          )}
          <TextField
            label="Batch ID"
            value={genBatchId}
            onChange={(e) => setGenBatchId(e.target.value)}
            fullWidth
            sx={{ mt: 1, mb: 2 }}
            placeholder="e.g. BATCH-001"
          />
          <TextField
            select
            label="Report Type"
            value={genType}
            onChange={(e) => setGenType(e.target.value)}
            fullWidth
          >
            <MenuItem value="batch">Batch Report</MenuItem>
            <MenuItem value="weekly_trend">Weekly Trend</MenuItem>
            <MenuItem value="monthly_dashboard">Monthly Dashboard</MenuItem>
          </TextField>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setGenerateOpen(false)} disabled={generateMutation.isPending}>
            Cancel
          </Button>
          <Button
            onClick={handleGenerate}
            variant="contained"
            disabled={!genBatchId.trim() || generateMutation.isPending}
            startIcon={generateMutation.isPending ? <CircularProgress size={16} /> : undefined}
          >
            {generateMutation.isPending ? 'Generating…' : 'Generate'}
          </Button>
        </DialogActions>
      </Dialog>

      {/* Sign Report Dialog — Req 15.6, 15.7, 15.8, 15.9 */}
      <Dialog
        open={!!signReportId}
        onClose={() => setSignReportId(null)}
        maxWidth="sm"
        fullWidth
      >
        <DialogTitle>Sign Report — {signReportId}</DialogTitle>
        <DialogContent>
          {signReportId && (
            <ReportSignature
              reportId={signReportId}
              signatures={signReportDetail?.signatures ?? []}
            />
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setSignReportId(null)}>Close</Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
}
