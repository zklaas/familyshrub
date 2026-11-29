#!/usr/bin/env bash
# Install the `familyshrub` command, icon and desktop menu entry for this user.
set -euo pipefail
HERE="$(dirname "$(readlink -f "$0")")"
mkdir -p ~/.local/bin ~/.local/share/applications
chmod +x "$HERE/run.sh"
ln -sf "$HERE/run.sh" ~/.local/bin/familyshrub
for s in 16 24 32 48 64 128 256 512; do
  d=~/.local/share/icons/hicolor/${s}x${s}/apps; mkdir -p "$d"
  cp "$HERE/icons/familyshrub-$s.png" "$d/familyshrub.png"
done
cat > ~/.local/share/applications/familyshrub.desktop <<DESK
[Desktop Entry]
Type=Application
Version=1.0
Name=FamilyShrub
GenericName=Family Tree
Comment=A family tree that keeps birth, adoptive, step and foster families separately tracked (GEDCOM + WikiTree)
Keywords=genealogy;family;tree;gedcom;wikitree;adoption;ancestry;
Exec=$HOME/.local/bin/familyshrub %f
Icon=familyshrub
Terminal=false
Categories=Office;Utility;
MimeType=application/x-gedcom;
StartupNotify=true
StartupWMClass=familyshrub
DESK
gtk-update-icon-cache -q ~/.local/share/icons/hicolor 2>/dev/null || true
update-desktop-database -q ~/.local/share/applications 2>/dev/null || true
bash "$HERE/claude-familyshrub-docker/install.sh" || echo "(Research with Claude not set up: see above)"
echo "Installed: run 'familyshrub'"
