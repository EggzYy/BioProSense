import type { Meta, StoryObj } from '@storybook/react';
import { ErrorAlert } from './index';

const meta: Meta<typeof ErrorAlert> = {
  title: 'Shared/ErrorAlert',
  component: ErrorAlert,
};

export default meta;
type Story = StoryObj<typeof ErrorAlert>;

export const SimpleMessage: Story = {
  args: {
    message: 'Failed to load batch data. Please try again.',
    title: 'Load Error',
  },
};

export const WithRetry: Story = {
  args: {
    message: 'Generation failed due to a server error.',
    title: 'Generation Failed',
    onRetry: () => alert('Retrying…'),
  },
};

export const WithDismiss: Story = {
  args: {
    message: 'Resource not found.',
    onDismiss: () => alert('Dismissed'),
  },
};

export const StructuredError: Story = {
  args: {
    appError: {
      message: 'Validation failed',
      suggestion: 'Check your input values and try again.',
      fieldErrors: {
        duration_days: ['Must be between 1 and 30'],
        scale_liters: ['Must be greater than 0'],
      },
      statusCode: 422,
    },
    title: 'Validation Error',
  },
};

export const Warning: Story = {
  args: {
    message: 'This batch is marked as synthetic data.',
    severity: 'warning',
  },
};
