/**
 * Dashboard — Module 1 landing page.
 *
 * Provides quick-access cards to all Module 1 features.
 */

import { Box, Card, CardActionArea, CardContent, Grid, Typography } from '@mui/material';
import {
  Sensors as SensorsIcon,
  ListAlt as ListAltIcon,
  CompareArrows as CompareIcon,
  Psychology as PsychologyIcon,
  Description as DescriptionIcon,
  DataObject as DataObjectIcon,
} from '@mui/icons-material';
import { useNavigate } from 'react-router-dom';

const cards = [
  {
    title: 'Real-time Monitor',
    description: 'Live sensor data from active bioreactors with WebSocket streaming.',
    icon: <SensorsIcon sx={{ fontSize: 40 }} />,
    path: '/bioprocess/realtime',
    color: '#1976d2',
  },
  {
    title: 'Batch List',
    description: 'Browse, filter, and manage batch records.',
    icon: <ListAltIcon sx={{ fontSize: 40 }} />,
    path: '/bioprocess/batches',
    color: '#2e7d32',
  },
  {
    title: 'Batch Comparison',
    description: 'Compare multiple batches side-by-side against the golden batch.',
    icon: <CompareIcon sx={{ fontSize: 40 }} />,
    path: '/bioprocess/comparison',
    color: '#ed6c02',
  },
  {
    title: 'Predictions',
    description: 'ML-powered titer, viability, impurity, and yield predictions.',
    icon: <PsychologyIcon sx={{ fontSize: 40 }} />,
    path: '/bioprocess/predictions',
    color: '#9c27b0',
  },
  {
    title: 'Reports',
    description: 'Generate, review, and sign GMP-compliant batch reports.',
    icon: <DescriptionIcon sx={{ fontSize: 40 }} />,
    path: '/bioprocess/reports',
    color: '#0288d1',
  },
  {
    title: 'Synthetic Data',
    description: 'Generate realistic synthetic batch data for testing and development.',
    icon: <DataObjectIcon sx={{ fontSize: 40 }} />,
    path: '/bioprocess/synthetic',
    color: '#d32f2f',
  },
];

export default function Dashboard() {
  const navigate = useNavigate();

  return (
    <Box>
      <Typography variant="h4" gutterBottom>
        Bioprocess Analytics
      </Typography>
      <Typography variant="body1" color="text.secondary" sx={{ mb: 3 }}>
        Module 1 — Real-time monitoring, batch analytics, predictions, and reporting.
      </Typography>

      <Grid container spacing={3}>
        {cards.map((card) => (
          <Grid size={{ xs: 12, sm: 6, md: 4 }} key={card.path}>
            <Card
              sx={{
                height: '100%',
                transition: 'box-shadow 0.2s',
                '&:hover': { boxShadow: 6 },
              }}
            >
              <CardActionArea
                onClick={() => navigate(card.path)}
                sx={{ height: '100%', display: 'flex', flexDirection: 'column', alignItems: 'flex-start', p: 1 }}
              >
                <CardContent>
                  <Box sx={{ color: card.color, mb: 1 }}>{card.icon}</Box>
                  <Typography variant="h6" gutterBottom>
                    {card.title}
                  </Typography>
                  <Typography variant="body2" color="text.secondary">
                    {card.description}
                  </Typography>
                </CardContent>
              </CardActionArea>
            </Card>
          </Grid>
        ))}
      </Grid>
    </Box>
  );
}
