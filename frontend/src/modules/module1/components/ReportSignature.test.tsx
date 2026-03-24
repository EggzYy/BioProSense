import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ReportSignature } from './ReportSignature';
import type { SignatureInfo } from '@/types';

/* ------------------------------------------------------------------ */
/*  Mocks                                                              */
/* ------------------------------------------------------------------ */

const mockMutate = vi.fn();
const mockReset = vi.fn();
let mockMutationState = {
  mutate: mockMutate,
  reset: mockReset,
  isPending: false,
  isError: false,
  error: null as Error | null,
};

vi.mock('../hooks/useReports', () => ({
  useSignReport: () => mockMutationState,
}));

/* ------------------------------------------------------------------ */
/*  Helpers                                                            */
/* ------------------------------------------------------------------ */

function makeSignature(overrides: Partial<SignatureInfo> = {}): SignatureInfo {
  return {
    id: 'sig-1',
    user_id: 'user-1',
    full_name: 'Jane Doe',
    role: 'approver',
    meaning: 'Reviewed and Approved',
    ip_address: '127.0.0.1',
    signed_at: '2024-06-15T10:00:00Z',
    ...overrides,
  };
}

function createQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

function renderComponent(props: Partial<Parameters<typeof ReportSignature>[0]> = {}) {
  const qc = createQueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <ReportSignature
        reportId="RPT-001"
        signatures={[]}
        {...props}
      />
    </QueryClientProvider>,
  );
}

/* ------------------------------------------------------------------ */
/*  Tests                                                              */
/* ------------------------------------------------------------------ */

describe('ReportSignature', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockMutationState = {
      mutate: mockMutate,
      reset: mockReset,
      isPending: false,
      isError: false,
      error: null,
    };
  });

  it('renders the Sign Report button', () => {
    renderComponent();
    expect(screen.getByRole('button', { name: /sign report/i })).toBeInTheDocument();
  });

  it('disables Sign Report button when disabled prop is true', () => {
    renderComponent({ disabled: true });
    expect(screen.getByRole('button', { name: /sign report/i })).toBeDisabled();
  });

  it('opens signature dialog on button click', async () => {
    renderComponent();
    await userEvent.click(screen.getByRole('button', { name: /sign report/i }));
    expect(screen.getByText('Electronic Signature')).toBeInTheDocument();
    expect(screen.getByText(/by signing, you confirm/i)).toBeInTheDocument();
  });

  it('displays signature history table when signatures exist', () => {
    const sigs = [
      makeSignature({ id: 'sig-1', full_name: 'Jane Doe', meaning: 'Reviewed and Approved' }),
      makeSignature({ id: 'sig-2', full_name: 'John Smith', role: 'admin', meaning: 'Verified' }),
    ];
    renderComponent({ signatures: sigs });
    expect(screen.getByText('Jane Doe')).toBeInTheDocument();
    expect(screen.getByText('John Smith')).toBeInTheDocument();
    expect(screen.getByText('Reviewed and Approved')).toBeInTheDocument();
    expect(screen.getByText('Verified')).toBeInTheDocument();
  });

  it('does not render signature table when no signatures', () => {
    renderComponent({ signatures: [] });
    expect(screen.queryByText('Signer')).not.toBeInTheDocument();
  });

  it('calls mutate when Sign button is clicked in dialog', async () => {
    renderComponent();
    await userEvent.click(screen.getByRole('button', { name: /sign report/i }));
    // Default meaning is "Reviewed and Approved"
    await userEvent.click(screen.getByRole('button', { name: /^sign$/i }));
    expect(mockMutate).toHaveBeenCalledWith(
      { reportId: 'RPT-001', meaning: 'Reviewed and Approved' },
      expect.any(Object),
    );
  });

  it('shows error alert when mutation fails', async () => {
    mockMutationState = {
      ...mockMutationState,
      isError: true,
      error: new Error('Signature failed'),
    };
    renderComponent();
    await userEvent.click(screen.getByRole('button', { name: /sign report/i }));
    expect(screen.getByText('Signature failed')).toBeInTheDocument();
  });
});
