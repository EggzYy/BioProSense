/**
 * Material-UI theme configuration for BioProSense.
 *
 * Brand palette uses a deep teal primary and amber accent,
 * chosen for readability in data-dense dashboards.
 * Color contrast ratios target WCAG 2.1 Level AA (4.5:1 for normal text).
 *
 * Contrast ratios on white (#ffffff) background:
 *   primary.main   #00695c  →  6.6:1  (normal text ✓)
 *   primary.light  #439889  →  3.5:1  (large text only ✓)
 *   primary.dark   #003d33  → 12.2:1  (normal text ✓)
 *   secondary.main #c17900  →  3.5:1  (large text only ✓, contrastText #000 → 6.0:1 ✓)
 *   secondary.dark #8a5600  →  6.2:1  (normal text ✓)
 *   error.main     #d32f2f  →  5.0:1  (normal text ✓)
 *   warning.main   #ed6c02  →  3.1:1  (large text only ✓)
 *   success.main   #2e7d32  →  5.1:1  (normal text ✓)
 *   text.primary   #212121  on #f5f5f5 → 14.8:1 (normal text ✓)
 *
 * Req 18.5, 18.7, 18.8
 */

import { createTheme } from '@mui/material/styles';

const theme = createTheme({
  palette: {
    primary: {
      main: '#00695c', // teal 800 — 6.6:1 on white
      light: '#439889', // 3.5:1 on white (large text / decorative)
      dark: '#003d33', // 12.2:1 on white
      contrastText: '#ffffff',
    },
    secondary: {
      main: '#c17900', // amber 800 — 3.5:1 on white (large text); contrastText 6.0:1
      light: '#f9a825', // decorative only (1.97:1 on white — not for text)
      dark: '#8a5600', // 6.2:1 on white
      contrastText: '#000000',
    },
    error: {
      main: '#d32f2f', // 5.0:1 on white
    },
    warning: {
      main: '#ed6c02', // 3.1:1 on white (large text only)
    },
    success: {
      main: '#2e7d32', // 5.1:1 on white
    },
    background: {
      default: '#f5f5f5',
      paper: '#ffffff',
    },
  },
  typography: {
    fontFamily: '"Inter", "Roboto", "Helvetica", "Arial", sans-serif',
    h5: { fontWeight: 600 },
    h6: { fontWeight: 600 },
  },
  shape: {
    borderRadius: 8,
  },
  components: {
    /*
     * Global focus-visible overrides — Req 18.5, 18.8
     * Provides a high-contrast 2px outline with 2px offset for all
     * interactive MUI components when navigated via keyboard.
     */
    MuiButtonBase: {
      styleOverrides: {
        root: {
          '&:focus-visible': {
            outline: '2px solid #005a4e',
            outlineOffset: '2px',
          },
        },
      },
    },
    MuiButton: {
      defaultProps: {
        disableElevation: true,
      },
      styleOverrides: {
        root: {
          textTransform: 'none',
          '&:focus-visible': {
            outline: '2px solid #005a4e',
            outlineOffset: '2px',
          },
        },
      },
    },
    MuiIconButton: {
      styleOverrides: {
        root: {
          '&:focus-visible': {
            outline: '2px solid #005a4e',
            outlineOffset: '2px',
          },
        },
      },
    },
    MuiTab: {
      styleOverrides: {
        root: {
          '&:focus-visible': {
            outline: '2px solid #005a4e',
            outlineOffset: '2px',
          },
        },
      },
    },
    MuiListItemButton: {
      styleOverrides: {
        root: {
          '&:focus-visible': {
            outline: '2px solid #005a4e',
            outlineOffset: '-2px',
          },
        },
      },
    },
    MuiLink: {
      styleOverrides: {
        root: {
          '&:focus-visible': {
            outline: '2px solid #005a4e',
            outlineOffset: '2px',
          },
        },
      },
    },
    MuiTextField: {
      styleOverrides: {
        root: {
          '& .MuiInputBase-root:focus-within': {
            outline: '2px solid #005a4e',
            outlineOffset: '1px',
          },
        },
      },
    },
    MuiSelect: {
      styleOverrides: {
        select: {
          '&:focus-visible': {
            outline: '2px solid #005a4e',
            outlineOffset: '2px',
          },
        },
      },
    },
    MuiChip: {
      styleOverrides: {
        root: {
          '&:focus-visible': {
            outline: '2px solid #005a4e',
            outlineOffset: '2px',
          },
        },
      },
    },
    MuiTableSortLabel: {
      styleOverrides: {
        root: {
          '&:focus-visible': {
            outline: '2px solid #005a4e',
            outlineOffset: '2px',
          },
        },
      },
    },
    MuiAppBar: {
      defaultProps: {
        elevation: 1,
      },
    },
  },
});

export default theme;
