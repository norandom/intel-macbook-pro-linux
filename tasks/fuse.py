"""FUSE for AppImages and for mounts other users may read (owner request 2026-12-08).

Run: .venv/bin/pyinfra @local tasks/fuse.py [--dry]

- libfuse2t64: an AppImage's runtime loads libfuse.so.2 to mount itself; Ubuntu 26.04 installs
  only FUSE 3. fusermount is already there (the fuse3 package links it to fusermount3).
- /etc/fuse.conf user_allow_other: without it fusermount refuses -o allow_other / allow_root to
  non-root users (sshfs, rclone, AppImage --appimage-mount, a container reading a user mount).
"""
from pyinfra.operations import files

from manage.packages import PackageRequest, install_packages
from manage.preflight import validate_local_context

PACKAGES = ("libfuse2t64", "fuse3")  # fuse3 owns /etc/fuse.conf and fusermount
# Matches the option line (commented or not), never the comment text that explains it.
ALLOW_OTHER = r"^#?\s*user_allow_other\s*$"

validate_local_context()
install_packages(PackageRequest(packages=PACKAGES, source="ubuntu"))
files.line(name="/etc/fuse.conf: user_allow_other", path="/etc/fuse.conf",
           line=ALLOW_OTHER, replace="user_allow_other", _sudo=True)
