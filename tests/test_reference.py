import pytest

from cellc_mcp import reference


def test_language_reference_mentions_core_constructs():
    text = reference.language_reference()
    for kw in ("resource", "action", "consume", "create", "transition"):
        assert kw in text


def test_list_and_get_example(tmp_path, monkeypatch):
    examples = tmp_path / "examples"
    examples.mkdir()
    (examples / "token.cell").write_text("module demo::token\nresource Token {}\n")
    monkeypatch.setenv("CELLSCRIPT_REPO", str(tmp_path))

    names = [e["name"] for e in reference.list_examples()]
    assert "token" in names
    assert "module demo::token" in reference.get_example("token")


def test_get_example_rejects_traversal(tmp_path, monkeypatch):
    (tmp_path / "examples").mkdir()
    monkeypatch.setenv("CELLSCRIPT_REPO", str(tmp_path))
    with pytest.raises(ValueError):
        reference.get_example("../../etc/passwd")
