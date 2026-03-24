import type { Meta, StoryObj } from '@storybook/react';
import { LoadingSpinner } from './index';

const meta: Meta<typeof LoadingSpinner> = {
  title: 'Shared/LoadingSpinner',
  component: LoadingSpinner,
};

export default meta;
type Story = StoryObj<typeof LoadingSpinner>;

export const Default: Story = {};

export const WithMessage: Story = {
  args: {
    message: 'Loading batch data…',
  },
};

export const FullPage: Story = {
  args: {
    message: 'Initializing application…',
    fullPage: true,
  },
};

export const ProgressBar: Story = {
  args: {
    variant: 'progress',
    progress: 65,
    message: 'Generating 10 batches…',
  },
};

export const IndeterminateProgress: Story = {
  args: {
    variant: 'progress',
    message: 'Processing…',
  },
};

export const LargeSpinner: Story = {
  args: {
    size: 80,
    message: 'Please wait…',
  },
};
