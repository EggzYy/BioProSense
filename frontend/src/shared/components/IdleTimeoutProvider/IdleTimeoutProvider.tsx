/**
 * IdleTimeoutProvider — shows a warning dialog before auto-logout due to inactivity.
 *
 * Uses useIdleTimeout to track activity. 2 minutes before the 30-minute timeout,
 * a dialog warns the user. If they click "Stay Logged In", the timer resets.
 * Otherwise, logout is called automatically.
 *
 * Requirements: 26.10
 */

import { useState, useCallback, type ReactNode } from 'react';
import {
  Dialog,
  DialogTitle,
  DialogContent,
  DialogContentText,
  DialogActions,
  Button,
} from '@mui/material';
import { useAuth } from '@/core/auth/useAuth';
import { useIdleTimeout } from '@/shared/hooks/useIdleTimeout';

export function IdleTimeoutProvider({ children }: { children: ReactNode }) {
  const { isAuthenticated, logout } = useAuth();
  const [warningOpen, setWarningOpen] = useState(false);

  const handleWarning = useCallback(() => {
    setWarningOpen(true);
  }, []);

  const handleTimeout = useCallback(() => {
    setWarningOpen(false);
    logout();
  }, [logout]);

  const { resetTimer } = useIdleTimeout({
    onTimeout: handleTimeout,
    onWarning: handleWarning,
    enabled: isAuthenticated,
  });

  const handleStayLoggedIn = useCallback(() => {
    setWarningOpen(false);
    resetTimer();
  }, [resetTimer]);

  return (
    <>
      {children}
      <Dialog
        open={warningOpen}
        aria-labelledby="idle-timeout-dialog-title"
        disableEscapeKeyDown
      >
        <DialogTitle id="idle-timeout-dialog-title">
          Session Expiring
        </DialogTitle>
        <DialogContent>
          <DialogContentText>
            Your session will expire in 2 minutes due to inactivity. Click
            below to stay logged in.
          </DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button
            onClick={handleStayLoggedIn}
            variant="contained"
            autoFocus
          >
            Stay Logged In
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}
