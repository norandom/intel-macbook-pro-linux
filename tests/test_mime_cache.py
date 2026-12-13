"""Desktop cache updates stay within the guarded vendor transaction."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from manage import mime_cache as mime, packages


class MimeCacheTests(unittest.TestCase):
    def test_only_selected_vendors_defer_the_system_database(self):
        for package, args, deferred in (
            ("pdfcraft", ["/usr/share/mime"], True),
            ("positron", ["/usr/share/mime"], True),
            ("bitwarden", ["/usr/share/mime"], True),
            ("other", ["/usr/share/mime"], False),
            ("pdfcraft", ["/some/other/mime"], False),
        ):
            with self.subTest(package=package, args=args), patch.dict(os.environ, DPKG_MAINTSCRIPT_PACKAGE=package), \
                    patch.object(mime.subprocess, "run") as run, patch.object(mime.os, "execv") as execv:
                run.return_value.returncode = 0
                mime.main(args)
                if deferred:
                    run.assert_called_once_with(["/usr/bin/dpkg-trigger", "--no-await", "/usr/share/mime/packages"])
                    execv.assert_not_called()
                else:
                    run.assert_not_called()
                    execv.assert_called_once_with(mime.UPDATER, [mime.UPDATER, *args])

    def test_failed_trigger_uses_normal_updater(self):
        with patch.dict(os.environ, DPKG_MAINTSCRIPT_PACKAGE="pdfcraft"), \
                patch.object(mime.subprocess, "run") as run, patch.object(mime.os, "execv") as execv:
            run.return_value.returncode = 1
            mime.main([str(mime.MIME)])
            execv.assert_called_once_with(mime.UPDATER, [mime.UPDATER, str(mime.MIME)])

    def test_trigger_only_skips_identical_output(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            live = root / "mime"
            (live / "packages").mkdir(parents=True)
            (live / "packages/example.xml").write_text("new")
            generator = root / "updater"
            generator.write_text('#!/bin/sh\ncp "$1/packages/example.xml" "$1/mime.cache"\n')
            generator.chmod(0o700)
            with patch.dict(os.environ, DPKG_MAINTSCRIPT_PACKAGE="shared-mime-info"), \
                    patch.object(mime, "MIME", live), patch.object(mime, "UPDATER", str(generator)), \
                    patch.object(mime, "RUNTIME", root), patch.object(mime.os, "execv") as execv:
                for contents in ("old", "new"):
                    (live / "mime.cache").write_text(contents)
                    mime.main([str(live)])
                    self.assertEqual(execv.called, contents == "old")
                    self.assertEqual((live / "mime.cache").read_text(), contents)
                    execv.reset_mock()

    def test_path_override_only_exists_during_vendor_install(self):
        argv = ("/usr/bin/apt-get", "--no-remove", "install", "/var/cache/t2-mac-kde/debs/pdfcraft_1.deb")
        plan = packages.PackagePlan((("pdfcraft", "1"),))
        with tempfile.TemporaryDirectory() as tmp, patch.object(packages, "LOCAL_DEBS", Path(tmp)), \
                patch.object(mime, "trigger_available", return_value=True), patch.object(packages.subprocess, "run") as run:
            def check(command, **kwargs):
                path = command[3].removeprefix("DPkg::Path=").split(":")[0]
                self.assertEqual(Path(path).parent, Path(tmp))
                self.assertTrue(os.access(Path(path) / "update-mime-database", os.X_OK))
                self.assertEqual(command[4:], argv[1:])
                self.assertEqual(kwargs, {"env": packages._ENV, "check": True})
                raise RuntimeError("interrupted")

            run.side_effect = check
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                packages._install_checked(argv, plan)
            self.assertEqual(list(Path(tmp).iterdir()), [])
