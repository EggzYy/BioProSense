/**
 * AuthGuard — route protection component.
 *
 * - Redirects unauthenticated users to /login (Req 17.1)
 * - Optionally checks user role; shows "Access Denied" on mismatch (Req 17.11, 17.12)
 */

import { Navigate, useLocation } from 'react-router-dom';
import { useAuth } from './useAuth';
import { Box, Typography, Button } from '@mui/material';

export interface AuthGuardProps {
  /** Roles allowed to access the wrapped route. If omitted, any authenticated user is allowed. */
  allowedRoles?: string[];
  children: React.ReactNode;
}

export function AuthGuard({ allowedRoles, children }: AuthGuardProps) {
  const { isAuthenticated, user } = useAuth();
  const location = useLocation();

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (allowedRoles && user && !user.roles.some((r) => allowedRoles.includes(r))) {
    return (
      <Box
        sx={{
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          minHeight: '60vh',
          gap: 2,
        }}
      >
        <Typography variant="h5" color="error">
          Access Denied
        </Typography>
        <Typography color="text.secondary">
          You do not have permission to view this page.
        </Typography>
        <Button variant="outlined" href="/">
          Go Home
        </Button>
      </Box>
    );
  }

  return <>{children}</>;
}
