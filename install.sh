#!/bin/sh
# Installs Carthage for the current user, or updates it (run it again).
set -eu
bin="$HOME/.local/bin"
data="${XDG_DATA_HOME:-$HOME/.local/share}"
repo=https://github.com/Rewrtzui/My-Own-Carthage-
url=$(curl -fsSL https://api.github.com/repos/Rewrtzui/My-Own-Carthage-/releases/latest \
    | grep -o '"browser_download_url": *"[^"]*x86_64\.AppImage"' | cut -d'"' -f4)
[ -n "$url" ] || { echo "Couldn't find the latest Carthage download." >&2; exit 1; }

mkdir -p "$bin" "$data/applications" "$data/icons/hicolor/512x512/apps"
echo "Downloading Carthage..."
curl -fL --progress-bar -o "$bin/carthage.part" "$url"
chmod +x "$bin/carthage.part"
mv "$bin/carthage.part" "$bin/carthage"
curl -fsSL -o "$data/icons/hicolor/512x512/apps/io.github.lopiksa.Carthage.png" "$repo/raw/main/carthage/assets/icons/carthage-512.png" || true
cat > "$data/applications/io.github.lopiksa.Carthage.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Carthage
Comment=Game launcher
Exec=$bin/carthage
Icon=io.github.lopiksa.Carthage
Categories=Game;
StartupWMClass=carthage
DESKTOP
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$data/applications" 2>/dev/null || true
command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -f -t "$data/icons/hicolor" 2>/dev/null || true
echo "Carthage is installed. Open it from your app menu or Ulauncher."
if [ "$(cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns 2>/dev/null || echo 0)" = "1" ] && [ ! -f /etc/apparmor.d/carthage ]; then
    echo "Note (Ubuntu 24.04+ / Linux Mint 27): install the AppArmor userns profile so QtWebEngine keeps sandboxing enabled:"
    echo "  curl -fsSL $repo/raw/main/packaging/install_apparmor.sh | sh -s -- \"$bin/carthage\""
fi
