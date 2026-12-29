#!/bin/sh
# Installs an AppArmor 4.0 profile on Ubuntu 24.04+ / Linux Mint 27 so Carthage's
# embedded QtWebEngine (Chromium) can keep its user-namespace sandbox enabled.
#
# Usage:
#   sh packaging/install_apparmor.sh                  # auto-detect ~/.local/bin/carthage
#   sh packaging/install_apparmor.sh /path/to/target  # AppImage, extracted Carthage dir, or venv
#   sh packaging/install_apparmor.sh --print [target] # print profile without installing
set -eu

PRINT_ONLY=0
if [ "${1:-}" = "--print" ]; then
    PRINT_ONLY=1
    shift
fi

TARGET="${1:-$HOME/.local/bin/carthage}"
if [ ! -e "$TARGET" ]; then
    cat >&2 <<'EOF'
Usage: sh packaging/install_apparmor.sh [--print] [path]

Pass the path to one of:
  - Installed AppImage (default: ~/.local/bin/carthage)
  - Extracted Carthage folder (e.g. ~/Carthage)
  - Python virtual environment used to run Carthage from source (e.g. ~/.venv)
EOF
    exit 1
fi

TARGET=$(readlink -f "$TARGET")
APP_BIN=""
WEP_BIN=""

if [ -d "$TARGET" ]; then
    [ -x "$TARGET/Carthage" ] && APP_BIN="$TARGET/Carthage"
    WEP_BIN=$(find "$TARGET" -maxdepth 8 -type f -name QtWebEngineProcess 2>/dev/null | head -n 1 || true)
    if [ -z "$APP_BIN" ] && [ -z "$WEP_BIN" ]; then
        echo "No Carthage or QtWebEngineProcess binary found under: $TARGET" >&2
        exit 1
    fi
else
    case "$(basename "$TARGET")" in
        QtWebEngineProcess) WEP_BIN="$TARGET" ;;
        *)
            APP_BIN="$TARGET"
            DIR=$(dirname "$TARGET")
            if [ -x "$DIR/_internal/PySide6/Qt/libexec/QtWebEngineProcess" ]; then
                WEP_BIN="$DIR/_internal/PySide6/Qt/libexec/QtWebEngineProcess"
            fi
            ;;
    esac
fi

escape_apparmor() {
    printf '%s' "$1" | sed 's/[]\"*?[{}]/\\&/g'
}

if [ -z "$APP_BIN" ] && [ -n "$WEP_BIN" ]; then
    cat >&2 <<'EOF'
Note: only QtWebEngineProcess was found (no standalone Carthage binary, e.g. a Python venv).
On Ubuntu 24.04+ / Linux Mint 27, Chromium's Zygote also requests userns from the parent Python
interpreter; granting userns to system python3 globally is intentionally avoided here.
For Glassy mode with full sandboxing, prefer the AppImage / extracted Linux build (or Plastic mode).
EOF
fi

PROFILE=$(
    cat <<'EOF'
# Allows Carthage's embedded QtWebEngine (Chromium) to keep its user-namespace
# sandbox enabled on Ubuntu 24.04+ / Linux Mint 27 without disabling sandboxing.
abi <abi/4.0>,
include <tunables/global>
EOF
    if [ -n "$APP_BIN" ]; then
        printf '\nprofile carthage "%s" flags=(unconfined) {\n  userns,\n}\n' "$(escape_apparmor "$APP_BIN")"
    fi
    if [ -n "$WEP_BIN" ]; then
        printf '\nprofile carthage-webengine "%s" flags=(unconfined) {\n  userns,\n}\n' "$(escape_apparmor "$WEP_BIN")"
    fi
)

if [ "$PRINT_ONLY" = "1" ]; then
    printf '%s\n' "$PROFILE"
    exit 0
fi

if ! command -v apparmor_parser >/dev/null 2>&1; then
    echo "apparmor_parser not found; AppArmor does not appear to be installed on this system." >&2
    exit 1
fi

DEST="/etc/apparmor.d/carthage"
echo "Installing AppArmor profile to $DEST..."
printf '%s\n' "$PROFILE" | sudo tee "$DEST" >/dev/null
sudo apparmor_parser -r "$DEST"
echo "Loaded $DEST. Carthage's QtWebEngine sandbox can now run on this system."
