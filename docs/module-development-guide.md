# Module Development Guide

This guide explains how to add a new module to the BioProSense frontend dashboard. The platform uses a plugin-based architecture where each module is a self-contained package with its own routes, pages, components, and hooks.

## Architecture Overview

The frontend supports 9 modules. Currently only Module 1 (Bioprocess Data Analytics) is active. Modules 2–9 are registered as disabled placeholders. Each module is defined by a `ModuleDefinition` and registered with the `ModuleRegistry` singleton.

```
frontend/src/modules/
├── module1/          # Active — Bioprocess Data Analytics
│   ├── pages/        # Page components (lazy-loaded)
│   ├── components/   # Module-specific components
│   └── hooks/        # Module-specific React hooks
├── module2/          # Your new module goes here
│   ├── pages/
│   ├── components/
│   └── hooks/
...
```

## Module Interface

Every module must conform to the `ModuleDefinition` interface defined in `frontend/src/core/routing/ModuleRegistry.ts`:

```typescript
interface ModuleDefinition {
  /** Unique module identifier (e.g. "module2") */
  id: string;
  /** Display name shown in the sidebar */
  name: string;
  /** Short description */
  description: string;
  /** Navigation item for the sidebar */
  nav: {
    label: string;    // Sidebar label
    icon: string;     // MUI icon name (e.g. "TrendingUp")
    path: string;     // Base URL path (e.g. "/optimization")
  };
  /** Routes provided by this module */
  routes: ModuleRoute[];
  /** Roles allowed to access this module (empty = all authenticated) */
  allowedRoles: string[];
  /** Whether the module is currently enabled */
  enabled: boolean;
}

interface ModuleRoute {
  /** Relative path within the module (e.g. "dashboard") */
  path: string;
  /** Lazy-loaded page component */
  component: LazyExoticComponent<ComponentType>;
  /** Label for breadcrumbs / sub-nav */
  label: string;
}
```

## Step-by-Step: Adding a New Module

### 1. Create the module directory

```
frontend/src/modules/module2/
├── pages/
│   └── Dashboard.tsx
├── components/
└── hooks/
```

### 2. Create your first page

```typescript
// frontend/src/modules/module2/pages/Dashboard.tsx
import { Box, Typography } from '@mui/material';

export default function Dashboard() {
  return (
    <Box sx={{ p: 2 }}>
      <Typography variant="h5">Process Optimization</Typography>
      <Typography variant="body2" color="text.secondary">
        Optimize bioprocess parameters for improved yield and quality.
      </Typography>
    </Box>
  );
}
```

### 3. Register the module in ModuleRegistry

Open `frontend/src/core/routing/ModuleRegistry.ts` and replace the disabled placeholder registration for your module with a full registration including lazy-loaded routes:

```typescript
import { lazy } from 'react';

// Lazy-load your pages
const OptDashboard = lazy(() =>
  import('@/modules/module2/pages/Dashboard').then((m) => ({
    default: m.default,
  })),
);

// Replace the placeholder registration for module2
ModuleRegistry.register({
  id: 'module2',
  name: 'Process Optimization',
  description: 'Optimize bioprocess parameters for improved yield',
  nav: {
    label: 'Process Optimization',
    icon: 'TrendingUp',
    path: '/optimization',
  },
  routes: [
    { path: '', component: OptDashboard, label: 'Dashboard' },
    // Add more routes as you build pages
  ],
  allowedRoles: [],   // Empty = all authenticated users
  enabled: true,       // Set to true to activate
});
```

Remove the corresponding entry from the `futureModules` array at the bottom of the file so it's no longer registered as a disabled placeholder.

### 4. Use shared components

All modules have access to the shared component library:

```typescript
import { DataTable } from '@/shared/components/DataTable';
import { Chart } from '@/shared/components/Chart';
import { FormField } from '@/shared/components/FormField';
import { LoadingSpinner } from '@/shared/components/LoadingSpinner';
import { ErrorAlert } from '@/shared/components/ErrorAlert';
```

### 5. Use the API client

Create module-specific API endpoint functions:

```typescript
// frontend/src/modules/module2/hooks/useOptimization.ts
import { useQuery, useMutation } from '@tanstack/react-query';
import { apiClient } from '@/core/api/client';

export function useOptimizationRuns() {
  return useQuery({
    queryKey: ['optimization', 'runs'],
    queryFn: () => apiClient.get('/api/v1/optimization/runs'),
    staleTime: 60_000,
  });
}
```

### 6. Add module-specific state (optional)

Use Zustand for module-level state management:

```typescript
// frontend/src/modules/module2/stores/optimizationStore.ts
import { create } from 'zustand';

interface OptimizationState {
  selectedObjective: string;
  setObjective: (objective: string) => void;
}

export const useOptimizationStore = create<OptimizationState>((set) => ({
  selectedObjective: 'titer',
  setObjective: (objective) => set({ selectedObjective: objective }),
}));
```

## Role-Based Access Control

Restrict module access by specifying `allowedRoles`:

```typescript
ModuleRegistry.register({
  // ...
  allowedRoles: ['analyst', 'admin'],  // Only these roles can access
  enabled: true,
});
```

Available roles: `reader`, `analyst`, `approver`, `admin`.

When `allowedRoles` is empty, all authenticated users can access the module.

## Testing Your Module

### Unit tests

Place test files alongside source files with `.test.tsx` suffix:

```
frontend/src/modules/module2/pages/Dashboard.test.tsx
```

Run with:

```bash
cd frontend && npx vitest --run src/modules/module2/
```

### E2E tests

Add Playwright tests in `frontend/tests/e2e/`:

```typescript
// frontend/tests/e2e/optimization.spec.ts
import { test, expect } from '@playwright/test';

test('optimization dashboard loads', async ({ page }) => {
  await page.goto('/optimization');
  await expect(page.getByText('Process Optimization')).toBeVisible();
});
```

## Checklist

- [ ] Module directory created under `frontend/src/modules/`
- [ ] At least one page component with default export
- [ ] Module registered in `ModuleRegistry` with `enabled: true`
- [ ] Placeholder entry removed from `futureModules` array
- [ ] Routes use `lazy()` for code splitting
- [ ] Shared components used where applicable
- [ ] Unit tests written for pages and components
- [ ] Module appears in sidebar and navigates correctly
