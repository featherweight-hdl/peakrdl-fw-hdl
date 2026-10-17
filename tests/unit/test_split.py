"""Split registers: a read-only and a write-only register at one offset
(SystemRDL 10.1-h), emitted with fw-hdl's decode access (``fw_reg_access_e``)
so the block routes reads to the one and writes to the other."""

import pytest

from peakrdl_fw_hdl.diagnostics import Codes

import utils


@pytest.fixture(scope="module")
def built():
    return utils.build("split")


def _inst(pkg, name):
    return next(r for r in pkg.top.regs if r.name == name)


@pytest.mark.parametrize("name,access", [
    ("prer", None),            # RW: the default, not emitted
    ("txr", "FW_REG_WO"),      # write-only half of a pair
    ("rxr", "FW_REG_RO"),      # read-only half of a pair
    ("cr", "FW_REG_WO"),
    ("sr", "FW_REG_RO"),
    ("unlock", "FW_REG_WO"),   # write-only, alone: reads 0
    ("ident", None),           # read-only, alone: stays RW (writes reach hooks)
])
def test_access(built, name, access):
    pkg, _x = built
    assert _inst(pkg, name).access == access


def test_pairs_share_an_offset(built):
    pkg, _x = built
    assert _inst(pkg, "txr").offset == _inst(pkg, "rxr").offset == 0x4
    assert _inst(pkg, "cr").offset == _inst(pkg, "sr").offset == 0x8
    assert pkg.top.size == 0x14


def test_access_is_a_named_ctor_argument():
    sv = utils.export_to_string("split")
    assert ".access(FW_REG_WO)" in sv
    assert ".access(FW_REG_RO)" in sv
    assert "FW_REG_RW" not in sv


def test_singlepulse_is_a_pulse_mask(built):
    """singlepulse -> pulse_mask (the bit reaches write observers but is never
    stored); hwclr needs nothing beyond hw_wmask (hardware clears the bit)."""
    pkg, x = built
    d = _inst(pkg, "cr").regdef
    assert d.pulse_mask == 0x01                   # iack
    assert d.hw_wmask & 0xC0 == 0xC0              # sta, sto: hwclr -> hw-writable
    assert not x.diagnostics.counts.get(Codes.SIDE_EFFECT)
    assert ".pulse_mask(" in utils.export_to_string("split")


def test_write_only_register_is_not_reported_lossy(built):
    """A register with no readable field is modelled exactly (FW_REG_WO);
    FWH-WRITEONLY is for a write-only field in a register software reads."""
    _pkg, x = built
    assert not x.diagnostics.counts.get(Codes.WRITE_ONLY)
