import type { Meta, StoryObj } from '@storybook/react';
import { Chart } from './index';

const sampleData = Array.from({ length: 50 }, (_, i) => ({
  day: +(i * 0.28).toFixed(2),
  pH: +(6.8 + Math.random() * 0.4).toFixed(2),
  DO: +(40 + Math.random() * 20).toFixed(1),
  temperature: +(36 + Math.random() * 0.5).toFixed(1),
}));

const meta: Meta<typeof Chart> = {
  title: 'Shared/Chart',
  component: Chart,
  args: {
    data: sampleData,
    xKey: 'day',
    xLabel: 'Batch Day',
    height: 300,
  },
};

export default meta;
type Story = StoryObj<typeof Chart>;

export const SingleSeries: Story = {
  args: {
    title: 'pH Over Time',
    series: [{ dataKey: 'pH', name: 'pH', color: '#1976d2' }],
    yLabel: '',
  },
};

export const MultipleSeries: Story = {
  args: {
    title: 'Process Parameters',
    series: [
      { dataKey: 'pH', name: 'pH', color: '#1976d2' },
      { dataKey: 'DO', name: 'DO (%)', color: '#d32f2f' },
      { dataKey: 'temperature', name: 'Temp (°C)', color: '#f57c00' },
    ],
  },
};

export const EmptyData: Story = {
  args: {
    title: 'No Data',
    data: [],
    series: [{ dataKey: 'pH', name: 'pH' }],
  },
};
