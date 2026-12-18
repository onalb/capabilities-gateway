"""Remove-all clears the fit store, and the list operation is empty afterward."""

from __future__ import annotations

from pathlib import Path

from capabilities_gateway.permits import gateway_tool_schemas
from capabilities_gateway.vacancy_math.store import DirectoryFitStore
from capabilities_gateway.vacancy_math.tools import delete_fit, list_trained_properties, reset_store


def _record(name: str) -> dict:
    return {"property": name, "as_of": "2024-01-01", "groups": []}


def _use_dir(monkeypatch, root: Path) -> None:
    monkeypatch.setenv("VACANCY_FIT_DIR", str(root))
    monkeypatch.delenv("AZURE_STORAGE_ACCOUNT", raising=False)
    reset_store()


def test_remove_all_then_list_is_empty(tmp_path, monkeypatch):
    _use_dir(monkeypatch, tmp_path)
    DirectoryFitStore(tmp_path).save(_record("Chambers Hill Elementary School"))
    DirectoryFitStore(tmp_path).save(_record("La Cordoba"))
    try:
        held = delete_fit(all_properties=True, confirm=False)
        assert held["deleted"] is False
        assert list_trained_properties()["properties"] == [
            "Chambers Hill Elementary School",
            "La Cordoba",
        ]
        wiped = delete_fit(all_properties=True, confirm=True)
        assert wiped["deleted"] is True
        assert wiped["count"] == 2
        listed = list_trained_properties()
        assert listed["properties"] == []
        assert listed["text"] == "No properties are trained yet."
        assert "Chambers Hill" not in listed["text"]
        assert "La Cordoba" not in listed["text"]
        assert list(tmp_path.glob("*.json")) == []
        schema = next(item for item in gateway_tool_schemas() if item["name"] == "delete_fit")
        assert "all_properties" in schema["inputSchema"]["properties"]
    finally:
        reset_store()
