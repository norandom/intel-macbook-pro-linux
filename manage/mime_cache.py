#!/usr/bin/python3 -I
"""Transaction-local update-mime-database for desktop vendor packages.

Craft calls the updater from both postrm and postinst, even on upgrades.
Each call replaces ~1,000 files watched by KDE. Let dpkg coalesce those
requests and avoid rewriting the live database when its contents match.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

VENDORS = frozenset({
    "bitwarden", "positron", "cadcraft", "deckcraft", "designcraft", "gridcraft",
    "lightcraft", "pdfcraft", "photocraft", "wordcraft",
})
RUNTIME = Path("/run")
MIME = Path("/usr/share/mime")
UPDATER = "/usr/bin/update-mime-database"


def trigger_available():
    try:
        triggers = Path("/var/lib/dpkg/triggers/File").read_text().splitlines()
    except OSError:
        return False
    return ("/usr/share/mime/packages shared-mime-info/noawait" in triggers
            and os.access(UPDATER, os.X_OK))


def current():
    # Build on tmpfs with the real XML inputs. A difference, missing file or
    # failed comparison always falls back to the distribution's normal update.
    with tempfile.TemporaryDirectory(dir=RUNTIME) as tmp:
        (Path(tmp) / "packages").symlink_to(MIME / "packages")
        result = subprocess.run([UPDATER, tmp], env=dict(os.environ, XDG_DATA_DIRS=str(RUNTIME)))
        return result.returncode == 0 and subprocess.run(
            ["/usr/bin/diff", "-qr", str(MIME), tmp], stdout=subprocess.DEVNULL
        ).returncode == 0


def main(args):
    package = os.environ.get("DPKG_MAINTSCRIPT_PACKAGE")
    if args == [str(MIME)]:
        try:
            if package in VENDORS:
                if subprocess.run(["/usr/bin/dpkg-trigger", "--no-await", str(MIME / "packages")]).returncode == 0:
                    return
            elif package == "shared-mime-info" and current():
                return
        except OSError as error:
            print(f"MIME cache comparison unavailable ({error}), using system updater", file=sys.stderr)
    os.execv(UPDATER, [UPDATER, *args])


if __name__ == "__main__":
    main(sys.argv[1:])
