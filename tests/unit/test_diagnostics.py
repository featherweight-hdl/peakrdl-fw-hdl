"""T-16 -- the unsupported-construct table: every row produces a located,
coded message and an in-source annotation (design §5, plan I-17..I-21)."""

import pytest

from peakrdl_fw_hdl.diagnostics import Codes, Diagnostics

import utils

#: exactly what `unsupported.rdl` must produce -- code -> count
UNSUPPORTED_CODES = {
    Codes.INTR: 1,
    Codes.SIDE_EFFECT: 2,      # swacc, swmod (singlepulse is pulse_mask)
    Codes.ALIAS: 1,
    Codes.EXTERNAL: 1,
    Codes.MEM: 1,
    Codes.ENDIAN: 1,           # a note, not a warning
    Codes.IGNORED: 1,          # a note, and only the first one
}


def test_unsupported_corpus_produces_exactly_the_expected_codes():
    _pkg, x = utils.build("unsupported")
    assert x.diagnostics.counts == UNSUPPORTED_CODES


def test_every_warning_carries_a_source_reference():
    """Messages go through the compiler's handler, so they carry file/line the
    same way a compile error does."""
    root = utils.compile_rdl("unsupported")
    seen = []

    class _Handler:
        def warning(self, text, src_ref=None):
            seen.append((text, src_ref))

        def error(self, text, src_ref=None):
            seen.append((text, src_ref))

        def info(self, text):
            pass

    from peakrdl_fw_hdl.build import Builder
    diag = Diagnostics(msg_handler=_Handler())
    Builder(root.top, "p", diag).build()

    assert seen
    for text, src_ref in seen:
        assert text.startswith("FWH-")
        assert src_ref is not None, text


def test_bridge_is_reported_on_the_root_addrmap():
    _pkg, x = utils.build("bridge")
    assert x.diagnostics.counts.get(Codes.BRIDGE) == 1


def test_memories_are_named_with_their_range():
    _pkg, x = utils.build("unsupported")
    text = [t for c, t in x.diagnostics.records if c == Codes.MEM][0]
    assert "buffer" in text
    assert "0x1000" in text          # its address
    assert "0x100" in text           # 64 entries x 4 bytes


def test_annotations_appear_in_the_source_and_vanish_without_comments():
    sv = utils.export_to_string("unsupported")
    for code in (Codes.INTR, Codes.SIDE_EFFECT, Codes.ALIAS, Codes.EXTERNAL):
        assert "// UNSUPPORTED: %s" % code in sv
    bare = utils.export_to_string("unsupported", emit_comments=False)
    assert "UNSUPPORTED" not in bare


def test_strict_promotes_warnings_and_leaves_notes_alone():
    _pkg, warn = utils.build("unsupported")
    _pkg, strict = utils.build("unsupported", strict=True)
    # same constructs, same codes -- only the policy differs
    assert strict.diagnostics.counts == warn.diagnostics.counts
    assert strict.diagnostics.n_errors == warn.diagnostics.n_warnings
    assert strict.diagnostics.n_warnings == 0
    # a note is informational, never escalated (here: FWH-ENDIAN, FWH-IGNORED)
    assert strict.diagnostics.n_notes == warn.diagnostics.n_notes == 2


def test_summary_reads_back_the_codes():
    _pkg, x = utils.build("unsupported")
    s = x.diagnostics.summary()
    assert "error(s)" in s and "warning(s)" in s and "note(s)" in s
    assert "FWH-MEM x1" in s


def test_clean_map_has_no_diagnostics():
    _pkg, x = utils.build("hier")
    assert x.diagnostics.records == []
    assert x.diagnostics.summary() == "PeakRDL-fw-hdl: no diagnostics"


@pytest.mark.parametrize("code", sorted(
    v for k, v in vars(Codes).items() if not k.startswith("_")))
def test_every_code_is_greppable(code):
    """Codes are the user's handle on a diagnostic, so they are short, prefixed,
    and stable."""
    assert code.startswith("FWH-")
    assert code.isupper() or "-" in code
    assert len(code) <= 20
