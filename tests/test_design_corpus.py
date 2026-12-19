import os
import shutil

import pytest

from cellc_mcp import design
from cellc_mcp import server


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


def test_server_exposes_design_notes():
    assert server.cellc_design_notes() == design.design_notes()


_HAS_CELLC = bool(os.environ.get("CELLC_BIN") or shutil.which("cellc"))


@pytest.mark.needs_cellc
@pytest.mark.skipif(not _HAS_CELLC, reason="cellc not installed")
def test_every_snippet_matches_its_declaration():
    for p in design.DESIGN_PATTERNS:
        if p.good_snippet:
            r = server.cellc_check_source(source=p.good_snippet)
            assert r.get("ok"), (p.id, "good_snippet must compile", r.get("diagnostics"))
        if p.bad_snippet:
            r = server.cellc_check_source(source=p.bad_snippet)
            assert not r.get("ok"), (p.id, "bad_snippet must fail")
            msg = (r.get("diagnostics") or [{}])[0].get("message", "")
            assert p.bad_expect in msg, (p.id, "expected", p.bad_expect, "got", msg)


def test_time_note_does_not_offer_header_deps_as_deadline_enforcement():
    # A transaction builder picks its header deps and any past header is
    # accepted, so a header dep proves only "at least this late". It can gate
    # unlock-after checks; it cannot enforce a deadline (an old header passes).
    p = next(p for p in design.DESIGN_PATTERNS if p.id == "time-as-field")
    assert "since" in p.do
    assert "now >=" in p.good_snippet
    assert "now <" not in p.good_snippet
