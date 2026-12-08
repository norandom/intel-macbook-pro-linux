"""tasks/fuse.py: FUSE 2 library for AppImages, user_allow_other in /etc/fuse.conf."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASK = (ROOT / "tasks/fuse.py").read_text()
# Ubuntu 26.04 fuse3 3.18.2-1 conffile, the lines that mention the option
STOCK = """# user_allow_other - Using the allow_other mount option works fine as root, but
# in order to have it work as a regular user, you need to set user_allow_other
# in /etc/fuse.conf as well. This option allows non-root users to use the

#user_allow_other

#mount_max = 1000
"""


class FuseTests(unittest.TestCase):
    def test_appimage_library_goes_through_the_guard(self):
        self.assertIn('"libfuse2t64"', TASK)
        self.assertIn("install_packages(PackageRequest(packages=PACKAGES", TASK)

    def test_allow_other_edits_only_the_option_line(self):
        pattern = re.search(r'ALLOW_OTHER = r"([^"]+)"', TASK).group(1)
        self.assertIn('line=ALLOW_OTHER, replace="user_allow_other", _sudo=True', TASK)
        for text in (STOCK, STOCK.replace("#user_allow_other", "user_allow_other")):  # fresh, deployed
            hits = [l for l in text.splitlines() if re.search(pattern, l)]
            self.assertEqual([h.lstrip("#") for h in hits], ["user_allow_other"])

    def test_wired_into_the_deploy_before_mounts(self):
        deploy = (ROOT / "deploy.py").read_text()
        self.assertLess(deploy.index('"fuse",'), deploy.index('"mounts",'))


if __name__ == "__main__":
    unittest.main()
