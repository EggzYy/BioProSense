/**
 * Keyboard navigation tests for DataTable.
 *
 * Validates: Requirements 18.5, 18.8
 */
import { render, fireEvent } from '@testing-library/react';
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

/** Helper: get the clickable data rows from the table body */
function getClickableRows() {
  const tbody = document.querySelector('tbody');
  if (!tbody) return [];
  return Array.from(tbody.querySelectorAll('tr[tabindex="0"]'));
}

describe('DataTable keyboard navigation', () => {
  it('clickable rows have tabIndex=0 and aria-label', () => {
    const onClick = vi.fn();
    render(
      <DataTable columns={columns} rows={rows} getRowKey={(r) => r.id} onRowClick={onClick} />,
    );

    const dataRows = getClickableRows();
    expect(dataRows.length).toBe(3);
    dataRows.forEach((row) => {
      expect(row.getAttribute('tabindex')).toBe('0');
      expect(row.getAttribute('aria-label')).toMatch(/View details for row/);
    });
  });

  it('non-clickable rows do not have tabIndex', () => {
    render(<DataTable columns={columns} rows={rows} getRowKey={(r) => r.id} />);

    const dataRows = getClickableRows();
    expect(dataRows.length).toBe(0);
  });

  it('triggers onRowClick when Enter is pressed on a focused row', () => {
    const onClick = vi.fn();
    render(
      <DataTable columns={columns} rows={rows} getRowKey={(r) => r.id} onRowClick={onClick} />,
    );

    const dataRows = getClickableRows();
    expect(dataRows.length).toBeGreaterThan(0);
    (dataRows[0] as HTMLElement).focus();
    fireEvent.keyDown(dataRows[0], { key: 'Enter' });

    expect(onClick).toHaveBeenCalledTimes(1);
    expect(onClick).toHaveBeenCalledWith(rows[0]);
  });

  it('triggers onRowClick when Space is pressed on a focused row', () => {
    const onClick = vi.fn();
    render(
      <DataTable columns={columns} rows={rows} getRowKey={(r) => r.id} onRowClick={onClick} />,
    );

    const dataRows = getClickableRows();
    expect(dataRows.length).toBeGreaterThan(0);
    (dataRows[1] as HTMLElement).focus();
    fireEvent.keyDown(dataRows[1], { key: ' ' });

    expect(onClick).toHaveBeenCalledTimes(1);
    expect(onClick).toHaveBeenCalledWith(rows[1]);
  });

  it('sort labels are keyboard accessible via Tab', async () => {
    const user = userEvent.setup();
    render(<DataTable columns={columns} rows={rows} getRowKey={(r) => r.id} />);

    // Tab into the table — sort labels should be reachable
    await user.tab();
    const activeEl = document.activeElement;
    // MUI TableSortLabel renders as a span with role="button"
    expect(activeEl?.tagName).toBe('SPAN');
    expect(activeEl?.getAttribute('role')).toBe('button');
  });
});
