/**
 * usePermissions — derives permission flags from the current user's roles.
 *
 * Role hierarchy (backend RBAC):
 *   reader < analyst < approver < admin
 *
 * Req 17.10: hide/disable UI elements based on role.
 */

import { useMemo } from 'react';
import { useAuth } from '@/core/auth/useAuth';

export interface Permissions {
  canGenerateSyntheticData: boolean;
  canDeleteSyntheticData: boolean;
  canSignReports: boolean;
  canRequestPredictions: boolean;
  canGenerateReports: boolean;
  canExportData: boolean;
}

function hasRole(roles: string[], target: string): boolean {
  return roles.includes(target);
}

function hasAnyRole(roles: string[], targets: string[]): boolean {
  return targets.some((t) => roles.includes(t));
}

export function usePermissions(): Permissions {
  const { user } = useAuth();
  const roles = user?.roles ?? [];

  return useMemo<Permissions>(
    () => ({
      canGenerateSyntheticData: hasAnyRole(roles, ['analyst', 'admin']),
      canDeleteSyntheticData: hasRole(roles, 'admin'),
      canSignReports: hasAnyRole(roles, ['approver', 'admin']),
      canRequestPredictions: hasAnyRole(roles, ['analyst', 'approver', 'admin']),
      canGenerateReports: hasAnyRole(roles, ['analyst', 'admin']),
      canExportData: hasAnyRole(roles, ['analyst', 'approver', 'admin']),
    }),
    [roles],
  );
}
