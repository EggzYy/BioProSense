import { Box, CircularProgress, LinearProgress, Typography } from '@mui/material';

export interface LoadingSpinnerProps {
  /** Optional message to display below the spinner */
  message?: string;
  /** Size of the spinner in px (only applies to 'spinner' variant) */
  size?: number;
  /** Whether to center the spinner in its container */
  fullPage?: boolean;
  /** Display variant: 'spinner' for circular, 'progress' for linear progress bar */
  variant?: 'spinner' | 'progress';
  /** Determinate progress value 0-100 (switches to determinate mode when provided) */
  progress?: number;
}

export function LoadingSpinner({
  message,
  size = 40,
  fullPage = false,
  variant = 'spinner',
  progress,
}: LoadingSpinnerProps) {
  const hasDeterminateProgress = typeof progress === 'number';

  return (
    <Box
      role="status"
      aria-label={message ?? 'Loading'}
      sx={{
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        gap: 2,
        ...(fullPage && { minHeight: '60vh' }),
        py: fullPage ? 0 : 4,
      }}
    >
      {variant === 'progress' ? (
        <Box sx={{ width: '100%' }}>
          <LinearProgress
            variant={hasDeterminateProgress ? 'determinate' : 'indeterminate'}
            value={hasDeterminateProgress ? progress : undefined}
          />
          {hasDeterminateProgress && (
            <Typography
              variant="body2"
              color="text.secondary"
              sx={{ mt: 1, textAlign: 'center' }}
            >
              {`${Math.round(progress)}%`}
            </Typography>
          )}
        </Box>
      ) : (
        <CircularProgress size={size} />
      )}
      {message && (
        <Typography variant="body2" color="text.secondary">
          {message}
        </Typography>
      )}
    </Box>
  );
}
