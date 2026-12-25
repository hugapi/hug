import runpy

import pytest

import hug.json_module


@pytest.mark.parametrize("value", ["0", "false", "NO", "off", ""])
def test_disable_ujson(monkeypatch, value):
    monkeypatch.setenv("HUG_USE_UJSON", value)
    module = runpy.run_path(hug.json_module.__file__)
    assert module["json"].__name__ == "json"
    assert not module["HUG_USE_UJSON"]
