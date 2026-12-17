# Licensed under a 3-clause BSD style license - see LICENSE.rst
"""Tests for selecting and excluding tests in run_testr."""

import argparse
import json
import textwrap

import pytest

from testr import packages
from testr.pytest_plugin import SKIP_REASON, matches

NODE_ID = "pkg/tests/test_mod.py::test_func"


def make_opt():
    return argparse.Namespace(includes=[], excludes=[], skip_tests=[])


@pytest.mark.parametrize(
    "nodeid, pattern, expected",
    [
        (NODE_ID, NODE_ID, True),
        (NODE_ID + "[1-2]", NODE_ID, True),
        ("pkg/tests/test_mod.py::TestClass::test_method", "pkg/tests/test_mod.py::TestClass", True),
        (NODE_ID, "pkg/tests/test_mod.py::*", True),
        (NODE_ID, "pkg/tests/test_mod.py::test_f*", True),
        ("pkg/tests/test_mod.py::TestClass::test_method", "*::TestClass", True),
        (NODE_ID + "[a[b]", NODE_ID + "[a[b]", True),
        (NODE_ID + "_extra", NODE_ID, False),
        ("pkg/tests/test_other.py::test_func", NODE_ID, False),
    ],
)
def test_matches(nodeid, pattern, expected):
    assert matches(nodeid, pattern) is expected


def test_add_exclude_routes_by_pattern_type():
    opt = make_opt()
    packages.add_exclude(opt, " *_long* ")
    packages.add_exclude(opt, NODE_ID)
    assert opt.excludes == ["*_long*"]
    assert opt.skip_tests == [NODE_ID]


def test_read_test_spec(tmp_path):
    spec = tmp_path / "spec"
    spec.write_text(
        textwrap.dedent(
            f"""\
            # Includes
            acisfp_check
            dpa_check   # trailing comment

            # Excludes
            -*_long*
            - kadi*head*
            -{NODE_ID}  # reason for skipping
            """
        )
    )
    includes, excludes = packages.read_test_spec(spec)
    assert includes == ["acisfp_check", "dpa_check"]
    assert excludes == ["*_long*", "kadi*head*", NODE_ID]


def test_read_test_spec_rejects_pytest_include(tmp_path):
    spec = tmp_path / "spec"
    spec.write_text(NODE_ID + "\n")
    with pytest.raises(ValueError, match="can only be excluded"):
        packages.read_test_spec(spec)


def test_include_test_file(monkeypatch):
    opt = make_opt()
    opt.includes = ["*"]
    opt.excludes = ["*_long*", "other_pkg/"]
    monkeypatch.setattr(packages, "opt", opt)
    assert packages.include_test_file("pkg", "test_unit.py")
    assert not packages.include_test_file("pkg", "test_regress_long.sh")
    assert not packages.include_test_file("other_pkg", "test_unit.py")


class OutcomeRecorder:
    """Pytest plugin that records the outcome of each test by node ID."""

    def __init__(self):
        self.outcomes = {}

    def pytest_runtest_logreport(self, report):
        if report.when == "call" or report.skipped:
            self.outcomes[report.nodeid] = report.outcome
            if report.skipped:
                self.outcomes[report.nodeid] += ": " + report.longrepr[2]


def test_plugin_skips_matching_tests(tmp_path):
    (tmp_path / "test_sample.py").write_text(
        textwrap.dedent(
            """\
            import pytest

            def test_keep():
                pass

            def test_drop():
                assert False

            @pytest.mark.parametrize("x", [1, 2])
            def test_param(x):
                assert False

            class TestClass:
                def test_method(self):
                    assert False
            """
        )
    )
    recorder = OutcomeRecorder()
    skips = ["test_sample.py::test_drop", "test_sample.py::test_param", "*::TestClass"]
    rc = pytest.main(
        [str(tmp_path), "--rootdir", str(tmp_path), "-q", "-p", "no:cacheprovider"]
        + ["-W", "ignore::pytest.PytestAssertRewriteWarning"]
        + ["-p", "testr.pytest_plugin"]
        + [f"--testr-skip={skip}" for skip in skips],
        plugins=[recorder],
    )
    skipped = f"skipped: Skipped: {SKIP_REASON}"
    assert recorder.outcomes == {
        "test_sample.py::test_keep": "passed",
        "test_sample.py::test_drop": skipped,
        "test_sample.py::test_param[1]": skipped,
        "test_sample.py::test_param[2]": skipped,
        "test_sample.py::TestClass::test_method": skipped,
    }
    assert rc == 0


JUNIT_XML = """\
<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest" tests="2">
<testcase classname="pkg.tests.test_mod" name="test_keep" file="pkg/tests/test_mod.py"/>
<testcase classname="pkg.tests.test_mod" name="test_func">
<skipped message="{reason}">skipped</skipped></testcase>
</testsuite></testsuites>
""".format(reason=SKIP_REASON)


def test_write_log_includes_pytest_cases(tmp_path, monkeypatch):
    """Cases from the runner's <script>.xml JUnit report end up in all_tests.json."""
    out_dir = tmp_path / "pkg"
    out_dir.mkdir()
    (out_dir / "test_unit.py").write_text("")
    (out_dir / "test_unit.log").write_text("")
    (out_dir / "test_unit.py.xml").write_text(JUNIT_XML)

    opt = make_opt()
    opt.log_dir = tmp_path
    opt.test_spec = None
    monkeypatch.setattr(packages, "opt", opt)

    test = {
        "file": "test_unit.py",
        "status": "pass",
        "out_dir": out_dir,
        "regress_dir": tmp_path / "regress",
        "package": "pkg",
        "package_version": "1.0",
        "t_start": "2026-12-17T00:00:00",
        "t_stop": "2026-12-17T00:00:01",
    }
    packages.write_log({"pkg": [test]})

    all_tests = json.loads((tmp_path / "all_tests.json").read_text())
    (suite,) = all_tests["test_suites"]
    statuses = {tc["name"]: tc["status"] for tc in suite["test_cases"]}
    assert statuses == {"test_keep": "pass", "test_func": "skipped"}
