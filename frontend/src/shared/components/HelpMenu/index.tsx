/**
 * HelpMenu — help dialog accessible from the application header.
 *
 * Provides:
 * - Quick-reference keyboard shortcuts
 * - Links to user guide and API docs
 * - Contextual help based on current page
 *
 * Req 25.3, 25.6, 25.7
 */

import { useState, useCallback } from 'react';
import {
  IconButton,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Button,
  Typography,
  Box,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Paper,
  Link,
  Tabs,
  Tab,
  Tooltip,
} from '@mui/material';
import HelpOutlineIcon from '@mui/icons-material/HelpOutline';
import { useLocation } from 'react-router-dom';

const KEYBOARD_SHORTCUTS = [
  { keys: 'Tab / Shift+Tab', action: 'Navigate between interactive elements' },
  { keys: 'Enter / Space', action: 'Activate buttons and links' },
  { keys: 'Escape', action: 'Close dialogs and menus' },
  { keys: 'Arrow keys', action: 'Navigate within tables and lists' },
];

interface ContextualHelp {
  title: string;
  description: string;
}

const PAGE_HELP: Record<string, ContextualHelp> = {
  '/bioprocess': {
    title: 'Dashboard',
    description: 'Overview of recent batch activity and system status.',
  },
  '/bioprocess/realtime': {
    title: 'Real-time Monitor',
    description:
      'Live sensor data from active bioreactors. Charts update at 1 Hz. Use the time window selector to adjust the visible range. A "stale data" warning appears if no data arrives for 10 seconds.',
  },
  '/bioprocess/batches': {
    title: 'Batch List',
    description:
      'Browse and filter batch records. Use the filters to narrow by facility, product, or date range. Select 2–5 batches and click "Compare" for side-by-side analysis.',
  },
  '/bioprocess/comparison': {
    title: 'Batch Comparison',
    description:
      'Compare selected batches with aligned time-series charts. Toggle parameters and export charts as PNG, SVG, or PDF.',
  },
  '/bioprocess/predictions': {
    title: 'Predictions',
    description:
      'Request ML predictions for titer, viability, impurity, or downstream yield. Select a batch and prediction day, then click "Predict".',
  },
  '/bioprocess/reports': {
    title: 'Reports',
    description:
      'Generate GMP-compliant batch reports. Approvers can electronically sign pending reports. Download completed reports as PDF.',
  },
  '/bioprocess/synthetic': {
    title: 'Synthetic Data',
    description:
      'Generate realistic test data. Configure product, facility, scale, duration, scenario, and optional seed. Supports bulk generation of up to 100 batches.',
  },
  '/bioprocess/training': {
    title: 'Training',
    description: 'Manage ML model training jobs and view training history.',
  },
  '/bioprocess/status': {
    title: 'System Status',
    description: 'View backend service health, API error rates, and system alerts.',
  },
};

function getContextualHelp(pathname: string): ContextualHelp | null {
  // Exact match first
  if (PAGE_HELP[pathname]) return PAGE_HELP[pathname];
  // Try prefix match for detail pages like /bioprocess/batches/:id
  for (const [path, help] of Object.entries(PAGE_HELP)) {
    if (pathname.startsWith(path) && path !== '/bioprocess') return help;
  }
  return null;
}

export function HelpMenu() {
  const [open, setOpen] = useState(false);
  const [tabIndex, setTabIndex] = useState(0);
  const location = useLocation();

  const contextHelp = getContextualHelp(location.pathname);

  const handleOpen = useCallback(() => {
    setOpen(true);
    setTabIndex(0);
  }, []);

  const handleClose = useCallback(() => setOpen(false), []);

  return (
    <>
      <Tooltip title="Help">
        <IconButton
          color="inherit"
          onClick={handleOpen}
          aria-label="Open help menu"
          size="small"
        >
          <HelpOutlineIcon />
        </IconButton>
      </Tooltip>

      <Dialog open={open} onClose={handleClose} maxWidth="sm" fullWidth>
        <DialogTitle>Help</DialogTitle>
        <DialogContent>
          <Tabs
            value={tabIndex}
            onChange={(_, v) => setTabIndex(v)}
            aria-label="Help tabs"
            sx={{ mb: 2 }}
          >
            <Tab label="This Page" />
            <Tab label="Keyboard Shortcuts" />
            <Tab label="Resources" />
          </Tabs>

          {/* Tab 0: Contextual help */}
          {tabIndex === 0 && (
            <Box>
              {contextHelp ? (
                <>
                  <Typography variant="subtitle1" gutterBottom>
                    {contextHelp.title}
                  </Typography>
                  <Typography variant="body2" color="text.secondary">
                    {contextHelp.description}
                  </Typography>
                </>
              ) : (
                <Typography variant="body2" color="text.secondary">
                  No contextual help available for this page.
                </Typography>
              )}
            </Box>
          )}

          {/* Tab 1: Keyboard shortcuts */}
          {tabIndex === 1 && (
            <TableContainer component={Paper} variant="outlined">
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell sx={{ fontWeight: 600 }}>Shortcut</TableCell>
                    <TableCell sx={{ fontWeight: 600 }}>Action</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {KEYBOARD_SHORTCUTS.map((s) => (
                    <TableRow key={s.keys}>
                      <TableCell>
                        <Typography variant="body2" fontFamily="monospace">
                          {s.keys}
                        </Typography>
                      </TableCell>
                      <TableCell>{s.action}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          )}

          {/* Tab 2: Resources */}
          {tabIndex === 2 && (
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
              <Link
                href="/docs/user-guide.md"
                target="_blank"
                rel="noopener noreferrer"
              >
                User Guide
              </Link>
              <Link
                href="/docs/api/synthetic-data-api.md"
                target="_blank"
                rel="noopener noreferrer"
              >
                Synthetic Data API Reference
              </Link>
              <Link
                href="/docs/module-development-guide.md"
                target="_blank"
                rel="noopener noreferrer"
              >
                Module Development Guide
              </Link>
            </Box>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={handleClose}>Close</Button>
        </DialogActions>
      </Dialog>
    </>
  );
}
