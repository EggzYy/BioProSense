/**
 * CP-10: Form Validation Property
 *
 * Validates Requirement 16.5:
 * - THE Frontend_Dashboard SHALL validate form inputs before submission
 *   (e.g., duration > 0, sampling_frequency between 1Hz and 1/minute)
 *
 * Uses fast-check to generate random form values and verifies that:
 * 1. Invalid inputs always produce validation errors
 * 2. Valid inputs never produce validation errors
 * 3. toConfig only produces well-typed configs from valid inputs
 */

import { describe, it, expect } from 'vitest';
import fc from 'fast-check';
import {
  validateForm,
  toConfig,
  type FormValues,
  type FormErrors,
} from '../../src/modules/module1/components/SyntheticDataForm';

// ---------------------------------------------------------------------------
// Arbitraries
// ---------------------------------------------------------------------------

/** Arbitrary that produces a fully valid FormValues object. */
const validFormArb: fc.Arbitrary<FormValues> = fc.record({
  product: fc.constantFrom('mAb-A', 'mAb-B'),
  facility: fc.constantFrom('FAC-001', 'FAC-002'),
  scale_liters: fc
    .double({ min: 0.1, max: 20000, noNaN: true })
    .map((n) => n.toFixed(1)),
  duration_days: fc.integer({ min: 1, max: 30 }).map(String),
  sampling_frequency_hz: fc
    .double({ min: 0.0000116, max: 0.0167, noNaN: true })
    .map((n) => n.toFixed(7)),
  scenario: fc.constantFrom(
    'normal',
    'spc_violation',
    'equipment_failure',
    'contamination',
    'optimization',
  ),
  seed: fc.oneof(
    fc.constant(''),
    fc.integer({ min: 0, max: 999999 }).map(String),
  ),
  quality_outcome: fc.constantFrom('', 'high', 'normal', 'low'),
  include_lims_data: fc.boolean(),
  bulk_count: fc.integer({ min: 1, max: 100 }).map(String),
});

/** Arbitrary that produces an invalid duration (out of range or non-numeric). */
const invalidDurationArb = fc.oneof(
  fc.constant('0'),
  fc.constant('-5'),
  fc.constant('31'),
  fc.constant('abc'),
  fc.constant(''),
);

/** Arbitrary that produces an invalid sampling frequency. */
const invalidFreqArb = fc.oneof(
  fc.constant('0'),
  fc.constant('-1'),
  fc.constant('1.5'),
  fc.constant('abc'),
  fc.constant(''),
);

/** Arbitrary that produces an invalid bulk count. */
const invalidCountArb = fc.oneof(
  fc.constant('0'),
  fc.constant('-1'),
  fc.constant('101'),
  fc.constant('2.5'),
  fc.constant('abc'),
  fc.constant(''),
);

/** Arbitrary that produces an invalid seed. */
const invalidSeedArb = fc.oneof(
  fc.constant('-1'),
  fc.constant('abc'),
  fc.constant('3.5'),
);

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function hasErrors(errors: FormErrors): boolean {
  return Object.keys(errors).length > 0;
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe('CP-10: Form Validation Property', () => {
  it('property: valid inputs never produce validation errors', () => {
    fc.assert(
      fc.property(validFormArb, (values) => {
        const errors = validateForm(values);
        expect(hasErrors(errors)).toBe(false);
      }),
      { numRuns: 200 },
    );
  });

  it('property: invalid duration always produces a duration error', () => {
    fc.assert(
      fc.property(validFormArb, invalidDurationArb, (base, badDuration) => {
        const values = { ...base, duration_days: badDuration };
        const errors = validateForm(values);
        expect(errors.duration_days).toBeDefined();
      }),
      { numRuns: 100 },
    );
  });

  it('property: invalid sampling frequency always produces a frequency error', () => {
    fc.assert(
      fc.property(validFormArb, invalidFreqArb, (base, badFreq) => {
        const values = { ...base, sampling_frequency_hz: badFreq };
        const errors = validateForm(values);
        expect(errors.sampling_frequency_hz).toBeDefined();
      }),
      { numRuns: 100 },
    );
  });

  it('property: invalid bulk count always produces a count error', () => {
    fc.assert(
      fc.property(validFormArb, invalidCountArb, (base, badCount) => {
        const values = { ...base, bulk_count: badCount };
        const errors = validateForm(values);
        expect(errors.bulk_count).toBeDefined();
      }),
      { numRuns: 100 },
    );
  });

  it('property: invalid seed always produces a seed error', () => {
    fc.assert(
      fc.property(validFormArb, invalidSeedArb, (base, badSeed) => {
        const values = { ...base, seed: badSeed };
        const errors = validateForm(values);
        expect(errors.seed).toBeDefined();
      }),
      { numRuns: 100 },
    );
  });

  it('property: empty product always produces a product error', () => {
    fc.assert(
      fc.property(validFormArb, (base) => {
        const values = { ...base, product: '' };
        const errors = validateForm(values);
        expect(errors.product).toBeDefined();
      }),
      { numRuns: 50 },
    );
  });

  it('property: empty facility always produces a facility error', () => {
    fc.assert(
      fc.property(validFormArb, (base) => {
        const values = { ...base, facility: '' };
        const errors = validateForm(values);
        expect(errors.facility).toBeDefined();
      }),
      { numRuns: 50 },
    );
  });

  it('property: toConfig produces correct types from valid inputs', () => {
    fc.assert(
      fc.property(validFormArb, (values) => {
        const config = toConfig(values);

        expect(typeof config.product).toBe('string');
        expect(typeof config.facility).toBe('string');
        expect(typeof config.scale_liters).toBe('number');
        expect(typeof config.duration_days).toBe('number');
        expect(typeof config.sampling_frequency_hz).toBe('number');
        expect(typeof config.scenario).toBe('string');
        expect(typeof config.include_lims_data).toBe('boolean');

        // Numeric fields are finite numbers
        expect(Number.isFinite(config.scale_liters)).toBe(true);
        expect(Number.isFinite(config.duration_days)).toBe(true);
        expect(Number.isFinite(config.sampling_frequency_hz)).toBe(true);

        // Optional fields are either undefined or correct type
        if (config.seed !== undefined) {
          expect(typeof config.seed).toBe('number');
          expect(Number.isInteger(config.seed)).toBe(true);
        }
        if (config.quality_outcome !== undefined) {
          expect(['high', 'normal', 'low']).toContain(config.quality_outcome);
        }
      }),
      { numRuns: 200 },
    );
  });
});
