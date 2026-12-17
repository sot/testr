# Licensed under a 3-clause BSD style license - see LICENSE.rst
"""
Pytest plugin that marks tests as skipped by node ID pattern.

``run_testr`` uses it to apply test-level exclusions from a test specification file or from
``--exclude`` patterns that contain ``::``. It is not auto-loaded; enable it with::

  pytest -p testr.pytest_plugin --testr-skip='pkg/tests/test_mod.py::test_func'
"""

from fnmatch import fnmatchcase

import pytest

SKIP_REASON = "excluded by testr test spec"


def node_and_parents(nodeid):
    """
    Return ``nodeid`` and the IDs of the nodes that contain it.

    E.g. ``a.py::Cls::test[1]`` gives ``a.py::Cls::test[1]``, ``a.py::Cls::test``,
    ``a.py::Cls`` and ``a.py``.
    """
    ids = [nodeid]
    if "[" in nodeid:
        nodeid = nodeid[: nodeid.index("[")]
        ids.append(nodeid)
    parts = nodeid.split("::")
    ids += ["::".join(parts[:i]) for i in range(len(parts) - 1, 0, -1)]
    return ids


def matches(nodeid, pattern):
    """
    Return True if ``nodeid`` is selected by ``pattern``.

    The pattern selects a test if it is equal to, or matches as a shell glob, the test node ID
    or the ID of any node containing it (class, function with parametrizations, module).
    """
    return any(
        node == pattern or fnmatchcase(node, pattern) for node in node_and_parents(nodeid)
    )


def pytest_addoption(parser):
    parser.addoption(
        "--testr-skip",
        action="append",
        default=[],
        metavar="PATTERN",
        help="Skip tests whose node ID matches PATTERN (can be repeated)",
    )


def pytest_collection_modifyitems(config, items):
    patterns = config.getoption("testr_skip")
    if not patterns:
        return

    skip_marker = pytest.mark.skip(reason=SKIP_REASON)
    for item in items:
        if any(matches(item.nodeid, pattern) for pattern in patterns):
            item.add_marker(skip_marker)
