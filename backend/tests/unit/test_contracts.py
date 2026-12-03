import pytest
from pydantic import ValidationError

from app.contracts import MemoryWriteRequest, RecallRequest, Scope

VALID = {
    "tenant_id": "tenant-a", "caller_id": "bob", "purpose": "Remember a stable preference",
    "content": "Employees accrue 1.5 days per month.", "confidence": 0.8,
}


def test_valid_write_defaults_to_personal_scope():
    body = MemoryWriteRequest(**VALID)
    assert body.scope is Scope.PERSONAL and body.fact_key is None


def test_unknown_fields_are_rejected():
    with pytest.raises(ValidationError):
        MemoryWriteRequest(**VALID, role="steward")


@pytest.mark.parametrize("confidence", [-0.01, 1.01])
def test_confidence_boundaries_are_enforced(confidence):
    with pytest.raises(ValidationError):
        MemoryWriteRequest(**(VALID | {"confidence": confidence}))


def test_confidence_exact_bounds_are_accepted():
    assert MemoryWriteRequest(**(VALID | {"confidence": 0})).confidence == 0
    assert MemoryWriteRequest(**(VALID | {"confidence": 1})).confidence == 1


@pytest.mark.parametrize("fact_key", ["Leave Rate", "leave;drop", "-leading", ""])
def test_fact_key_must_be_a_safe_slot_name(fact_key):
    with pytest.raises(ValidationError):
        MemoryWriteRequest(**(VALID | {"fact_key": fact_key}))


def test_control_characters_are_rejected_and_content_is_trimmed():
    with pytest.raises(ValidationError):
        MemoryWriteRequest(**(VALID | {"content": "bad\x00text"}))
    assert MemoryWriteRequest(**(VALID | {"content": "  padded  "})).content == "padded"


def test_content_length_limit_is_inclusive_at_2000():
    MemoryWriteRequest(**(VALID | {"content": "x" * 2000}))
    with pytest.raises(ValidationError):
        MemoryWriteRequest(**(VALID | {"content": "x" * 2001}))


@pytest.mark.parametrize("top_k", [0, 11])
def test_top_k_boundaries(top_k):
    with pytest.raises(ValidationError):
        RecallRequest(query="annual leave", top_k=top_k)


def test_recall_requires_at_least_one_scope():
    with pytest.raises(ValidationError):
        RecallRequest(query="annual leave", scopes=[])
