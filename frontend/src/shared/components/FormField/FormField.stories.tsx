import type { Meta, StoryObj } from '@storybook/react';
import { FormField } from './index';

const meta: Meta<typeof FormField> = {
  title: 'Shared/FormField',
  component: FormField,
};

export default meta;
type Story = StoryObj<typeof FormField>;

export const TextInput: Story = {
  args: {
    label: 'Product',
    value: 'mAb-A',
    helperText: 'Enter the product identifier',
  },
};

export const NumberInput: Story = {
  args: {
    label: 'Duration (days)',
    type: 'number',
    value: '14',
    helperText: '1–30 days',
  },
};

export const WithError: Story = {
  args: {
    label: 'Scale (liters)',
    type: 'number',
    value: '-5',
    error: 'Scale must be between 0.1 and 20,000',
    helperText: '0.1–20,000 L',
  },
};

export const SelectField: Story = {
  args: {
    label: 'Scenario',
    value: 'normal',
    options: [
      { value: 'normal', label: 'Normal Operation' },
      { value: 'spc_violation', label: 'SPC Violation' },
      { value: 'equipment_failure', label: 'Equipment Failure' },
      { value: 'contamination', label: 'Contamination Event' },
      { value: 'optimization', label: 'Process Optimization' },
    ],
  },
};

export const Required: Story = {
  args: {
    label: 'Facility',
    required: true,
    value: '',
    helperText: 'This field is required',
  },
};
