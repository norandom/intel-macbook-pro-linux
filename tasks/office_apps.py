"""Office and creative apps: LibreOffice Writer + Calc (Ubuntu archive, Tabbed UI admin
layer), the ArtCraft suite (storytold/*) and OpenIDEA (l0ng-ai/openidea) as pinned .debs.

Every .deb is downloaded by URL, sha256-checked, then installed through the guarded
root helper (`python -m manage.packages --apply <staged .deb>`: apt simulation without
removals, protected-package check, payload + maintainer-script scan). A package whose
dpkg version is the pin or newer is skipped
(OpenIDEA updates itself; apt would refuse the downgrade and fail the batch). Bumping a pin: edit VERSION + SHA256
(GitHub shows the asset digest on the release page / `gh api .../releases`).
"""
from pathlib import Path
import subprocess

from pyinfra.operations import files, server
from manage.applications import needs_pinned_deb
from manage.packages import PackageRequest, install_packages, schedule_batch
from manage.preflight import validate_local_context

# Ubuntu archive: Writer + Calc with the GTK3 (Wayland) UI, German UI pack, de + en-US
# spelling/hyphenation/thesaurus, Carlito (metric-compatible Calibri).
LIBREOFFICE = (
    "libreoffice-calc", "libreoffice-writer", "libreoffice-gtk3", "fonts-crosextra-carlito",
    "libreoffice-l10n-de", "hunspell-de-de", "hunspell-en-us", "hyphen-de", "hyphen-en-us",
    "mythes-de", "mythes-en-us",
)
XCD_DEST = "/usr/lib/libreoffice/share/registry/t2-mac-kde.xcd"

# ArtCraft suite: name -> (version, sha256 of <name>-<ver>-linux-x86_64.deb = GitHub asset digest).
ARTCRAFT = {
    "pdfcraft": ("0.23.2", "a3bb94c645d0fa77fc948dacf21199bdd3fd9812f0d506268a97507635e344f8"),
    "designcraft": ("0.22.0", "f8f15868641670ca866fa065e2d414d50b9d9c452ddea4ac2a892043c242d4c7"),
    "gridcraft": ("0.20.0", "d1ef4643993a770c53bb9b884550dd991c79ba7e8f41174750b8769c6c062958"),
    "lightcraft": ("0.22.0", "e386b65f7a064eee76441aa1894fe41e5f840e783d3a0c7ed6b5c9638bbb7b85"),
    "photocraft": ("0.24.6", "56588294050866c4918ef84c8b50f19002ee9f34f5e8e85d787da04f6b72e1c2"),
    "wordcraft": ("0.21.0", "139cc656e75fb1a4c945dece297877d0c24c09138f58e58a0431965ff4b7b356"),
    "deckcraft": ("0.20.0", "523211d540a89bf9e9750ed08dfe5b00a35a7c33e8b0fba3175d542601be58b7"),
    "cadcraft": ("0.21.0", "642805540e9ba9bc92aea901e7020c0f30e0843752327f41af160c5dc79b1eba"),
}

# OpenIDEA (Apache-2.0): releases are near-daily; bump these two lines by hand.
OPENIDEA_VERSION = "0.1.59"
OPENIDEA_SHA256 = "da78cdef462fb33e62c8e62fbb3790e9854174b57972f11e2c4e8e51ee21d80f"


def debs() -> dict[str, tuple[str, str, str]]:
    """dpkg package -> (dpkg version, url, sha256) for every pinned .deb."""
    table = {name: (f"{ver}-1", f"https://github.com/storytold/{name}/releases/download/v{ver}/"
                    f"{name}-{ver}-linux-x86_64.deb", sha) for name, (ver, sha) in ARTCRAFT.items()}
    table["open-idea"] = (OPENIDEA_VERSION, "https://github.com/l0ng-ai/openidea/releases/download/"
                          f"v{OPENIDEA_VERSION}/OpenIDEA_{OPENIDEA_VERSION}_amd64.deb", OPENIDEA_SHA256)
    return table


def installed_version(package: str) -> str | None:
    result = subprocess.run(["dpkg-query", "-W", "-f=${Version}", package],
                            capture_output=True, text=True, timeout=10)
    return result.stdout.strip() if result.returncode == 0 else None


validate_local_context()
# One guarded transaction: missing LibreOffice packages + every pinned .deb missing or older.
missing_lo = tuple(p for p in LIBREOFFICE if installed_version(p) is None)
if missing_lo:
    install_packages(PackageRequest(packages=missing_lo), preview_only=True)  # plan-time guard preview
schedule_batch("Office + Craft + OpenIDEA", packages=missing_lo,
               debs=[(p, v, u, s) for p, (v, u, s) in debs().items() if needs_pinned_deb(p, v)])
# Tabbed UI (ribbon) for Writer and Calc as the system default: an admin .xcd layer;
# the user's own choice in View > User Interface overrides it.
files.put(name="LibreOffice: Tabbed UI layer", src=str(Path(__file__).resolve().parents[1] / "files/office-apps/t2-mac-kde.xcd"),
          dest=XCD_DEST, user="root", group="root", mode="644", _sudo=True)
