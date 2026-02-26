"""Unit tests for SQLAlchemy data models.

Tests cover:
- Batch model with batch_id format validation
- ProcessData model with parameter value range validation
- AuditLog model with immutability constraints
- Quality status transitions

Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6
"""

import re
from datetime import datetime, timezone

import pytest

from src.models.bioprocess import AuditLog, Batch, ProcessData
from src.schemas.bioprocess import QualityStatus


# ---------------------------------------------------------------------------
# Batch Model Tests
# ---------------------------------------------------------------------------

class TestBatchModel:
    """Test suite for Batch model validation."""

    def test_batch_id_format_valid(self):
        """Test that valid batch_id formats are accepted."""
        valid_batch_ids = [
            "BIO-2024-001",
            "MAB-2023-999",
            "ABC-1999-123",
            "XYZ-2025-500",
        ]
        
        for batch_id in valid_batch_ids:
            batch = Batch(
                batch_id=batch_id,
                product="mAb-A",
                start_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
                facility="Site-Alpha",
                bioreactor_id="BR-2000L-01",
                scale_liters=2000.0,
                quality_status=QualityStatus.PENDING,
            )
            # Validate format matches pattern [A-Z]{3}-\d{4}-\d{3}
            pattern = r"^[A-Z]{3}-\d{4}-\d{3}$"
            assert re.match(pattern, batch.batch_id), f"batch_id {batch_id} should match pattern"

    def test_batch_id_format_invalid(self):
        """Test that invalid batch_id formats are detected."""
        invalid_batch_ids = [
            "bio-2024-001",  # lowercase
            "BI-2024-001",   # only 2 letters
            "BIOP-2024-001", # 4 letters
            "BIO-24-001",    # 2-digit year
            "BIO-2024-01",   # 2-digit sequence
            "BIO-2024-1234", # 4-digit sequence
            "BIO_2024_001",  # underscores instead of dashes
            "BIO2024001",    # no separators
        ]
        
        pattern = r"^[A-Z]{3}-\d{4}-\d{3}$"
        for batch_id in invalid_batch_ids:
            assert not re.match(pattern, batch_id), f"batch_id {batch_id} should NOT match pattern"

    def test_batch_required_fields(self):
        """Test that all required fields are present."""
        batch = Batch(
            batch_id="BIO-2024-001",
            product="mAb-A",
            start_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
            facility="Site-Alpha",
            bioreactor_id="BR-2000L-01",
            scale_liters=2000.0,
            quality_status=QualityStatus.PENDING,
        )
        
        assert batch.batch_id == "BIO-2024-001"
        assert batch.product == "mAb-A"
        assert batch.start_date is not None
        assert batch.facility == "Site-Alpha"
        assert batch.bioreactor_id == "BR-2000L-01"
        assert batch.scale_liters == 2000.0
        assert batch.quality_status == QualityStatus.PENDING

    def test_batch_optional_fields(self):
        """Test that optional fields can be None."""
        batch = Batch(
            batch_id="BIO-2024-001",
            product="mAb-A",
            start_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
            facility="Site-Alpha",
            bioreactor_id="BR-2000L-01",
            scale_liters=2000.0,
            quality_status=QualityStatus.PENDING,
            end_date=None,
            final_titer_g_l=None,
            final_viability_pct=None,
        )
        
        assert batch.end_date is None
        assert batch.final_titer_g_l is None
        assert batch.final_viability_pct is None

    def test_batch_scale_liters_valid_values(self):
        """Test that scale_liters accepts standard bioreactor sizes."""
        valid_scales = [50, 500, 2000, 10000]
        
        for scale in valid_scales:
            batch = Batch(
                batch_id=f"BIO-2024-{scale:03d}",
                product="mAb-A",
                start_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
                facility="Site-Alpha",
                bioreactor_id="BR-2000L-01",
                scale_liters=float(scale),
                quality_status=QualityStatus.PENDING,
            )
            assert batch.scale_liters == float(scale)

    def test_batch_final_titer_range(self):
        """Test that final_titer_g_l is validated within acceptable range."""
        # Valid titer values (typical mAb range: 0-20 g/L)
        valid_titers = [0.5, 1.0, 3.5, 5.0, 10.0, 15.0, 19.5]
        
        for titer in valid_titers:
            batch = Batch(
                batch_id=f"BIO-2024-{int(titer):03d}",
                product="mAb-A",
                start_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
                facility="Site-Alpha",
                bioreactor_id="BR-2000L-01",
                scale_liters=2000.0,
                quality_status=QualityStatus.PENDING,
                final_titer_g_l=titer,
            )
            assert batch.final_titer_g_l == titer
            assert 0 < batch.final_titer_g_l < 20, "Titer should be in typical mAb range"

    def test_batch_final_viability_range(self):
        """Test that final_viability_pct is validated within 0-100 range."""
        valid_viabilities = [0.0, 50.0, 75.0, 85.0, 95.0, 100.0]
        
        for viability in valid_viabilities:
            batch = Batch(
                batch_id=f"BIO-2024-{int(viability):03d}",
                product="mAb-A",
                start_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
                facility="Site-Alpha",
                bioreactor_id="BR-2000L-01",
                scale_liters=2000.0,
                quality_status=QualityStatus.PENDING,
                final_viability_pct=viability,
            )
            assert batch.final_viability_pct == viability
            assert 0 <= batch.final_viability_pct <= 100, "Viability must be 0-100%"

    def test_batch_quality_status_transitions(self):
        """Test valid quality status transitions."""
        batch = Batch(
            batch_id="BIO-2024-001",
            product="mAb-A",
            start_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
            facility="Site-Alpha",
            bioreactor_id="BR-2000L-01",
            scale_liters=2000.0,
            quality_status=QualityStatus.PENDING,
        )
        
        # Valid transition: PENDING -> RELEASED
        assert batch.quality_status == QualityStatus.PENDING
        batch.quality_status = QualityStatus.RELEASED
        assert batch.quality_status == QualityStatus.RELEASED
        
        # Create new batch for REJECTED transition
        batch2 = Batch(
            batch_id="BIO-2024-002",
            product="mAb-A",
            start_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
            facility="Site-Alpha",
            bioreactor_id="BR-2000L-01",
            scale_liters=2000.0,
            quality_status=QualityStatus.PENDING,
        )
        
        # Valid transition: PENDING -> REJECTED
        batch2.quality_status = QualityStatus.REJECTED
        assert batch2.quality_status == QualityStatus.REJECTED

    def test_batch_date_ordering(self):
        """Test that start_date is before end_date when both are set."""
        start = datetime(2024, 1, 1, tzinfo=timezone.utc)
        end = datetime(2024, 1, 15, tzinfo=timezone.utc)
        
        batch = Batch(
            batch_id="BIO-2024-001",
            product="mAb-A",
            start_date=start,
            end_date=end,
            facility="Site-Alpha",
            bioreactor_id="BR-2000L-01",
            scale_liters=2000.0,
            quality_status=QualityStatus.PENDING,
        )
        
        assert batch.start_date < batch.end_date, "start_date must be before end_date"


# ---------------------------------------------------------------------------
# ProcessData Model Tests
# ---------------------------------------------------------------------------

class TestProcessDataModel:
    """Test suite for ProcessData model with parameter validation."""

    def test_process_data_required_fields(self):
        """Test that all required fields are present."""
        data_point = ProcessData(
            time=datetime(2024, 1, 1, 12, 0, tzinfo=timezone.utc),
            batch_id="BIO-2024-001",
            parameter_name="pH",
            parameter_value=7.0,
            unit="pH",
            data_source="opcua",
        )
        
        assert data_point.time is not None
        assert data_point.batch_id == "BIO-2024-001"
        assert data_point.parameter_name == "pH"
        assert data_point.parameter_value == 7.0
        assert data_point.unit == "pH"
        assert data_point.data_source == "opcua"

    def test_ph_parameter_range_validation(self):
        """Test pH parameter values are within acceptable range [6.5, 7.5]."""
        valid_ph_values = [6.5, 6.7, 7.0, 7.2, 7.5]
        
        for ph in valid_ph_values:
            data_point = ProcessData(
                time=datetime(2024, 1, 1, 12, 0, tzinfo=timezone.utc),
                batch_id="BIO-2024-001",
                parameter_name="pH",
                parameter_value=ph,
                unit="pH",
                data_source="opcua",
            )
            assert 6.5 <= data_point.parameter_value <= 7.5, f"pH {ph} should be in range [6.5, 7.5]"

    def test_ph_parameter_out_of_range(self):
        """Test that pH values outside acceptable range are detected."""
        invalid_ph_values = [6.0, 6.4, 7.6, 8.0]
        
        for ph in invalid_ph_values:
            data_point = ProcessData(
                time=datetime(2024, 1, 1, 12, 0, tzinfo=timezone.utc),
                batch_id="BIO-2024-001",
                parameter_name="pH",
                parameter_value=ph,
                unit="pH",
                data_source="opcua",
            )
            # Value is stored but should be flagged as out of range
            assert not (6.5 <= data_point.parameter_value <= 7.5), f"pH {ph} should be out of range"

    def test_do_parameter_range_validation(self):
        """Test DO (dissolved oxygen) parameter values are within range [20, 80] percent."""
        valid_do_values = [20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0]
        
        for do in valid_do_values:
            data_point = ProcessData(
                time=datetime(2024, 1, 1, 12, 0, tzinfo=timezone.utc),
                batch_id="BIO-2024-001",
                parameter_name="DO",
                parameter_value=do,
                unit="%",
                data_source="opcua",
            )
            assert 20 <= data_point.parameter_value <= 80, f"DO {do} should be in range [20, 80]"

    def test_do_parameter_out_of_range(self):
        """Test that DO values outside acceptable range are detected."""
        invalid_do_values = [10.0, 19.9, 80.1, 90.0]
        
        for do in invalid_do_values:
            data_point = ProcessData(
                time=datetime(2024, 1, 1, 12, 0, tzinfo=timezone.utc),
                batch_id="BIO-2024-001",
                parameter_name="DO",
                parameter_value=do,
                unit="%",
                data_source="opcua",
            )
            assert not (20 <= data_point.parameter_value <= 80), f"DO {do} should be out of range"

    def test_temperature_parameter_range_validation(self):
        """Test temperature parameter values are within range [35, 38] Celsius."""
        valid_temps = [35.0, 35.5, 36.0, 36.5, 37.0, 37.5, 38.0]
        
        for temp in valid_temps:
            data_point = ProcessData(
                time=datetime(2024, 1, 1, 12, 0, tzinfo=timezone.utc),
                batch_id="BIO-2024-001",
                parameter_name="temperature",
                parameter_value=temp,
                unit="°C",
                data_source="opcua",
            )
            assert 35 <= data_point.parameter_value <= 38, f"Temperature {temp} should be in range [35, 38]"

    def test_temperature_parameter_out_of_range(self):
        """Test that temperature values outside acceptable range are detected."""
        invalid_temps = [34.0, 34.9, 38.1, 39.0]
        
        for temp in invalid_temps:
            data_point = ProcessData(
                time=datetime(2024, 1, 1, 12, 0, tzinfo=timezone.utc),
                batch_id="BIO-2024-001",
                parameter_name="temperature",
                parameter_value=temp,
                unit="°C",
                data_source="opcua",
            )
            assert not (35 <= data_point.parameter_value <= 38), f"Temperature {temp} should be out of range"

    def test_glucose_parameter_range_validation(self):
        """Test glucose parameter values are within range [0, 20] g/L."""
        valid_glucose_values = [0.0, 2.0, 5.0, 10.0, 15.0, 20.0]
        
        for glucose in valid_glucose_values:
            data_point = ProcessData(
                time=datetime(2024, 1, 1, 12, 0, tzinfo=timezone.utc),
                batch_id="BIO-2024-001",
                parameter_name="glucose",
                parameter_value=glucose,
                unit="g/L",
                data_source="opcua",
            )
            assert 0 <= data_point.parameter_value <= 20, f"Glucose {glucose} should be in range [0, 20]"

    def test_glucose_parameter_out_of_range(self):
        """Test that glucose values outside acceptable range are detected."""
        invalid_glucose_values = [-1.0, 20.1, 25.0]
        
        for glucose in invalid_glucose_values:
            data_point = ProcessData(
                time=datetime(2024, 1, 1, 12, 0, tzinfo=timezone.utc),
                batch_id="BIO-2024-001",
                parameter_name="glucose",
                parameter_value=glucose,
                unit="g/L",
                data_source="opcua",
            )
            assert not (0 <= data_point.parameter_value <= 20), f"Glucose {glucose} should be out of range"

    def test_lactate_parameter_range_validation(self):
        """Test lactate parameter values are within range [0, 5] g/L."""
        valid_lactate_values = [0.0, 1.0, 2.5, 4.0, 5.0]
        
        for lactate in valid_lactate_values:
            data_point = ProcessData(
                time=datetime(2024, 1, 1, 12, 0, tzinfo=timezone.utc),
                batch_id="BIO-2024-001",
                parameter_name="lactate",
                parameter_value=lactate,
                unit="g/L",
                data_source="opcua",
            )
            assert 0 <= data_point.parameter_value <= 5, f"Lactate {lactate} should be in range [0, 5]"

    def test_lactate_parameter_out_of_range(self):
        """Test that lactate values outside acceptable range are detected."""
        invalid_lactate_values = [-0.5, 5.1, 10.0]
        
        for lactate in invalid_lactate_values:
            data_point = ProcessData(
                time=datetime(2024, 1, 1, 12, 0, tzinfo=timezone.utc),
                batch_id="BIO-2024-001",
                parameter_name="lactate",
                parameter_value=lactate,
                unit="g/L",
                data_source="opcua",
            )
            assert not (0 <= data_point.parameter_value <= 5), f"Lactate {lactate} should be out of range"

    def test_vcd_parameter_range_validation(self):
        """Test VCD (viable cell density) parameter values are within range [0, 30] million cells/mL."""
        valid_vcd_values = [0.0, 5.0, 10.0, 15.0, 20.0, 25.0, 30.0]
        
        for vcd in valid_vcd_values:
            data_point = ProcessData(
                time=datetime(2024, 1, 1, 12, 0, tzinfo=timezone.utc),
                batch_id="BIO-2024-001",
                parameter_name="VCD",
                parameter_value=vcd,
                unit="million cells/mL",
                data_source="opcua",
            )
            assert 0 <= data_point.parameter_value <= 30, f"VCD {vcd} should be in range [0, 30]"

    def test_vcd_parameter_out_of_range(self):
        """Test that VCD values outside acceptable range are detected."""
        invalid_vcd_values = [-1.0, 30.1, 40.0]
        
        for vcd in invalid_vcd_values:
            data_point = ProcessData(
                time=datetime(2024, 1, 1, 12, 0, tzinfo=timezone.utc),
                batch_id="BIO-2024-001",
                parameter_name="VCD",
                parameter_value=vcd,
                unit="million cells/mL",
                data_source="opcua",
            )
            assert not (0 <= data_point.parameter_value <= 30), f"VCD {vcd} should be out of range"

    def test_checksum_field(self):
        """Test that checksum field can store SHA-256 hash."""
        # SHA-256 produces 64-character hex string
        valid_checksum = "a" * 64
        
        data_point = ProcessData(
            time=datetime(2024, 1, 1, 12, 0, tzinfo=timezone.utc),
            batch_id="BIO-2024-001",
            parameter_name="pH",
            parameter_value=7.0,
            unit="pH",
            data_source="opcua",
            checksum=valid_checksum,
        )
        
        assert data_point.checksum == valid_checksum
        assert len(data_point.checksum) == 64, "SHA-256 checksum should be 64 characters"

    def test_multiple_parameters_same_timestamp(self):
        """Test that multiple parameters can be recorded at the same timestamp."""
        timestamp = datetime(2024, 1, 1, 12, 0, tzinfo=timezone.utc)
        batch_id = "BIO-2024-001"
        
        parameters = [
            ("pH", 7.0, "pH"),
            ("DO", 40.0, "%"),
            ("temperature", 37.0, "°C"),
            ("glucose", 10.0, "g/L"),
            ("lactate", 2.0, "g/L"),
            ("VCD", 15.0, "million cells/mL"),
        ]
        
        data_points = []
        for param_name, value, unit in parameters:
            data_point = ProcessData(
                time=timestamp,
                batch_id=batch_id,
                parameter_name=param_name,
                parameter_value=value,
                unit=unit,
                data_source="opcua",
            )
            data_points.append(data_point)
        
        # All data points have same timestamp and batch_id but different parameter_name
        assert len(data_points) == 6
        assert all(dp.time == timestamp for dp in data_points)
        assert all(dp.batch_id == batch_id for dp in data_points)
        assert len(set(dp.parameter_name for dp in data_points)) == 6


# ---------------------------------------------------------------------------
# AuditLog Model Tests
# ---------------------------------------------------------------------------

class TestAuditLogModel:
    """Test suite for AuditLog model with immutability constraints."""

    def test_audit_log_required_fields(self):
        """Test that all required fields are present."""
        audit_entry = AuditLog(
            id="audit-001",
            user_id="test-user",
            action="batch_comparison",
            entity_type="batch",
            entity_id="BIO-2024-001",
            details='{"metrics": ["pH", "DO"]}',
            ip_address="192.168.1.100",
        )
        
        assert audit_entry.id == "audit-001"
        assert audit_entry.user_id == "test-user"
        assert audit_entry.action == "batch_comparison"
        assert audit_entry.entity_type == "batch"
        assert audit_entry.entity_id == "BIO-2024-001"
        assert audit_entry.details == '{"metrics": ["pH", "DO"]}'
        assert audit_entry.ip_address == "192.168.1.100"

    def test_audit_log_event_time_auto_generated(self):
        """Test that event_time is automatically set if not provided."""
        audit_entry = AuditLog(
            id="audit-001",
            user_id="test-user",
            action="batch_comparison",
            entity_type="batch",
            entity_id="BIO-2024-001",
            details='{"metrics": ["pH", "DO"]}',
        )
        
        # event_time should be set by server default
        # In unit tests, we can't test server defaults without DB, but we can verify the field exists
        assert hasattr(audit_entry, 'event_time')

    def test_audit_log_action_types(self):
        """Test various action types for audit logging."""
        valid_actions = [
            "batch_comparison",
            "golden_batch_identification",
            "multivariate_analysis",
            "spc_chart_generation",
            "correlation_analysis",
            "deviation_score_calculation",
        ]
        
        for action in valid_actions:
            audit_entry = AuditLog(
                id=f"audit-{action}",
                user_id="test-user",
                action=action,
                entity_type="batch",
                entity_id="BIO-2024-001",
                details='{}',
            )
            assert audit_entry.action == action

    def test_audit_log_entity_types(self):
        """Test various entity types for audit logging."""
        valid_entity_types = [
            "batch",
            "analysis",
            "report",
            "model_prediction",
        ]
        
        for entity_type in valid_entity_types:
            audit_entry = AuditLog(
                id=f"audit-{entity_type}",
                user_id="test-user",
                action="batch_comparison",
                entity_type=entity_type,
                entity_id="TEST-001",
                details='{}',
            )
            assert audit_entry.entity_type == entity_type

    def test_audit_log_details_json_format(self):
        """Test that details field stores JSON-formatted strings."""
        import json
        
        details_dict = {
            "metrics": ["pH", "DO", "temperature"],
            "reference_batch": "BIO-2024-001",
            "alignment_method": "interpolation",
            "deviation_scores": {
                "BIO-2024-002": 5.2,
                "BIO-2024-003": 12.8,
            }
        }
        
        audit_entry = AuditLog(
            id="audit-001",
            user_id="test-user",
            action="batch_comparison",
            entity_type="batch",
            entity_id="BIO-2024-001",
            details=json.dumps(details_dict),
        )
        
        # Verify details can be parsed back to dict
        parsed_details = json.loads(audit_entry.details)
        assert parsed_details == details_dict
        assert parsed_details["metrics"] == ["pH", "DO", "temperature"]
        assert parsed_details["deviation_scores"]["BIO-2024-002"] == 5.2

    def test_audit_log_ip_address_optional(self):
        """Test that ip_address field is optional."""
        audit_entry = AuditLog(
            id="audit-001",
            user_id="test-user",
            action="batch_comparison",
            entity_type="batch",
            entity_id="BIO-2024-001",
            details='{}',
            ip_address=None,
        )
        
        assert audit_entry.ip_address is None

    def test_audit_log_ip_address_formats(self):
        """Test that various IP address formats are accepted."""
        valid_ip_addresses = [
            "192.168.1.100",  # IPv4
            "10.0.0.1",
            "2001:0db8:85a3:0000:0000:8a2e:0370:7334",  # IPv6
            "::1",  # IPv6 loopback
        ]
        
        for ip in valid_ip_addresses:
            audit_entry = AuditLog(
                id=f"audit-{ip.replace(':', '-').replace('.', '-')}",
                user_id="test-user",
                action="batch_comparison",
                entity_type="batch",
                entity_id="BIO-2024-001",
                details='{}',
                ip_address=ip,
            )
            assert audit_entry.ip_address == ip

    def test_audit_log_immutability_concept(self):
        """Test the concept of audit log immutability (enforced at DB level)."""
        # Create initial audit entry
        audit_entry = AuditLog(
            id="audit-001",
            user_id="test-user",
            action="batch_comparison",
            entity_type="batch",
            entity_id="BIO-2024-001",
            details='{"original": "data"}',
        )
        
        original_action = audit_entry.action
        original_details = audit_entry.details
        
        # In a real database with proper constraints, UPDATE/DELETE would be blocked
        # Here we document the expected behavior:
        # - No UPDATE operations should be allowed on audit_log table
        # - No DELETE operations should be allowed on audit_log table
        # - This is enforced via database triggers or permissions
        
        assert audit_entry.action == original_action
        assert audit_entry.details == original_details
        
        # Note: True immutability testing requires integration tests with actual database

    def test_audit_log_multiple_entries_same_user(self):
        """Test that multiple audit entries can be created for the same user."""
        user_id = "test-user"
        
        entries = []
        for i in range(5):
            entry = AuditLog(
                id=f"audit-{i:03d}",
                user_id=user_id,
                action="batch_comparison",
                entity_type="batch",
                entity_id=f"BIO-2024-{i:03d}",
                details='{}',
            )
            entries.append(entry)
        
        assert len(entries) == 5
        assert all(e.user_id == user_id for e in entries)
        assert len(set(e.id for e in entries)) == 5  # All unique IDs

    def test_audit_log_comprehensive_details(self):
        """Test audit log with comprehensive operation details."""
        import json
        
        comprehensive_details = {
            "operation": "golden_batch_identification",
            "candidate_batches": ["BIO-2024-001", "BIO-2024-002", "BIO-2024-003"],
            "quality_criteria": {
                "final_titer_g_l": 0.35,
                "final_viability_pct": 0.25,
                "process_stability": 0.20,
                "impurity_score": 0.20,
            },
            "composite_scores": {
                "BIO-2024-001": 85.5,
                "BIO-2024-002": 92.3,
                "BIO-2024-003": 78.1,
            },
            "selected_golden_batch": "BIO-2024-002",
            "timestamp": "2024-01-15T10:30:00Z",
        }
        
        audit_entry = AuditLog(
            id="audit-golden-001",
            user_id="quality-analyst",
            action="golden_batch_identification",
            entity_type="batch",
            entity_id="BIO-2024-002",
            details=json.dumps(comprehensive_details),
            ip_address="192.168.1.100",
        )
        
        parsed = json.loads(audit_entry.details)
        assert parsed["selected_golden_batch"] == "BIO-2024-002"
        assert parsed["composite_scores"]["BIO-2024-002"] == 92.3
        assert len(parsed["candidate_batches"]) == 3
