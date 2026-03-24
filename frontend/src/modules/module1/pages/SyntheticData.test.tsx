import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

/* ------------------------------------------------------------------ */
/*  Mocks                                                              */
/* ------------------------------------------------------------------ */

const mockNavigate = vi.fn();
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom');
  return { ...actual, useNavigate: () => mockNavigate };
});

const mockSingleMutate = vi.fn();
const mockBulkMutate = vi.fn();

let mockSingleState = {
  mutate: mockSingleMutate,
  isPending: false,
};

let mockBulkState = {
  mutate: mockBulkMutate,
  isPending: false,
};

vi.mock('../hooks/useBatches', () => ({
  useGenerateSynthetic: () => ({
    single: mockSingleState,
    bulk: mockBulkState,
  }),
}));

/* ------------------------------------------------------------------ */
/*  Helpers                                                            */
/* ------------------------------------------------------------------ */

function createQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

import SyntheticDataPage from './SyntheticData';

function renderPage() {
  const qc = createQueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <SyntheticDataPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

/* ------------------------------------------------------------------ */
/*  Tests                                                              */
/* ------------------------------------------------------------------ */

describe('SyntheticData page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockSingleState = { mutate: mockSingleMutate, isPending: false };
    mockBulkState = { mutate: mockBulkMutate, isPending: false };
  });

  it('renders page title and description', () => {
    renderPage();
    expect(screen.getByText('Synthetic Data Generation')).toBeInTheDocument();
    expect(screen.getByText(/generate realistic bioprocess/i)).toBeInTheDocument();
  });

  it('renders the SyntheticDataForm', () => {
    renderPage();
    expect(screen.getByText('Generation Configuration')).toBeInTheDocument();
  });

  it('calls single.mutate when form is submitted with count=1', async () => {
    renderPage();
    await userEvent.click(screen.getByRole('button', { name: /generate batch/i }));
    expect(mockSingleMutate).toHaveBeenCalledTimes(1);
  });

  it('shows progress indicator when generation is pending', () => {
    mockSingleState = { mutate: mockSingleMutate, isPending: true };
    renderPage();
    expect(screen.getByText(/generating batch/i)).toBeInTheDocument();
  });

  it('shows success message after generation completes', async () => {
    // Simulate successful generation by triggering onSuccess callback
    mockSingleMutate.mockImplementation((_config: unknown, opts: { onSuccess: (r: unknown) => void }) => {
      opts.onSuccess({
        batch_id: 'SYN-001',
        record_count: 1000,
        generation_time_seconds: 2.5,
        seed_used: 42,
      });
    });

    renderPage();
    await userEvent.click(screen.getByRole('button', { name: /generate batch/i }));
    expect(screen.getByText(/batch generated successfully/i)).toBeInTheDocument();
    expect(screen.getByText('SYN-001')).toBeInTheDocument();
  });

  it('shows error message when generation fails', async () => {
    mockSingleMutate.mockImplementation((_config: unknown, opts: { onError: (e: Error) => void }) => {
      opts.onError(new Error('Database connection failed'));
    });

    renderPage();
    await userEvent.click(screen.getByRole('button', { name: /generate batch/i }));
    expect(screen.getByText('Generation failed')).toBeInTheDocument();
    expect(screen.getByText('Database connection failed')).toBeInTheDocument();
  });

  it('provides a View Batch link after successful generation', async () => {
    mockSingleMutate.mockImplementation((_config: unknown, opts: { onSuccess: (r: unknown) => void }) => {
      opts.onSuccess({
        batch_id: 'SYN-002',
        record_count: 500,
        generation_time_seconds: 1.0,
        seed_used: 99,
      });
    });

    renderPage();
    await userEvent.click(screen.getByRole('button', { name: /generate batch/i }));
    const viewBtn = screen.getByRole('button', { name: /view batch/i });
    expect(viewBtn).toBeInTheDocument();
    await userEvent.click(viewBtn);
    expect(mockNavigate).toHaveBeenCalledWith('/bioprocess/batches/SYN-002');
  });
});
