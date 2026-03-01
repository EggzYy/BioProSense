"""Data streaming utilities for large dataset processing.

Uses pandas chunksize to read large result sets from the database without
loading everything into memory at once.
"""

from __future__ import annotations

import logging
from typing import AsyncIterator

import pandas as pd
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

DEFAULT_CHUNK_SIZE = 5_000


async def stream_process_data(
    db_session: AsyncSession,
    batch_id: str,
    parameter_name: str | None = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> AsyncIterator[pd.DataFrame]:
    """Stream process data for a batch in fixed-size chunks.

    Yields :class:`pandas.DataFrame` chunks so callers can process large
    datasets incrementally without exhausting memory.

    Args:
        db_session: SQLAlchemy async session.
        batch_id: Batch identifier to query.
        parameter_name: Optional filter for a single parameter.
        chunk_size: Number of rows per chunk (default 5 000).

    Yields:
        DataFrame chunks with columns ``time``, ``batch_id``,
        ``parameter_name``, ``parameter_value``, ``unit``.
    """
    params: dict = {"batch_id": batch_id, "limit": chunk_size}

    base_query = (
        "SELECT time, batch_id, parameter_name, parameter_value, unit "
        "FROM process_data "
        "WHERE batch_id = :batch_id"
    )
    if parameter_name is not None:
        base_query += " AND parameter_name = :parameter_name"
        params["parameter_name"] = parameter_name

    base_query += " ORDER BY time"

    offset = 0
    while True:
        query = f"{base_query} LIMIT :limit OFFSET :offset"
        params["offset"] = offset

        result = await db_session.execute(text(query), params)
        rows = result.fetchall()

        if not rows:
            break

        columns = ["time", "batch_id", "parameter_name", "parameter_value", "unit"]
        chunk = pd.DataFrame(rows, columns=columns)
        yield chunk

        if len(rows) < chunk_size:
            break

        offset += chunk_size


async def stream_process_data_to_dataframe(
    db_session: AsyncSession,
    batch_id: str,
    parameter_name: str | None = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> pd.DataFrame:
    """Convenience wrapper that collects all chunks into a single DataFrame.

    For datasets that *do* fit in memory but benefit from chunked DB reads
    to avoid long-running single queries.
    """
    chunks: list[pd.DataFrame] = []
    async for chunk in stream_process_data(
        db_session, batch_id, parameter_name, chunk_size
    ):
        chunks.append(chunk)

    if not chunks:
        return pd.DataFrame(columns=["time", "batch_id", "parameter_name", "parameter_value", "unit"])

    return pd.concat(chunks, ignore_index=True)
