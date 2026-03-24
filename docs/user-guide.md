# BioProSense User Guide

## Getting Started

BioProSense is a bioprocess data analytics platform for monitoring, analyzing, and predicting bioreactor manufacturing outcomes. This guide covers the main features available in Module 1 — Bioprocess Data Analytics.

### Logging In

1. Navigate to the application URL
2. Enter your username and password
3. Click "Login"

Your session will automatically expire after 30 minutes of inactivity. If your token expires during use, the system will attempt to refresh it automatically.

---

## Navigation

The sidebar lists all platform modules. Module 1 (Bioprocess Analytics) is currently active. Modules 2–9 are planned for future releases.

Within Module 1, the sidebar provides access to:

- **Dashboard** — Overview of recent activity
- **Real-time Monitor** — Live sensor data from active bioreactors
- **Batches** — Browse, filter, and compare batch records
- **Predictions** — On-demand ML predictions for in-progress batches
- **Reports** — Generate and sign GMP-compliant batch reports
- **Synthetic Data** — Generate test data for development
- **Training** — Model training management
- **System Status** — Backend service health

---

## Batch Management

### Viewing Batches

The Batches page displays a paginated table of all batch records (25 per page). Use the filters at the top to narrow results by facility, product, date range, or synthetic status.

### Batch Detail

Click any batch row to view its detail page with:
- Summary statistics (duration, final titer, peak VCD, quality grade)
- Time-series charts for all critical process parameters
- "Predict Titer" button for in-progress batches

### Comparing Batches

1. Select 2–5 batches using the checkboxes in the batch list
2. Click "Compare Batches"
3. View aligned time-series charts and deviation scores vs. the golden batch
4. Toggle which parameters are displayed
5. Export charts as PNG, SVG, or PDF

---

## Real-Time Monitoring

The Real-time Monitor page connects via WebSocket to display live sensor data.

- Charts update at 1 Hz for pH, DO, temperature, glucose, lactate, VCD, titer, and DCW
- Connection status indicator shows connected/disconnected/reconnecting state
- Select time windows: 1h, 6h, 24h, or full batch
- A "stale data" warning appears if no data arrives for 10 seconds
- Use pause/resume controls to freeze the display

---

## Predictions

Request ML predictions for any batch:

1. Navigate to Predictions or click "Predict Titer" from a batch detail page
2. Select a prediction type tab: Titer, Viability, Impurity, or Downstream Yield
3. Choose a prediction day (Day 3–14)
4. Click "Predict"

Results include the predicted value, confidence interval, feature importance scores, and model version.

---

## Reports

### Generating Reports

1. Navigate to Reports
2. Click "Generate Report" (requires analyst or admin role)
3. Select batch and report type
4. Wait for generation to complete

### Signing Reports

1. Find a pending report in the list
2. Click "Sign Report" (requires approver role)
3. Select or enter a signature meaning
4. Confirm — the signature is recorded in the audit trail

### Downloading Reports

Click "Download PDF" on any completed report.

---

## Synthetic Data Generation

Generate realistic test data without production access:

1. Navigate to Synthetic Data
2. Configure: product, facility, scale, duration, sampling frequency, scenario
3. Optionally set a random seed for reproducible results
4. Set batch count (1–100) for bulk generation
5. Click "Generate"

See the [Synthetic Data API docs](api/synthetic-data-api.md) for scenario descriptions.

---

## Keyboard Shortcuts

| Shortcut              | Action                          |
|-----------------------|---------------------------------|
| `Tab` / `Shift+Tab`  | Navigate between interactive elements |
| `Enter` / `Space`    | Activate buttons and links      |
| `Escape`             | Close dialogs and menus         |
| `Arrow keys`         | Navigate within tables and lists |

All interactive elements support keyboard navigation with visible focus indicators.

---

## Data Export

- **CSV Export** — Available on the Batches page for filtered batch lists
- **Excel Export** — Available on the Comparison page for multi-batch data
- **Chart Export** — PNG, SVG, or PDF from any chart visualization
- **Print View** — Formatted print layout available on major pages

---

## Troubleshooting

- **"Stale data" warning** — Check your network connection or verify the backend is running
- **"Access Denied"** — Your role does not have permission for this action. Contact your administrator
- **Generation failures** — Check your input parameters and try again. Use the "Retry" button on error messages
- **WebSocket disconnected** — The system will automatically reconnect. If it persists, refresh the page
