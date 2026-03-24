import { describe, it, expect } from 'vitest';
import { ModuleRegistry } from './ModuleRegistry';

describe('ModuleRegistry', () => {
  it('has module1 registered and enabled', () => {
    const mod = ModuleRegistry.get('module1');
    expect(mod).toBeDefined();
    expect(mod!.enabled).toBe(true);
    expect(mod!.nav.path).toBe('/bioprocess');
  });

  it('has 9 total modules registered', () => {
    expect(ModuleRegistry.getAll()).toHaveLength(9);
  });

  it('has exactly 1 enabled module', () => {
    expect(ModuleRegistry.getEnabled()).toHaveLength(1);
    expect(ModuleRegistry.getEnabled()[0].id).toBe('module1');
  });

  it('has 8 disabled modules', () => {
    expect(ModuleRegistry.getDisabled()).toHaveLength(8);
  });

  it('module1 has routes for all expected pages', () => {
    const mod = ModuleRegistry.get('module1')!;
    const paths = mod.routes.map((r) => r.path);
    expect(paths).toContain('');
    expect(paths).toContain('realtime');
    expect(paths).toContain('batches');
    expect(paths).toContain('batches/:batchId');
    expect(paths).toContain('predictions');
    expect(paths).toContain('reports');
    expect(paths).toContain('synthetic');
  });

  it('disabled modules have no routes', () => {
    for (const mod of ModuleRegistry.getDisabled()) {
      expect(mod.routes).toHaveLength(0);
    }
  });
});
