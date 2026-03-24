import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi } from 'vitest';
import { PrintButton } from './index';

describe('PrintButton', () => {
  it('renders with default label', () => {
    render(<PrintButton />);
    expect(screen.getByRole('button', { name: /print view/i })).toBeInTheDocument();
  });

  it('renders with custom label', () => {
    render(<PrintButton label="Print Report" />);
    expect(screen.getByRole('button', { name: /print report/i })).toBeInTheDocument();
  });

  it('calls window.print() on click', async () => {
    const printSpy = vi.spyOn(window, 'print').mockImplementation(() => {});
    render(<PrintButton />);

    await userEvent.click(screen.getByRole('button', { name: /print view/i }));

    expect(printSpy).toHaveBeenCalledOnce();
    printSpy.mockRestore();
  });

  it('has the no-print class so it hides during printing', () => {
    render(<PrintButton />);
    const button = screen.getByRole('button', { name: /print view/i });
    expect(button).toHaveClass('no-print');
  });
});
