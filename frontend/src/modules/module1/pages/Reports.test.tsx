import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReportSummary } from '@/types';

/* ------------------------------------------------------------------ */
/*  Mocks                                                              */
/* ------------------------------------------------------------------ */

const mockRefetch = vi.fn();
let mockReportsReturn: {
  data: { reports: ReportSummary[]; meta: { total: number; page: number; limit: number } } | undefined;
  isLoading: boolean;
  isError: boolean;
  error: Error | null;
  refetch: () => void;
};

const mockGenerateMutate = vi.fn();
const mockDownloadMutate = vi.fn();

vi.mock('../hooks/useReports', () => ({
  useReports: () => mockReportsReturn,
  useReport: () => ({ data: undefined }),
  useGenerateReport: () => ({
    mutate: mockGenerateMutate,
    isPending: false,
    isError: false,
    error: null,
    reset: vi.fn(),
  }),
  useDownloadReport: () => ({
    mutate: mockDownloadMutate,
    isPending: false,
  }),
}));

vi.mock('@/shared/hooks/usePermissions', () => ({
  usePermissions: () => ({
    canGenerateReports: true,
    canSignReports: true,
    canExportData: true,
    canRequestPredictions: true,
    canGenerateSyntheticData: true,
    canDeleteSyntheticData: false,
  }),
}));

vi.mock('@/shared/hooks/useDebounce', () => ({
  useDebounce: (val: string) => val,
}));

// Mock ReportSignature to simplify dialog testing
vi.mock('../components/ReportSignature', () => ({
  ReportSignature: () => <div data-testid="report-signature">Signature Form</div>,
}));

/* ------------------------------------------------------------------ */
/*  Helpers                                                            */
/* ------------------------------------------------------------------ */

function makeReport(overrides: Partial<ReportSummary> = {}): ReportSummary {
  return {
    id: 'RPT-001',
    report_type: 'batch',
    batch_id: 'BATCH-001',
    title: 'Batch Report for BATCH-001',
    status: 'completed',
    file_checksum: 'abc123',
    generated_by: 'analyst1',
    generated_at: '2024-06-15T10:00:00Z',
    ...overrides,
  };
}

function createQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

import ReportsPage from './Reports';

function renderReports() {
  const qc = createQueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <ReportsPage />
    </QueryClientProvider>,
  );
}

/* ------------------------------------------------------------------ */
/*  Tests                                                              */
/* ------------------------------------------------------------------ */

describe('Reports page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockReportsReturn = {
      data: undefined,
      isLoading: true,
      isError: false,
      error: null,
      refetch: mockRefetch,
    };
  });

  it('shows loading spinner while data is loading', () => {
    renderReports();
    expect(screen.getByText('Loading reports…')).toBeInTheDocument();
  });

  it('shows error alert when fetch fails', () => {
    mockReportsReturn = {
      data: undefined,
      isLoading: false,
      isError: true,
      error: new Error('Server error'),
      refetch: mockRefetch,
    };
    renderReports();
    expect(screen.getByText('Failed to load reports')).toBeInTheDocument();
    expect(screen.getByText('Server error')).toBeInTheDocument();
  });

  it('renders page title and Generate Report button', () => {
    mockReportsReturn = {
      data: { reports: [], meta: { total: 0, page: 1, limit: 25 } },
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetch,
    };
    renderReports();
    expect(screen.getByText('Reports')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /generate report/i })).toBeInTheDocument();
  });

  it('renders report data in the table', () => {
    const reports = [
      makeReport({ id: 'RPT-001', title: 'Batch Report for BATCH-001', status: 'completed' }),
      makeReport({ id: 'RPT-002', title: 'Weekly Trend', status: 'signed', report_type: 'weekly_trend' }),
    ];
    mockReportsReturn = {
      data: { reports, meta: { total: 2, page: 1, limit: 25 } },
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetch,
    };
    renderReports();
    expect(screen.getByText('RPT-001')).toBeInTheDocument();
    expect(screen.getByText('RPT-002')).toBeInTheDocument();
    expect(screen.getByText('Batch Report for BATCH-001')).toBeInTheDocument();
  });

  it('renders filter fields', () => {
    mockReportsReturn = {
      data: { reports: [], meta: { total: 0, page: 1, limit: 25 } },
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetch,
    };
    renderReports();
    expect(screen.getByLabelText(/batch id/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/report type/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/status/i)).toBeInTheDocument();
  });

  it('shows PDF download button for completed reports', () => {
    mockReportsReturn = {
      data: {
        reports: [makeReport({ status: 'completed' })],
        meta: { total: 1, page: 1, limit: 25 },
      },
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetch,
    };
    renderReports();
    expect(screen.getByRole('button', { name: /pdf/i })).toBeInTheDocument();
  });

  it('shows Sign button for completed reports when user can sign', () => {
    mockReportsReturn = {
      data: {
        reports: [makeReport({ status: 'completed' })],
        meta: { total: 1, page: 1, limit: 25 },
      },
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetch,
    };
    renderReports();
    expect(screen.getByRole('button', { name: /^sign$/i })).toBeInTheDocument();
  });

  it('opens Generate Report dialog on button click', async () => {
    mockReportsReturn = {
      data: { reports: [], meta: { total: 0, page: 1, limit: 25 } },
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetch,
    };
    renderReports();
    await userEvent.click(screen.getByRole('button', { name: /generate report/i }));
    // Dialog contains a Batch ID input field
    const batchIdInputs = screen.getAllByLabelText(/batch id/i);
    // There should be 2: one in filters and one in the dialog
    expect(batchIdInputs.length).toBeGreaterThanOrEqual(2);
    // Dialog also has a Cancel button
    expect(screen.getByRole('button', { name: /cancel/i })).toBeInTheDocument();
  });
});
