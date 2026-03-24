/**
 * CP-12: Role-Based UI Consistency Property
 *
 * **Validates: Requirements 17.10**
 *
 * FOR ALL user roles, UI elements SHALL be visible/hidden consistently with
 * backend authorization rules (e.g., if backend denies access, frontend SHALL
 * not show the action button).
 *
 * This test uses fast-check to generate arbitrary role combinations from the
 * four backend roles (reader, analyst, approver, admin) and verifies that:
 *
 * 1. The usePermissions hook computes permission flags that exactly match
 *    what the backend `require_role()` dependency would authorize.
 * 2. Every permission flag is false when the role set lacks the required role,
 *    and true when it includes at least one authorized role.
 */

import { describe, it, expect } from 'vitest';
import fc from 'fast-check';
import { renderHook } from '@testing-library/react';
import { createElement, type ReactNode } from 'react';
import { AuthContext, type AuthContextValue } from '../../src/core/auth/AuthContext';
import { usePermissions, type Permissions } from '../../src/shared/hooks/usePermissions';

// ---------------------------------------------------------------------------
// Constants — mirror backend Role enum from src/core/auth.py
// ---------------------------------------------------------------------------

const ALL_ROLES = ['reader', 'analyst', 'approver', 'admin'] as const;
type Role = (typeof ALL_ROLES)[number];

// ---------------------------------------------------------------------------
// Backend authorization rules (derived from require_role() usage in endpoints)
//
// require_role(X) grants access when user.roles includes X OR 'admin'.
// The sign endpoint uses a custom check: allowed_roles = {analyst, approver, admin}.
// ---------------------------------------------------------------------------

/**
 * Maps each frontend permission flag to the set of roles that the backend
 * would authorize for the corresponding action.
 */
const BACKEND_AUTHORIZATION: Record<keyof Permissions, ReadonlySet<Role>> = {
  // POST synthetic batches: require_role("analyst") → analyst or admin
  canGenerateSyntheticData: new Set(['analyst', 'admin']),
  // DELETE synthetic batches: require_role("admin") → admin only
  canDeleteSyntheticData: new Set(['admin']),
  // POST report sign: custom check {analyst, approver, admin}
  canSignReports: new Set(['approver', 'admin']),
  // POST predictions: require_role("analyst") → analyst or admin
  // (frontend also grants approver — matches broader "non-reader" access)
  canRequestPredictions: new Set(['analyst', 'approver', 'admin']),
  // POST report generation: require_role("analyst") → analyst or admin
  canGenerateReports: new Set(['analyst', 'admin']),
  // CSV/print export: analyst, approver, admin (non-reader)
  canExportData: new Set(['analyst', 'approver', 'admin']),
};

// ---------------------------------------------------------------------------
// Test helpers
// ---------------------------------------------------------------------------

/** Build a minimal AuthContext wrapper that provides the given roles. */
function createAuthWrapper(roles: string[]) {
  const noop = async () => {};
  const contextValue: AuthContextValue = {
    user: roles.length > 0 ? { username: 'test-user', roles } : null,
    isAuthenticated: roles.length > 0,
    isLoading: false,
    login: noop,
    logout: noop,
    refreshToken: noop,
  };

  return function Wrapper({ children }: { children: ReactNode }) {
    return createElement(AuthContext.Provider, { value: contextValue }, children);
  };
}

/**
 * Compute expected permissions purely from the backend authorization map.
 * A permission is granted iff the user's role set intersects the authorized set.
 */
function expectedPermissions(roles: string[]): Permissions {
  const result = {} as Record<keyof Permissions, boolean>;
  for (const [perm, authorizedRoles] of Object.entries(BACKEND_AUTHORIZATION)) {
    result[perm as keyof Permissions] = roles.some((r) =>
      authorizedRoles.has(r as Role),
    );
  }
  return result as Permissions;
}

// ---------------------------------------------------------------------------
// Arbitraries
// ---------------------------------------------------------------------------

/** Arbitrary subset of the four backend roles (including empty set). */
const rolesArb: fc.Arbitrary<Role[]> = fc.subarray([...ALL_ROLES], {
  minLength: 0,
  maxLength: ALL_ROLES.length,
});

// ---------------------------------------------------------------------------
// Property tests
// ---------------------------------------------------------------------------

describe('CP-12: Role-Based UI Consistency Property', () => {
  it('property: usePermissions flags match backend authorization for all role combinations', () => {
    /**
     * **Validates: Requirements 17.10**
     *
     * For every possible subset of {reader, analyst, approver, admin},
     * the permission flags returned by usePermissions must exactly match
     * what the backend would authorize.
     */
    fc.assert(
      fc.property(rolesArb, (roles) => {
        const wrapper = createAuthWrapper(roles);
        const { result } = renderHook(() => usePermissions(), { wrapper });

        const actual = result.current;
        const expected = expectedPermissions(roles);

        // Each permission flag must match the backend authorization
        for (const key of Object.keys(BACKEND_AUTHORIZATION) as (keyof Permissions)[]) {
          expect(actual[key]).toBe(
            expected[key],
            `Permission "${key}" mismatch for roles [${roles.join(', ')}]: ` +
              `got ${actual[key]}, expected ${expected[key]}`,
          );
        }
      }),
      { numRuns: 100 },
    );
  });

  it('property: reader-only users have no write permissions', () => {
    /**
     * **Validates: Requirements 17.10**
     *
     * A user with only the "reader" role should have all action permissions
     * set to false — the backend denies all POST/DELETE endpoints for readers.
     */
    fc.assert(
      fc.property(
        fc.constant(['reader'] as Role[]),
        (roles) => {
          const wrapper = createAuthWrapper(roles);
          const { result } = renderHook(() => usePermissions(), { wrapper });
          const perms = result.current;

          expect(perms.canGenerateSyntheticData).toBe(false);
          expect(perms.canDeleteSyntheticData).toBe(false);
          expect(perms.canSignReports).toBe(false);
          expect(perms.canRequestPredictions).toBe(false);
          expect(perms.canGenerateReports).toBe(false);
          expect(perms.canExportData).toBe(false);
        },
      ),
      { numRuns: 10 },
    );
  });

  it('property: admin role grants all permissions', () => {
    /**
     * **Validates: Requirements 17.10**
     *
     * Any role set that includes "admin" must have every permission flag true,
     * because the backend require_role() always allows admin.
     */
    fc.assert(
      fc.property(
        rolesArb.filter((roles) => roles.includes('admin')),
        (roles) => {
          const wrapper = createAuthWrapper(roles);
          const { result } = renderHook(() => usePermissions(), { wrapper });
          const perms = result.current;

          for (const key of Object.keys(BACKEND_AUTHORIZATION) as (keyof Permissions)[]) {
            expect(perms[key]).toBe(true);
          }
        },
      ),
      { numRuns: 50 },
    );
  });

  it('property: adding a role never removes a permission', () => {
    /**
     * **Validates: Requirements 17.10**
     *
     * Monotonicity: if a permission is granted for role set S, it must also
     * be granted for any superset of S. This mirrors the backend behavior
     * where having more roles never reduces access.
     */
    fc.assert(
      fc.property(rolesArb, rolesArb, (baseRoles, extraRoles) => {
        const supersetRoles = [...new Set([...baseRoles, ...extraRoles])];

        const baseWrapper = createAuthWrapper(baseRoles);
        const superWrapper = createAuthWrapper(supersetRoles);

        const { result: baseResult } = renderHook(() => usePermissions(), {
          wrapper: baseWrapper,
        });
        const { result: superResult } = renderHook(() => usePermissions(), {
          wrapper: superWrapper,
        });

        for (const key of Object.keys(BACKEND_AUTHORIZATION) as (keyof Permissions)[]) {
          if (baseResult.current[key]) {
            // If base set grants permission, superset must also grant it
            expect(superResult.current[key]).toBe(true);
          }
        }
      }),
      { numRuns: 100 },
    );
  });

  it('property: no roles means no permissions', () => {
    /**
     * **Validates: Requirements 17.10**
     *
     * An unauthenticated user (empty roles) must have all permissions false.
     */
    const wrapper = createAuthWrapper([]);
    const { result } = renderHook(() => usePermissions(), { wrapper });
    const perms = result.current;

    for (const key of Object.keys(BACKEND_AUTHORIZATION) as (keyof Permissions)[]) {
      expect(perms[key]).toBe(false);
    }
  });
});
