import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

/* ------------------------------------------------------------------ */
/*  Mocks                                                              */
/* ------------------------------------------------------------------ */

const mockRefetch = vi.fn();

let mockHealthReturn: {
  health: {
    status: string;
    services: Record<string, { status: string; latency_ms: number }>;
    uptime_seconds: number;
    version: string;
  } | undefined;
  isLoading: boolean;
  isError: boolean;
  apiErrorRate: { errorCount: number; totalCount: number; rate: number };
  refetch: () => void;
};

vi.mock('@/core/monitoring/useHealthStatus', () => ({
  useHealthStatus: () => mockHealthReturn,
}));

/* ------------------------------------------------------------------ */
/*  Helpers                                                            */
/* ------------------------------------------------------------------ */

function createQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

import StatusPage from './StatusPage';

function renderStatusPage() {
  const qc = createQueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <StatusPage />
    </QueryClientProvider>,
  );
}

/* ------------------------------------------------------------------ */
/*  Tests                                                              */
/* ------------------------------------------------------------------ */

describe('StatusPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockHealthReturn = {
      health: undefined,
      isLoading: true,
      isError: false,
      apiErrorRate: { errorCount: 0, totalCount: 0, rate: 0 },
      refetch: mockRefetch,
    };
  });

  it('shows loading state when data is loading', () => {
    renderStatusPage();
    expect(screen.getByRole('progressbar')).toBeInTheDocument();
  });

  it('renders service statuses in the table', () => {
    mockHealthReturn = {
      health: {
        status: 'healthy',
        services: {
          database: { status: 'healthy', latency_ms: 5 },
          redis: { status: 'healthy', latency_ms: 2 },
          kafka: { status: 'degraded', latency_ms: 150 },
        },
        uptime_seconds: 86400,
        version: '1.0.0',
      },
      isLoading: false,
      isError: false,
      apiErrorRate: { errorCount: 0, totalCount: 10, rate: 0 },
      refetch: mockRefetch,
    };

    renderStatusPage();

    expect(screen.getByText('System Status')).toBeInTheDocument();
    expect(screen.getByText('HEALTHY')).toBeInTheDocument();
    expect(screen.getByText('database')).toBeInTheDocument();
    expect(screen.getByText('redis')).toBeInTheDocument();
    expect(screen.getByText('kafka')).toBeInTheDocument();
    expect(screen.getByText('5 ms')).toBeInTheDocument();
    expect(screen.getByText('2 ms')).toBeInTheDocument();
    expect(screen.getByText('150 ms')).toBeInTheDocument();
    expect(screen.getByText((_content, el) => el?.textContent === 'Version: 1.0.0')).toBeInTheDocument();
  });

  it('shows error rate warning when rate exceeds 5%', () => {
    mockHealthReturn = {
      health: {
        status: 'healthy',
        services: {},
        uptime_seconds: 100,
        version: '1.0.0',
      },
      isLoading: false,
      isError: false,
      apiErrorRate: { errorCount: 8, totalCount: 100, rate: 8 },
      refetch: mockRefetch,
    };

    renderStatusPage();

    expect(screen.getByText(/API error rate exceeds 5% threshold/)).toBeInTheDocument();
  });

  it('does not show error rate warning when rate is below 5%', () => {
    mockHealthReturn = {
      health: {
        status: 'healthy',
        services: {},
        uptime_seconds: 100,
        version: '1.0.0',
      },
      isLoading: false,
      isError: false,
      apiErrorRate: { errorCount: 1, totalCount: 100, rate: 1 },
      refetch: mockRefetch,
    };

    renderStatusPage();

    expect(screen.queryByText(/API error rate exceeds 5% threshold/)).not.toBeInTheDocument();
  });

  it('shows error alert when backend is unreachable', () => {
    mockHealthReturn = {
      health: undefined,
      isLoading: false,
      isError: true,
      apiErrorRate: { errorCount: 0, totalCount: 0, rate: 0 },
      refetch: mockRefetch,
    };

    renderStatusPage();

    expect(screen.getByText(/Unable to reach the backend/)).toBeInTheDocument();
  });

  it('calls refetch when Refresh button is clicked', async () => {
    mockHealthReturn = {
      health: {
        status: 'healthy',
        services: {},
        uptime_seconds: 100,
        version: '1.0.0',
      },
      isLoading: false,
      isError: false,
      apiErrorRate: { errorCount: 0, totalCount: 0, rate: 0 },
      refetch: mockRefetch,
    };

    renderStatusPage();

    await userEvent.click(screen.getByRole('button', { name: /refresh/i }));
    expect(mockRefetch).toHaveBeenCalledOnce();
  });

  it('displays uptime and version info', () => {
    mockHealthReturn = {
      health: {
        status: 'degraded',
        services: {
          database: { status: 'healthy', latency_ms: 3 },
        },
        uptime_seconds: 90061, // 1d 1h 1m
        version: '2.3.4',
      },
      isLoading: false,
      isError: false,
      apiErrorRate: { errorCount: 0, totalCount: 0, rate: 0 },
      refetch: mockRefetch,
    };

    renderStatusPage();

    expect(screen.getByText(/1d 1h 1m/)).toBeInTheDocument();
    expect(screen.getByText((_content, el) => el?.textContent === 'Version: 2.3.4')).toBeInTheDocument();
  });
});
