import { useState, useMemo, useCallback } from 'react';

export interface PaginationState {
  page: number;
  rowsPerPage: number;
  total: number;
}

export interface PaginationActions {
  setPage: (page: number) => void;
  setRowsPerPage: (rowsPerPage: number) => void;
  setTotal: (total: number) => void;
  goToFirst: () => void;
  goToLast: () => void;
  goToNext: () => void;
  goToPrev: () => void;
}

export interface PaginationResult extends PaginationState, PaginationActions {
  /** Total number of pages */
  pageCount: number;
  /** Whether there is a next page */
  hasNext: boolean;
  /** Whether there is a previous page */
  hasPrev: boolean;
  /** Zero-based offset for API queries */
  offset: number;
}

/**
 * Manages pagination state including page, rowsPerPage, and total.
 *
 * @param initialRowsPerPage - Rows per page (default: 25, matching Req 12.1)
 */
export function usePagination(initialRowsPerPage = 25): PaginationResult {
  const [page, setPageRaw] = useState(0);
  const [rowsPerPage, setRowsPerPageRaw] = useState(initialRowsPerPage);
  const [total, setTotal] = useState(0);

  const pageCount = useMemo(
    () => (total > 0 ? Math.ceil(total / rowsPerPage) : 0),
    [total, rowsPerPage],
  );

  const hasNext = page < pageCount - 1;
  const hasPrev = page > 0;
  const offset = page * rowsPerPage;

  const setPage = useCallback(
    (p: number) => {
      const clamped = Math.max(0, Math.min(p, Math.max(pageCount - 1, 0)));
      setPageRaw(clamped);
    },
    [pageCount],
  );

  const setRowsPerPage = useCallback((rpp: number) => {
    setRowsPerPageRaw(rpp);
    setPageRaw(0); // reset to first page on page-size change
  }, []);

  const goToFirst = useCallback(() => setPageRaw(0), []);
  const goToLast = useCallback(
    () => setPageRaw(Math.max(pageCount - 1, 0)),
    [pageCount],
  );
  const goToNext = useCallback(
    () => setPageRaw((p) => Math.min(p + 1, Math.max(pageCount - 1, 0))),
    [pageCount],
  );
  const goToPrev = useCallback(
    () => setPageRaw((p) => Math.max(p - 1, 0)),
    [],
  );

  return {
    page,
    rowsPerPage,
    total,
    pageCount,
    hasNext,
    hasPrev,
    offset,
    setPage,
    setRowsPerPage,
    setTotal,
    goToFirst,
    goToLast,
    goToNext,
    goToPrev,
  };
}
