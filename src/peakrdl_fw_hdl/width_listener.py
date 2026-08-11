"""Per-block data width (design §4.2).

``fw_reg_block #(W)`` carries a single width, so every block gets the maximum
``regwidth`` of its subtree and narrower registers are padded into it. This is
PeakRDL-uvm's ``PreExportListener`` / ``bus_width_db`` pattern, with ``regwidth``
in place of ``accesswidth`` -- fw-hdl models the register *word*, not the bus beat.

The same walk records registers whose ``accesswidth < regwidth``: those are
accessed in multiple bus words, which the word-atomic ``fw_reg_block`` cannot
represent.
"""

from typing import TYPE_CHECKING, Dict, List

from systemrdl import RDLListener, RDLWalker

if TYPE_CHECKING:
    from systemrdl.node import Node

#: Width used for a block that contains no registers at all.
DEFAULT_WIDTH = 32


class WidthListener(RDLListener):
    def __init__(self) -> None:
        #: node path -> max regwidth over the subtree
        self.width_db: Dict[str, int] = {}
        #: registers accessed in more than one bus word
        self.multiword: List["Node"] = []
        self._stack: List[int] = []

    # -- groups -----------------------------------------------------------
    def enter_Addrmap(self, node: "Node") -> None:
        self._stack.append(0)

    def exit_Addrmap(self, node: "Node") -> None:
        self._exit_group(node)

    def enter_Regfile(self, node: "Node") -> None:
        self._stack.append(0)

    def exit_Regfile(self, node: "Node") -> None:
        self._exit_group(node)

    def _exit_group(self, node: "Node") -> None:
        width = self._stack.pop() or DEFAULT_WIDTH
        self.width_db[node.get_path()] = width
        if self._stack:
            self._stack[-1] = max(width, self._stack[-1])

    # -- leaves -----------------------------------------------------------
    def enter_Reg(self, node: "Node") -> None:
        regwidth = node.get_property("regwidth")
        if node.get_property("accesswidth") < regwidth:
            self.multiword.append(node)
        if self._stack:
            self._stack[-1] = max(regwidth, self._stack[-1])

    def enter_Mem(self, node: "Node") -> None:
        if self._stack:
            self._stack[-1] = max(node.get_property("memwidth"), self._stack[-1])


def compute_widths(top: "Node") -> WidthListener:
    """Walk ``top`` and return the populated listener."""
    listener = WidthListener()
    RDLWalker().walk(top, listener)
    # RDLWalker enters the top node itself, so its own entry is present; a walk
    # rooted at a non-addrmap would leave the db empty, which build.py treats as
    # "use the default".
    return listener
