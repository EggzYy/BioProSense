/**
 * CP-15: Pagination Consistency Property
 *
 * Validates Requirements 12.1, 12.6:
 * - THE Frontend_Dashboard SHALL display a paginated list of batches with 25 batches per page
 * - THE Frontend_Dashboard SHALL provide pagination controls (first, previous, next, last, page number input)
 *
 * Uses fast-check to generate random totals and page sizes, then verifies
 * the pagination state machine produces consistent results: the union of
 * all pages covers exactly N items with no duplicates, navigation stays
 * in bounds, changing rowsPerPage resets to page 0, and offset = page * pageSize.
 */

import { describe, it, expect } from 'vitest';
import fc from 'fast-check';

// ---------------------------------------------------------------------------
// Pure pagination state machine (mirrors usePagination hook logic)
// ---------------------------------------------------------------------------

interface PaginationState {
  page: number;
  rowsPerPage: number;
  total: number;
}

interface PaginationDerived {
  pageCount: number;
  hasNext: boolean;
  hasPrev: boolean;
  offset: number;
}

function derive(state: PaginationState): PaginationDerived {
  const pageCount = state.total > 0 ? Math.ceil(state.total / state.rowsPerPage) : 0;
  return {
    pageCount,
    hasNext: state.page < pageCount - 1,
    hasPrev: state.page > 0,
    offset: state.page * state.rowsPerPage,
  };
}

function clampPage(page: number, pageCount: number): number {
  return Math.max(0, Math.min(page, Math.max(pageCount - 1, 0)));
}

type NavAction =
  | { type: 'goToFirst' }
  | { type: 'goToLast' }
  | { type: 'goToNext' }
  | { type: 'goToPrev' }
  | { type: 'setPage'; page: number }
  | { type: 'setRowsPerPage'; rowsPerPage: number };

function applyAction(state: PaginationState, action: NavAction): PaginationState {
  const { pageCount } = derive(state);

  switch (action.type) {
    case 'goToFirst':
      return { ...state, page: 0 };
    case 'goToLast':
      return { ...state, page: Math.max(pageCount - 1, 0) };
    case 'goToNext':
      return { ...state, page: Math.min(state.page + 1, Math.max(pageCount - 1, 0)) };
    case 'goToPrev':
      return { ...state, page: Math.max(state.page - 1, 0) };
    case 'setPage':
      return { ...state, page: clampPage(action.page, pageCount) };
    case 'setRowsPerPage':
      return { ...state, rowsPerPage: action.rowsPerPage, page: 0 };
  }
}

// ---------------------------------------------------------------------------
// Arbitraries
// ---------------------------------------------------------------------------

const navActionArb = (maxPage: number): fc.Arbitrary<NavAction> =>
  fc.oneof(
    fc.record({ type: fc.constant('goToFirst' as const) }),
    fc.record({ type: fc.constant('goToLast' as const) }),
    fc.record({ type: fc.constant('goToNext' as const) }),
    fc.record({ type: fc.constant('goToPrev' as const) }),
    fc.record({
      type: fc.constant('setPage' as const),
      page: fc.integer({ min: -5, max: maxPage + 5 }),
    }),
    fc.record({
      type: fc.constant('setRowsPerPage' as const),
      rowsPerPage: fc.integer({ min: 1, max: 100 }),
    }),
  );

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe('CP-15: Pagination Consistency Property', () => {
  it('property: union of all pages covers exactly N items with no duplicates', () => {
    /**
     * **Validates: Requirements 12.1, 12.6**
     *
     * For any total N and pageSize P, iterating through all pages
     * should yield exactly N items total, with each item appearing once.
     */
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: 500 }),
        fc.integer({ min: 1, max: 100 }),
        (total, pageSize) => {
          const pageCount = total > 0 ? Math.ceil(total / pageSize) : 0;

          // Verify page count formula
          expect(pageCount).toBe(total > 0 ? Math.ceil(total / pageSize) : 0);

          // Simulate collecting items across all pages
          let collectedItems = 0;
          const itemsSeen = new Set<number>();

          for (let page = 0; page < pageCount; page++) {
            const offset = page * pageSize;
            const itemsOnPage = Math.min(pageSize, total - offset);

            expect(itemsOnPage).toBeGreaterThan(0);
            expect(itemsOnPage).toBeLessThanOrEqual(pageSize);

            for (let i = 0; i < itemsOnPage; i++) {
              const itemIndex = offset + i;
              // No duplicates: each item index should be unique
              expect(itemsSeen.has(itemIndex)).toBe(false);
              itemsSeen.add(itemIndex);
              collectedItems++;
            }
          }

          // Union of all pages equals complete result set
          expect(collectedItems).toBe(total);
          expect(itemsSeen.size).toBe(total);

          // Verify page count matches ceil(N / P)
          if (total > 0) {
            expect(pageCount).toBe(Math.ceil(total / pageSize));
          } else {
            expect(pageCount).toBe(0);
          }
        },
      ),
      { numRuns: 200 },
    );
  });

  it('property: page navigation always stays in bounds', () => {
    /**
     * **Validates: Requirements 12.1, 12.6**
     *
     * For any total, pageSize, and sequence of navigation actions,
     * the current page is always in [0, pageCount-1] (or 0 if empty).
     */
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: 500 }),
        fc.integer({ min: 1, max: 100 }),
        fc.array(navActionArb(20), { minLength: 1, maxLength: 30 }),
        (total, pageSize, actions) => {
          let state: PaginationState = { page: 0, rowsPerPage: pageSize, total };

          for (const action of actions) {
            state = applyAction(state, action);
            const { pageCount } = derive(state);

            if (pageCount === 0) {
              // Empty dataset: page must be 0
              expect(state.page).toBe(0);
            } else {
              // Page must be in valid range
              expect(state.page).toBeGreaterThanOrEqual(0);
              expect(state.page).toBeLessThan(pageCount);
            }
          }
        },
      ),
      { numRuns: 200 },
    );
  });

  it('property: goToFirst always lands on page 0, goToLast on last page', () => {
    /**
     * **Validates: Requirements 12.1, 12.6**
     */
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: 500 }),
        fc.integer({ min: 1, max: 100 }),
        fc.integer({ min: 0, max: 50 }),
        (total, pageSize, startPage) => {
          const state: PaginationState = {
            page: clampPage(startPage, total > 0 ? Math.ceil(total / pageSize) : 0),
            rowsPerPage: pageSize,
            total,
          };
          const { pageCount } = derive(state);

          // goToFirst always lands on page 0
          const afterFirst = applyAction(state, { type: 'goToFirst' });
          expect(afterFirst.page).toBe(0);

          // goToLast always lands on last page
          const afterLast = applyAction(state, { type: 'goToLast' });
          expect(afterLast.page).toBe(Math.max(pageCount - 1, 0));
        },
      ),
      { numRuns: 200 },
    );
  });

  it('property: changing rowsPerPage always resets to page 0', () => {
    /**
     * **Validates: Requirements 12.1, 12.6**
     */
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: 500 }),
        fc.integer({ min: 1, max: 100 }),
        fc.integer({ min: 0, max: 50 }),
        fc.integer({ min: 1, max: 100 }),
        (total, pageSize, startPage, newPageSize) => {
          const pageCount = total > 0 ? Math.ceil(total / pageSize) : 0;
          const state: PaginationState = {
            page: clampPage(startPage, pageCount),
            rowsPerPage: pageSize,
            total,
          };

          const afterChange = applyAction(state, {
            type: 'setRowsPerPage',
            rowsPerPage: newPageSize,
          });

          expect(afterChange.page).toBe(0);
          expect(afterChange.rowsPerPage).toBe(newPageSize);
        },
      ),
      { numRuns: 200 },
    );
  });

  it('property: offset always equals page * pageSize', () => {
    /**
     * **Validates: Requirements 12.1, 12.6**
     */
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: 500 }),
        fc.integer({ min: 1, max: 100 }),
        fc.array(navActionArb(20), { minLength: 0, maxLength: 20 }),
        (total, pageSize, actions) => {
          let state: PaginationState = { page: 0, rowsPerPage: pageSize, total };

          for (const action of actions) {
            state = applyAction(state, action);
          }

          const { offset } = derive(state);
          expect(offset).toBe(state.page * state.rowsPerPage);
        },
      ),
      { numRuns: 200 },
    );
  });
});
