"""Run the real CLI and check the same output contract in every test."""

import json
import subprocess
import sys


def run_cli(case, project, *args, fail=False, env=None, flags=()):
    result = subprocess.run(
        [sys.executable, *flags, "-m", "filmcut", project, *args],
        check=False,
        capture_output=True,
        encoding="utf8",
        env=env,
    )
    if fail:
        case.assertNotEqual(result.returncode, 0)
        case.assertFalse(result.stdout)
        case.assertNotIn("Traceback", result.stderr)
        case.assertNotIn("usage:", result.stderr)
        case.assertTrue(result.stderr.strip())
        return result.stderr
    case.assertEqual(result.returncode, 0, result.stderr)
    case.assertFalse(result.stderr)
    case.assertEqual(len(result.stdout.splitlines()), 1)
    data = json.loads(result.stdout)
    case.assertIsInstance(data, dict)
    return data
