import {
  useState,
  useRef,
  useMemo,
  useCallback,
  useEffect,
  type ReactNode,
  type KeyboardEvent,
} from 'react';
import {
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TableSortLabel,
  TablePagination,
  Paper,
  Typography,
  Box,
} from '@mui/material';

/**
 * Threshold above which virtual scrolling is enabled (Req 20.5).
 * Below this count every row is rendered normally.
 */
const VIRTUAL_SCROLL_THRESHOLD = 100;
const ROW_HEIGHT = 41; // MUI dense table row height in px
const OVERSCAN = 5; // extra rows rendered above/below viewport

export type SortDirection = 'asc' | 'desc';

export interface Column<T> {
  /** Unique key matching a property on the row data */
  id: keyof T & string;
  /** Column header label */
  label: string;
  /** Whether this column is sortable */
  sortable?: boolean;
  /** Custom cell renderer */
  render?: (row: T) => ReactNode;
  /** Text alignment */
  align?: 'left' | 'center' | 'right';
  /** Min width in px */
  minWidth?: number;
}

export interface DataTableProps<T> {
  /** Column definitions */
  columns: Column<T>[];
  /** Row data */
  rows: T[];
  /** Unique key extractor for each row */
  getRowKey: (row: T) => string | number;
  /** Title displayed above the table */
  title?: string;
  /** Rows per page options */
  rowsPerPageOptions?: number[];
  /** Default rows per page */
  defaultRowsPerPage?: number;
  /** Default sort column */
  defaultSortColumn?: keyof T & string;
  /** Default sort direction */
  defaultSortDirection?: SortDirection;
  /** Callback when a row is clicked */
  onRowClick?: (row: T) => void;
  /** Whether to use server-side pagination (disables client-side) */
  serverSide?: boolean;
  /** Total row count for server-side pagination */
  totalCount?: number;
  /** Current page for server-side pagination (0-indexed) */
  page?: number;
  /** Rows per page for server-side pagination */
  rowsPerPage?: number;
  /** Callback for server-side page change */
  onPageChange?: (page: number) => void;
  /** Callback for server-side rows-per-page change */
  onRowsPerPageChange?: (rowsPerPage: number) => void;
  /** Callback for server-side sort change */
  onSortChange?: (column: keyof T & string, direction: SortDirection) => void;
  /**
   * Enable virtual scrolling when row count exceeds VIRTUAL_SCROLL_THRESHOLD.
   * Renders only visible rows for large datasets (Req 20.5).
   * Max height of the scrollable area in px (default 600).
   */
  virtualScrollHeight?: number;
}

function defaultComparator<T>(a: T, b: T, orderBy: keyof T): number {
  const aVal = a[orderBy];
  const bVal = b[orderBy];
  if (bVal == null) return -1;
  if (aVal == null) return 1;
  if (bVal < aVal) return 1;
  if (bVal > aVal) return -1;
  return 0;
}

export function DataTable<T>({
  columns,
  rows,
  getRowKey,
  title,
  rowsPerPageOptions = [10, 25, 50],
  defaultRowsPerPage = 25,
  defaultSortColumn,
  defaultSortDirection = 'asc',
  onRowClick,
  serverSide = false,
  totalCount,
  page: controlledPage,
  rowsPerPage: controlledRowsPerPage,
  onPageChange,
  onRowsPerPageChange,
  onSortChange,
  virtualScrollHeight = 600,
}: DataTableProps<T>) {
  const [localPage, setLocalPage] = useState(0);
  const [localRowsPerPage, setLocalRowsPerPage] = useState(defaultRowsPerPage);
  const [sortColumn, setSortColumn] = useState<(keyof T & string) | undefined>(defaultSortColumn);
  const [sortDirection, setSortDirection] = useState<SortDirection>(defaultSortDirection);

  // Virtual scroll state
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const [scrollTop, setScrollTop] = useState(0);

  const page = serverSide ? (controlledPage ?? 0) : localPage;
  const rowsPerPage = serverSide ? (controlledRowsPerPage ?? defaultRowsPerPage) : localRowsPerPage;

  const handleSort = useCallback(
    (column: keyof T & string) => {
      const isAsc = sortColumn === column && sortDirection === 'asc';
      const newDir: SortDirection = isAsc ? 'desc' : 'asc';
      setSortColumn(column);
      setSortDirection(newDir);
      onSortChange?.(column, newDir);
    },
    [sortColumn, sortDirection, onSortChange],
  );

  const handlePageChange = useCallback(
    (_: unknown, newPage: number) => {
      if (serverSide) {
        onPageChange?.(newPage);
      } else {
        setLocalPage(newPage);
      }
    },
    [serverSide, onPageChange],
  );

  const handleRowsPerPageChange = useCallback(
    (event: React.ChangeEvent<HTMLInputElement>) => {
      const value = parseInt(event.target.value, 10);
      if (serverSide) {
        onRowsPerPageChange?.(value);
        onPageChange?.(0);
      } else {
        setLocalRowsPerPage(value);
        setLocalPage(0);
      }
    },
    [serverSide, onRowsPerPageChange, onPageChange],
  );

  const displayedRows = useMemo(() => {
    if (serverSide) return rows;

    const sorted = [...rows];
    if (sortColumn) {
      const dir = sortDirection === 'asc' ? 1 : -1;
      sorted.sort((a, b) => dir * defaultComparator(a, b, sortColumn));
    }
    return sorted.slice(page * rowsPerPage, page * rowsPerPage + rowsPerPage);
  }, [rows, serverSide, sortColumn, sortDirection, page, rowsPerPage]);

  const count = serverSide ? (totalCount ?? rows.length) : rows.length;

  // ---------------------------------------------------------------------------
  // Virtual scrolling logic (Req 20.5)
  // ---------------------------------------------------------------------------
  const useVirtual = displayedRows.length > VIRTUAL_SCROLL_THRESHOLD;

  const handleScroll = useCallback(() => {
    if (scrollContainerRef.current) {
      setScrollTop(scrollContainerRef.current.scrollTop);
    }
  }, []);

  // Attach scroll listener when virtual scrolling is active
  useEffect(() => {
    const el = scrollContainerRef.current;
    if (!useVirtual || !el) return;
    el.addEventListener('scroll', handleScroll, { passive: true });
    return () => el.removeEventListener('scroll', handleScroll);
  }, [useVirtual, handleScroll]);

  const { visibleRows, topPad, bottomPad } = useMemo(() => {
    if (!useVirtual) {
      return { visibleRows: displayedRows, topPad: 0, bottomPad: 0 };
    }
    const totalHeight = displayedRows.length * ROW_HEIGHT;
    const startIdx = Math.max(0, Math.floor(scrollTop / ROW_HEIGHT) - OVERSCAN);
    const visibleCount = Math.ceil(virtualScrollHeight / ROW_HEIGHT) + 2 * OVERSCAN;
    const endIdx = Math.min(displayedRows.length, startIdx + visibleCount);

    return {
      visibleRows: displayedRows.slice(startIdx, endIdx),
      topPad: startIdx * ROW_HEIGHT,
      bottomPad: Math.max(0, totalHeight - endIdx * ROW_HEIGHT),
    };
  }, [useVirtual, displayedRows, scrollTop, virtualScrollHeight]);

  // ---------------------------------------------------------------------------
  // Row renderer (shared between virtual and normal modes)
  // ---------------------------------------------------------------------------
  const renderRow = useCallback(
    (row: T) => (
      <TableRow
        key={getRowKey(row)}
        hover={!!onRowClick}
        onClick={onRowClick ? () => onRowClick(row) : undefined}
        onKeyDown={
          onRowClick
            ? (e: KeyboardEvent<HTMLTableRowElement>) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  onRowClick(row);
                }
              }
            : undefined
        }
        tabIndex={onRowClick ? 0 : undefined}
        role={onRowClick ? 'button' : undefined}
        aria-label={onRowClick ? `View details for row ${getRowKey(row)}` : undefined}
        sx={
          onRowClick
            ? {
                cursor: 'pointer',
                '&:focus-visible': {
                  outline: '2px solid #005a4e',
                  outlineOffset: '-2px',
                },
              }
            : undefined
        }
      >
        {columns.map((col) => (
          <TableCell key={col.id} align={col.align ?? 'left'}>
            {col.render ? col.render(row) : String(row[col.id] ?? '')}
          </TableCell>
        ))}
      </TableRow>
    ),
    [columns, getRowKey, onRowClick],
  );

  return (
    <Paper variant="outlined">
      {title && (
        <Box sx={{ px: 2, pt: 2 }}>
          <Typography variant="h6">{title}</Typography>
        </Box>
      )}
      <TableContainer
        ref={useVirtual ? scrollContainerRef : undefined}
        sx={useVirtual ? { maxHeight: virtualScrollHeight, overflow: 'auto' } : undefined}
      >
        <Table size="small">
          <TableHead>
            <TableRow>
              {columns.map((col) => (
                <TableCell
                  key={col.id}
                  align={col.align ?? 'left'}
                  sx={{ fontWeight: 600, minWidth: col.minWidth }}
                >
                  {col.sortable !== false ? (
                    <TableSortLabel
                      active={sortColumn === col.id}
                      direction={sortColumn === col.id ? sortDirection : 'asc'}
                      onClick={() => handleSort(col.id)}
                    >
                      {col.label}
                    </TableSortLabel>
                  ) : (
                    col.label
                  )}
                </TableCell>
              ))}
            </TableRow>
          </TableHead>
          <TableBody>
            {displayedRows.length === 0 ? (
              <TableRow>
                <TableCell colSpan={columns.length} align="center">
                  <Typography variant="body2" color="text.secondary" sx={{ py: 4 }}>
                    No data available
                  </Typography>
                </TableCell>
              </TableRow>
            ) : (
              <>
                {topPad > 0 && (
                  <TableRow>
                    <TableCell
                      colSpan={columns.length}
                      sx={{ p: 0, border: 0, height: topPad }}
                    />
                  </TableRow>
                )}
                {visibleRows.map(renderRow)}
                {bottomPad > 0 && (
                  <TableRow>
                    <TableCell
                      colSpan={columns.length}
                      sx={{ p: 0, border: 0, height: bottomPad }}
                    />
                  </TableRow>
                )}
              </>
            )}
          </TableBody>
        </Table>
      </TableContainer>
      <TablePagination
        component="div"
        count={count}
        page={page}
        onPageChange={handlePageChange}
        rowsPerPage={rowsPerPage}
        onRowsPerPageChange={handleRowsPerPageChange}
        rowsPerPageOptions={rowsPerPageOptions}
      />
    </Paper>
  );
}
