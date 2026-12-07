"""Sennheiser BTD 700 USB dongle: control tools and the PipeWire sink switcher (config `btd700`).

Run: .venv/bin/pyinfra @local tasks/btd700.py [--dry] [--use-sudo-password]

The dongle is a USB sound card that does the Bluetooth itself (aptX Lossless/Adaptive, LC3), so
the headphones never show up in BlueZ. Sound works without this task; it adds what Sennheiser's
Dongle Control app does elsewhere, from btd700ctl (files/btd700, LGPL-2.1, see SOURCE.txt):
- built as the user into ~/.local/bin: btd700d, btd700mon, btd700mode, btd700_example;
- btd700d.service (user): default sink = the dongle while headphones are connected, the previous
  sink again afterwards;
- udev rule: the logged-in user may open the dongle's control interface (hidraw, uaccess);
- config `btd700_audio_mode` ("high_quality" default, "gaming" = low latency, "broadcast") is
  written to a plugged-in dongle, which keeps it.
The EasyEffects preset for its sink comes from tasks/audio_effects.py. `btd700 = false` (default)
and a re-run removes everything this task installed.
"""
import glob
import os
from pathlib import Path

from pyinfra.operations import files, server
from pyinfra.operations.util import any_changed

from manage.packages import PackageRequest, install_packages
from manage.preflight import validate_local_context
from manage.userconfig import setting

MODES = ("high_quality", "gaming", "broadcast")
BINARIES = ("btd700d", "btd700mon", "btd700mode", "btd700_example")
RULE = "/etc/udev/rules.d/70-t2-btd700.rules"
# What the former hand-run install.sh (cmake --install to /usr/local, a 0666 rule) left behind.
LEGACY_FILES = ("/usr/local/bin/btd700d", "/usr/local/bin/btd700mon", "/usr/local/lib/libbtd700ctl.a",
                "/usr/local/lib/systemd/user/btd700d.service", "/etc/udev/rules.d/99-btd700.rules")
LEGACY_DIR = "/usr/local/include/btd700"
UDEV_APPLY = ["udevadm control --reload", "udevadm trigger --subsystem-match=hidraw --action=change"]

validate_local_context()
enabled = setting("btd700", False)
if not isinstance(enabled, bool):
    raise ValueError("btd700 must be true or false")
mode = setting("btd700_audio_mode", "high_quality")
if mode not in MODES:
    raise ValueError(f"btd700_audio_mode must be one of {', '.join(MODES)}")

project = Path(__file__).resolve().parents[1]
src = project / "files/btd700"
home = os.path.expanduser("~")
build_src = f"{home}/.local/share/t2-mac-kde/btd700-src"
unit = f"{home}/.config/systemd/user/btd700d.service"
sources = sorted(str(p.relative_to(src)) for p in src.rglob("*")
                 if p.is_file() and p.suffix in (".c", ".h", ".cpp", ".txt") or p.name in ("LICENSE", "build-btd700"))

legacy = [files.file(name=f"Former /usr/local install: {path} removed", path=path, present=False, _sudo=True)
          for path in LEGACY_FILES if os.path.lexists(path)]
if os.path.isdir(LEGACY_DIR):
    legacy.append(files.directory(name=f"Former /usr/local install: {LEGACY_DIR} removed", path=LEGACY_DIR,
                                  present=False, _sudo=True))

if enabled:
    install_packages(PackageRequest(packages=("libhidapi-dev", "cmake", "pkg-config", "gcc", "g++", "make"),
                                    source="ubuntu"))
    src_ops = [files.put(name=f"BTD 700 source: {rel}", src=str(src / rel), dest=f"{build_src}/{rel}",
                         mode="755" if rel == "build-btd700" else "644", create_remote_dir=True)
               for rel in sources]
    server.shell(name="BTD 700 tools: build into ~/.local/bin (no-op when current)",
                 commands=[f"{build_src}/build-btd700 {build_src}"])
    rule = files.put(name="udev: the logged-in user may control the BTD 700", src=str(src / "70-t2-btd700.rules"),
                     dest=RULE, mode="644", _sudo=True)
    server.shell(name="udev: apply the BTD 700 rule now", commands=UDEV_APPLY, _sudo=True,
                 _if=any_changed(rule, *legacy))
    unit_op = files.put(name="User unit btd700d.service (sink follows the headphones)",
                        src=str(src / "daemon/btd700d.service"), dest=unit, mode="644", create_remote_dir=True)
    server.shell(name="btd700d.service enabled at login",
                 commands=["systemctl --user daemon-reload", "systemctl --user reenable btd700d.service"])
    server.shell(name="Restart btd700d (tools, unit or udev rule changed)",
                 commands=["systemctl --user restart btd700d.service"],
                 _if=any_changed(unit_op, rule, *src_ops, *legacy))
    server.shell(name="Start btd700d (if not running)", commands=["systemctl --user start btd700d.service"])
    server.shell(name=f"BTD 700 audio mode: {mode}", commands=[f"{home}/.local/bin/btd700mode {mode}"],
                 _if=lambda: bool(glob.glob("/dev/snd/by-id/usb-Sennheiser_BTD_700_*")))
else:
    if os.path.lexists(unit) or legacy:
        server.shell(name="btd700d.service stopped and disabled",
                     commands=["systemctl --user disable --now btd700d.service 2>/dev/null || true"])
    files.file(name="User unit btd700d.service removed", path=unit, present=False)
    for name in BINARIES:
        files.file(name=f"~/.local/bin/{name} removed", path=f"{home}/.local/bin/{name}", present=False)
    files.directory(name="BTD 700 build source removed", path=build_src, present=False)
    rule = files.file(name="udev: BTD 700 rule removed", path=RULE, present=False, _sudo=True)
    server.shell(name="udev: BTD 700 access back to the default", commands=UDEV_APPLY, _sudo=True,
                 _if=any_changed(rule, *legacy))
    server.shell(name="systemd --user daemon-reload (btd700d removed)", commands=["systemctl --user daemon-reload"])
