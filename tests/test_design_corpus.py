from cellc_mcp import design


def test_pattern_set_well_formed():
    ps = design.DESIGN_PATTERNS
    assert len(ps) >= 12
    ids = [p.id for p in ps]
    assert len(ids) == len(set(ids))  # unique ids
    for p in ps:
        assert p.principle and p.do            # every rule has a principle + a do
        if p.bad_snippet:
            assert p.bad_expect                # an anti-pattern must pin a diagnostic


def test_design_notes_renders_core_rules():
    text = design.design_notes()
    assert text.strip()
    assert len(text) < 1844                    # stays compact for the system prompt
    low = text.lower()
    # the rules that fix the observed mistakes must be present
    assert "lock_args" in low
    assert "const" in low and "address" in low
    assert "conserve" in low or "sum(outputs)" in low


def test_design_notes_excludes_snippets():
    # snippets are for validation only; the injected text must not inline them
    text = design.design_notes()
    for p in design.DESIGN_PATTERNS:
        if p.good_snippet:
            assert p.good_snippet not in text
