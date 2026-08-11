"""The documentation is part of the deliverable, so the parts of it that can go
stale are checked here (plan D-6, the T-16 extension).

A limitations page that has drifted from the codes the tool actually emits is
worse than no page at all: it is a promise the tool no longer keeps.
"""

import os

import pytest

from peakrdl_fw_hdl.diagnostics import Codes

DOCS = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "docs")

ALL_CODES = sorted(v for k, v in vars(Codes).items() if not k.startswith("_"))


def _read(name):
    with open(os.path.join(DOCS, name)) as f:
        return f.read()


@pytest.mark.parametrize("code", ALL_CODES)
def test_every_message_code_is_documented(code):
    assert code in _read("limitations.rst"), (
        "%s is emitted by the exporter but is not in docs/limitations.rst" % code)


def test_every_cli_flag_is_documented():
    from peakrdl_fw_hdl.__peakrdl__ import Exporter

    class _Group:
        def __init__(self):
            self.flags = []

        def add_argument(self, *args, **kwargs):
            self.flags.extend(a for a in args if a.startswith("--"))

    group = _Group()
    Exporter().add_exporter_arguments(group)

    usage = _read("usage.rst")
    for flag in group.flags:
        assert flag in usage, "%s is not documented in docs/usage.rst" % flag


def test_every_shipped_template_is_documented():
    import peakrdl_fw_hdl

    tdir = os.path.join(os.path.dirname(peakrdl_fw_hdl.__file__), "templates")
    templates = _read("templates.rst")
    for name in sorted(os.listdir(tdir)):
        assert "``%s``" % name in templates, (
            "template %s is not documented in docs/templates.rst" % name)


def test_index_lists_every_page():
    index = _read("index.rst")
    for name in sorted(os.listdir(DOCS)):
        if not name.endswith(".rst") or name == "index.rst":
            continue
        assert name[:-4] in index, "docs/%s is not in the index toctree" % name
