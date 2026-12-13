"""Exercise pyinfra's password flags against the installed sudo-rs diagnostic."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class SudoPromptTests(unittest.TestCase):
    def run_fixture(self, flag=None, patched=False, *, launcher_args=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sudo = root / 'sudo'
            sudo.write_text('''#!/usr/bin/python3
import os, subprocess, sys
args = sys.argv[1:]
if '-A' not in args:
    print('sudo: interactive authentication is required', file=sys.stderr)
    sys.exit(1)
password = subprocess.check_output([os.environ['SUDO_ASKPASS']], text=True).strip()
if password != 'fixture-private-password':
    sys.exit(1)
while args and args[0] in ('-H', '-A', '-k', '-n'):
    args.pop(0)
sys.exit(subprocess.call(args))
''')
            sudo.chmod(0o755)
            deploy = root / 'deploy.py'
            deploy.write_text(("import manage.preflight\n" if patched else "")
                              + "from pyinfra.operations import server\n"
                              "server.shell(commands='printf fixture-operation-ran', _sudo=True)\n")
            runner = root / '.venv/bin/pyinfra'
            runner.parent.mkdir(parents=True)
            runner.write_text(f'#!{sys.executable}\n' + '''import sys
from unittest.mock import patch
from pyinfra_cli.cli import cli
def prompt(message):
    print('fixture-prompt', file=sys.stderr)
    return 'fixture-private-password'
with patch('pyinfra_cli.cli.getpass', prompt), patch('pyinfra.connectors.util.getpass', prompt):
    cli.main(args=sys.argv[1:])
''')
            runner.chmod(0o755)
            environment = dict(os.environ, PATH=str(root) + os.pathsep + os.environ['PATH'],
                               PYTHONPATH=str(Path(__file__).resolve().parents[1]))
            command = [runner, '@local', deploy, flag, '-y']
            if launcher_args is not None:
                shutil.copy(Path(__file__).resolve().parents[1] / 'deploy.sh', root)
                for name in ('one', 'two'):
                    (root / f'{name}.py').write_text(deploy.read_text().replace('fixture-operation-ran', name + '-ran'))
                environment['PYINFRA_YES'] = '1' if '--dry' in launcher_args else '0'
                command = [root / 'deploy.sh', *launcher_args]
            return subprocess.run(command, env=environment, stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, timeout=30)

    def test_launcher_prompts_once_and_never_waits_for_enter(self):
        for args in ([], ['one.py', 'two.py']):
            with self.subTest(args=args):
                result = self.run_fixture(launcher_args=args)
                output = result.stdout + result.stderr
                self.assertEqual(result.returncode, 0, output)
                self.assertEqual(output.count('fixture-prompt'), 1)
                self.assertNotIn('Press enter', output)
                self.assertNotIn('fixture-private-password', output)
                if args:
                    self.assertIn('one-ran', output)
                    self.assertIn('two-ran', output)
                    self.assertNotIn('fixture-operation-ran', output)
                else:
                    self.assertIn('fixture-operation-ran', output)

    def test_launcher_dry_run_shows_changes_without_startup_prompt(self):
        result = self.run_fixture(launcher_args=['--dry'])
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output)
        self.assertIn('Detected changes', output)
        self.assertNotIn('fixture-prompt', output)

    def test_documented_flag_prompts_before_sudo_rs_retry_is_needed(self):
        result = self.run_fixture('--same-sudo-password')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('fixture-operation-ran', result.stdout + result.stderr)
        self.assertNotIn('fixture-private-password', result.stdout + result.stderr)

    def test_automatic_retry_misses_current_sudo_rs_prefix(self):
        result = self.run_fixture('--use-sudo-password')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('sudo: interactive authentication is required', result.stdout + result.stderr)

    def test_project_patch_lets_use_sudo_password_retry(self):
        result = self.run_fixture('--use-sudo-password', patched=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('fixture-operation-ran', result.stdout + result.stderr)
        self.assertNotIn('fixture-private-password', result.stdout + result.stderr)
