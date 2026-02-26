"""Tests for src/core/audit.py."""

from src.core.audit import DataIntegrityError, compute_sha256


class TestComputeSha256:
    def test_deterministic(self):
        data = b"hello world"
        assert compute_sha256(data) == compute_sha256(data)

    def test_known_hash(self):
        result = compute_sha256(b"hello world")
        assert result == "b94d27b9934d3e08a52e52d7da7dabfac484efe37a5380ee9088f7ace2efcde9"

    def test_empty_bytes(self):
        result = compute_sha256(b"")
        assert isinstance(result, str)
        assert len(result) == 64

    def test_different_data_different_hash(self):
        assert compute_sha256(b"a") != compute_sha256(b"b")


class TestDataIntegrityError:
    def test_is_exception(self):
        assert issubclass(DataIntegrityError, Exception)

    def test_can_raise(self):
        try:
            raise DataIntegrityError("checksum mismatch")
        except DataIntegrityError as e:
            assert str(e) == "checksum mismatch"
