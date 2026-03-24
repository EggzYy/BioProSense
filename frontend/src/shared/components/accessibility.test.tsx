/**
 * Accessibility tests — verifies ARIA attributes and landmarks
 * across shared and layout components.
 *
 * Validates: Requirements 18.6
 */

import { render, screen } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { LoadingSpinner } from './LoadingSpinner';
import { ErrorAlert } from './ErrorAlert';
import { ErrorBoundary } from './ErrorBoundary';
import { Chart } from './Chart';
import { FormField } from './FormField';

// ---------------------------------------------------------------------------
// LoadingSpinner — role="status"
// ---------------------------------------------------------------------------

describe('LoadingSpinner ARIA', () => {
  it('has role="status" and aria-label defaulting to "Loading"', () => {
    render(<LoadingSpinner />);
    const el = screen.getByRole('status');
    expect(el).toHaveAttribute('aria-label', 'Loading');
  });

  it('uses message as aria-label when provided', () => {
    render(<LoadingSpinner message="Fetching data…" />);
    expect(screen.getByRole('status')).toHaveAttribute('aria-label', 'Fetching data…');
  });
});

// ---------------------------------------------------------------------------
// ErrorAlert — role="alert" + aria-live
// ---------------------------------------------------------------------------

describe('ErrorAlert ARIA', () => {
  it('renders with role="alert"', () => {
    render(<ErrorAlert message="Something went wrong" />);
    expect(screen.getByRole('alert')).toBeInTheDocument();
  });

  it('has aria-live="assertive" for immediate screen reader announcement', () => {
    render(<ErrorAlert message="Network error" />);
    expect(screen.getByRole('alert')).toHaveAttribute('aria-live', 'assertive');
  });
});

// ---------------------------------------------------------------------------
// ErrorBoundary — fallback has role="alert"
// ---------------------------------------------------------------------------

describe('ErrorBoundary ARIA', () => {
  it('renders fallback with role="alert" when an error occurs', () => {
    const ThrowError = () => {
      throw new Error('Test error');
    };

    // Suppress console.error from ErrorBoundary
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {});

    render(
      <ErrorBoundary>
        <ThrowError />
      </ErrorBoundary>,
    );

    expect(screen.getByRole('alert')).toBeInTheDocument();
    expect(screen.getByText('Something went wrong')).toBeInTheDocument();

    spy.mockRestore();
  });
});

// ---------------------------------------------------------------------------
// Chart — role="img" with descriptive aria-label
// ---------------------------------------------------------------------------

describe('Chart ARIA', () => {
  const sampleData = [
    { day: 0, pH: 7.0, DO: 50 },
    { day: 1, pH: 7.1, DO: 48 },
  ];

  it('wraps chart in role="img" with descriptive aria-label', () => {
    render(
      <Chart
        data={sampleData}
        xKey="day"
        series={[
          { dataKey: 'pH', name: 'pH' },
          { dataKey: 'DO', name: 'Dissolved Oxygen' },
        ]}
        title="Environment"
      />,
    );

    const chartImg = screen.getByRole('img');
    expect(chartImg).toHaveAttribute(
      'aria-label',
      'Environment line chart showing pH, Dissolved Oxygen',
    );
  });

  it('generates aria-label without title prefix when title is omitted', () => {
    render(
      <Chart
        data={sampleData}
        xKey="day"
        series={[{ dataKey: 'pH', name: 'pH' }]}
      />,
    );

    const chartImg = screen.getByRole('img');
    expect(chartImg).toHaveAttribute('aria-label', 'Line chart showing pH');
  });
});

// ---------------------------------------------------------------------------
// FormField — id for label association
// ---------------------------------------------------------------------------

describe('FormField ARIA', () => {
  it('sets id from explicit id prop for label association', () => {
    render(<FormField id="my-field" label="Name" />);
    const input = document.getElementById('my-field');
    expect(input).toBeInTheDocument();
  });

  it('falls back to name prop as id when id is not provided', () => {
    render(<FormField name="email" label="Email" />);
    const input = document.getElementById('email');
    expect(input).toBeInTheDocument();
  });
});
