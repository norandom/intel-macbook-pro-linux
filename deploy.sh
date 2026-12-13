#!/usr/bin/env bash
# Run as the desktop user. pyinfra requests sudo only for privileged operations.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if (( EUID == 0 )); then
    echo "Run ./deploy.sh as your desktop user, without sudo." >&2
    exit 1
fi
if [[ ! -x .venv/bin/pyinfra ]]; then
    echo "Missing .venv/bin/pyinfra; set up the project environment first (see README.md)." >&2
    exit 1
fi
# A single pyinfra process shares the startup prompt across all selected tasks.
# With no explicit task list, keep the full workstation deployment.
deploys=(deploy.py)
flags=(--same-sudo-password --yes)
for arg in "$@"; do
    case "$arg" in
        *.py) deploys=() ;;
        --dry)
            # Show the plan even in shells that export PYINFRA_YES=1.
            export PYINFRA_YES=0
            flags=()
            ;;
    esac
done
exec .venv/bin/pyinfra @local "${deploys[@]}" "${flags[@]}" "$@"
