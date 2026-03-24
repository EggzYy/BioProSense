/**
 * WebSocket manager with automatic reconnection and event-based subscriptions.
 *
 * - Manages connection lifecycle (connect, disconnect)
 * - Exponential backoff reconnection (1s → 30s cap, max 10 attempts)
 * - Typed subscribe/unsubscribe pattern for event listeners
 * - Connection status tracking (Requirements 11.4, 11.5)
 */

export type ConnectionStatus = 'connected' | 'disconnected' | 'reconnecting' | 'error';

export const ConnectionStatus = {
  CONNECTED: 'connected',
  DISCONNECTED: 'disconnected',
  RECONNECTING: 'reconnecting',
  ERROR: 'error',
} as const;

export interface WebSocketMessage {
  type: string;
  data: unknown;
  timestamp: string;
}

/** Callback for event data. */
export type EventCallback = (data: unknown) => void;

/** Callback for connection status changes. */
export type StatusCallback = (status: ConnectionStatus) => void;

// Internal reserved event key for status listeners
const STATUS_EVENT = '__connection_status__';

export class WebSocketManager {
  private ws: WebSocket | null = null;
  private listeners: Map<string, Set<EventCallback>> = new Map();
  private reconnectAttempts = 0;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private _status: ConnectionStatus = ConnectionStatus.DISCONNECTED;
  private intentionalClose = false;
  private readonly url: string;

  /** Maximum reconnection attempts before giving up. */
  readonly maxReconnectAttempts: number;
  /** Initial delay in ms before first reconnect attempt. */
  readonly initialReconnectDelay: number;
  /** Maximum delay cap in ms for exponential backoff. */
  readonly maxReconnectDelay: number;

  constructor(
    url: string,
    options?: {
      maxReconnectAttempts?: number;
      initialReconnectDelay?: number;
      maxReconnectDelay?: number;
    },
  ) {
    this.url = url;
    this.maxReconnectAttempts = options?.maxReconnectAttempts ?? 10;
    this.initialReconnectDelay = options?.initialReconnectDelay ?? 1_000;
    this.maxReconnectDelay = options?.maxReconnectDelay ?? 30_000;
  }

  /** Current connection status. */
  get status(): ConnectionStatus {
    return this._status;
  }

  /** Open the WebSocket connection. Safe to call multiple times. */
  connect(): void {
    // Prevent duplicate connections
    if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }

    this.intentionalClose = false;
    this.createConnection();
  }

  /** Gracefully close the connection. Stops reconnection attempts. */
  disconnect(): void {
    this.intentionalClose = true;
    this.clearReconnectTimer();
    this.reconnectAttempts = 0;

    if (this.ws) {
      this.ws.onopen = null;
      this.ws.onmessage = null;
      this.ws.onclose = null;
      this.ws.onerror = null;
      this.ws.close();
      this.ws = null;
    }

    this.setStatus(ConnectionStatus.DISCONNECTED);
  }

  /**
   * Subscribe to a specific event type.
   * Returns an unsubscribe function for cleanup.
   */
  subscribe(eventType: string, callback: EventCallback): () => void {
    if (!this.listeners.has(eventType)) {
      this.listeners.set(eventType, new Set());
    }
    this.listeners.get(eventType)!.add(callback);

    return () => {
      this.listeners.get(eventType)?.delete(callback);
      // Clean up empty sets
      if (this.listeners.get(eventType)?.size === 0) {
        this.listeners.delete(eventType);
      }
    };
  }

  /**
   * Subscribe to connection status changes.
   * Returns an unsubscribe function.
   */
  onStatusChange(callback: StatusCallback): () => void {
    return this.subscribe(STATUS_EVENT, callback as EventCallback);
  }

  /** Send a JSON-serialisable message over the connection. */
  send(message: unknown): void {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(message));
    }
  }

  /** Number of reconnection attempts made since last successful connect. */
  get currentReconnectAttempts(): number {
    return this.reconnectAttempts;
  }

  // ---------------------------------------------------------------------------
  // Internals
  // ---------------------------------------------------------------------------

  private createConnection(): void {
    try {
      this.ws = new WebSocket(this.url);
    } catch {
      this.setStatus(ConnectionStatus.ERROR);
      this.scheduleReconnect();
      return;
    }

    this.ws.onopen = () => {
      this.reconnectAttempts = 0;
      this.setStatus(ConnectionStatus.CONNECTED);
    };

    this.ws.onmessage = (event: MessageEvent) => {
      try {
        const message: WebSocketMessage = JSON.parse(event.data as string);
        this.notifyListeners(message.type, message.data);
      } catch {
        // Non-JSON messages are silently ignored
      }
    };

    this.ws.onclose = () => {
      this.ws = null;
      if (!this.intentionalClose) {
        this.setStatus(ConnectionStatus.DISCONNECTED);
        this.scheduleReconnect();
      }
    };

    this.ws.onerror = () => {
      this.setStatus(ConnectionStatus.ERROR);
      // onclose will fire after onerror, which triggers reconnect
    };
  }

  private scheduleReconnect(): void {
    if (this.intentionalClose) return;
    if (this.reconnectAttempts >= this.maxReconnectAttempts) return;

    this.setStatus(ConnectionStatus.RECONNECTING);
    this.reconnectAttempts++;

    const delay = Math.min(
      this.initialReconnectDelay * Math.pow(2, this.reconnectAttempts - 1),
      this.maxReconnectDelay,
    );

    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.createConnection();
    }, delay);
  }

  private clearReconnectTimer(): void {
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  private setStatus(status: ConnectionStatus): void {
    if (this._status === status) return;
    this._status = status;
    this.notifyListeners(STATUS_EVENT, status);
  }

  private notifyListeners(eventType: string, data: unknown): void {
    const callbacks = this.listeners.get(eventType);
    if (!callbacks) return;
    for (const cb of callbacks) {
      try {
        cb(data);
      } catch {
        // Listener errors must not break the manager
      }
    }
  }
}

/**
 * Detect whether the current environment supports WebSocket.
 * Returns false in very old browsers or environments where WebSocket is undefined.
 *
 * Requirement: 28.6
 */
export function isWebSocketSupported(): boolean {
  return typeof WebSocket !== 'undefined';
}
