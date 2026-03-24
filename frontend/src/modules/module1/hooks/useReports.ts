/**
 * useReports — React Query hooks for report management.
 *
 * Provides queries for report listing and mutations for
 * generate, sign, and download operations.
 *
 * Req 15.1
 */

import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  listReports,
  getReport,
  generateReport,
  signReport,
  downloadReport,
  type ReportListParams,
} from '@/core/api/endpoints/reports';
import type { ReportDetail } from '@/types';

const REPORT_STALE_TIME = 30_000; // 30 seconds
const REPORT_GC_TIME = 5 * 60_000; // 5 minutes

/**
 * Hook for fetching paginated report list with filtering.
 * Req 15.1
 */
export function useReports(filters: ReportListParams = {}) {
  return useQuery({
    queryKey: ['reports', filters],
    queryFn: () => listReports(filters),
    staleTime: REPORT_STALE_TIME,
    gcTime: REPORT_GC_TIME,
  });
}

/**
 * Hook for fetching a single report's detail including signatures.
 */
export function useReport(reportId: string | undefined) {
  return useQuery({
    queryKey: ['report', reportId],
    queryFn: () => getReport(reportId!),
    enabled: !!reportId,
    staleTime: REPORT_STALE_TIME,
    gcTime: REPORT_GC_TIME,
  });
}

/**
 * Mutation hook for generating a new report.
 * Invalidates the report list cache on success.
 * Req 15.2, 15.3, 15.4
 */
export function useGenerateReport() {
  const queryClient = useQueryClient();
  return useMutation<ReportDetail, Error, { batchId: string; reportType?: string }>({
    mutationFn: ({ batchId, reportType }) => generateReport(batchId, reportType),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['reports'] });
    },
  });
}

/**
 * Mutation hook for electronically signing a report.
 * Invalidates both the report list and the individual report cache.
 * Req 15.7, 15.8
 */
export function useSignReport() {
  const queryClient = useQueryClient();
  return useMutation<ReportDetail, Error, { reportId: string; meaning: string }>({
    mutationFn: ({ reportId, meaning }) => signReport(reportId, meaning),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ['reports'] });
      queryClient.setQueryData(['report', data.id], data);
    },
  });
}

/**
 * Mutation hook for downloading a report PDF.
 * Triggers a browser download on success.
 * Req 15.5
 */
export function useDownloadReport() {
  return useMutation<Blob, Error, { reportId: string; filename?: string }>({
    mutationFn: ({ reportId }) => downloadReport(reportId),
    onSuccess: (blob, { reportId, filename }) => {
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename ?? `report-${reportId}.pdf`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    },
  });
}
