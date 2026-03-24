import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi } from 'vitest';
import { DataTable, type Column } from './index';

interface TestRow {
  id: string;
  name: string;
  value: number;
}

const columns: Column<TestRow>[] = [
  { id: 'id', label: 'ID' },
  { id: 'name', label: 'Name' },
  { id: 'value', label: 'Value', align: 'right' },
];

const rows: TestRow[] = [
  { id: '1', name: 'Alpha', value: 30 },
  { id: '2', name: 'Beta', value: 10 },
  { id: '3', name: 'Gamma', value: 20 },
];

describe('DataTable', () => {
  it('renders column headers and rows', () => {
    render(<DataTable columns={columns} rows={rows} getRowKey={(r) => r.id} />);
    expect(screen.getByText('ID')).toBeInTheDocument();
    expect(screen.getByText('Name')).toBeInTheDocument();
    expect(screen.getByText('Alpha')).toBeInTheDocument();
    expect(screen.getByText('Beta')).toBeInTheDocument();
    expect(screen.getByText('Gamma')).toBeInTheDocument();
  });

  it('shows empty state when no rows', () => {
    render(<DataTable columns={columns} rows={[]} getRowKey={(r) => r.id} />);
    expect(screen.getByText('No data available')).toBeInTheDocument();
  });

  it('sorts rows when a column header is clicked', async () => {
    render(<DataTable columns={columns} rows={rows} getRowKey={(r) => r.id} />);

    // Click "Value" to sort ascending
    await userEvent.click(screen.getByText('Value'));

    const tableBody = screen.getAllByRole('row').slice(1); // skip header
    const firstRowCells = within(tableBody[0]).getAllByRole('cell');
    expect(firstRowCells[2].textContent).toBe('10'); // Beta has lowest value

    // Click again to sort descending
    await userEvent.click(screen.getByText('Value'));
    const tableBody2 = screen.getAllByRole('row').slice(1);
    const firstRowCells2 = within(tableBody2[0]).getAllByRole('cell');
    expect(firstRowCells2[2].textContent).toBe('30'); // Alpha has highest value
  });

  it('calls onRowClick when a row is clicked', async () => {
    const onClick = vi.fn();
    render(
      <DataTable columns={columns} rows={rows} getRowKey={(r) => r.id} onRowClick={onClick} />,
    );
    await userEvent.click(screen.getByText('Beta'));
    expect(onClick).toHaveBeenCalledWith(rows[1]);
  });

  it('paginates rows client-side', async () => {
    const manyRows: TestRow[] = Array.from({ length: 30 }, (_, i) => ({
      id: String(i),
      name: `Row ${i}`,
      value: i,
    }));

    render(
      <DataTable
        columns={columns}
        rows={manyRows}
        getRowKey={(r) => r.id}
        defaultRowsPerPage={10}
      />,
    );

    // Should show first 10 rows
    expect(screen.getByText('Row 0')).toBeInTheDocument();
    expect(screen.getByText('Row 9')).toBeInTheDocument();
    expect(screen.queryByText('Row 10')).not.toBeInTheDocument();

    // Navigate to next page
    const nextButton = screen.getByLabelText(/next page/i);
    await userEvent.click(nextButton);
    expect(screen.getByText('Row 10')).toBeInTheDocument();
    expect(screen.queryByText('Row 0')).not.toBeInTheDocument();
  });

  it('renders a title when provided', () => {
    render(<DataTable columns={columns} rows={rows} getRowKey={(r) => r.id} title="Batches" />);
    expect(screen.getByText('Batches')).toBeInTheDocument();
  });

  it('uses custom render function for cells', () => {
    const customColumns: Column<TestRow>[] = [
      ...columns.slice(0, 2),
      { id: 'value', label: 'Value', render: (row) => <strong>{row.value}x</strong> },
    ];
    render(<DataTable columns={customColumns} rows={rows} getRowKey={(r) => r.id} />);
    expect(screen.getByText('30x')).toBeInTheDocument();
  });
});
