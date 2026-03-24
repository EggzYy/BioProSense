/**
 * useWebSocket — React hook wrapping WebSocketManager with polling fallback.
 *
 * Manages connection lifecycle (connect on mount, disconnect on unmount),
 * exposes reactive connection status, and provides a subscribe helper
 * that auto-cleans up on unmount.
 *
 * When WebSocket is not supported in the current environment, the hook
 * transparently falls back to HTTP polling via PollingFallback.
 *
 * Requirements: 11.1, 11.4, 28.6
 */

import { useEffect, useRef, useState, useCallback, useMemo } from 'react';
import {
  WebSocketManager,
  ConnectionStatus,
  isWebSocketSupported,
  type EventCallback,
} from '@/core/api/websocket';
import { PollingFallback } from '@/core/api/pollingFallback';

export interface UseWebSocketOptions {
  /** WebSocket URL. Defaults to env-based WS URL. */
  url?: string;
  /** Connect automatically on mount. Default true. */
  autoConnect?: boolean;
  /** REST endpoint used when falling back to polling. Defaults to /api/v1/ws/poll. */
  pollingUrl?: string;
  /** Polling interval in ms when using fallback. Default 2000. */
  pollingInterval?: number;
}

export interface UseWebSocketReturn {
  /** Current connection status. */
  status: (typeof ConnectionStatus)[keyof typeof ConnectionStatus];
  /** Whether the socket is currently connected. */
  isConnected: boolean;
  /** Subscribe to a WebSocket event type. Returns unsubscribe fn. */
  subscribe: (eventType: string, callback: EventCallback) => () => void;
  /** Send a message over the socket. */
  send: (message: unknown) => void;
  /** Manually connect (useful when autoConnect is false). */
  connect: () => void;
  /** Manually disconnect. */
  disconnect: () => void;
  /** Active transport: 'websocket' or 'polling'. */
  transport: 'websocket' | 'polling';
}

function getDefaultWsUrl(): string {
  const base = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000';
  const wsProtocol = base.startsWith('https') ? 'wss' : 'ws';
  const host = base.replace(/^https?:\/\//, '');
  return `${wsProtocol}://${host}/ws/realtime`;
}

const DEFAULT_POLLING_URL = '/api/v1/ws/poll';

// ---------------------------------------------------------------------------
// Polling-based implementation (fallback)
// ---------------------------------------------------------------------------

function usePollingFallback(options: {
  pollingUrl: string;
  pollingInterval: number;
  autoConnect: boolean;
}): UseWebSocketReturn {
  const { pollingUrl, pollingInterval, autoConnect } = options;

  const [status, setStatus] = useState<(typeof ConnectionStatus)[keyof typeof ConnectionStatus]>(
    ConnectionStatus.DISCONNECTED,
  );
  const listenersRef = useRef<Map<string, Set<EventCallback>>>(new Map());
  const pollerRef = useRef<PollingFallback | null>(null);

  // Create poller once via lazy init pattern
  if (pollerRef.current == null) {
    pollerRef.current = new PollingFallback({
      url: pollingUrl,
      interval: pollingInterval,
      onData: (data) => {
        // Expect data shaped like WebSocketMessage or array thereof
        const messages = Array.isArray(data) ? data : [data];
        for (const msg of messages) {
          const m = msg as { type?: string; data?: unknown };
          if (m.type) {
            const cbs = listenersRef.current.get(m.type);
            if (cbs) {
              for (const cb of cbs) {
                try { cb(m.data); } catch { /* listener errors must not break polling */ }
              }
            }
          }
        }
      },
      onStatusChange: (s) => {
        const mapped =
          s === 'connected'
            ? ConnectionStatus.CONNECTED
            : s === 'error'
              ? ConnectionStatus.ERROR
              : ConnectionStatus.DISCONNECTED;
        setStatus(mapped);
      },
    });
  }

  useEffect(() => {
    const poller = pollerRef.current;
    if (autoConnect && poller) {
      poller.start();
    }
    return () => {
      poller?.stop();
    };
  }, [autoConnect]);

  const subscribe = useCallback((eventType: string, callback: EventCallback) => {
    if (!listenersRef.current.has(eventType)) {
      listenersRef.current.set(eventType, new Set());
    }
    listenersRef.current.get(eventType)!.add(callback);
    return () => {
      listenersRef.current.get(eventType)?.delete(callback);
      if (listenersRef.current.get(eventType)?.size === 0) {
        listenersRef.current.delete(eventType);
      }
    };
  }, []);

  const send = useCallback((_message?: unknown) => {
    void _message; // Polling transport is receive-only; send is a no-op
  }, []);

  const connect = useCallback(() => pollerRef.current?.start(), []);
  const disconnect = useCallback(() => pollerRef.current?.stop(), []);

  const isConnected = status === ConnectionStatus.CONNECTED;

  return useMemo(
    () => ({ status, isConnected, subscribe, send, connect, disconnect, transport: 'polling' as const }),
    [status, isConnected, subscribe, send, connect, disconnect],
  );
}

// ---------------------------------------------------------------------------
// WebSocket-based implementation (primary)
// ---------------------------------------------------------------------------

function useWebSocketTransport(options: {
  url: string;
  autoConnect: boolean;
}): UseWebSocketReturn {
  const { url, autoConnect } = options;

  const managerRef = useRef<WebSocketManager | null>(null);
  const [status, setStatus] = useState<(typeof ConnectionStatus)[keyof typeof ConnectionStatus]>(
    ConnectionStatus.DISCONNECTED,
  );

  // Create manager once per URL (lazy init pattern)
  if (managerRef.current == null) {
    managerRef.current = new WebSocketManager(url);
  }

  // Update manager when URL changes
  useEffect(() => {
    if ((managerRef.current as unknown as { url?: string }).url !== url) {
      managerRef.current = new WebSocketManager(url);
    }
  }, [url]);

  // Track status changes
  useEffect(() => {
    const mgr = managerRef.current;
    if (!mgr) return;
    const unsub = mgr.onStatusChange((s) => {
      setStatus(s as (typeof ConnectionStatus)[keyof typeof ConnectionStatus]);
    });
    return unsub;
  }, [url]);

  // Auto-connect / disconnect lifecycle
  useEffect(() => {
    const mgr = managerRef.current;
    if (!mgr) return;
    if (autoConnect) {
      mgr.connect();
    }
    return () => {
      mgr.disconnect();
    };
  }, [url, autoConnect]);

  const subscribe = useCallback(
    (eventType: string, callback: EventCallback) => managerRef.current!.subscribe(eventType, callback),
    [url],
  );

  const send = useCallback((message: unknown) => managerRef.current!.send(message), [url]);
  const connect = useCallback(() => managerRef.current!.connect(), [url]);
  const disconnect = useCallback(() => managerRef.current!.disconnect(), [url]);

  const isConnected = status === ConnectionStatus.CONNECTED;

  return useMemo(
    () => ({ status, isConnected, subscribe, send, connect, disconnect, transport: 'websocket' as const }),
    [status, isConnected, subscribe, send, connect, disconnect],
  );
}

// ---------------------------------------------------------------------------
// Public hook — selects transport automatically
// ---------------------------------------------------------------------------

export function useWebSocket(options: UseWebSocketOptions = {}): UseWebSocketReturn {
  const { url, autoConnect = true, pollingUrl, pollingInterval = 2000 } = options;
  const resolvedUrl = url ?? getDefaultWsUrl();
  const resolvedPollingUrl = pollingUrl ?? DEFAULT_POLLING_URL;

  const wsSupported = isWebSocketSupported();

  // Hooks must be called unconditionally, so we call both but only
  // wire up the active one via autoConnect.
  const wsResult = useWebSocketTransport({
    url: resolvedUrl,
    autoConnect: wsSupported ? autoConnect : false,
  });

  const pollingResult = usePollingFallback({
    pollingUrl: resolvedPollingUrl,
    pollingInterval,
    autoConnect: wsSupported ? false : autoConnect,
  });

  return wsSupported ? wsResult : pollingResult;
}
