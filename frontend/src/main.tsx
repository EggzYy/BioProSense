import { applyPolyfills } from '@/core/compatibility/polyfills'

// ── Polyfills (Req 28.7) — must run before any other code ───────────────────
applyPolyfills();

import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import './styles/print.css'
import App from './App.tsx'
import { initDebugMode } from '@/core/monitoring/debugMode'
import { errorLogger } from '@/core/monitoring/errorLogger'
import { performanceTracker } from '@/core/monitoring/performanceTracker'

// ── Debug mode (Req 29.7, 29.8) — must run before other monitoring ──────────
initDebugMode();

// ── Global error handlers (Req 29.1, 29.2) ──────────────────────────────────
window.onerror = (message, source, lineno, colno, error) => {
  errorLogger.captureError(error ?? message, {
    meta: { source: 'window.onerror', file: source, line: lineno, col: colno },
  });
};

window.onunhandledrejection = (event: PromiseRejectionEvent) => {
  errorLogger.captureError(event.reason ?? 'Unhandled promise rejection', {
    meta: { source: 'unhandledrejection' },
  });
};

// ── Performance tracking (Req 29.3, 29.4) ───────────────────────────────────
performanceTracker.init();

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
