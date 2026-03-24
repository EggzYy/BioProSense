import { useState, useEffect, useMemo, useCallback, useRef } from 'react';
import {
  Box,
  Typography,
  Chip,
  Checkbox,
  Button,
  IconButton,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogContentText,
  DialogActions,
} from '@mui/material';
import DownloadIcon from '@mui/icons-material/Download';
import DeleteIcon from '@mui/icons-material/Delete';
import { useNavigate } from 'react-router-dom';
import { PrintButton } from '@/shared/components/PrintButton';
import { DataTable, type Column, type SortDirection } from '@/shared/components/DataTable';
import { LoadingSpinner } from '@/shared/components/LoadingSpinner';
import { ErrorAlert } from '@/shared/components/ErrorAlert';
import { BatchFilters } from '../components/BatchFilters';
import { useBatches, useDeleteBatch } from '../hooks/useBatches';
import { useBatchStore } from '../stores/batchStore';
import { useAuth } from '@/core/auth/useAuth';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { formatDate, formatTiter } from '@/shared/utils/formatters';
import { exportBatchesToCsv } from '@/shared/utils/exportUtils';
import { logAuditEvent } from '@/core/api/endpoints/audit';
import type { Batch, QualityStatus } from '@/types';
import type { BatchListParams } from '@/core/api/endpoints/batches';

const PAGE_SIZE = 25;

const statusColorMap: Record<QualityStatus, 'default' | 'success' | 'error' | 'warning' | 'info'> = {
  pending: 'default',
  released: 'success',
  rejected: 'error',
  under_review: 'warning',
  completed: 'info',
};

const statusLabelMap: Record<QualityStatus, string> = {
  pending: 'Pending',
  released: 'Released',
  rejected: 'Rejected',
  under_review: 'Under Review',
  completed: 'Completed',
};


const baseColumns: Column<Batch>[] = [
  { id: 'batch_id', label: 'Batch ID', sortable: true, minWidth: 140 },
  { id: 'product', label: 'Product', sortable: false, minWidth: 100 },
  {
    id: 'start_date',
    label: 'Start Date',
    sortable: true,
    minWidth: 130,
    render: (row) => formatDate(row.start_date),
  },
  {
    id: 'quality_status',
    label: 'Status',
    sortable: false,
    minWidth: 120,
    render: (row) => (
      <Box sx={{ display: 'flex', gap: 0.5, alignItems: 'center' }}>
        <Chip
          label={statusLabelMap[row.quality_status] ?? row.quality_status}
          color={statusColorMap[row.quality_status] ?? 'default'}
          size="small"
        />
        {row.is_synthetic && (
          <Chip label="Synthetic" size="small" variant="outlined" color="info" />
        )}
      </Box>
    ),
  },
  {
    id: 'final_titer_g_l',
    label: 'Final Titer',
    sortable: true,
    align: 'right',
    minWidth: 110,
    render: (row) => formatTiter(row.final_titer_g_l),
  },
];

/** Reset page to 0 whenever store filters change. */
function usePageState(initial: number) {
  const [page, setPage] = useState(initial);
  const filters = useBatchStore((s) => s.filters);
  const prevFiltersRef = useRef(filters);

  // Reset page when filters change (derived state pattern)
  if (prevFiltersRef.current !== filters) {
    prevFiltersRef.current = filters;
    if (page !== 0) {
      setPage(0);
    }
  }

  return [page, setPage] as const;
}

export default function BatchList() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { canExportData } = usePermissions();
  const { filters, sortBy, sortOrder, setSort, selectedBatchIds, toggleBatchSelection, clearSelection } = useBatchStore();
  const [currentPage, setCurrentPage] = usePageState(0);
  const deleteMutation = useDeleteBatch();
  const [deleteTarget, setDeleteTarget] = useState<string | null>(null);

  const handleDeleteClick = useCallback((e: React.MouseEvent, batchId: string) => {
    e.stopPropagation();
    setDeleteTarget(batchId);
  }, []);

  const handleDeleteConfirm = useCallback(() => {
    if (deleteTarget) {
      deleteMutation.mutate(deleteTarget);
      setDeleteTarget(null);
    }
  }, [deleteTarget, deleteMutation]);

  const checkboxColumn: Column<Batch> = useMemo(
    () => ({
      id: '_select' as keyof Batch & string,
      label: '',
      sortable: false,
      minWidth: 50,
      render: (row: Batch) => (
        <Checkbox
          checked={selectedBatchIds.includes(row.batch_id)}
          onClick={(e) => {
            e.stopPropagation();
            toggleBatchSelection(row.batch_id);
          }}
          size="small"
          slotProps={{ input: { 'aria-label': `Select ${row.batch_id}` } }}
        />
      ),
    }),
    [selectedBatchIds, toggleBatchSelection],
  );

  const columns = useMemo(() => [checkboxColumn, ...baseColumns, {
    id: '_actions' as keyof Batch & string,
    label: '',
    sortable: false,
    minWidth: 50,
    align: 'center' as const,
    render: (row: Batch) => (
      <IconButton
        size="small"
        color="error"
        onClick={(e) => handleDeleteClick(e, row.batch_id)}
        aria-label={`Delete batch ${row.batch_id}`}
      >
        <DeleteIcon fontSize="small" />
      </IconButton>
    ),
  }], [checkboxColumn, handleDeleteClick]);

  const params: BatchListParams = useMemo(
    () => ({
      page: currentPage + 1, // API is 1-indexed, DataTable is 0-indexed
      limit: PAGE_SIZE,
      facility: filters.facility || undefined,
      product: filters.product || undefined,
      start_date: filters.dateRange.start || undefined,
      end_date: filters.dateRange.end || undefined,
      show_synthetic: filters.showSynthetic,
      sort_by: sortBy || undefined,
      sort_order: sortOrder || undefined,
    }),
    [currentPage, filters, sortBy, sortOrder],
  );

  const { data, isLoading, isError, error, refetch } = useBatches(params);

  const batches = data?.batches ?? [];
  const total = data?.meta?.total ?? 0;

  const rangeStart = total === 0 ? 0 : currentPage * PAGE_SIZE + 1;
  const rangeEnd = Math.min((currentPage + 1) * PAGE_SIZE, total);

  const handlePageChange = useCallback(
    (newPage: number) => setCurrentPage(newPage),
    [setCurrentPage],
  );

  const handleSortChange = useCallback(
    (column: keyof Batch & string, direction: SortDirection) => {
      setSort(column, direction);
      setCurrentPage(0);
    },
    [setSort, setCurrentPage],
  );

  const handleRowClick = useCallback(
    (row: Batch) => navigate(`/bioprocess/batches/${row.batch_id}`),
    [navigate],
  );

  const handleExportCsv = useCallback(() => {
    exportBatchesToCsv(batches, {
      username: user?.username ?? 'unknown',
      filters,
      totalCount: total,
    });
    logAuditEvent({
      action: 'export_csv',
      entity_type: 'batch_list',
      details: {
        filters,
        batch_count: batches.length,
        total_count: total,
      },
    });
  }, [batches, user, filters, total]);

  if (isLoading && !data) {
    return <LoadingSpinner message="Loading batches…" fullPage />;
  }

  if (isError) {
    return (
      <ErrorAlert
        title="Failed to load batches"
        message={error instanceof Error ? error.message : 'An unexpected error occurred'}
        onRetry={() => refetch()}
      />
    );
  }

  return (
    <Box sx={{ p: 2, display: 'flex', flexDirection: 'column', gap: 2 }}>
      <Typography variant="h5">Batches</Typography>

      <Box className="no-print">
        <BatchFilters />
      </Box>

      {selectedBatchIds.length > 0 && (
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 2 }} className="no-print">
          <Typography variant="body2" color="text.secondary">
            {selectedBatchIds.length} {selectedBatchIds.length === 1 ? 'batch' : 'batches'} selected
          </Typography>
          <Button
            variant="contained"
            size="small"
            disabled={selectedBatchIds.length < 2 || selectedBatchIds.length > 5}
            onClick={() =>
              navigate(`/bioprocess/comparison?batches=${selectedBatchIds.join(',')}`)
            }
          >
            Compare Batches
          </Button>
          <Button variant="outlined" size="small" onClick={clearSelection}>
            Clear Selection
          </Button>
        </Box>
      )}

      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <Typography variant="body2" color="text.secondary">
          {total === 0
            ? 'No batches found'
            : `Showing ${rangeStart}\u2013${rangeEnd} of ${total} batches`}
        </Typography>
        <Box sx={{ display: 'flex', gap: 1 }}>
          {canExportData && (
            <Button
              variant="outlined"
              size="small"
              startIcon={<DownloadIcon />}
              onClick={handleExportCsv}
              disabled={batches.length === 0}
              className="no-print"
            >
              Export to CSV
            </Button>
          )}
          {canExportData && (
            <PrintButton
              onPrint={() => {
                logAuditEvent({
                  action: 'print_view',
                  entity_type: 'batch_list',
                  details: { filters, batch_count: batches.length },
                });
              }}
            />
          )}
        </Box>
      </Box>

      <DataTable<Batch>
        columns={columns}
        rows={batches}
        getRowKey={(row) => row.batch_id}
        onRowClick={handleRowClick}
        serverSide
        totalCount={total}
        page={currentPage}
        rowsPerPage={PAGE_SIZE}
        onPageChange={handlePageChange}
        onSortChange={handleSortChange}
        defaultSortColumn={sortBy as keyof Batch & string}
        defaultSortDirection={sortOrder}
        rowsPerPageOptions={[25]}
      />

      <Dialog open={deleteTarget !== null} onClose={() => setDeleteTarget(null)}>
        <DialogTitle>Delete Batch</DialogTitle>
        <DialogContent>
          <DialogContentText>
            Are you sure you want to delete batch <strong>{deleteTarget}</strong>?
            This will permanently remove the batch and all its process data.
          </DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDeleteTarget(null)}>Cancel</Button>
          <Button
            onClick={handleDeleteConfirm}
            color="error"
            variant="contained"
            disabled={deleteMutation.isPending}
          >
            {deleteMutation.isPending ? 'Deleting…' : 'Delete'}
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
}
