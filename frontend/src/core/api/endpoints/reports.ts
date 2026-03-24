/** Report API endpoint functions. */

import apiClient from '@/core/api/client';
import type { ApiResponse, ReportSummary, ReportDetail, PaginationMeta } from '@/types';

export interface ReportListParams {
  page?: number;
  limit?: number;
  batch_id?: string;
  report_type?: string;
  status?: string;
  start_date?: string;
  end_date?: string;
}

export interface ReportListResult {
  reports: ReportSummary[];
  meta: PaginationMeta;
}

export async function listReports(params: ReportListParams = {}): Promise<ReportListResult> {
  const { data } = await apiClient.get<ApiResponse<ReportSummary[]>>('/api/v1/reports', {
    params,
  });
  return {
    reports: data.data ?? [],
    meta: data.meta ?? { total: 0, page: 1, limit: 25 },
  };
}

export async function getReport(reportId: string): Promise<ReportDetail> {
  const { data } = await apiClient.get<ApiResponse<ReportDetail>>(`/api/v1/reports/${reportId}`);
  if (data.success && data.data) return data.data;
  throw new Error(data.error ?? 'Failed to fetch report');
}

export async function generateReport(
  batchId: string,
  reportType: string = 'batch',
): Promise<ReportDetail> {
  const { data } = await apiClient.post<ApiResponse<ReportDetail>>('/api/v1/reports/generate', {
    batch_id: batchId,
    report_type: reportType,
  });
  if (data.success && data.data) return data.data;
  throw new Error(data.error ?? 'Report generation failed');
}

export async function signReport(reportId: string, meaning: string): Promise<ReportDetail> {
  const { data } = await apiClient.post<ApiResponse<ReportDetail>>(
    `/api/v1/reports/${reportId}/sign`,
    { meaning },
  );
  if (data.success && data.data) return data.data;
  throw new Error(data.error ?? 'Report signing failed');
}

export async function downloadReport(reportId: string): Promise<Blob> {
  const response = await apiClient.get(`/api/v1/reports/${reportId}/download`, {
    responseType: 'blob',
  });
  return response.data as Blob;
}
