"""Checkpoint domain restoration without arbitrary constructors or pickle."""

import importlib

import ormsgpack
import pytest
from langgraph.checkpoint.serde.jsonplus import EXT_CONSTRUCTOR_KW_ARGS

from agent.limits import ExecutionBudget
from agent.planner import SearchPlan
from tools.checkpoint_serde import checkpoint_serializer
from tools.schemas import Profile, WorkMode


def test_domain_models_and_enums_roundtrip_without_permissive_warnings(caplog):
    serde = checkpoint_serializer()
    values = [Profile(profile_id="synthetic", full_name="Fixture", email="fixture@example.invalid"),
        WorkMode.REMOTE, ExecutionBudget(), SearchPlan(plan_id="synthetic")]
    restored = serde.loads_typed(serde.dumps_typed(values))
    assert all(type(left) is type(right) and left == right for left, right in zip(values, restored, strict=True))
    assert "unregistered" not in caplog.text


def test_unregistered_constructor_is_not_imported(monkeypatch):
    original = importlib.import_module
    def guarded(name, *args, **kwargs):
        assert name != "interniq_untrusted_fixture", "Unregistered constructor imported"
        return original(name, *args, **kwargs)
    monkeypatch.setattr(importlib, "import_module", guarded)
    raw = ormsgpack.packb(ormsgpack.Ext(EXT_CONSTRUCTOR_KW_ARGS,
        ormsgpack.packb(("interniq_untrusted_fixture", "Unexpected", {"value": "inert"}))))
    assert checkpoint_serializer().loads_typed(("msgpack", raw)) == {"value": "inert"}


def test_pickle_input_is_disabled():
    with pytest.raises(NotImplementedError, match="Unknown serialization type"):
        checkpoint_serializer().loads_typed(("pickle", b"untrusted bytes"))
