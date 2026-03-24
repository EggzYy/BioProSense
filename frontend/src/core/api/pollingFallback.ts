/**
 * HTTP polling fallback for environments where WebSocket is not available.
 *
 * Uses the existing Axios apiClient to poll a REST endpoint at a configurable
 * interval, with automatic retry and exponential backoff on transient failures.
 *
 * Requirements: 28.6
 */

import apiClient from '@/core/api/client';

export interface PollingFallbackOptions {
  /** API endpoint to poll for data */
  url: string;
  /** Polling interval in ms (default 2000) */
  interval?: number;
  /** Callback when new data arrives */
  onData: (data: unknown) => void;
  /** Callback for status changes */
  onStatusChange?: (status: 'connected' | 'disconnected' | 'error') => void;
}

const DEFAULT_INTERVAL = 2000;
const MAX_BACKOFF = 16_000;
const BASE_BACKOFF = 1000;

export class PollingFallback {
  private readonly url: string;
  private readonly interval: number;
  private readonly onData: (data: unknown) => void;
  private readonly onStatusChange?: (status: 'connected' | 'disconnected' | 'error') => void;

  private timerId: ReturnType<typeof setTimeout> | null = null;
  private _isActive = false;
  private consecutiveErrors = 0;

  constructor(options: PollingFallbackOptions) {
    this.url = options.url;
    this.interval = options.interval ?? DEFAULT_INTERVAL;
    this.onData = options.onData;
    this.onStatusChange = options.onStatusChange;
  }

  get isActive(): boolean {
    return this._isActive;
  }

  start(): void {
    if (this._isActive) return;
    this._isActive = true;
    this.consecutiveErrors = 0;
    this.schedulePoll(0);
  }

  stop(): void {
    this._isActive = false;
    if (this.timerId !== null) {
      clearTimeout(this.timerId);
      this.timerId = null;
    }
    this.onStatusChange?.('disconnected');
  }

  private schedulePoll(delay: number): void {
    this.timerId = setTimeout(() => {
      void this.poll();
    }, delay);
  }

  private async poll(): Promise<void> {
    if (!this._isActive) return;

    try {
      const response = await apiClient.get(this.url);
      this.consecutiveErrors = 0;
      this.onStatusChange?.('connected');
      this.onData(response.data);
    } catch {
      this.consecutiveErrors++;
      this.onStatusChange?.('error');
    }

    if (!this._isActive) return;

    // On errors, apply exponential backoff; otherwise use normal interval
    const nextDelay =
      this.consecutiveErrors > 0
        ? Math.min(BASE_BACKOFF * Math.pow(2, this.consecutiveErrors - 1), MAX_BACKOFF)
        : this.interval;

    this.schedulePoll(nextDelay);
  }
}
