import { render, screen, act, fireEvent } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { NotificationProvider, useNotification } from './NotificationContext';

/** Helper component that exposes notification methods via buttons */
function TestHarness() {
  const { showSuccess, showError, showWarning, showInfo } = useNotification();
  return (
    <div>
      <button onClick={() => showSuccess('Operation succeeded')}>Success</button>
      <button onClick={() => showError('Something failed')}>Error</button>
      <button onClick={() => showWarning('Be careful')}>Warning</button>
      <button onClick={() => showInfo('FYI')}>Info</button>
    </div>
  );
}

function renderWithProvider() {
  return render(
    <NotificationProvider>
      <TestHarness />
    </NotificationProvider>,
  );
}

describe('NotificationProvider', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    act(() => {
      vi.runOnlyPendingTimers();
    });
    vi.useRealTimers();
  });

  it('renders a success notification and auto-dismisses after 5 seconds', () => {
    renderWithProvider();

    act(() => {
      fireEvent.click(screen.getByRole('button', { name: 'Success' }));
    });

    expect(screen.getByText('Operation succeeded')).toBeInTheDocument();

    // Advance past the 5-second auto-dismiss
    act(() => {
      vi.advanceTimersByTime(5000);
    });

    // MUI Snackbar fires onClose, then the Grow/Slide transition runs.
    // In jsdom transitions complete instantly, but we need to flush remaining timers.
    act(() => {
      vi.advanceTimersByTime(1000);
    });

    expect(screen.queryByText('Operation succeeded')).not.toBeInTheDocument();
  });

  it('renders an error notification that does NOT auto-dismiss', () => {
    renderWithProvider();

    act(() => {
      fireEvent.click(screen.getByRole('button', { name: 'Error' }));
    });

    expect(screen.getByText('Something failed')).toBeInTheDocument();

    // Wait well past the 5-second window
    act(() => {
      vi.advanceTimersByTime(15_000);
    });

    // Error notification should still be visible — autoHideDuration is null
    expect(screen.getByText('Something failed')).toBeInTheDocument();
  });

  it('allows manual dismissal of error notifications', () => {
    renderWithProvider();

    act(() => {
      fireEvent.click(screen.getByRole('button', { name: 'Error' }));
    });

    expect(screen.getByText('Something failed')).toBeInTheDocument();

    // Click the close button on the Alert
    act(() => {
      fireEvent.click(screen.getByRole('button', { name: /close/i }));
    });

    // Flush transition timers
    act(() => {
      vi.advanceTimersByTime(1000);
    });

    expect(screen.queryByText('Something failed')).not.toBeInTheDocument();
  });

  it('supports showing multiple notifications via queue', () => {
    renderWithProvider();

    // Fire two notifications quickly
    act(() => {
      fireEvent.click(screen.getByRole('button', { name: 'Success' }));
    });
    act(() => {
      fireEvent.click(screen.getByRole('button', { name: 'Warning' }));
    });

    // First notification should be visible
    expect(screen.getByText('Operation succeeded')).toBeInTheDocument();

    // Dismiss the first one by advancing past auto-dismiss + transition
    act(() => {
      vi.advanceTimersByTime(5000);
    });
    act(() => {
      vi.advanceTimersByTime(1000);
    });

    // Allow queue processing (setTimeout(0) in handleExited)
    act(() => {
      vi.advanceTimersByTime(100);
    });

    // Second notification should now appear
    expect(screen.getByText('Be careful')).toBeInTheDocument();
  });

  it('throws when useNotification is used outside provider', () => {
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {});

    function Orphan() {
      useNotification();
      return null;
    }

    expect(() => render(<Orphan />)).toThrow(
      'useNotification must be used within a NotificationProvider',
    );

    spy.mockRestore();
  });
});
