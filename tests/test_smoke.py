import cellc_mcp


def test_package_has_version():
    assert isinstance(cellc_mcp.__version__, str)
    assert cellc_mcp.__version__
