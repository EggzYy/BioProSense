import { render, screen } from '@testing-library/react';
import { describe, it, expect, vi, beforeAll } from 'vitest';
import { Chart } from './index';

// recharts uses ResizeObserver internally — stub it for jsdom
beforeAll(() => {
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
});

const sampleData = [
  { day: 0, ph: 7.0, temp: 36.5 },
  { day: 1, ph: 7.1, temp: 36.6 },
  { day: 2, ph: 6.9, temp: 36.4 },
];

describe('Chart', () => {
  it('renders a title when provided', () => {
    render(
      <Chart
        data={sampleData}
        xKey="day"
        series={[{ dataKey: 'ph', name: 'pH' }]}
        title="pH Over Time"
      />,
    );
    expect(screen.getByText('pH Over Time')).toBeInTheDocument();
  });

  it('renders without crashing when data is empty', () => {
    const { container } = render(
      <Chart data={[]} xKey="day" series={[{ dataKey: 'ph', name: 'pH' }]} />,
    );
    expect(container).toBeTruthy();
  });

  it('renders multiple series', () => {
    const { container } = render(
      <Chart
        data={sampleData}
        xKey="day"
        series={[
          { dataKey: 'ph', name: 'pH' },
          { dataKey: 'temp', name: 'Temperature' },
        ]}
      />,
    );
    expect(container).toBeTruthy();
  });
});
