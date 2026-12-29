#!/usr/bin/env bash
# Build & install /Applications/OwlBox.app and ~/.local/bin/owlbox
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
APP_PATH="/Applications/OwlBox.app"
LAUNCHER_BIN="$HOME/.local/bin/owlbox"

mkdir -p "$HOME/.local/bin"

cat > "$LAUNCHER_BIN" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="$REPO_DIR\${PYTHONPATH:+:\$PYTHONPATH}"
exec "$REPO_DIR/.venv/bin/python3" -m owlbox "\$@"
EOF
chmod +x "$LAUNCHER_BIN"
echo "Installed CLI launcher: $LAUNCHER_BIN"

rm -rf "$APP_PATH"
mkdir -p "$APP_PATH/Contents/MacOS" "$APP_PATH/Contents/Resources"

"$REPO_DIR/.venv/bin/python3" "$REPO_DIR/scripts/generate_icon.py" "$APP_PATH/Contents/Resources/icon.icns"

cat > "$APP_PATH/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key>
    <string>OwlBox</string>
    <key>CFBundleDisplayName</key>
    <string>OwlBox</string>
    <key>CFBundleIdentifier</key>
    <string>com.owlshul.owlbox</string>
    <key>CFBundleVersion</key>
    <string>1.0.0</string>
    <key>CFBundleShortVersionString</key>
    <string>1.0.0</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleExecutable</key>
    <string>owlbox-app</string>
    <key>CFBundleIconFile</key>
    <string>icon</string>
    <key>LSMinimumSystemVersion</key>
    <string>11.0</string>
    <key>CFBundleDocumentTypes</key>
    <array>
        <dict>
            <key>CFBundleTypeName</key>
            <string>Any File or Folder</string>
            <key>CFBundleTypeRole</key>
            <string>Viewer</string>
            <key>LSItemContentTypes</key>
            <array>
                <string>public.data</string>
                <string>public.folder</string>
            </array>
        </dict>
    </array>
</dict>
</plist>
PLIST

cat > "$APP_PATH/Contents/MacOS/owlbox-app" <<EOF
#!/usr/bin/env bash
ARGS=""
for arg in "\$@"; do
    ESCAPED=\$(printf "%q" "\$arg")
    ARGS="\$ARGS \$ESCAPED"
done
/usr/bin/osascript <<OSA
tell application "Terminal"
    activate
    do script "$LAUNCHER_BIN\$ARGS"
end tell
OSA
exit 0
EOF
chmod +x "$APP_PATH/Contents/MacOS/owlbox-app"
touch "$APP_PATH"
echo "Installed macOS app bundle: $APP_PATH"
