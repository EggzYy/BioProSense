/**
 * SyntheticDataForm — configuration form for synthetic batch generation.
 *
 * Provides fields for product, facility, scale, duration, sampling frequency,
 * scenario template, seed, quality outcome, and bulk count. Validates inputs
 * client-side before submission.
 *
 * Req 16.2, 16.3, 16.4, 16.5, 16.10, 16.12
 */

import { useState, useCallback, useMemo } from 'react';
import {
  Box,
  Button,
  Typography,
  Paper,
  Divider,
  Collapse,
  Switch,
  FormControlLabel,
  Tooltip,
} from '@mui/material';
import SendIcon from '@mui/icons-material/Send';
import InfoOutlinedIcon from '@mui/icons-material/InfoOutlined';
import { FormField, type SelectOption } from '@/shared/components/FormField';
import {
  required,
  numericRange,
} from '@/shared/utils/validators';
import { sanitizeInput } from '@/shared/utils/sanitize';
import type { SyntheticBatchConfig } from '@/types';

// ---------------------------------------------------------------------------
// Scenario templates (Req 16.3, 16.4)
// ---------------------------------------------------------------------------

interface ScenarioTemplate {
  value: string;
  label: string;
  defaults: Partial<FormValues>;
}

const SCENARIO_TEMPLATES: ScenarioTemplate[] = [
  {
    value: 'normal',
    label: 'Normal Operation',
    defaults: { duration_days: '14', quality_outcome: 'normal' },
  },
  {
    value: 'spc_violation',
    label: 'SPC Violation',
    defaults: { duration_days: '14', quality_outcome: 'low' },
  },
  {
    value: 'equipment_failure',
    label: 'Equipment Failure',
    defaults: { duration_days: '10', quality_outcome: 'low' },
  },
  {
    value: 'contamination',
    label: 'Contamination Event',
    defaults: { duration_days: '7', quality_outcome: 'low' },
  },
  {
    value: 'optimization',
    label: 'Process Optimization',
    defaults: { duration_days: '14', quality_outcome: 'high' },
  },
];

const SCENARIO_OPTIONS: SelectOption[] = SCENARIO_TEMPLATES.map((s) => ({
  value: s.value,
  label: s.label,
}));

const QUALITY_OPTIONS: SelectOption[] = [
  { value: '', label: 'Auto (based on scenario)' },
  { value: 'high', label: 'High' },
  { value: 'normal', label: 'Normal' },
  { value: 'low', label: 'Low' },
];

const PRODUCT_OPTIONS: SelectOption[] = [
  { value: 'mAb-A', label: 'mAb-A' },
  { value: 'mAb-B', label: 'mAb-B' },
];

const FACILITY_OPTIONS: SelectOption[] = [
  { value: 'FAC-001', label: 'FAC-001' },
  { value: 'FAC-002', label: 'FAC-002' },
];

// ---------------------------------------------------------------------------
// Form state
// ---------------------------------------------------------------------------

export interface FormValues {
  product: string;
  facility: string;
  scale_liters: string;
  duration_days: string;
  sampling_frequency_hz: string;
  scenario: string;
  seed: string;
  quality_outcome: string;
  include_lims_data: boolean;
  bulk_count: string;
}

export type FormErrors = Partial<Record<keyof FormValues, string>>;

const INITIAL_VALUES: FormValues = {
  product: 'mAb-A',
  facility: 'FAC-001',
  scale_liters: '2000',
  duration_days: '14',
  sampling_frequency_hz: '0.0003',
  scenario: 'normal',
  seed: '',
  quality_outcome: '',
  include_lims_data: true,
  bulk_count: '1',
};

// ---------------------------------------------------------------------------
// Validation (Req 16.5)
// ---------------------------------------------------------------------------

export function validateForm(values: FormValues): FormErrors {
  const errors: FormErrors = {};

  const productErr = required(values.product, 'Product');
  if (productErr) errors.product = productErr;

  const facilityErr = required(values.facility, 'Facility');
  if (facilityErr) errors.facility = facilityErr;

  const scale = Number(values.scale_liters);
  const scaleErr = numericRange(scale, 0.1, 20000, 'Scale');
  if (scaleErr) errors.scale_liters = scaleErr;

  const duration = Number(values.duration_days);
  const durationErr = numericRange(duration, 1, 30, 'Duration');
  if (durationErr) errors.duration_days = durationErr;

  const freq = Number(values.sampling_frequency_hz);
  const freqErr = numericRange(freq, 0.0000116, 0.0167, 'Sampling frequency');
  if (freqErr) errors.sampling_frequency_hz = freqErr;

  const scenarioErr = required(values.scenario, 'Scenario');
  if (scenarioErr) errors.scenario = scenarioErr;

  if (values.seed.trim() !== '') {
    const seedNum = Number(values.seed);
    if (isNaN(seedNum) || seedNum < 0 || !Number.isInteger(seedNum)) {
      errors.seed = 'Seed must be a non-negative integer';
    }
  }

  if (
    values.quality_outcome &&
    !['high', 'normal', 'low'].includes(values.quality_outcome)
  ) {
    errors.quality_outcome = 'Must be high, normal, or low';
  }

  const count = Number(values.bulk_count);
  const countErr = numericRange(count, 1, 100, 'Batch count');
  if (countErr) errors.bulk_count = countErr;
  if (!countErr && !Number.isInteger(count)) {
    errors.bulk_count = 'Batch count must be a whole number';
  }

  return errors;
}

/** Convert form string values to typed config for the API. */
export function toConfig(values: FormValues): SyntheticBatchConfig {
  return {
    product: sanitizeInput(values.product),
    facility: sanitizeInput(values.facility),
    scale_liters: Number(values.scale_liters),
    duration_days: Number(values.duration_days),
    sampling_frequency_hz: Number(values.sampling_frequency_hz),
    scenario: sanitizeInput(values.scenario),
    seed: values.seed.trim() ? Number(values.seed) : undefined,
    quality_outcome:
      (values.quality_outcome as 'high' | 'normal' | 'low') || undefined,
    include_lims_data: values.include_lims_data,
  };
}

// ---------------------------------------------------------------------------
// Field tooltip helper (Req 25.4)
// ---------------------------------------------------------------------------

// eslint-disable-next-line @typescript-eslint/no-unused-vars
function FieldTip({ tip }: { tip: string }) {
  return (
    <Tooltip title={tip} arrow placement="top">
      <InfoOutlinedIcon
        fontSize="small"
        color="action"
        sx={{ ml: 0.5, verticalAlign: 'middle', cursor: 'help' }}
        aria-label={tip}
      />
    </Tooltip>
  );
}

// ---------------------------------------------------------------------------
// Props
// ---------------------------------------------------------------------------

export interface SyntheticDataFormProps {
  /** Called when the user submits a valid form. */
  onSubmit: (config: SyntheticBatchConfig, count: number) => void;
  /** Whether a generation request is in flight. */
  isLoading?: boolean;
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

export default function SyntheticDataForm({
  onSubmit,
  isLoading = false,
}: SyntheticDataFormProps) {
  const [values, setValues] = useState<FormValues>(INITIAL_VALUES);
  const [errors, setErrors] = useState<FormErrors>({});
  const [showAdvanced, setShowAdvanced] = useState(false);

  const isBulk = useMemo(() => Number(values.bulk_count) > 1, [values.bulk_count]);

  const handleChange = useCallback(
    (field: keyof FormValues) =>
      (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
        const newValues = { ...values, [field]: e.target.value };

        // Pre-populate defaults when scenario changes (Req 16.4)
        if (field === 'scenario') {
          const template = SCENARIO_TEMPLATES.find(
            (s) => s.value === e.target.value,
          );
          if (template) {
            Object.assign(newValues, template.defaults);
          }
        }

        setValues(newValues);
        // Clear field error on change
        if (errors[field]) {
          setErrors((prev) => {
            const next = { ...prev };
            delete next[field];
            return next;
          });
        }
      },
    [values, errors],
  );

  const handleToggle = useCallback(
    (field: 'include_lims_data') => (_: unknown, checked: boolean) => {
      setValues((prev) => ({ ...prev, [field]: checked }));
    },
    [],
  );

  const handleSubmit = useCallback(
    (e: React.FormEvent) => {
      e.preventDefault();
      const validationErrors = validateForm(values);
      setErrors(validationErrors);
      if (Object.keys(validationErrors).length > 0) return;

      onSubmit(toConfig(values), Number(values.bulk_count));
    },
    [values, onSubmit],
  );

  return (
    <Paper variant="outlined" sx={{ p: 3 }}>
      <Typography variant="h6" gutterBottom>
        Generation Configuration
      </Typography>

      <Box component="form" onSubmit={handleSubmit} noValidate>
        {/* Core fields */}
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' }, gap: 1 }}>
          <FormField
            label="Product"
            value={values.product}
            onChange={handleChange('product')}
            error={errors.product}
            options={PRODUCT_OPTIONS}
            required
            helperText="Monoclonal antibody product line"
          />
          <FormField
            label="Facility"
            value={values.facility}
            onChange={handleChange('facility')}
            error={errors.facility}
            options={FACILITY_OPTIONS}
            required
            helperText="Manufacturing site identifier"
          />
          <FormField
            label="Scale (liters)"
            type="number"
            value={values.scale_liters}
            onChange={handleChange('scale_liters')}
            error={errors.scale_liters}
            helperText="Bioreactor volume: 0.1 – 20,000 L"
            inputProps={{ min: 0.1, max: 20000, step: 100 }}
            required
          />
          <FormField
            label="Duration (days)"
            type="number"
            value={values.duration_days}
            onChange={handleChange('duration_days')}
            error={errors.duration_days}
            helperText="Batch culture duration: 1 – 30 days (typical: 14)"
            inputProps={{ min: 1, max: 30, step: 1 }}
            required
          />
          <FormField
            label="Sampling Frequency (Hz)"
            type="number"
            value={values.sampling_frequency_hz}
            onChange={handleChange('sampling_frequency_hz')}
            error={errors.sampling_frequency_hz}
            helperText="Sensor reading rate: 0.0000116 (1/day) – 0.0167 (1/min)"
            inputProps={{ min: 0.0000116, max: 0.0167, step: 0.0001 }}
            required
          />
          <FormField
            label="Scenario"
            value={values.scenario}
            onChange={handleChange('scenario')}
            error={errors.scenario}
            options={SCENARIO_OPTIONS}
            required
            helperText="Template controlling process behavior and deviations"
          />
        </Box>

        <Divider sx={{ my: 2 }} />

        {/* Bulk generation (Req 16.10) */}
        <FormField
          label="Number of Batches"
          type="number"
          value={values.bulk_count}
          onChange={handleChange('bulk_count')}
          error={errors.bulk_count}
          helperText={isBulk ? `Bulk generation: ${values.bulk_count} batches` : 'Single batch'}
          inputProps={{ min: 1, max: 100, step: 1 }}
        />

        {/* Advanced / optional fields */}
        <Button
          size="small"
          onClick={() => setShowAdvanced((prev) => !prev)}
          sx={{ mb: 1, textTransform: 'none' }}
        >
          {showAdvanced ? 'Hide advanced options' : 'Show advanced options'}
        </Button>

        <Collapse in={showAdvanced}>
          <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' }, gap: 1 }}>
            <FormField
              label="Quality Outcome"
              value={values.quality_outcome}
              onChange={handleChange('quality_outcome')}
              error={errors.quality_outcome}
              options={QUALITY_OPTIONS}
              helperText="Target quality level; auto-derived from scenario if blank"
            />
            <FormField
              label="Random Seed"
              type="number"
              value={values.seed}
              onChange={handleChange('seed')}
              error={errors.seed}
              helperText="Set a seed for reproducible generation (same seed = same data)"
              inputProps={{ min: 0, step: 1 }}
            />
          </Box>
          <Tooltip title="Include simulated HPLC, flow cytometry, and mass spectrometry results" arrow>
            <FormControlLabel
              control={
                <Switch
                  checked={values.include_lims_data}
                  onChange={handleToggle('include_lims_data')}
                />
              }
              label="Include LIMS analytical data"
            />
          </Tooltip>
        </Collapse>

        <Box sx={{ mt: 2 }}>
          <Button
            type="submit"
            variant="contained"
            disabled={isLoading}
            startIcon={<SendIcon />}
            aria-label={isBulk ? `Generate ${values.bulk_count} batches` : 'Generate batch'}
          >
            {isLoading
              ? 'Generating…'
              : isBulk
                ? `Generate ${values.bulk_count} Batches`
                : 'Generate Batch'}
          </Button>
        </Box>
      </Box>
    </Paper>
  );
}
