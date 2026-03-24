import { describe, it, expect, vi, beforeEach } from 'vitest';
import { logAuditEvent } from './audit';
import apiClient from '@/core/api/client';

vi.mock('@/core/api/client', () => ({
  default: {
    post: vi.fn(),
  },
}));

const mockPost = vi.mocked(apiClient.post);

describe('logAuditEvent', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('makes POST request with correct payload', async () => {
    mockPost.mockResolvedValueOnce({ data: { success: true } } as never);

    await logAuditEvent({
      action: 'export_csv',
      entity_type: 'batch_list',
      details: { batch_count: 10 },
    });

    expect(mockPost).toHaveBeenCalledWith('/api/v1/audit/events', {
      action: 'export_csv',
      entity_type: 'batch_list',
      details: { batch_count: 10 },
    });
  });

  it('does not throw on failure', async () => {
    mockPost.mockRejectedValueOnce(new Error('Network error'));

    // Should resolve without throwing
    await expect(
      logAuditEvent({ action: 'export_csv', entity_type: 'batch_list' }),
    ).resolves.toBeUndefined();
  });

  it('sends entity_id when provided', async () => {
    mockPost.mockResolvedValueOnce({ data: { success: true } } as never);

    await logAuditEvent({
      action: 'print_view',
      entity_type: 'batch_detail',
      entity_id: 'BATCH-001',
    });

    expect(mockPost).toHaveBeenCalledWith('/api/v1/audit/events', {
      action: 'print_view',
      entity_type: 'batch_detail',
      entity_id: 'BATCH-001',
    });
  });
});
