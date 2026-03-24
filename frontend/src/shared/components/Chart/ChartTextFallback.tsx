/**
 * ChartTextFallback — text-only table fallback when chart rendering fails.
 *
 * Renders an MUI Table showing the same data that would have been charted,
 * with a note explaining why the chart is unavailable.
 *
 * Requirement: 28.8
 */

import {
  Box,
  Typography,
  TableContainer,
  Table,
  TableHead,
  TableBody,
  TableRow,
  TableCell,
  Paper,
} from '@mui/material';

export interface ChartTextFallbackProps {
  data: Record<string, unknown>[];
  xKey: string;
  series: { dataKey: string; name: string }[];
  title?: string;
}

export function ChartTextFallback({ data, xKey, series, title }: ChartTextFallbackProps) {
  return (
    <Box>
      {title && (
        <Typography variant="subtitle1" gutterBottom>
          {title}
        </Typography>
      )}
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
        Chart rendering is not available in your browser. Showing data as a table.
      </Typography>
      <TableContainer component={Paper} variant="outlined">
        <Table size="small" aria-label={title ? `${title} data table` : 'Chart data table'}>
          <TableHead>
            <TableRow>
              <TableCell>{xKey}</TableCell>
              {series.map((s) => (
                <TableCell key={s.dataKey} align="right">
                  {s.name}
                </TableCell>
              ))}
            </TableRow>
          </TableHead>
          <TableBody>
            {data.length === 0 ? (
              <TableRow>
                <TableCell colSpan={1 + series.length} align="center">
                  No data available
                </TableCell>
              </TableRow>
            ) : (
              data.map((row, idx) => (
                <TableRow key={idx}>
                  <TableCell>{String(row[xKey] ?? '')}</TableCell>
                  {series.map((s) => (
                    <TableCell key={s.dataKey} align="right">
                      {row[s.dataKey] != null ? String(row[s.dataKey]) : '—'}
                    </TableCell>
                  ))}
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </TableContainer>
    </Box>
  );
}
