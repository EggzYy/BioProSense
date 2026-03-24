/**
 * Export utilities for batch data (CSV and Excel).
 *
 * Generates CSV content with metadata headers and multi-sheet Excel workbooks,
 * then triggers browser downloads.
 */

import type { Batch, BatchDetailResponse, ProcessDataPoint } from '@/types';
import type { BatchFilters } from '@/modules/module1/stores/batchStore';
import { formatDate, formatTiter } from './formatters';
import * as XLSX from 'xlsx';

export interface ExportMetadata {
  username: string;
  filters: BatchFilters;
  totalCount: number;
}

/** Escape a CSV field value — wraps in quotes if it contains commas, quotes, or newlines. */
function escapeCsvField(value: string): string {
  if (value.includes(',') || value.includes('"') || value.includes('\n')) {
    return `"${value.replace(/"/g, '""')}"`;
  }
  return value;
}

/** Build the metadata comment rows at the top of the CSV. */
function buildMetadataRows(meta: ExportMetadata): string[] {
  const rows: string[] = [];
  rows.push(`# Export Date: ${new Date().toISOString()}`);
  rows.push(`# Exported By: ${meta.username}`);
  rows.push(`# Total Batches: ${meta.totalCount}`);

  const activeFilters: string[] = [];
  if (meta.filters.facility) activeFilters.push(`Facility=${meta.filters.facility}`);
  if (meta.filters.product) activeFilters.push(`Product=${meta.filters.product}`);
  if (meta.filters.dateRange.start) activeFilters.push(`Start Date=${meta.filters.dateRange.start}`);
  if (meta.filters.dateRange.end) activeFilters.push(`End Date=${meta.filters.dateRange.end}`);
  activeFilters.push(`Show Synthetic=${meta.filters.showSynthetic}`);

  rows.push(`# Filters: ${activeFilters.length > 0 ? activeFilters.join('; ') : 'None'}`);
  return rows;
}

const CSV_COLUMNS: { key: keyof Batch; header: string }[] = [
  { key: 'batch_id', header: 'Batch ID' },
  { key: 'product', header: 'Product' },
  { key: 'facility', header: 'Facility' },
  { key: 'bioreactor_id', header: 'Bioreactor ID' },
  { key: 'scale_liters', header: 'Scale (L)' },
  { key: 'start_date', header: 'Start Date' },
  { key: 'end_date', header: 'End Date' },
  { key: 'final_titer_g_l', header: 'Final Titer (g/L)' },
  { key: 'final_viability_pct', header: 'Final Viability (%)' },
  { key: 'quality_status', header: 'Quality Status' },
  { key: 'is_synthetic', header: 'Synthetic' },
  { key: 'generation_scenario', header: 'Generation Scenario' },
];

/** Format a batch field value for CSV output. */
function formatFieldValue(batch: Batch, key: keyof Batch): string {
  const value = batch[key];
  if (value == null) return '';
  if (key === 'start_date' || key === 'end_date') return formatDate(value as string);
  if (key === 'final_titer_g_l') return formatTiter(value as number);
  if (key === 'final_viability_pct') {
    const num = value as number;
    return isNaN(num) ? '' : `${num.toFixed(1)}%`;
  }
  if (key === 'is_synthetic') return value ? 'Yes' : 'No';
  return String(value);
}

/** Generate a CSV string from an array of batches with metadata header. */
export function generateBatchCsv(batches: Batch[], meta: ExportMetadata): string {
  const lines: string[] = [];

  // Metadata comment rows
  lines.push(...buildMetadataRows(meta));
  lines.push('');

  // Header row
  lines.push(CSV_COLUMNS.map((c) => escapeCsvField(c.header)).join(','));

  // Data rows
  for (const batch of batches) {
    const row = CSV_COLUMNS.map((c) => escapeCsvField(formatFieldValue(batch, c.key)));
    lines.push(row.join(','));
  }

  return lines.join('\n');
}

/** Trigger a browser file download from a string. */
export function downloadCsvFile(csvContent: string, filename: string): void {
  const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.style.display = 'none';
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

/** Export batches to a CSV file download. */
export function exportBatchesToCsv(batches: Batch[], meta: ExportMetadata): void {
  const csv = generateBatchCsv(batches, meta);
  const timestamp = new Date().toISOString().slice(0, 10);
  downloadCsvFile(csv, `batches-export-${timestamp}.csv`);
}


// ---------------------------------------------------------------------------
// Excel export for batch comparison (Req 30.7)
// ---------------------------------------------------------------------------

/** All chartable parameters used in batch comparison. */
const COMPARISON_PARAMETERS = ['pH', 'DO', 'temperature', 'glucose', 'lactate', 'VCD', 'titer'] as const;

export interface ComparisonExportData {
  /** Batch metadata for all compared batches. */
  batches: BatchDetailResponse[];
  /** Process data keyed by batch ID. */
  processDataByBatch: Map<string, ProcessDataPoint[]>;
  /** Deviation scores: batchId → paramName → RMSE score. */
  deviationScores: Map<string, Map<string, number>>;
  /** The golden/reference batch ID. */
  goldenBatchId: string;
  /** Which parameters are currently visible/selected. */
  visibleParameters: Set<string>;
  /** Username of the person exporting. */
  username: string;
}

/** Convert an ISO timestamp to batch day relative to batch start. */
function toBatchDayExcel(isoTime: string, batchStart: string): number {
  const ms = new Date(isoTime).getTime() - new Date(batchStart).getTime();
  return Number((ms / (1000 * 60 * 60 * 24)).toFixed(2));
}

/** Build the Metadata sheet rows. */
export function buildMetadataSheet(data: ComparisonExportData): Record<string, string>[] {
  const batchIds = data.batches.map((b) => b.batch_id);
  return [
    { Field: 'Export Date', Value: new Date().toISOString() },
    { Field: 'Exported By', Value: data.username },
    { Field: 'Batch IDs', Value: batchIds.join(', ') },
    { Field: 'Golden Batch', Value: data.goldenBatchId },
    { Field: 'Visible Parameters', Value: [...data.visibleParameters].join(', ') },
  ];
}

/** Build the Batch Summary sheet rows. */
export function buildBatchSummarySheet(
  batches: BatchDetailResponse[],
): Record<string, string | number | null>[] {
  return batches.map((b) => ({
    'Batch ID': b.batch_id,
    Product: b.product,
    Facility: b.facility,
    'Start Date': formatDate(b.start_date),
    'End Date': formatDate(b.end_date),
    'Final Titer (g/L)': b.final_titer_g_l,
    'Quality Status': b.quality_status,
  }));
}

/** Build the Deviation Scores sheet rows. */
export function buildDeviationScoresSheet(
  deviationScores: Map<string, Map<string, number>>,
  visibleParameters: Set<string>,
): Record<string, string | number>[] {
  const rows: Record<string, string | number>[] = [];
  for (const [batchId, paramScores] of deviationScores) {
    const row: Record<string, string | number> = { Batch: batchId };
    for (const param of COMPARISON_PARAMETERS) {
      if (!visibleParameters.has(param)) continue;
      const score = paramScores.get(param);
      row[param] = score != null && !isNaN(score) ? Number(score.toFixed(4)) : '';
    }
    rows.push(row);
  }
  return rows;
}

/** Build a parameter time-series sheet with columns: Batch Day, then one per batch. */
export function buildParameterSheet(
  param: string,
  batches: BatchDetailResponse[],
  processDataByBatch: Map<string, ProcessDataPoint[]>,
): Record<string, number | string>[] {
  const daySet = new Set<number>();
  const batchDayMaps = new Map<string, Map<number, number>>();

  for (const batch of batches) {
    const pd = processDataByBatch.get(batch.batch_id);
    if (!pd) continue;
    const dayMap = new Map<number, number>();
    for (const pt of pd) {
      if (pt.parameter_name !== param) continue;
      const day = toBatchDayExcel(pt.time, batch.start_date);
      dayMap.set(day, pt.parameter_value);
      daySet.add(day);
    }
    batchDayMaps.set(batch.batch_id, dayMap);
  }

  const sortedDays = [...daySet].sort((a, b) => a - b);
  return sortedDays.map((day) => {
    const row: Record<string, number | string> = { 'Batch Day': day };
    for (const batch of batches) {
      const dayMap = batchDayMaps.get(batch.batch_id);
      const val = dayMap?.get(day);
      row[batch.batch_id] = val != null ? val : '';
    }
    return row;
  });
}

/**
 * Build an XLSX workbook from batch comparison data.
 * Pure function — takes data in, returns a workbook object.
 */
export function buildComparisonWorkbook(data: ComparisonExportData): XLSX.WorkBook {
  const wb = XLSX.utils.book_new();

  // Sheet 1: Metadata
  const metaRows = buildMetadataSheet(data);
  const metaWs = XLSX.utils.json_to_sheet(metaRows);
  XLSX.utils.book_append_sheet(wb, metaWs, 'Metadata');

  // Sheet 2: Batch Summary
  const summaryRows = buildBatchSummarySheet(data.batches);
  const summaryWs = XLSX.utils.json_to_sheet(summaryRows);
  XLSX.utils.book_append_sheet(wb, summaryWs, 'Batch Summary');

  // Sheet 3: Deviation Scores
  const deviationRows = buildDeviationScoresSheet(data.deviationScores, data.visibleParameters);
  const deviationWs = XLSX.utils.json_to_sheet(deviationRows);
  XLSX.utils.book_append_sheet(wb, deviationWs, 'Deviation Scores');

  // Sheet 4+: One sheet per visible parameter
  for (const param of COMPARISON_PARAMETERS) {
    if (!data.visibleParameters.has(param)) continue;
    const paramRows = buildParameterSheet(param, data.batches, data.processDataByBatch);
    if (paramRows.length === 0) continue;
    const ws = XLSX.utils.json_to_sheet(paramRows);
    XLSX.utils.book_append_sheet(wb, ws, `Parameter - ${param}`);
  }

  return wb;
}

/** Export batch comparison data as a multi-sheet Excel file download. */
export function exportComparisonToExcel(data: ComparisonExportData): void {
  const wb = buildComparisonWorkbook(data);
  const timestamp = new Date().toISOString().slice(0, 10);
  XLSX.writeFile(wb, `batch-comparison-${timestamp}.xlsx`);
}
