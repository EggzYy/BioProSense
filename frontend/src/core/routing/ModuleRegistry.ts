/**
 * ModuleRegistry — plugin system for platform modules.
 *
 * Defines the module interface (routes, nav items, permissions) and provides
 * a registry for lazy-loaded module code.
 *
 * Req 27.1, 27.2, 27.3, 27.8
 */

import type { ComponentType, LazyExoticComponent } from 'react';

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface ModuleNavItem {
  /** Display label in sidebar */
  label: string;
  /** MUI icon name or component */
  icon: string;
  /** Base path for the module (e.g. "/bioprocess") */
  path: string;
}

export interface ModuleRoute {
  /** Relative path within the module (e.g. "batches", "realtime") */
  path: string;
  /** Lazy-loaded page component */
  component: LazyExoticComponent<ComponentType>;
  /** Label for breadcrumbs / sub-nav */
  label: string;
}

export interface ModuleDefinition {
  /** Unique module identifier */
  id: string;
  /** Display name */
  name: string;
  /** Short description */
  description: string;
  /** Navigation item for the sidebar */
  nav: ModuleNavItem;
  /** Routes provided by this module */
  routes: ModuleRoute[];
  /** Roles allowed to access this module (empty = all authenticated) */
  allowedRoles: string[];
  /** Whether the module is currently enabled */
  enabled: boolean;
}

// ---------------------------------------------------------------------------
// Registry singleton
// ---------------------------------------------------------------------------

class ModuleRegistryImpl {
  private modules: Map<string, ModuleDefinition> = new Map();

  register(module: ModuleDefinition): void {
    this.modules.set(module.id, module);
  }

  get(id: string): ModuleDefinition | undefined {
    return this.modules.get(id);
  }

  getAll(): ModuleDefinition[] {
    return Array.from(this.modules.values());
  }

  getEnabled(): ModuleDefinition[] {
    return this.getAll().filter((m) => m.enabled);
  }

  getDisabled(): ModuleDefinition[] {
    return this.getAll().filter((m) => !m.enabled);
  }
}

export const ModuleRegistry = new ModuleRegistryImpl();

// ---------------------------------------------------------------------------
// Module 1 registration (only active module)
// ---------------------------------------------------------------------------

import { lazy } from 'react';

const DashboardPage = lazy(() =>
  import('@/modules/module1/pages/Dashboard').then((m) => ({
    default: m.default,
  })),
);

const BatchListPage = lazy(() =>
  import('@/modules/module1/pages/BatchList').then((m) => ({
    default: m.default,
  })),
);

const BatchDetailPage = lazy(() =>
  import('@/modules/module1/pages/BatchDetail').then((m) => ({
    default: m.default,
  })),
);

const BatchComparisonPage = lazy(() =>
  import('@/modules/module1/pages/BatchComparison').then((m) => ({
    default: m.default,
  })),
);

const PredictionsPage = lazy(() =>
  import('@/modules/module1/pages/Predictions').then((m) => ({
    default: m.default,
  })),
);

const RealtimeMonitorPage = lazy(() =>
  import('@/modules/module1/pages/RealtimeMonitor').then((m) => ({
    default: m.default,
  })),
);

const ReportsPage = lazy(() =>
  import('@/modules/module1/pages/Reports').then((m) => ({
    default: m.default,
  })),
);

const SyntheticDataPage = lazy(() =>
  import('@/modules/module1/pages/SyntheticData').then((m) => ({
    default: m.default,
  })),
);

const TrainingPage = lazy(() =>
  import('@/modules/module1/pages/Training').then((m) => ({
    default: m.default,
  })),
);

const StatusPage = lazy(() =>
  import('@/modules/module1/pages/StatusPage').then((m) => ({
    default: m.default,
  })),
);

ModuleRegistry.register({
  id: 'module1',
  name: 'Bioprocess Data Analytics',
  description: 'Real-time monitoring, batch analytics, predictions, and reporting',
  nav: {
    label: 'Bioprocess Analytics',
    icon: 'Science',
    path: '/bioprocess',
  },
  routes: [
    { path: '', component: DashboardPage, label: 'Dashboard' },
    { path: 'realtime', component: RealtimeMonitorPage, label: 'Real-time Monitor' },
    { path: 'batches', component: BatchListPage, label: 'Batches' },
    { path: 'batches/:batchId', component: BatchDetailPage, label: 'Batch Detail' },
    { path: 'comparison', component: BatchComparisonPage, label: 'Comparison' },
    { path: 'predictions', component: PredictionsPage, label: 'Predictions' },
    { path: 'reports', component: ReportsPage, label: 'Reports' },
    { path: 'synthetic', component: SyntheticDataPage, label: 'Synthetic Data' },
    { path: 'training', component: TrainingPage, label: 'Training' },
    { path: 'status', component: StatusPage, label: 'System Status' },
  ],
  allowedRoles: [],
  enabled: true,
});

// Modules 2-9: disabled placeholders
const futureModules: Array<{ id: string; name: string; icon: string; path: string }> = [
  { id: 'module2', name: 'Process Optimization', icon: 'TrendingUp', path: '/optimization' },
  { id: 'module3', name: 'Quality Management', icon: 'VerifiedUser', path: '/quality' },
  { id: 'module4', name: 'Supply Chain', icon: 'LocalShipping', path: '/supply-chain' },
  { id: 'module5', name: 'Equipment Management', icon: 'Build', path: '/equipment' },
  { id: 'module6', name: 'Environmental Monitoring', icon: 'Thermostat', path: '/environment' },
  { id: 'module7', name: 'Regulatory Compliance', icon: 'Gavel', path: '/compliance' },
  { id: 'module8', name: 'Training & Knowledge', icon: 'School', path: '/training' },
  { id: 'module9', name: 'Enterprise Integration', icon: 'Hub', path: '/integration' },
];

for (const fm of futureModules) {
  ModuleRegistry.register({
    id: fm.id,
    name: fm.name,
    description: 'Coming Soon',
    nav: { label: fm.name, icon: fm.icon, path: fm.path },
    routes: [],
    allowedRoles: [],
    enabled: false,
  });
}
