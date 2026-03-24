import { render, screen } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { FormField } from './index';

describe('FormField', () => {
  it('renders a text input with label', () => {
    render(<FormField label="Product" />);
    expect(screen.getByLabelText('Product')).toBeInTheDocument();
  });

  it('displays an error message', () => {
    render(<FormField label="Duration" error="Required" />);
    expect(screen.getByText('Required')).toBeInTheDocument();
  });

  it('renders a select field when options are provided', () => {
    render(
      <FormField
        label="Scenario"
        value="normal"
        options={[
          { label: 'Normal', value: 'normal' },
          { label: 'SPC Violation', value: 'spc_violation' },
        ]}
      />,
    );
    expect(screen.getByLabelText('Scenario')).toBeInTheDocument();
  });

  it('shows helper text when no error', () => {
    render(<FormField label="Seed" helperText="Optional for reproducibility" />);
    expect(screen.getByText('Optional for reproducibility')).toBeInTheDocument();
  });

  it('replaces helper text with error when both provided', () => {
    render(<FormField label="Seed" helperText="Optional" error="Must be positive" />);
    // Error takes the primary helper slot
    expect(screen.getByText('Must be positive')).toBeInTheDocument();
    // Original helper text still shown in secondary slot
    expect(screen.getByText('Optional')).toBeInTheDocument();
  });
});
