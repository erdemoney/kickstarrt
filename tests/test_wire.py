import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from scripts.wire import Change, WireError, apply_changes


class WireTests(unittest.TestCase):
    def test_empty_confirmation_defaults_to_skip(self):
        change = Change("first", "first change", [], lambda: None)
        output = io.StringIO()

        with patch("builtins.input", return_value=""):
            with redirect_stdout(output):
                result = apply_changes([change], yes=False)

        self.assertEqual(result, 0)
        self.assertIn("skipped 1", output.getvalue())

    def test_invalid_confirmation_reprompts(self):
        applied = []
        change = Change("first", "first change", [], lambda: applied.append(True))
        output = io.StringIO()

        with patch("builtins.input", side_effect=["maybe", "y"]):
            with redirect_stdout(output):
                result = apply_changes([change], yes=False)

        self.assertEqual(result, 0)
        self.assertEqual(applied, [True])
        self.assertIn("Please answer y, n, or q.", output.getvalue())

    def test_skip_continues_to_later_checkpoints(self):
        applied = []
        changes = [
            Change("first", "first change", [], lambda: applied.append("first")),
            Change("second", "second change", [], lambda: applied.append("second")),
        ]
        output = io.StringIO()

        with patch("builtins.input", side_effect=["n", "y"]):
            with redirect_stdout(output):
                result = apply_changes(changes, yes=False)

        self.assertEqual(result, 0)
        self.assertEqual(applied, ["second"])
        self.assertIn("Skipped; continuing", output.getvalue())
        self.assertIn("Completed 1/2 checkpoint(s); skipped 1.", output.getvalue())

    def test_quit_stops_before_later_checkpoints(self):
        applied = []
        changes = [
            Change("first", "first change", [], lambda: applied.append("first")),
            Change("second", "second change", [], lambda: applied.append("second")),
        ]
        output = io.StringIO()

        with patch("builtins.input", side_effect=["q"]):
            with redirect_stdout(output):
                result = apply_changes(changes, yes=False)

        self.assertEqual(result, 0)
        self.assertEqual(applied, [])
        self.assertIn("2 checkpoint(s) left unapplied", output.getvalue())

    def test_failure_stops_after_prior_skips(self):
        def fail():
            raise WireError("test failure")

        changes = [
            Change("first", "first change", [], lambda: None),
            Change("second", "second change", [], fail),
            Change("third", "third change", [], lambda: self.fail("continued")),
        ]
        errors = io.StringIO()
        output = io.StringIO()

        with patch("builtins.input", side_effect=["n", "y"]):
            with redirect_stderr(errors):
                with redirect_stdout(output):
                    result = apply_changes(changes, yes=False)

        self.assertEqual(result, 1)
        self.assertIn("Applied 0 and skipped 1", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
