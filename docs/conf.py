# Configuration file for the Sphinx documentation builder.
# https://www.sphinx-doc.org/en/master/usage/configuration.html

import datetime
import os
import sys

sys.path.insert(0, os.path.abspath("../src"))

from peakrdl_fw_hdl.__about__ import __version__  # noqa: E402

# -- Project information -----------------------------------------------------
project = "PeakRDL-fw-hdl"
copyright = "%d, Matthew Ballance" % datetime.datetime.now().year
author = "Matthew Ballance"
release = __version__
version = __version__
html_title = project

# -- General configuration ---------------------------------------------------
extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
    "sphinx.ext.intersphinx",
]

templates_path = ["_templates"]
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store", "design.md", "plan.md"]

intersphinx_mapping = {
    "systemrdl": ("https://systemrdl-compiler.readthedocs.io/en/latest/", None),
    "peakrdl": ("https://peakrdl.readthedocs.io/en/latest/", None),
}

nitpicky = True
# Targets that live in an inventory we do not (or cannot) resolve.
nitpick_ignore = [
    ("py:class", "systemrdl.Node"),
    ("py:class", "systemrdl.node.Node"),
]

# -- Options for HTML output -------------------------------------------------
html_theme = "sphinx_book_theme"
html_theme_options = {
    "use_download_button": False,
}
html_static_path = []

# -- autodoc -----------------------------------------------------------------
autodoc_member_order = "bysource"
autodoc_typehints = "description"
