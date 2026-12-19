import pytest

from cellc_mcp import reference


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


def test_list_examples_recurses(tmp_path, monkeypatch):
    ex = tmp_path / "examples"
    (ex / "finance").mkdir(parents=True)
    (ex / "token.cell").write_text("module a::token;\n")
    (ex / "finance" / "vault.cell").write_text("module a::vault;\n")
    monkeypatch.setenv("CELLSCRIPT_REPO", str(tmp_path))
    assert [e["name"] for e in reference.list_examples()] == ["finance/vault", "token"]
    assert "module a::vault" in reference.get_example("finance/vault")


@pytest.mark.parametrize("bad", ["finance/../../etc/passwd", "/etc/passwd", "token.cell",
                                 "finance\\vault", "", "a//b", "./token"])
def test_get_example_rejects_bad_names(tmp_path, monkeypatch, bad):
    (tmp_path / "examples").mkdir()
    monkeypatch.setenv("CELLSCRIPT_REPO", str(tmp_path))
    with pytest.raises(ValueError):
        reference.get_example(bad)


def test_get_example_rejects_symlink_escape(tmp_path, monkeypatch):
    ex = tmp_path / "examples"
    ex.mkdir()
    outside = tmp_path / "secret.cell"
    outside.write_text("secret")
    (ex / "link.cell").symlink_to(outside)
    monkeypatch.setenv("CELLSCRIPT_REPO", str(tmp_path))
    with pytest.raises(ValueError):
        reference.get_example("link")
    assert "link" not in [e["name"] for e in reference.list_examples()]
