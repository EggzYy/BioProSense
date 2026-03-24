/** Audit API endpoint functions. */

import apiClient from '@/core/api/client';

export interface AuditEventPayload {
  action: string;
  entity_type: string;
  entity_id?: string;
  details?: Record<string, unknown>;
}

/**
 * Log an audit event. Fire-and-forget — failures are silently swallowed
 * so that the export/print operation is never blocked.
 */
export function logAuditEvent(data: AuditEventPayload): Promise<void> {
  return apiClient
    .post('/api/v1/audit/events', data)
    .then(() => undefined)
    .catch(() => {});
}
