/**
 * Tests for ChartTextFallback — text-only table fallback for charts.
 *
 * Validates: Requirement 28.8
 */

import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { ChartTextFallback } from './ChartTextFallback';

const sampleData = [
  { day: 0, pH: 7.0, DO: 55 },
  { day: 1, pH: 7.1, DO: 52 },
  { day: 2, pH: 6.9, DO: 48 },
];

const series = [
  { dataKey: 'pH', name: 'pH' },
  { dataKey: 'DO', name: 'Dissolved Oxygen' },
];

describe('ChartTextFallback', () => {
  it('renders table with correct data', () => {
    render(
      <ChartTextFallback data={sampleData} xKey="day" series={series} title="Process Data" />,
    );

    // Title
    expect(screen.getByText('Process Data')).toBeInTheDocument();

    // Column headers
    expect(screen.getByText('day')).toBeInTheDocument();
    expect(screen.getByText('pH')).toBeInTheDocument();
    expect(screen.getByText('Dissolved Oxygen')).toBeInTheDocument();

    // Data values
    expect(screen.getByText('7')).toBeInTheDocument();
    expect(screen.getByText('7.1')).toBeInTheDocument();
    expect(screen.getByText('55')).toBeInTheDocument();
    expect(screen.getByText('48')).toBeInTheDocument();
  });

  it('shows fallback message', () => {
    render(<ChartTextFallback data={sampleData} xKey="day" series={series} />);

    expect(
      screen.getByText(
        'Chart rendering is not available in your browser. Showing data as a table.',
      ),
    ).toBeInTheDocument();
  });

  it('handles empty data', () => {
    render(<ChartTextFallback data={[]} xKey="day" series={series} />);

    expect(screen.getByText('No data available')).toBeInTheDocument();
  });

  it('renders without title when not provided', () => {
    render(<ChartTextFallback data={sampleData} xKey="day" series={series} />);

    // The table should have an accessible label
    expect(screen.getByRole('table', { name: 'Chart data table' })).toBeInTheDocument();
  });

  it('shows dash for missing values', () => {
    const dataWithMissing = [{ day: 0, pH: 7.0 }]; // DO is missing
    render(<ChartTextFallback data={dataWithMissing} xKey="day" series={series} />);

    expect(screen.getByText('—')).toBeInTheDocument();
  });
});
