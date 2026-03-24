import { useState, useEffect } from 'react';
import {
  Box,
  TextField,
  Switch,
  FormControlLabel,
  Button,
  Stack,
  Tooltip,
} from '@mui/material';
import { useDebounce } from '@/shared/hooks/useDebounce';
import { useBatchStore } from '../stores/batchStore';
import { sanitizeInput } from '@/shared/utils/sanitize';

/**
 * Filter bar for the batch list page.
 * Text inputs (facility, product) are debounced before updating the store
 * to avoid excessive API calls (Req 20.7).
 * Date range and showSynthetic update the store immediately.
 *
 * Validates: Requirements 12.2, 12.3, 20.7
 */
export function BatchFilters() {
  const { filters, setFilter, resetFilters } = useBatchStore();

  // Local state for text inputs so we can debounce them
  const [localFacility, setLocalFacility] = useState(filters.facility);
  const [localProduct, setLocalProduct] = useState(filters.product);

  const debouncedFacility = useDebounce(localFacility, 300);
  const debouncedProduct = useDebounce(localProduct, 300);

  // Sync debounced values to the store
  useEffect(() => {
    if (debouncedFacility !== filters.facility) {
      setFilter('facility', sanitizeInput(debouncedFacility));
    }
  }, [debouncedFacility, filters.facility, setFilter]);

  useEffect(() => {
    if (debouncedProduct !== filters.product) {
      setFilter('product', sanitizeInput(debouncedProduct));
    }
  }, [debouncedProduct, filters.product, setFilter]);

  // Reset local state when store filters are reset
  // eslint-disable-next-line react-hooks/set-state-in-effect -- syncing local state from external store
  useEffect(() => {
    setLocalFacility(filters.facility);
    setLocalProduct(filters.product);
  }, [filters.facility, filters.product]);

  return (
    <Stack
      direction="row"
      spacing={2}
      sx={{ flexWrap: 'wrap', alignItems: 'center', gap: 2 }}
    >
      <Tooltip title="Filter batches by manufacturing facility code" arrow>
        <TextField
          label="Facility"
          size="small"
          value={localFacility}
          onChange={(e) => setLocalFacility(e.target.value)}
          inputProps={{ 'aria-label': 'Filter by facility' }}
        />
      </Tooltip>

      <Tooltip title="Filter batches by product identifier (e.g. mAb-A)" arrow>
        <TextField
          label="Product"
          size="small"
          value={localProduct}
          onChange={(e) => setLocalProduct(e.target.value)}
          inputProps={{ 'aria-label': 'Filter by product' }}
        />
      </Tooltip>

      <TextField
        label="Start Date"
        type="date"
        size="small"
        value={filters.dateRange.start}
        onChange={(e) =>
          setFilter('dateRange', { ...filters.dateRange, start: e.target.value })
        }
        slotProps={{ inputLabel: { shrink: true } }}
        inputProps={{ 'aria-label': 'Start date' }}
      />

      <TextField
        label="End Date"
        type="date"
        size="small"
        value={filters.dateRange.end}
        onChange={(e) =>
          setFilter('dateRange', { ...filters.dateRange, end: e.target.value })
        }
        slotProps={{ inputLabel: { shrink: true } }}
        inputProps={{ 'aria-label': 'End date' }}
      />

      <Tooltip title="Include synthetic (generated) batches in the list" arrow>
        <FormControlLabel
          control={
            <Switch
              checked={filters.showSynthetic}
              onChange={(e) => setFilter('showSynthetic', e.target.checked)}
              inputProps={{ 'aria-label': 'Show synthetic batches' }}
            />
          }
          label="Show Synthetic"
        />
      </Tooltip>

      <Box>
        <Button variant="outlined" size="small" onClick={resetFilters}>
          Reset Filters
        </Button>
      </Box>
    </Stack>
  );
}
