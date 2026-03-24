import type { Meta, StoryObj } from '@storybook/react';
import { Button, Stack } from '@mui/material';
import { NotificationProvider, useNotification } from './NotificationContext';

function NotificationDemo() {
  const { showSuccess, showError, showWarning, showInfo } = useNotification();

  return (
    <Stack spacing={2} direction="row">
      <Button
        variant="contained"
        color="success"
        onClick={() => showSuccess('Batch generated successfully!')}
      >
        Success
      </Button>
      <Button
        variant="contained"
        color="error"
        onClick={() => showError('Generation failed. Please try again.')}
      >
        Error
      </Button>
      <Button
        variant="contained"
        color="warning"
        onClick={() => showWarning('This batch contains synthetic data.')}
      >
        Warning
      </Button>
      <Button
        variant="contained"
        color="info"
        onClick={() => showInfo('Report generation started.')}
      >
        Info
      </Button>
    </Stack>
  );
}

const meta: Meta = {
  title: 'Shared/Notification',
  decorators: [
    (Story) => (
      <NotificationProvider>
        <Story />
      </NotificationProvider>
    ),
  ],
};

export default meta;

export const AllVariants: StoryObj = {
  render: () => <NotificationDemo />,
};
