/**
 * NotificationContext — global toast notification system using MUI Snackbar + Alert.
 *
 * Provides showSuccess, showError, showWarning, showInfo methods via useNotification hook.
 *
 * - Success/warning/info notifications auto-dismiss after 5 seconds (Req 19.10)
 * - Error notifications require manual dismissal (Req 19.11)
 * - Supports stacking via a queue — shows one notification at a time
 *
 * Requirements: 19.9, 19.10, 19.11
 */

import {
  createContext,
  useCallback,
  useContext,
  useState,
  type ReactNode,
} from 'react';
import { Alert, Snackbar, type AlertColor } from '@mui/material';

interface Notification {
  id: number;
  message: string;
  severity: AlertColor;
}

interface NotificationContextValue {
  showSuccess: (message: string) => void;
  showError: (message: string) => void;
  showWarning: (message: string) => void;
  showInfo: (message: string) => void;
}

const NotificationContext = createContext<NotificationContextValue | null>(null);

let nextId = 0;

const AUTO_DISMISS_MS = 5000;

export function NotificationProvider({ children }: { children: ReactNode }) {
  const [, setQueue] = useState<Notification[]>([]);
  const [current, setCurrent] = useState<Notification | null>(null);
  const [open, setOpen] = useState(false);

  const enqueue = useCallback(
    (message: string, severity: AlertColor) => {
      const notification: Notification = { id: nextId++, message, severity };

      setCurrent((prev) => {
        if (prev === null) {
          // Nothing showing — display immediately
          setOpen(true);
          return notification;
        }
        // Something already showing — add to queue
        setQueue((q) => [...q, notification]);
        return prev;
      });
    },
    [],
  );

  const handleClose = useCallback(
    (_event?: React.SyntheticEvent | Event, reason?: string) => {
      // For error notifications, ignore clickaway — require explicit close
      if (reason === 'clickaway') return;
      setOpen(false);
    },
    [],
  );

  const handleExited = useCallback(() => {
    setCurrent(null);
    // Show next in queue after exit transition
    setQueue((q) => {
      if (q.length > 0) {
        const [next, ...rest] = q;
        // Use setTimeout(0) to let React settle before showing next
        setTimeout(() => {
          setCurrent(next);
          setOpen(true);
        }, 0);
        return rest;
      }
      return q;
    });
  }, []);

  const showSuccess = useCallback((message: string) => enqueue(message, 'success'), [enqueue]);
  const showError = useCallback((message: string) => enqueue(message, 'error'), [enqueue]);
  const showWarning = useCallback((message: string) => enqueue(message, 'warning'), [enqueue]);
  const showInfo = useCallback((message: string) => enqueue(message, 'info'), [enqueue]);

  const autoHideDuration =
    current?.severity === 'error' ? null : AUTO_DISMISS_MS;

  return (
    <NotificationContext.Provider
      value={{ showSuccess, showError, showWarning, showInfo }}
    >
      {children}
      <Snackbar
        open={open}
        autoHideDuration={autoHideDuration}
        onClose={handleClose}
        TransitionProps={{ onExited: handleExited }}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
      >
        {current ? (
          <Alert
            onClose={handleClose}
            severity={current.severity}
            variant="filled"
            sx={{ width: '100%' }}
          >
            {current.message}
          </Alert>
        ) : undefined}
      </Snackbar>
    </NotificationContext.Provider>
  );
}

export function useNotification(): NotificationContextValue {
  const ctx = useContext(NotificationContext);
  if (!ctx) {
    throw new Error('useNotification must be used within a NotificationProvider');
  }
  return ctx;
}
