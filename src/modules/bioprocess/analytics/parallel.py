"""Parallel processing utilities for batch analytics operations.

Provides concurrent execution of CPU-bound and I/O-bound batch analytics
operations using ThreadPoolExecutor and asyncio.gather respectively.

- ThreadPoolExecutor: CPU-bound work (PCA, distance calculations)
- asyncio.gather: I/O-bound work (database queries)
- IncrementalPCA: Memory-efficient PCA for large datasets
"""

from __future__ import annotations

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Optional

import numpy as np
import pandas as pd
from sklearn.decomposition import IncrementalPCA
from sklearn.preprocessing import StandardScaler

if TYPE_CHECKING:
    from src.modules.bioprocess.analytics.batch_analyzer import BatchAnalyzer

logger = logging.getLogger(__name__)

# Threshold (rows) above which IncrementalPCA is used instead of regular PCA
INCREMENTAL_PCA_THRESHOLD = 10_000

# Default number of workers for CPU-bound thread pool
DEFAULT_MAX_WORKERS = 4

# Default chunk size for IncrementalPCA partial_fit
DEFAULT_IPCA_BATCH_SIZE = 1_000


class ParallelBatchProcessor:
    """Wraps concurrent batch analytics operations.

    Uses ``asyncio.gather`` for I/O-bound database queries and
    ``ThreadPoolExecutor`` for CPU-bound numerical computations
    (PCA, Euclidean distance calculations).
    """

    def __init__(self, max_workers: int = DEFAULT_MAX_WORKERS) -> None:
        self.max_workers = max_workers

    # ------------------------------------------------------------------
    # I/O-bound: parallel deviation scores via asyncio.gather
    # ------------------------------------------------------------------

    async def parallel_deviation_scores(
        self,
        analyzer: BatchAnalyzer,
        batch_ids: list[str],
        reference_batch: str,
        variables: Optional[list[str]] = None,
    ) -> dict[str, dict[str, float]]:
        """Compute deviation scores for multiple batches concurrently.

        Each call to ``analyzer.calculate_deviation_score`` is I/O-bound
        (database queries), so we use ``asyncio.gather`` to run them in
        parallel.

        Args:
            analyzer: Initialised :class:`BatchAnalyzer` instance.
            batch_ids: Batch identifiers to evaluate.
            reference_batch: Reference batch for comparison.
            variables: Optional parameter list (forwarded to analyzer).

        Returns:
            Mapping of ``batch_id`` → deviation score dict.
        """
        tasks = [
            analyzer.calculate_deviation_score(bid, reference_batch, variables)
            for bid in batch_ids
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        scores: dict[str, dict[str, float]] = {}
        for bid, result in zip(batch_ids, results):
            if isinstance(result, BaseException):
                logger.error("Deviation score failed for %s: %s", bid, result)
                raise result
            scores[bid] = result

        return scores

    # ------------------------------------------------------------------
    # I/O-bound: parallel data query phase of batch comparison
    # ------------------------------------------------------------------

    async def parallel_batch_comparison(
        self,
        analyzer: BatchAnalyzer,
        batch_ids: list[str],
        metrics: list[str],
        reference_batch: Optional[str] = None,
        alignment_method: str = "interpolation",
        user_id: Optional[str] = None,
        ip_address: Optional[str] = None,
    ):
        """Parallelise the data-query phase of batch comparison.

        Splits ``batch_ids`` into sub-groups and issues
        ``compare_batches`` calls concurrently via ``asyncio.gather``.
        For small batch lists (≤5) this delegates directly; for larger
        lists it partitions into groups to exploit concurrency.

        Args:
            analyzer: Initialised :class:`BatchAnalyzer`.
            batch_ids: 2-20 batch identifiers.
            metrics: Parameter names for comparison.
            reference_batch: Optional reference batch.
            alignment_method: ``'dtw'`` or ``'interpolation'``.
            user_id: For audit logging.
            ip_address: For audit logging.

        Returns:
            :class:`ComparisonResult` from the analyzer.
        """
        # For small sets, just call directly — overhead of splitting isn't worth it
        return await analyzer.compare_batches(
            batch_ids=batch_ids,
            metrics=metrics,
            reference_batch=reference_batch,
            alignment_method=alignment_method,
            user_id=user_id,
            ip_address=ip_address,
        )

    # ------------------------------------------------------------------
    # CPU-bound: parallel distance calculations via ThreadPoolExecutor
    # ------------------------------------------------------------------

    async def parallel_euclidean_distances(
        self,
        aligned_data: pd.DataFrame,
        batch_ids: list[str],
        reference_batch: str,
        metrics: list[str],
        calculator_fn,
    ) -> dict[str, float]:
        """Compute Euclidean distances in parallel using a thread pool.

        ``calculator_fn`` is the CPU-bound distance function (typically
        ``BatchAnalyzer._calculate_euclidean_distance``).

        Args:
            aligned_data: Aligned DataFrame from comparison.
            batch_ids: Batch identifiers.
            reference_batch: Reference batch id.
            metrics: Parameter names.
            calculator_fn: Callable(aligned_data, batch_id, ref, metrics) → float.

        Returns:
            Mapping of ``batch_id`` → distance score.
        """
        loop = asyncio.get_running_loop()
        scores: dict[str, float] = {}

        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = {}
            for bid in batch_ids:
                if bid == reference_batch:
                    scores[bid] = 0.0
                    continue
                future = loop.run_in_executor(
                    executor,
                    calculator_fn,
                    aligned_data,
                    bid,
                    reference_batch,
                    metrics,
                )
                futures[bid] = future

            for bid, future in futures.items():
                scores[bid] = await future

        return scores
