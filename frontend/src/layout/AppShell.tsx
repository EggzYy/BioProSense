/**
 * AppShell — main layout wrapper with header and sidebar.
 *
 * Responsive behaviour:
 *  - Desktop (≥ md): permanent sidebar, no toggle needed
 *  - Tablet / mobile (< md): collapsible temporary sidebar via hamburger menu
 *
 * Req 10.7, 18.1, 18.2, 18.3
 */

import { useState } from 'react';
import { Outlet } from 'react-router-dom';
import { Box, Toolbar, useMediaQuery, useTheme } from '@mui/material';
import { Header } from './Header';
import { Sidebar, DRAWER_WIDTH } from './Sidebar';

export function AppShell() {
  const theme = useTheme();
  const isDesktop = useMediaQuery(theme.breakpoints.up('md'));
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const handleMenuToggle = () => setSidebarOpen((prev) => !prev);
  const handleSidebarClose = () => setSidebarOpen(false);

  return (
    <Box sx={{ display: 'flex', minHeight: '100vh' }}>
      <Header onMenuToggle={handleMenuToggle} sidebarPermanent={isDesktop} />
      <Sidebar open={sidebarOpen} onClose={handleSidebarClose} />

      {/* Main content area */}
      <Box
        component="main"
        aria-label="Main content"
        sx={{
          flexGrow: 1,
          width: { md: `calc(100% - ${DRAWER_WIDTH}px)` },
          minWidth: 0, // prevent flex overflow
        }}
      >
        {/* Spacer matching AppBar height */}
        <Toolbar />
        <Box sx={{ p: { xs: 2, sm: 3 } }}>
          <Outlet />
        </Box>
      </Box>
    </Box>
  );
}
