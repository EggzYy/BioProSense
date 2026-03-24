import { describe, it, expect, vi, beforeEach } from 'vitest';
import { generateBatchCsv, downloadCsvFile } from './exportUtils';
import type { Batch } from '@/types';
import type { BatchFilters } from '@/modules/module1/stores/batchStore';

const defaultFilters: BatchFilters = {
  facility: '',
  product: '',
  dateRange: { start: '', end: '' },
  showSynthetic: true,
};

function makeBatch(overrides: Partial<Batch> = {}): Batch {
  return {
    batch_id: 'BATCH-001',
    product: 'mAb-A',
    facility: 'Site-1',
    bioreactor_id: 'BR-01',
    scale_liters: 2000,
    start_date: '2026-03-01T00:00:00Z',
    end_date: '2026-03-15T00:00:00Z',
    final_titer_g_l: 4.56,
    final_viability_pct: 92.3,
    quality_status: 'released',
    created_at: '2026-03-01T00:00:00Z',
    is_synthetic: false,
    generation_scenario: undefined,
    ...overrides,
  };
}

describe('generateBatchCsv', () => {
  it('includes metadata comment rows at the top', () => {
    const csv = generateBatchCsv([], {
      username: 'testuser',
      filters: defaultFilters,
      totalCount: 0,
    });

    const lines = csv.split('\n');
    expect(lines[0]).toMatch(/^# Export Date:/);
    expect(lines[1]).toBe('# Exported By: testuser');
    expect(lines[2]).toBe('# Total Batches: 0');
    expect(lines[3]).toMatch(/^# Filters:/);
  });

  it('includes active filters in metadata', () => {
    const filters: BatchFilters = {
      facility: 'Site-1',
      product: 'mAb-A',
      dateRange: { start: '2026-01-01', end: '2026-06-30' },
      showSynthetic: false,
    };

    const csv = generateBatchCsv([], {
      username: 'admin',
      filters,
      totalCount: 10,
    });

    const filterLine = csv.split('\n').find((l) => l.startsWith('# Filters:'))!;
    expect(filterLine).toContain('Facility=Site-1');
    expect(filterLine).toContain('Product=mAb-A');
    expect(filterLine).toContain('Start Date=2026-01-01');
    expect(filterLine).toContain('End Date=2026-06-30');
    expect(filterLine).toContain('Show Synthetic=false');
  });

  it('includes a header row with all column names', () => {
    const csv = generateBatchCsv([], {
      username: 'u',
      filters: defaultFilters,
      totalCount: 0,
    });

    const lines = csv.split('\n');
    // Header row is after metadata + blank line
    const headerLine = lines.find(
      (l) => !l.startsWith('#') && l.trim() !== '' && l.includes('Batch ID'),
    )!;
    expect(headerLine).toContain('Batch ID');
    expect(headerLine).toContain('Product');
    expect(headerLine).toContain('Final Titer (g/L)');
    expect(headerLine).toContain('Quality Status');
    expect(headerLine).toContain('Synthetic');
  });

  it('generates data rows for each batch', () => {
    const batches = [makeBatch(), makeBatch({ batch_id: 'BATCH-002', product: 'mAb-B' })];

    const csv = generateBatchCsv(batches, {
      username: 'u',
      filters: defaultFilters,
      totalCount: 2,
    });

    const dataLines = csv
      .split('\n')
      .filter((l) => !l.startsWith('#') && l.trim() !== '' && !l.includes('Batch ID'));
    expect(dataLines).toHaveLength(2);
    expect(dataLines[0]).toContain('BATCH-001');
    expect(dataLines[1]).toContain('BATCH-002');
  });

  it('formats titer and viability values', () => {
    const csv = generateBatchCsv([makeBatch({ final_titer_g_l: 3.456, final_viability_pct: 88.77 })], {
      username: 'u',
      filters: defaultFilters,
      totalCount: 1,
    });

    const dataLine = csv
      .split('\n')
      .filter((l) => !l.startsWith('#') && l.trim() !== '' && !l.includes('Batch ID'))[0];
    expect(dataLine).toContain('3.46 g/L');
    expect(dataLine).toContain('88.8%');
  });

  it('handles null values gracefully', () => {
    const csv = generateBatchCsv(
      [makeBatch({ final_titer_g_l: null, final_viability_pct: null, end_date: null })],
      { username: 'u', filters: defaultFilters, totalCount: 1 },
    );

    // Should not throw and should produce a valid CSV line
    const dataLines = csv
      .split('\n')
      .filter((l) => !l.startsWith('#') && l.trim() !== '' && !l.includes('Batch ID'));
    expect(dataLines).toHaveLength(1);
  });

  it('marks synthetic batches as Yes', () => {
    const csv = generateBatchCsv([makeBatch({ is_synthetic: true, generation_scenario: 'normal' })], {
      username: 'u',
      filters: defaultFilters,
      totalCount: 1,
    });

    const dataLine = csv
      .split('\n')
      .filter((l) => !l.startsWith('#') && l.trim() !== '' && !l.includes('Batch ID'))[0];
    expect(dataLine).toContain('Yes');
    expect(dataLine).toContain('normal');
  });

  it('escapes fields containing commas', () => {
    const csv = generateBatchCsv([makeBatch({ product: 'mAb-A, variant' })], {
      username: 'u',
      filters: defaultFilters,
      totalCount: 1,
    });

    const dataLine = csv
      .split('\n')
      .filter((l) => !l.startsWith('#') && l.trim() !== '' && !l.includes('Batch ID'))[0];
    expect(dataLine).toContain('"mAb-A, variant"');
  });
});

describe('downloadCsvFile', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('creates a link element and triggers a click', () => {
    const createObjectURL = vi.fn(() => 'blob:test');
    const revokeObjectURL = vi.fn();
    global.URL.createObjectURL = createObjectURL;
    global.URL.revokeObjectURL = revokeObjectURL;

    const clickSpy = vi.fn();
    const appendSpy = vi.spyOn(document.body, 'appendChild').mockImplementation((node) => {
      // Spy on click of the anchor element
      if (node instanceof HTMLAnchorElement) {
        node.click = clickSpy;
      }
      return node;
    });
    const removeSpy = vi.spyOn(document.body, 'removeChild').mockImplementation((node) => node);

    downloadCsvFile('col1,col2\na,b', 'test.csv');

    expect(createObjectURL).toHaveBeenCalledOnce();
    expect(clickSpy).toHaveBeenCalledOnce();
    expect(appendSpy).toHaveBeenCalledOnce();
    expect(removeSpy).toHaveBeenCalledOnce();
    expect(revokeObjectURL).toHaveBeenCalledOnce();

    appendSpy.mockRestore();
    removeSpy.mockRestore();
  });
});


// ---------------------------------------------------------------------------
// Excel export tests (Req 30.7)
// ---------------------------------------------------------------------------
import {
  buildMetadataSheet,
  buildBatchSummarySheet,
  buildDeviationScoresSheet,
  buildParameterSheet,
  buildComparisonWorkbook,
  type ComparisonExportData,
} from './exportUtils';
import type { BatchDetailResponse, ProcessDataPoint } from '@/types';

function makeBatchDetail(overrides: Partial<BatchDetailResponse> = {}): BatchDetailResponse {
  return {
    batch_id: 'B001',
    product: 'mAb-A',
    facility: 'Site-1',
    bioreactor_id: 'BR-01',
    scale_liters: 2000,
    start_date: '2026-03-01T00:00:00Z',
    end_date: '2026-03-15T00:00:00Z',
    final_titer_g_l: 4.56,
    final_viability_pct: 92.3,
    quality_status: 'released',
    parameter_stats: {},
    ...overrides,
  };
}

function makeProcessPoint(overrides: Partial<ProcessDataPoint> = {}): ProcessDataPoint {
  return {
    time: '2026-03-02T00:00:00Z',
    batch_id: 'B001',
    parameter_name: 'pH',
    parameter_value: 7.0,
    unit: '',
    ...overrides,
  };
}

function makeComparisonData(overrides: Partial<ComparisonExportData> = {}): ComparisonExportData {
  const b1 = makeBatchDetail({ batch_id: 'B001' });
  const b2 = makeBatchDetail({ batch_id: 'B002', product: 'mAb-B' });

  const processDataByBatch = new Map<string, ProcessDataPoint[]>();
  processDataByBatch.set('B001', [
    makeProcessPoint({ batch_id: 'B001', time: '2026-03-02T00:00:00Z', parameter_name: 'pH', parameter_value: 7.0 }),
    makeProcessPoint({ batch_id: 'B001', time: '2026-03-03T00:00:00Z', parameter_name: 'pH', parameter_value: 7.1 }),
  ]);
  processDataByBatch.set('B002', [
    makeProcessPoint({ batch_id: 'B002', time: '2026-03-02T00:00:00Z', parameter_name: 'pH', parameter_value: 6.9 }),
    makeProcessPoint({ batch_id: 'B002', time: '2026-03-03T00:00:00Z', parameter_name: 'pH', parameter_value: 7.05 }),
  ]);

  const deviationScores = new Map<string, Map<string, number>>();
  const b2Scores = new Map<string, number>();
  b2Scores.set('pH', 0.0707);
  deviationScores.set('B002', b2Scores);

  return {
    batches: [b1, b2],
    processDataByBatch,
    deviationScores,
    goldenBatchId: 'B001',
    visibleParameters: new Set(['pH']),
    username: 'testuser',
    ...overrides,
  };
}

describe('buildMetadataSheet', () => {
  it('includes export date, username, batch IDs, golden batch, and visible params', () => {
    const data = makeComparisonData();
    const rows = buildMetadataSheet(data);

    expect(rows).toHaveLength(5);
    expect(rows[0].Field).toBe('Export Date');
    expect(rows[1]).toEqual({ Field: 'Exported By', Value: 'testuser' });
    expect(rows[2]).toEqual({ Field: 'Batch IDs', Value: 'B001, B002' });
    expect(rows[3]).toEqual({ Field: 'Golden Batch', Value: 'B001' });
    expect(rows[4].Field).toBe('Visible Parameters');
    expect(rows[4].Value).toContain('pH');
  });
});

describe('buildBatchSummarySheet', () => {
  it('returns one row per batch with key fields', () => {
    const batches = [
      makeBatchDetail({ batch_id: 'B001', product: 'mAb-A', quality_status: 'released' }),
      makeBatchDetail({ batch_id: 'B002', product: 'mAb-B', quality_status: 'pending' }),
    ];
    const rows = buildBatchSummarySheet(batches);

    expect(rows).toHaveLength(2);
    expect(rows[0]['Batch ID']).toBe('B001');
    expect(rows[0]['Product']).toBe('mAb-A');
    expect(rows[0]['Quality Status']).toBe('released');
    expect(rows[1]['Batch ID']).toBe('B002');
  });

  it('handles null end_date and titer', () => {
    const rows = buildBatchSummarySheet([
      makeBatchDetail({ end_date: null, final_titer_g_l: null }),
    ]);
    expect(rows).toHaveLength(1);
    expect(rows[0]['Final Titer (g/L)']).toBeNull();
  });
});

describe('buildDeviationScoresSheet', () => {
  it('returns rows with RMSE scores for visible parameters', () => {
    const scores = new Map<string, Map<string, number>>();
    const b2Scores = new Map<string, number>();
    b2Scores.set('pH', 0.12345);
    b2Scores.set('DO', 2.5);
    scores.set('B002', b2Scores);

    const rows = buildDeviationScoresSheet(scores, new Set(['pH', 'DO']));

    expect(rows).toHaveLength(1);
    expect(rows[0]['Batch']).toBe('B002');
    expect(rows[0]['pH']).toBe(0.1235); // rounded to 4 decimals
    expect(rows[0]['DO']).toBe(2.5);
  });

  it('excludes non-visible parameters', () => {
    const scores = new Map<string, Map<string, number>>();
    const b2Scores = new Map<string, number>();
    b2Scores.set('pH', 0.1);
    b2Scores.set('DO', 2.0);
    scores.set('B002', b2Scores);

    const rows = buildDeviationScoresSheet(scores, new Set(['pH']));
    expect(rows[0]).not.toHaveProperty('DO');
  });

  it('uses empty string for NaN scores', () => {
    const scores = new Map<string, Map<string, number>>();
    const b2Scores = new Map<string, number>();
    b2Scores.set('pH', NaN);
    scores.set('B002', b2Scores);

    const rows = buildDeviationScoresSheet(scores, new Set(['pH']));
    expect(rows[0]['pH']).toBe('');
  });
});

describe('buildParameterSheet', () => {
  it('builds aligned time-series rows with batch day and batch columns', () => {
    const b1 = makeBatchDetail({ batch_id: 'B001', start_date: '2026-03-01T00:00:00Z' });
    const b2 = makeBatchDetail({ batch_id: 'B002', start_date: '2026-03-01T00:00:00Z' });

    const processDataByBatch = new Map<string, ProcessDataPoint[]>();
    processDataByBatch.set('B001', [
      makeProcessPoint({ batch_id: 'B001', time: '2026-03-02T00:00:00Z', parameter_name: 'pH', parameter_value: 7.0 }),
    ]);
    processDataByBatch.set('B002', [
      makeProcessPoint({ batch_id: 'B002', time: '2026-03-02T00:00:00Z', parameter_name: 'pH', parameter_value: 6.9 }),
    ]);

    const rows = buildParameterSheet('pH', [b1, b2], processDataByBatch);

    expect(rows).toHaveLength(1);
    expect(rows[0]['Batch Day']).toBe(1);
    expect(rows[0]['B001']).toBe(7.0);
    expect(rows[0]['B002']).toBe(6.9);
  });

  it('returns empty array when no data exists for the parameter', () => {
    const b1 = makeBatchDetail({ batch_id: 'B001' });
    const processDataByBatch = new Map<string, ProcessDataPoint[]>();
    processDataByBatch.set('B001', []);

    const rows = buildParameterSheet('titer', [b1], processDataByBatch);
    expect(rows).toHaveLength(0);
  });

  it('uses empty string for missing batch values at a given day', () => {
    const b1 = makeBatchDetail({ batch_id: 'B001', start_date: '2026-03-01T00:00:00Z' });
    const b2 = makeBatchDetail({ batch_id: 'B002', start_date: '2026-03-01T00:00:00Z' });

    const processDataByBatch = new Map<string, ProcessDataPoint[]>();
    processDataByBatch.set('B001', [
      makeProcessPoint({ batch_id: 'B001', time: '2026-03-02T00:00:00Z', parameter_name: 'pH', parameter_value: 7.0 }),
    ]);
    processDataByBatch.set('B002', []); // no pH data for B002

    const rows = buildParameterSheet('pH', [b1, b2], processDataByBatch);
    expect(rows).toHaveLength(1);
    expect(rows[0]['B002']).toBe('');
  });
});

describe('buildComparisonWorkbook', () => {
  it('creates a workbook with Metadata, Batch Summary, Deviation Scores, and parameter sheets', () => {
    const data = makeComparisonData();
    const wb = buildComparisonWorkbook(data);

    expect(wb.SheetNames).toContain('Metadata');
    expect(wb.SheetNames).toContain('Batch Summary');
    expect(wb.SheetNames).toContain('Deviation Scores');
    expect(wb.SheetNames).toContain('Parameter - pH');
  });

  it('only includes sheets for visible parameters', () => {
    const data = makeComparisonData({ visibleParameters: new Set(['pH', 'DO']) });
    // Add some DO data so the sheet is created
    const b1Pd = data.processDataByBatch.get('B001') ?? [];
    b1Pd.push(makeProcessPoint({ batch_id: 'B001', time: '2026-03-02T00:00:00Z', parameter_name: 'DO', parameter_value: 50 }));
    data.processDataByBatch.set('B001', b1Pd);

    const wb = buildComparisonWorkbook(data);

    expect(wb.SheetNames).toContain('Parameter - pH');
    expect(wb.SheetNames).toContain('Parameter - DO');
    expect(wb.SheetNames).not.toContain('Parameter - temperature');
  });

  it('skips parameter sheets with no data', () => {
    const data = makeComparisonData({ visibleParameters: new Set(['pH', 'titer']) });
    // No titer data in processDataByBatch
    const wb = buildComparisonWorkbook(data);

    expect(wb.SheetNames).toContain('Parameter - pH');
    expect(wb.SheetNames).not.toContain('Parameter - titer');
  });
});
