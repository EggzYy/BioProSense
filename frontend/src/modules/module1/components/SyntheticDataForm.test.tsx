import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import SyntheticDataForm, {
  validateForm,
  toConfig,
  type FormValues,
} from './SyntheticDataForm';

/* ------------------------------------------------------------------ */
/*  validateForm unit tests                                            */
/* ------------------------------------------------------------------ */

const VALID_VALUES: FormValues = {
  product: 'mAb-A',
  facility: 'FAC-001',
  scale_liters: '2000',
  duration_days: '14',
  sampling_frequency_hz: '0.0003',
  scenario: 'normal',
  seed: '',
  quality_outcome: '',
  include_lims_data: true,
  bulk_count: '1',
};

describe('validateForm', () => {
  it('returns no errors for valid default values', () => {
    expect(Object.keys(validateForm(VALID_VALUES))).toHaveLength(0);
  });

  it('requires product', () => {
    const errors = validateForm({ ...VALID_VALUES, product: '' });
    expect(errors.product).toBeDefined();
  });

  it('requires facility', () => {
    const errors = validateForm({ ...VALID_VALUES, facility: '' });
    expect(errors.facility).toBeDefined();
  });

  it('rejects scale outside range', () => {
    expect(validateForm({ ...VALID_VALUES, scale_liters: '0' }).scale_liters).toBeDefined();
    expect(validateForm({ ...VALID_VALUES, scale_liters: '30000' }).scale_liters).toBeDefined();
  });

  it('rejects duration outside 1-30', () => {
    expect(validateForm({ ...VALID_VALUES, duration_days: '0' }).duration_days).toBeDefined();
    expect(validateForm({ ...VALID_VALUES, duration_days: '31' }).duration_days).toBeDefined();
  });

  it('rejects invalid seed', () => {
    expect(validateForm({ ...VALID_VALUES, seed: '-1' }).seed).toBeDefined();
    expect(validateForm({ ...VALID_VALUES, seed: '3.5' }).seed).toBeDefined();
  });

  it('accepts empty seed', () => {
    expect(validateForm({ ...VALID_VALUES, seed: '' }).seed).toBeUndefined();
  });

  it('rejects non-integer bulk count', () => {
    expect(validateForm({ ...VALID_VALUES, bulk_count: '2.5' }).bulk_count).toBeDefined();
  });

  it('rejects bulk count outside 1-100', () => {
    expect(validateForm({ ...VALID_VALUES, bulk_count: '0' }).bulk_count).toBeDefined();
    expect(validateForm({ ...VALID_VALUES, bulk_count: '101' }).bulk_count).toBeDefined();
  });

  it('rejects invalid quality_outcome', () => {
    expect(
      validateForm({ ...VALID_VALUES, quality_outcome: 'invalid' }).quality_outcome,
    ).toBeDefined();
  });
});

/* ------------------------------------------------------------------ */
/*  toConfig unit tests                                                */
/* ------------------------------------------------------------------ */

describe('toConfig', () => {
  it('converts string values to typed config', () => {
    const config = toConfig(VALID_VALUES);
    expect(config.product).toBe('mAb-A');
    expect(config.scale_liters).toBe(2000);
    expect(config.duration_days).toBe(14);
    expect(config.seed).toBeUndefined();
    expect(config.quality_outcome).toBeUndefined();
    expect(config.include_lims_data).toBe(true);
  });

  it('includes seed when provided', () => {
    const config = toConfig({ ...VALID_VALUES, seed: '42' });
    expect(config.seed).toBe(42);
  });

  it('includes quality_outcome when provided', () => {
    const config = toConfig({ ...VALID_VALUES, quality_outcome: 'high' });
    expect(config.quality_outcome).toBe('high');
  });
});

/* ------------------------------------------------------------------ */
/*  Component rendering tests                                          */
/* ------------------------------------------------------------------ */

describe('SyntheticDataForm component', () => {
  const onSubmit = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders the form with core fields', () => {
    render(<SyntheticDataForm onSubmit={onSubmit} />);
    expect(screen.getByText('Generation Configuration')).toBeInTheDocument();
    expect(screen.getByLabelText(/product/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/facility/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/scale/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/duration/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/scenario/i)).toBeInTheDocument();
  });

  it('renders submit button with correct label', () => {
    render(<SyntheticDataForm onSubmit={onSubmit} />);
    expect(screen.getByRole('button', { name: /generate batch/i })).toBeInTheDocument();
  });

  it('disables submit button when isLoading is true', () => {
    render(<SyntheticDataForm onSubmit={onSubmit} isLoading />);
    // The button text changes to "Generating…" and is disabled
    const btn = screen.getByRole('button', { name: /generate/i });
    expect(btn).toBeDisabled();
  });

  it('calls onSubmit with valid config on form submit', async () => {
    render(<SyntheticDataForm onSubmit={onSubmit} />);
    await userEvent.click(screen.getByRole('button', { name: /generate batch/i }));
    expect(onSubmit).toHaveBeenCalledTimes(1);
    const [config, count] = onSubmit.mock.calls[0];
    expect(config.product).toBe('mAb-A');
    expect(count).toBe(1);
  });

  it('shows bulk label when batch count > 1', async () => {
    render(<SyntheticDataForm onSubmit={onSubmit} />);
    const countInput = screen.getByLabelText(/number of batches/i);
    await userEvent.clear(countInput);
    await userEvent.type(countInput, '5');
    expect(screen.getByRole('button', { name: /generate 5 batches/i })).toBeInTheDocument();
  });
});
