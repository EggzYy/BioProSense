/**
 * Header — top application bar.
 *
 * Displays app title, current user info, and logout button.
 * Includes a menu button to toggle the sidebar on smaller screens.
 *
 * Req 17.8, 17.9
 */

import {
  AppBar,
  Toolbar,
  Typography,
  IconButton,
  Button,
  Box,
  Chip,
} from '@mui/material';
import MenuIcon from '@mui/icons-material/Menu';
import LogoutIcon from '@mui/icons-material/Logout';
import { useAuth } from '@/core/auth/useAuth';
import { HelpMenu } from '@/shared/components/HelpMenu';

interface HeaderProps {
  /** Callback to toggle the sidebar drawer */
  onMenuToggle: () => void;
  /** Whether the sidebar is permanently visible (desktop) */
  sidebarPermanent?: boolean;
}

export function Header({ onMenuToggle, sidebarPermanent = false }: HeaderProps) {
  const { user, logout, isLoading } = useAuth();

  return (
    <AppBar
      position="fixed"
      sx={{ zIndex: (theme) => theme.zIndex.drawer + 1 }}
      color="primary"
      elevation={1}
    >
      <Toolbar>
        {/* Menu toggle — hidden on desktop when sidebar is permanent */}
        {!sidebarPermanent && (
          <IconButton
            edge="start"
            color="inherit"
            aria-label="toggle navigation menu"
            onClick={onMenuToggle}
            sx={{ mr: 1 }}
          >
            <MenuIcon />
          </IconButton>
        )}

        <Typography variant="h6" noWrap component="div" sx={{ flexGrow: 1 }}>
          BioProSense
        </Typography>

        {/* Help menu + User info + logout */}
        {user && (
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <HelpMenu />
            <Typography
              variant="body2"
              noWrap
              sx={{ display: { xs: 'none', sm: 'block' } }}
            >
              {user.full_name ?? user.username}
            </Typography>
            <Chip
              label={user.roles[0] ?? 'user'}
              size="small"
              variant="outlined"
              sx={{
                color: 'inherit',
                borderColor: 'rgba(255,255,255,0.5)',
                display: { xs: 'none', md: 'flex' },
              }}
            />
            <Button
              color="inherit"
              size="small"
              startIcon={<LogoutIcon />}
              onClick={() => void logout()}
              disabled={isLoading}
              aria-label="Log out"
            >
              Logout
            </Button>
          </Box>
        )}
      </Toolbar>
    </AppBar>
  );
}
