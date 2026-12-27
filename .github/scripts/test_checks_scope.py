import unittest

from checks_scope import scope


class Scope(unittest.TestCase):
    def test_console_and_docs_keep_only_the_main_image_and_console(self):
        self.assertFalse(any(scope([b"console/src/app.ts", b"docs/a.md"]).values()))

    def test_engine_and_cli(self):
        self.assertEqual(scope([b"engine/a.py"]), dict(pytest=True, browser=False, workbench=False))
        self.assertTrue(scope([b"engine/factory/cli.py", b"console/a"])["workbench"])

    def test_full_for_build_inputs_unknown_or_empty(self):
        for path in (b"deploy/browser/capture.py", b".dockerignore", b".github/a", b"new"):
            self.assertTrue(all(scope([path, b"docs/a"]).values()))
        self.assertTrue(all(scope([]).values()))
