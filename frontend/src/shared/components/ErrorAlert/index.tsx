/**
 * ErrorAlert — displays user-friendly error messages with actionable suggestions.
 *
 * Supports two usage modes:
 *  1. Simple: pass `message` (and optional `title`, `severity`)
 *  2. Structured: pass an `AppError` from errorHandler.ts to display
 *     the message, suggestion, and field-level validation errors.
 *
 * Never renders raw error objects, stack traces, or technical details.
 *
 * Requirements: 19.1-19.7
 */

import {
  Alert,
  AlertTitle,
  Box,
  Button,
  List,
  ListItem,
  ListItemText,
  Typography,
  type AlertColor,
} from '@mui/material';
import { type AxiosError } from 'axios';
import { handleApiError, type AppError } from '@/core/api/errorHandler';
import type { ApiResponse } from '@/types';

export interface ErrorAlertProps {
  /** Error message to display (used when appError is not provided) */
  message?: string;
  /** Structured error from handleApiError — takes precedence over message */
  appError?: AppError;
  /** Optional title for the alert */
  title?: string;
  /** Severity level */
  severity?: AlertColor;
  /** Callback when the user clicks retry */
  onRetry?: () => void;
  /** Callback when the alert is dismissed */
  onDismiss?: () => void;
}

/**
 * Sanitise a value so we never accidentally render an object, Error instance,
 * or anything that could leak technical details.
 */
function safeMessage(value: unknown): string {
  if (typeof value === 'string' && value.length > 0) return value;
  return 'An unexpected error occurred.';
}

export function ErrorAlert({
  message,
  appError,
  title,
  severity = 'error',
  onRetry,
  onDismiss,
}: ErrorAlertProps) {
  const displayMessage = appError ? safeMessage(appError.message) : safeMessage(message);
  const suggestion = appError?.suggestion;
  const fieldErrors = appError?.fieldErrors;
  const hasFieldErrors = fieldErrors && Object.keys(fieldErrors).length > 0;

  return (
    <Alert
      severity={severity}
      role="alert"
      aria-live="assertive"
      onClose={onDismiss}
      action={
        onRetry ? (
          <Button color="inherit" size="small" onClick={onRetry}>
            Retry
          </Button>
        ) : undefined
      }
      sx={{ my: 2 }}
    >
      {title && <AlertTitle>{title}</AlertTitle>}

      {displayMessage}

      {suggestion && (
        <Typography variant="body2" sx={{ mt: 1 }} color="text.secondary">
          {suggestion}
        </Typography>
      )}

      {hasFieldErrors && (
        <Box sx={{ mt: 1 }}>
          <List dense disablePadding>
            {Object.entries(fieldErrors).map(([field, errors]) =>
              errors.map((err, idx) => (
                <ListItem key={`${field}-${idx}`} disableGutters sx={{ py: 0 }}>
                  <ListItemText
                    primary={field === '_root' ? err : `${field}: ${err}`}
                    primaryTypographyProps={{ variant: 'body2' }}
                  />
                </ListItem>
              )),
            )}
          </List>
        </Box>
      )}
    </Alert>
  );
}

// ---------------------------------------------------------------------------
// ApiErrorAlert — convenience wrapper that accepts an AxiosError directly
// ---------------------------------------------------------------------------

export interface ApiErrorAlertProps {
  /** Raw Axios error — will be mapped to AppError internally */
  error: AxiosError<ApiResponse>;
  /** Optional title override */
  title?: string;
  /** Severity level */
  severity?: AlertColor;
  /** Callback when the user clicks retry */
  onRetry?: () => void;
  /** Callback when the alert is dismissed */
  onDismiss?: () => void;
}

/**
 * Accepts an AxiosError, converts it via `handleApiError`, and renders
 * a fully sanitised ErrorAlert. Pages can use this as a drop-in replacement
 * when they already have the raw Axios error.
 */
export function ApiErrorAlert({
  error,
  title,
  severity = 'error',
  onRetry,
  onDismiss,
}: ApiErrorAlertProps) {
  const appError = handleApiError(error);

  return (
    <ErrorAlert
      appError={appError}
      title={title}
      severity={severity}
      onRetry={onRetry}
      onDismiss={onDismiss}
    />
  );
}
