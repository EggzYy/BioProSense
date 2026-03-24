import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import BrowserWarning from './BrowserWarning';
import * as bd from './browserDetect';

// We spy on detectBrowser so we can control the return value per test.
const spy = vi.spyOn(bd, 'detectBrowser');

beforeEach(() => {
  spy.mockReset();
});

describe('BrowserWarning', () => {
  it('renders a warning for unsupported browsers', () => {
    spy.mockReturnValue({ name: 'Chrome', version: 80, isSupported: false });
    render(<BrowserWarning />);

    expect(screen.getByText('Unsupported Browser')).toBeInTheDocument();
    expect(screen.getByText(/Chrome 80/)).toBeInTheDocument();
  });

  it('does not render when the browser is supported', () => {
    spy.mockReturnValue({ name: 'Chrome', version: 120, isSupported: true });
    const { container } = render(<BrowserWarning />);

    expect(container.firstChild).toBeNull();
  });

  it('can be dismissed with the close button', async () => {
    spy.mockReturnValue({ name: 'Firefox', version: 70, isSupported: false });
    render(<BrowserWarning />);

    expect(screen.getByText('Unsupported Browser')).toBeInTheDocument();

    const closeBtn = screen.getByRole('button', { name: /close/i });
    await userEvent.click(closeBtn);

    expect(screen.queryByText('Unsupported Browser')).not.toBeInTheDocument();
  });

  it('lists supported browsers in the message', () => {
    spy.mockReturnValue({ name: 'Unknown', version: 0, isSupported: false });
    render(<BrowserWarning />);

    const alert = screen.getByRole('alert');
    expect(alert.textContent).toMatch(/Chrome 90\+/);
    expect(alert.textContent).toMatch(/Firefox 88\+/);
    expect(alert.textContent).toMatch(/Edge 90\+/);
    expect(alert.textContent).toMatch(/Safari 14\+/);
  });
});
