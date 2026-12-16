#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"

BIN_DIR="${HOME}/.local/bin"
APP_DIR="${HOME}/.local/share/applications"
ICON_BASE="${HOME}/.local/share/icons/hicolor"

mkdir -p "${BIN_DIR}" "${APP_DIR}"

# 1. Launcher
cat > "${BIN_DIR}/eclipse" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="${SCRIPT_DIR}:${REPO_ROOT}/EclipsePeripherals\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 -m eclipse_linux.main "\$@"
EOF
chmod +x "${BIN_DIR}/eclipse"

# 2. Extract PNG icons from EclipseCommand/app.ico if available
ICO_PATH="${REPO_ROOT}/EclipseCommand/app.ico"
if [ -f "${ICO_PATH}" ]; then
  python3 - "${ICO_PATH}" "${ICON_BASE}" <<'PY'
import struct, sys
from pathlib import Path

ico_path = Path(sys.argv[1])
base = Path(sys.argv[2])
data = ico_path.read_bytes()
_, _, count = struct.unpack_from("<HHH", data, 0)
for i in range(count):
    w, h, _, _, _, _, size, off = struct.unpack_from("<BBBBHHII", data, 6 + i * 16)
    w = w or 256
    h = h or 256
    out_dir = base / f"{w}x{h}" / "apps"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "io.github.lastmeee.Eclipse.png").write_bytes(data[off:off + size])
PY
fi

# 3. Desktop entry + Toggle action
cat > "${APP_DIR}/io.github.lastmeee.Eclipse.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Eclipse
Comment=Центр управления ASUS TUF/ROG
Exec=${BIN_DIR}/eclipse
Icon=io.github.lastmeee.Eclipse
Terminal=false
Categories=System;Settings;HardwareSettings;
StartupNotify=true
StartupWMClass=io.github.lastmeee.Eclipse
Keywords=asus;tuf;rog;armoury;fan;aura;gpu;tdp;
Actions=Toggle;

[Desktop Action Toggle]
Name=Показать/Скрыть Eclipse
Exec=${BIN_DIR}/eclipse --toggle
X-KDE-Shortcuts=Launch (3);Launch (1);Launch (5);Launch (6)
EOF

# 4. Refresh desktop & icon caches
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "${ICON_BASE}" >/dev/null 2>&1 || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "${APP_DIR}" >/dev/null 2>&1 || true
fi
if command -v kbuildsycoca6 >/dev/null 2>&1; then
  kbuildsycoca6 >/dev/null 2>&1 || true
fi

echo "Eclipse Linux installed to ${BIN_DIR}/eclipse"
echo "Run: eclipse"
