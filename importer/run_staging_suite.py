"""Run each declared regression/integration test once in its defining class."""
from pathlib import Path
import unittest


def cases(suite):
    for entry in suite:
        if isinstance(entry, unittest.TestSuite):
            yield from cases(entry)
        else:
            yield entry


def main():
    from staging_env import seal
    seal()
    directory = Path(__file__).parent
    discovery = unittest.defaultTestLoader.discover(str(directory))
    selected = {}
    for test in cases(discovery):
        cls = type(test)
        name = test.id().rsplit(".", 1)[-1]
        if name in vars(cls) or isinstance(test, unittest.loader._FailedTest):
            selected.setdefault(test.id(), test)
    suite = unittest.TestSuite(selected.values())
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() and not result.skipped and not result.expectedFailures else 1


if __name__ == "__main__":
    raise SystemExit(main())
