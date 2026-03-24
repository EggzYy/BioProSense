import type { Meta, StoryObj } from '@storybook/react';
import { DataTable, type Column } from './index';

interface SampleRow {
  id: string;
  product: string;
  titer: number;
  status: string;
}

const columns: Column<SampleRow>[] = [
  { id: 'id', label: 'Batch ID', sortable: true },
  { id: 'product', label: 'Product', sortable: true },
  { id: 'titer', label: 'Final Titer (g/L)', sortable: true, align: 'right' },
  { id: 'status', label: 'Status' },
];

const rows: SampleRow[] = Array.from({ length: 60 }, (_, i) => ({
  id: `BATCH-${String(i + 1).padStart(3, '0')}`,
  product: i % 2 === 0 ? 'mAb-A' : 'mAb-B',
  titer: +(2 + Math.random() * 4).toFixed(2),
  status: i % 5 === 0 ? 'rejected' : 'released',
}));

const meta: Meta<typeof DataTable<SampleRow>> = {
  title: 'Shared/DataTable',
  component: DataTable,
  args: {
    columns,
    rows,
    getRowKey: (row: SampleRow) => row.id,
    title: 'Batch Records',
  },
};

export default meta;
type Story = StoryObj<typeof DataTable<SampleRow>>;

export const Default: Story = {};

export const WithRowClick: Story = {
  args: {
    onRowClick: (row: SampleRow) => alert(`Clicked ${row.id}`),
  },
};

export const Empty: Story = {
  args: { rows: [] },
};

export const CustomPageSize: Story = {
  args: { defaultRowsPerPage: 10 },
};
