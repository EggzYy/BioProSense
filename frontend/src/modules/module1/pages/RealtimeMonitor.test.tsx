import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { ConnectionStatus } from '@/core/api/websocket';

/* ------------------------------------------------------------------ */
/*  Mocks                                                              */
/* ------------------------------------------------------------------ */

const mockSubscribe = vi.fn(() => vi.fn());
const mockSend = vi.fn();
const mockConnect = vi.fn();
const mockDisconnect = vi.fn();

let mockWebSocketReturn = {
  status: ConnectionStatus.DISCONNECTED as string,
  isConnected: false,
  subscribe: mockSubscribe,
  send: mockSend,
  connect: mockConnect,
  disconnect: mockDisconnect,
};

vi.mock('../hooks/useWebSocket', () => ({
  useWebSocket: () => mockWebSocketReturn,
}));

// Mock Chart to avoid Recharts rendering issues in jsdom
vi.mock('@/shared/components/Chart', () => ({
  Chart: ({ title }: { title?: string }) => <div data-testid="chart">{title ?? 'chart'}</div>,
}));

/* ------------------------------------------------------------------ */
/*  Helpers                                                            */
/* ------------------------------------------------------------------ */

import RealtimeMonitor from './RealtimeMonitor';

function renderMonitor() {
  return render(<RealtimeMonitor />);
}

/* ------------------------------------------------------------------ */
/*  Tests                                                              */
/* ------------------------------------------------------------------ */

describe('RealtimeMonitor', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: false });
    vi.clearAllMocks();
    mockWebSocketReturn = {
      status: ConnectionStatus.DISCONNECTED,
      isConnected: false,
      subscribe: mockSubscribe,
      send: mockSend,
      connect: mockConnect,
      disconnect: mockDisconnect,
    };
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('renders the page title', () => {
    renderMonitor();
    expect(screen.getByText('Real-time Monitoring')).toBeInTheDocument();
  });

  it('displays connection status chip', () => {
    mockWebSocketReturn = { ...mockWebSocketReturn, status: ConnectionStatus.CONNECTED, isConnected: true };
    renderMonitor();
    expect(screen.getByLabelText(/connection status: connected/i)).toBeInTheDocument();
  });

  it('displays disconnected status', () => {
    renderMonitor();
    expect(screen.getByLabelText(/connection status: disconnected/i)).toBeInTheDocument();
  });

  it('renders bioreactor selector', () => {
    renderMonitor();
    expect(screen.getByLabelText(/bioreactor/i)).toBeInTheDocument();
  });

  it('renders time window selector', () => {
    renderMonitor();
    expect(screen.getByLabelText(/time window/i)).toBeInTheDocument();
  });

  it('renders pause/resume button and toggles', async () => {
    vi.useRealTimers();
    renderMonitor();
    const btn = screen.getByRole('button', { name: /pause live updates/i });
    expect(btn).toBeInTheDocument();
    await userEvent.click(btn);
    expect(screen.getByRole('button', { name: /resume live updates/i })).toBeInTheDocument();
    vi.useFakeTimers({ shouldAdvanceTime: false });
  });

  it('subscribes to sensor_reading events on mount', () => {
    renderMonitor();
    expect(mockSubscribe).toHaveBeenCalledWith('sensor_reading', expect.any(Function));
  });

  it('shows parameter value cards with dash when no data', () => {
    mockWebSocketReturn = { ...mockWebSocketReturn, isConnected: true };
    renderMonitor();
    const dashes = screen.getAllByText('—');
    expect(dashes.length).toBeGreaterThanOrEqual(7);
  });

  it('shows waiting message when connected but no data', () => {
    mockWebSocketReturn = { ...mockWebSocketReturn, status: ConnectionStatus.CONNECTED, isConnected: true };
    renderMonitor();
    expect(screen.getByText('Waiting for data…')).toBeInTheDocument();
  });

  it('shows connect message when disconnected and no data', () => {
    renderMonitor();
    expect(screen.getByText('Connect to start receiving data.')).toBeInTheDocument();
  });
});
