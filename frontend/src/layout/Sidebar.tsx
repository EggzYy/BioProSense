/**
 * Sidebar — module navigation drawer.
 *
 * Lists all 9 platform modules. Module 1 is enabled and clickable;
 * Modules 2-9 are disabled with a "Coming Soon" tooltip.
 * Collapsible on tablet / mobile via a temporary drawer.
 *
 * Req 10.1, 10.2, 10.3, 10.4
 */

import {
  Collapse,
  Drawer,
  List,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  Toolbar,
  Tooltip,
  useMediaQuery,
  useTheme,
  Box,
  Divider,
  Typography,
} from '@mui/material';
import {
  ExpandLess,
  ExpandMore,
  Dashboard as DashboardIcon,
  Sensors as SensorsIcon,
  ListAlt as ListAltIcon,
  CompareArrows as CompareIcon,
  Psychology as PsychologyIcon,
  Description as DescriptionIcon,
  DataObject as DataObjectIcon,
  ModelTraining as ModelTrainingIcon,
  MonitorHeart as MonitorHeartIcon,
} from '@mui/icons-material';
import * as Icons from '@mui/icons-material';
import { useNavigate, useLocation } from 'react-router-dom';
import { ModuleRegistry, type ModuleDefinition } from '@/core/routing/ModuleRegistry';

/** Drawer width constant shared with AppShell */
export const DRAWER_WIDTH = 260;

interface SidebarProps {
  open: boolean;
  onClose: () => void;
}

/**
 * Resolve an icon name string (e.g. "Science") to the corresponding MUI icon component.
 * Falls back to a generic icon if not found.
 */
function resolveIcon(iconName: string) {
  const IconComponent = (Icons as Record<string, React.ComponentType>)[iconName];
  if (IconComponent) return <IconComponent />;
  return <Icons.Extension />;
}

/** Sub-navigation items for Module 1 */
const MODULE1_SUBNAV = [
  { path: '/bioprocess', label: 'Dashboard', icon: <DashboardIcon fontSize="small" /> },
  { path: '/bioprocess/realtime', label: 'Real-time Monitor', icon: <SensorsIcon fontSize="small" /> },
  { path: '/bioprocess/batches', label: 'Batches', icon: <ListAltIcon fontSize="small" /> },
  { path: '/bioprocess/comparison', label: 'Comparison', icon: <CompareIcon fontSize="small" /> },
  { path: '/bioprocess/predictions', label: 'Predictions', icon: <PsychologyIcon fontSize="small" /> },
  { path: '/bioprocess/reports', label: 'Reports', icon: <DescriptionIcon fontSize="small" /> },
  { path: '/bioprocess/synthetic', label: 'Synthetic Data', icon: <DataObjectIcon fontSize="small" /> },
  { path: '/bioprocess/training', label: 'Training', icon: <ModelTrainingIcon fontSize="small" /> },
  { path: '/bioprocess/status', label: 'System Status', icon: <MonitorHeartIcon fontSize="small" /> },
];

function ModuleItem({ module }: { module: ModuleDefinition }) {
  const navigate = useNavigate();
  const location = useLocation();
  const isActive = location.pathname.startsWith(module.nav.path);

  if (!module.enabled) {
    return (
      <Tooltip title="Coming Soon" placement="right" arrow>
        <span>
          <ListItemButton disabled sx={{ opacity: 0.5 }}>
            <ListItemIcon sx={{ minWidth: 40 }}>
              {resolveIcon(module.nav.icon)}
            </ListItemIcon>
            <ListItemText
              primary={module.nav.label}
              primaryTypographyProps={{ noWrap: true, variant: 'body2' }}
            />
          </ListItemButton>
        </span>
      </Tooltip>
    );
  }

  // Module 1 gets expandable sub-navigation
  if (module.id === 'module1') {
    return (
      <>
        <ListItemButton
          selected={isActive}
          onClick={() => navigate(module.nav.path)}
          aria-current={isActive ? 'page' : undefined}
        >
          <ListItemIcon sx={{ minWidth: 40 }}>
            {resolveIcon(module.nav.icon)}
          </ListItemIcon>
          <ListItemText
            primary={module.nav.label}
            primaryTypographyProps={{ noWrap: true, variant: 'body2' }}
          />
          {isActive ? <ExpandLess /> : <ExpandMore />}
        </ListItemButton>
        <Collapse in={isActive} timeout="auto" unmountOnExit>
          <List component="div" disablePadding>
            {MODULE1_SUBNAV.map((item) => {
              const subActive = location.pathname === item.path;
              return (
                <ListItemButton
                  key={item.path}
                  selected={subActive}
                  onClick={() => navigate(item.path)}
                  sx={{ pl: 4 }}
                  aria-current={subActive ? 'page' : undefined}
                >
                  <ListItemIcon sx={{ minWidth: 32 }}>
                    {item.icon}
                  </ListItemIcon>
                  <ListItemText
                    primary={item.label}
                    primaryTypographyProps={{ noWrap: true, variant: 'body2', fontSize: '0.85rem' }}
                  />
                </ListItemButton>
              );
            })}
          </List>
        </Collapse>
      </>
    );
  }

  return (
    <ListItemButton
      selected={isActive}
      onClick={() => navigate(module.nav.path)}
      aria-current={isActive ? 'page' : undefined}
    >
      <ListItemIcon sx={{ minWidth: 40 }}>
        {resolveIcon(module.nav.icon)}
      </ListItemIcon>
      <ListItemText
        primary={module.nav.label}
        primaryTypographyProps={{ noWrap: true, variant: 'body2' }}
      />
    </ListItemButton>
  );
}

export function Sidebar({ open, onClose }: SidebarProps) {
  const theme = useTheme();
  const isDesktop = useMediaQuery(theme.breakpoints.up('md'));
  const modules = ModuleRegistry.getAll();

  const drawerContent = (
    <Box sx={{ overflow: 'auto' }} role="navigation" aria-label="Module navigation">
      {/* Spacer so content sits below the AppBar */}
      <Toolbar />
      <Box sx={{ px: 2, py: 1 }}>
        <Typography variant="overline" color="text.secondary">
          Modules
        </Typography>
      </Box>
      <Divider />
      <List disablePadding>
        {modules.map((m) => (
          <ModuleItem key={m.id} module={m} />
        ))}
      </List>
    </Box>
  );

  // Desktop: permanent drawer
  if (isDesktop) {
    return (
      <Drawer
        variant="permanent"
        open
        sx={{
          width: DRAWER_WIDTH,
          flexShrink: 0,
          '& .MuiDrawer-paper': { width: DRAWER_WIDTH, boxSizing: 'border-box' },
        }}
      >
        {drawerContent}
      </Drawer>
    );
  }

  // Tablet / mobile: temporary drawer
  return (
    <Drawer
      variant="temporary"
      open={open}
      onClose={onClose}
      ModalProps={{ keepMounted: true }}
      sx={{
        '& .MuiDrawer-paper': { width: DRAWER_WIDTH, boxSizing: 'border-box' },
      }}
    >
      {drawerContent}
    </Drawer>
  );
}
