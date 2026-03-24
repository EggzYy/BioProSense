"""Property-based preservation tests for the report-greenlet bugfix.

**Property 2: Preservation** — Non-signature code paths remain unchanged after
the fix.  These tests capture baseline behaviour on UNFIXED code and must
continue to pass after the fix is applied.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5**
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from hypothesis import given, settings, strategies as st

from src.api.v1.reports import _report_to_response
from src.core.auth import create_access_token
from src.core.database import get_db
from src.main import app
from src.models.reporting import ReportStatus, ReportType

# ---------------------------------------------------------------------------
# Strategies & constants
# ---------------------------------------------------------------------------

_report_type_st = st.sampled_from(list(ReportType))
_report_status_st = st.sampled_from(list(ReportStatus))
_report_id_st = st.uuids().map(str)
_sig_count_st = st.integers(min_value=0, max_value=10)
_batch_id_st = st.one_of(
    st.none(),
    st.text(
        alphabet=st.characters(
            whitelist_categories=("L", "N"), whitelist_characters="-"
        ),
        min_size=1, max_size=50,
    ).map(lambda s: s.strip() or "B-1"),
)

REPORT_TYPES = ["batch", "weekly_trend", "monthly_dashboard"]
REPORT_STATUSES = [
    "generating", "generated", "analyst_signed", "approved", "failed"
]
REPORTS_URL = "/api/v1/reports"
DOWNLOAD_URL = "/api/v1/reports/{rid}/download"
SIGS_URL = "/api/v1/reports/{rid}/signatures"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _headers() -> dict[str, str]:
    tok = create_access_token(data={"sub": "reader", "roles": ["reader"]})
    return {"Authorization": f"Bearer {tok}"}

def _db_override(session):
    async def _f():
        yield session
    return _f

def _sig(sid: str = "sig-001") -> SimpleNamespace:
    return SimpleNamespace(
        id=sid, report_id="rpt-001", user_id="analyst",
        full_name="Analyst", role="analyst", meaning="Verified",
        ip_address="127.0.0.1",
        signed_at=datetime(2024, 2, 1, tzinfo=timezone.utc),
    )

def _rpt(
    rid: str = "rpt-001", rtype: str = "batch",
    bid: str | None = "BATCH-001", rstatus: str = "generated",
    fpath: str = "/tmp/r.pdf", nsigs: int = 0,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=rid, report_type=rtype, batch_id=bid,
        title=f"Report-{rid}", status=rstatus,
        file_path=fpath, file_checksum="a" * 64,
        generated_by="analyst",
        generated_at=datetime(2024, 1, 15, tzinfo=timezone.utc),
        signatures=[_sig(f"s{i}") for i in range(nsigs)],
    )

def _sess_with(report):
    s = AsyncMock()
    s.commit = AsyncMock()
    s.flush = AsyncMock()
    s.close = AsyncMock()
    r = MagicMock()
    r.scalars.return_value.first.return_value = report
    s.execute = AsyncMock(return_value=r)
    return s

def _sess_none():
    s = AsyncMock()
    s.commit = AsyncMock()
    s.flush = AsyncMock()
    s.close = AsyncMock()
    r = MagicMock()
    r.scalars.return_value.first.return_value = None
    s.execute = AsyncMock(return_value=r)
    return s

def _sess_list(reports, total):
    s = AsyncMock()
    s.commit = AsyncMock()
    s.flush = AsyncMock()
    s.close = AsyncMock()
    cr = MagicMock()
    cr.scalar.return_value = total
    lr = MagicMock()
    lr.scalars.return_value.all.return_value = reports
    s.execute = AsyncMock(side_effect=[cr, lr])
    return s


# ---------------------------------------------------------------------------
# Test 1: _report_to_response with pre-loaded signatures
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestReportToResponsePreservation:
    """Validates: Req 3.1"""

    @settings(max_examples=50, deadline=None)
    @given(
        rid=_report_id_st, rtype=_report_type_st,
        bid=_batch_id_st, rstatus=_report_status_st,
        nsigs=_sig_count_st,
    )
    def test_valid_dict_with_matching_sig_count(
        self, rid, rtype, bid, rstatus, nsigs,
    ):
        report = _rpt(rid=rid, rtype=rtype, bid=bid, rstatus=rstatus, nsigs=nsigs)
        result = _report_to_response(report)
        assert isinstance(result, dict)
        assert result["id"] == rid
        assert result["report_type"] == rtype
        assert result["batch_id"] == bid
        assert result["status"] == rstatus
        assert isinstance(result["signatures"], list)
        assert len(result["signatures"]) == nsigs

    @settings(max_examples=30, deadline=None)
    @given(rid=_report_id_st, rtype=_report_type_st)
    def test_empty_sigs_returns_empty_list(self, rid, rtype):
        report = _rpt(rid=rid, rtype=rtype, nsigs=0)
        result = _report_to_response(report)
        assert result["signatures"] == []


# ---------------------------------------------------------------------------
# Test 2: _get_report_or_404 raises 404 for invalid IDs
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestGetReportOr404Preservation:
    """Validates: Req 3.3"""

    @settings(max_examples=30, deadline=None)
    @given(rid=_report_id_st)
    def test_invalid_id_returns_404(self, rid):
        from fastapi.testclient import TestClient
        ms = _sess_none()
        app.dependency_overrides[get_db] = _db_override(ms)
        try:
            c = TestClient(app)
            r = c.get(f"{REPORTS_URL}/{rid}", headers=_headers())
            assert r.status_code == 404
            b = r.json()
            assert b["success"] is False
            assert b["error_type"] == "ReportNotFoundError"
        finally:
            app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# Test 3: get_report_signatures via SignatureService (not relationship)
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestGetReportSignaturesPreservation:
    """Validates: Req 3.1"""

    @settings(max_examples=20, deadline=None)
    @given(rid=_report_id_st)
    def test_sigs_endpoint_uses_service(self, rid):
        from fastapi.testclient import TestClient
        sigs = [_sig(f"s{i}") for i in range(2)]
        ms = AsyncMock()
        ms.commit = AsyncMock()
        ms.flush = AsyncMock()
        ms.close = AsyncMock()
        app.dependency_overrides[get_db] = _db_override(ms)
        try:
            with patch("src.api.v1.reports.SignatureService") as ss_cls, \
                 patch("src.api.v1.reports.AuditLogger"):
                ss = AsyncMock()
                ss.get_signatures = AsyncMock(return_value=sigs)
                ss_cls.return_value = ss
                c = TestClient(app)
                r = c.get(SIGS_URL.format(rid=rid), headers=_headers())
                assert r.status_code == 200
                b = r.json()
                assert b["success"] is True
                assert len(b["data"]) == 2
                ss.get_signatures.assert_called_once_with(rid)
        finally:
            app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# Test 4: download_report accesses only column attributes
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestDownloadReportPreservation:
    """Validates: Req 3.2"""

    @settings(max_examples=20, deadline=None)
    @given(rid=_report_id_st)
    def test_download_returns_pdf(self, rid):
        from fastapi.testclient import TestClient
        report = _rpt(rid=rid)
        ms = _sess_with(report)
        app.dependency_overrides[get_db] = _db_override(ms)
        try:
            with patch("src.api.v1.reports.Path") as pc:
                mp = MagicMock()
                mp.exists.return_value = True
                mp.read_bytes.return_value = b"%PDF-1.4 fake"
                mp.name = "test.pdf"
                pc.return_value = mp
                c = TestClient(app)
                r = c.get(DOWNLOAD_URL.format(rid=rid), headers=_headers())
                assert r.status_code == 200
                assert r.headers["content-type"] == "application/pdf"
        finally:
            app.dependency_overrides.pop(get_db, None)

    @settings(max_examples=20, deadline=None)
    @given(rid=_report_id_st)
    def test_download_missing_report_404(self, rid):
        from fastapi.testclient import TestClient
        ms = _sess_none()
        app.dependency_overrides[get_db] = _db_override(ms)
        try:
            c = TestClient(app)
            r = c.get(DOWNLOAD_URL.format(rid=rid), headers=_headers())
            assert r.status_code == 404
            assert r.json()["success"] is False
        finally:
            app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# Test 5: list_reports filter and pagination correctness
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestListReportsFilterPreservation:
    """Validates: Req 3.4"""

    @settings(max_examples=30, deadline=None)
    @given(
        rtype=st.sampled_from(REPORT_TYPES),
        rstatus=st.sampled_from(REPORT_STATUSES),
    )
    def test_filtered_reports_match(self, rtype, rstatus):
        from fastapi.testclient import TestClient
        rpts = [_rpt(rid=f"r{i}", rtype=rtype, rstatus=rstatus) for i in range(3)]
        ms = _sess_list(rpts, total=3)
        app.dependency_overrides[get_db] = _db_override(ms)
        try:
            c = TestClient(app)
            r = c.get(
                REPORTS_URL,
                params={"report_type": rtype, "status": rstatus},
                headers=_headers(),
            )
            assert r.status_code == 200
            b = r.json()
            assert b["success"] is True
            for rp in b["data"]:
                assert rp["report_type"] == rtype
                assert rp["status"] == rstatus
        finally:
            app.dependency_overrides.pop(get_db, None)

    @settings(max_examples=20, deadline=None)
    @given(data=st.data())
    def test_pagination_meta_correct(self, data):
        from fastapi.testclient import TestClient
        page = data.draw(st.integers(min_value=1, max_value=10))
        limit = data.draw(st.integers(min_value=1, max_value=200))
        total = data.draw(st.integers(min_value=0, max_value=50))
        rpts = [_rpt(rid=f"r{i}") for i in range(min(limit, total))]
        ms = _sess_list(rpts, total=total)
        app.dependency_overrides[get_db] = _db_override(ms)
        try:
            c = TestClient(app)
            r = c.get(
                REPORTS_URL,
                params={"page": page, "limit": limit},
                headers=_headers(),
            )
            assert r.status_code == 200
            meta = r.json()["meta"]
            assert meta["total"] == total
            assert meta["page"] == page
            assert meta["limit"] == limit
        finally:
            app.dependency_overrides.pop(get_db, None)

    @settings(max_examples=20, deadline=None)
    @given(
        bid=st.text(
            alphabet=st.characters(
                whitelist_categories=("L", "N"), whitelist_characters="-"
            ),
            min_size=1, max_size=20,
        ).map(lambda s: s.strip() or "B1"),
    )
    def test_batch_id_filter(self, bid):
        from fastapi.testclient import TestClient
        rpts = [_rpt(rid=f"r{i}", bid=bid) for i in range(2)]
        ms = _sess_list(rpts, total=2)
        app.dependency_overrides[get_db] = _db_override(ms)
        try:
            c = TestClient(app)
            r = c.get(
                REPORTS_URL,
                params={"batch_id": bid},
                headers=_headers(),
            )
            assert r.status_code == 200
            for rp in r.json()["data"]:
                assert rp["batch_id"] == bid
        finally:
            app.dependency_overrides.pop(get_db, None)
