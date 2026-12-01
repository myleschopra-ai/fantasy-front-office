import builtins
import importlib.util
import os
import unittest
from pathlib import Path
from unittest import mock

TARGET = Path(__file__).resolve().parent / "test_build_weekly_projections.py"
REASON = "pyarrow is not installed (pip install -r requirements-data.txt)"


def load_target(ci: str | None, pyarrow_available: bool, import_error: ImportError | None = None):
    """Import the guarded test module fresh.

    pyarrow_available=False makes `import pyarrow` raise ModuleNotFoundError (name "pyarrow");
    import_error makes it raise that exact error instead, as a broken install would.
    """
    spec = importlib.util.spec_from_file_location("weekly_projections_guard_probe", TARGET)
    module = importlib.util.module_from_spec(spec)
    # A None entry in sys.modules makes `import pyarrow` raise ModuleNotFoundError.
    blocked = {} if pyarrow_available else {"pyarrow": None, "pyarrow.parquet": None}
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if import_error is not None and name.split(".")[0] == "pyarrow":
            raise import_error
        return real_import(name, *args, **kwargs)

    with mock.patch.dict("sys.modules", blocked), mock.patch.dict(os.environ), \
            mock.patch("builtins.__import__", fake_import):
        os.environ.pop("CI", None)
        if ci is not None:
            os.environ["CI"] = ci
        spec.loader.exec_module(module)
    return module


class PyarrowGuardTest(unittest.TestCase):
    def test_missing_pyarrow_skips_the_module_when_ci_is_unset(self):
        with self.assertRaises(unittest.SkipTest) as caught:
            load_target(None, pyarrow_available=False)
        self.assertEqual(str(caught.exception), REASON)

    def test_missing_pyarrow_fails_the_module_when_ci_is_set(self):
        with self.assertRaises(ImportError):
            load_target("true", pyarrow_available=False)

    def test_missing_pyarrow_fails_the_module_when_ci_is_set_but_empty(self):
        with self.assertRaises(ModuleNotFoundError):
            load_target("", pyarrow_available=False)

    def test_a_broken_pyarrow_install_surfaces_locally(self):
        failures = [
            ImportError("libarrow.so: cannot open shared object file"),
            ModuleNotFoundError("No module named 'numpy'", name="numpy"),
        ]
        for failure in failures:
            with self.subTest(failure=repr(failure)):
                with self.assertRaises(ImportError) as caught:
                    load_target(None, pyarrow_available=True, import_error=failure)
                self.assertIs(caught.exception, failure)

    def test_installed_pyarrow_loads_the_module_and_its_six_tests(self):
        try:
            import pyarrow  # noqa: F401
        except ModuleNotFoundError as error:
            # Same rule as the module under test: skip only when CI is unset
            # and pyarrow itself is the missing module.
            if "CI" in os.environ or getattr(error, "name", None) != "pyarrow":
                raise
            self.skipTest("pyarrow is not installed")
        module = load_target(None, pyarrow_available=True)
        suite = unittest.defaultTestLoader.loadTestsFromModule(module)
        self.assertEqual(suite.countTestCases(), 6)


if __name__ == "__main__":
    unittest.main()
