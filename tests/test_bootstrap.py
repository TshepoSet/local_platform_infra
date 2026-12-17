"""Validate first-run setup, reuse, dependency updates, and failed-install recovery."""
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('bootstrap', Path(__file__).resolve().parents[1] / 'tools/bootstrap.py')
bootstrap = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bootstrap)


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name) / 'checkout with spaces'
        self.root.mkdir()
        (self.root / 'pyproject.toml').write_text('[project]\nname="example"\n')
        (self.root / 'requirements.txt').write_text('typer\n')

    def fake_create(self, directory):
        (directory / 'bin').mkdir(parents=True)
        (directory / 'bin/python').touch()

    def test_fresh_environment_reused_and_dependencies_updated(self):
        with patch.object(bootstrap.venv.EnvBuilder, 'create', side_effect=self.fake_create) as create, \
                patch.object(bootstrap.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as run:
            python = bootstrap.ensure_environment(self.root)
            create.assert_called_once()
            self.assertEqual(run.call_count, 2)
            self.assertEqual(run.call_args.args[0], [str(python), '-m', 'pip', 'install', '-e', str(self.root)])
            bootstrap.ensure_environment(self.root)
            self.assertEqual(run.call_count, 3)  # Import check only, no pip/network.
            (self.root / 'requirements.txt').write_text('typer\nPyYAML\n')
            bootstrap.ensure_environment(self.root)
            self.assertEqual(run.call_count, 5)
            self.assertEqual(create.call_count, 1)

    def test_failed_install_is_retried_without_recording_success(self):
        with patch.object(bootstrap.venv.EnvBuilder, 'create', side_effect=self.fake_create), \
                patch.object(bootstrap.subprocess, 'run', side_effect=[
                    subprocess.CompletedProcess([], 1), subprocess.CalledProcessError(1, ['pip'])]):
            with self.assertRaises(subprocess.CalledProcessError):
                bootstrap.ensure_environment(self.root)
        self.assertFalse((self.root / '.venv/.lp-bootstrap').exists())
        with patch.object(bootstrap.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as run:
            bootstrap.ensure_environment(self.root)
            self.assertEqual(run.call_count, 2)

    def test_broken_dependencies_repaired_even_with_current_stamp(self):
        self.fake_create(self.root / '.venv')
        (self.root / '.venv/.lp-bootstrap').write_text(bootstrap.fingerprint(self.root))
        with patch.object(bootstrap.subprocess, 'run', side_effect=[
                subprocess.CompletedProcess([], 1), subprocess.CompletedProcess([], 0)]) as run:
            bootstrap.ensure_environment(self.root)
            self.assertIn('pip', run.call_args.args[0])

    def test_launcher_install_is_idempotent_and_preserves_existing_commands(self):
        (self.root / 'bin').mkdir()
        (self.root / 'bin/lp').touch()
        directory = self.root / 'user-bin'
        bootstrap.install_launcher(self.root, directory)
        bootstrap.install_launcher(self.root, directory)
        self.assertEqual((directory / 'lp').resolve(), self.root / 'bin/lp')
        (directory / 'lp').unlink()
        (directory / 'lp').write_text('existing command')
        with self.assertRaises(ValueError):
            bootstrap.install_launcher(self.root, directory)
        self.assertEqual((directory / 'lp').read_text(), 'existing command')
