"""A per-user Mac app, started through Launch Services so screen consent belongs to it.

The Mac builds the app once with its own system tools. Only the owner's Check installs
it or asks for consent. A job can ask for a picture but cannot choose a path for the app
to write to. Each launch receives only the name of a private, short-lived directory.
"""

import hashlib

SOURCE = r"""
ObjC.import("AppKit");
ObjC.import("CoreGraphics");
ObjC.bindFunction("CGPreflightScreenCaptureAccess", ["bool", []]);
ObjC.bindFunction("CGRequestScreenCaptureAccess", ["bool", []]);

function run() {
    const args = ObjC.deepUnwrap($.NSProcessInfo.processInfo.arguments);
    const mode = args[args.length - 2], token = args[args.length - 1];
    if (!/^foreman-shot\.[a-zA-Z0-9]{10}$/.test(token) || !["check", "capture"].includes(mode)) return;
    const dir = ObjC.unwrap($.NSHomeDirectory()) + "/Library/Caches/" + token;
    function finish(status) {
        $(status).writeToFileAtomicallyEncodingError(dir + "/status", true, $.NSUTF8StringEncoding, null);
    }
    try {
        if (!$.NSScreen.screens.count) return finish("display");
        if (!$.CGPreflightScreenCaptureAccess()) {
            // The owner can take as long as needed. Never hold the SSH check open for the prompt.
            finish("permission");
            if (mode === "check") $.CGRequestScreenCaptureAccess();
            return;
        }
        const shot = $.NSTask.alloc.init;
        shot.launchPath = "/usr/sbin/screencapture";
        shot.arguments = ["-x", "-m", "-t", "png", dir + "/picture.png"];
        shot.launch;
        shot.waitUntilExit;
        finish(shot.terminationStatus === 0 ? "ok" : "capture");
    } catch (error) {
        finish("failed");
    }
}
"""

# Preserve the same signed bundle across checks. Never replace an unrelated application.
APP = 'app="$HOME/Applications/Foreman Desktop.app"\n'
INSTALL = (
    APP
    + r"""
install_foreman_desktop() (
    set -eu
    umask 077
    mkdir -p "$HOME/Applications"
    if [ -e "$app" ] || [ -L "$app" ]; then
        [ ! -L "$app" ] &&
        /usr/bin/codesign --verify --strict -R='identifier "io.foreman.desktop"' "$app" &&
        [ "$(cat "$app/Contents/Resources/foreman-version")" = "SOURCE_HASH" ] && exit 0
        echo "Foreman Desktop.app already exists. Inspect it in ~/Applications before moving it aside." >&2
        exit 1
    fi
    stage=$(mktemp -d "$HOME/Applications/.foreman.XXXXXXXXXX")
    trap 'rm -rf "$stage"' EXIT
    build="$stage/Foreman Desktop.app"
    /usr/bin/osacompile -l JavaScript -o "$build" <<'END_FOREMAN_JS'
SOURCE_TEXT
END_FOREMAN_JS
    info="$build/Contents/Info.plist"
    /usr/bin/plutil -replace CFBundleIdentifier -string io.foreman.desktop "$info"
    /usr/bin/plutil -replace CFBundleName -string "Foreman Desktop" "$info"
    /usr/bin/plutil -replace LSUIElement -bool true "$info"
    echo "SOURCE_HASH" > "$build/Contents/Resources/foreman-version"
    /usr/bin/codesign --force --sign - "$build"
    /usr/bin/codesign --verify --strict "$build"
    /bin/mv -n "$build" "$app"
)
install_foreman_desktop
[ "$?" -eq 0 ] || exit 1
""".replace("SOURCE_HASH", hashlib.sha256(SOURCE.encode()).hexdigest()).replace("SOURCE_TEXT", SOURCE)
)

# This script runs inside the signed-in user's GUI session. Launch a fresh instance for
# every request, including simultaneous checks. No stdout until the complete PNG exists.
CAPTURE = r"""
foreman_capture() (
    app="$HOME/Applications/Foreman Desktop.app"
    set -eu
    umask 077
    [ ! -L "$app" ] && [ -d "$app" ] || {
        echo "Run Check in Settings, Machines to install Foreman Desktop." >&2
        exit 1
    }
    mkdir -p "$HOME/Library/Caches"
    dir=$(mktemp -d "$HOME/Library/Caches/foreman-shot.XXXXXXXXXX")
    trap 'rm -rf "$dir"' EXIT
    /usr/bin/open -g -n "$app" --args "$1" "$(basename "$dir")"
    n=0
    while [ ! -s "$dir/status" ] && [ "$n" -lt 60 ]; do
        sleep 0.25
        n=$((n + 1))
    done
    case "$(cat "$dir/status" 2>/dev/null)" in
        ok) cat "$dir/picture.png"; exit 0 ;;
        permission)
            echo "Foreman Desktop needs Screen Recording permission on this Mac." >&2 ;;
        display) echo "No display is available on this Mac." >&2 ;;
        capture) echo "Foreman Desktop has permission but could not capture the main display." >&2 ;;
        *) echo "Foreman Desktop did not return a picture. Check the app on the Mac and retry." >&2 ;;
    esac
    exit 1
)
"""

ERRORS = {
    "Foreman Desktop needs Screen Recording permission on this Mac.": (
        "On the Mac, open System Settings → Privacy & Security → Screen & System Audio Recording. "
        "Enable Foreman Desktop, then retry the check. If missing, add ~/Applications/Foreman Desktop.app with +."
    ),
    "No display is available on this Mac.": "Connect or enable a display on the Mac and retry the check.",
}


def picture(check: bool) -> str:
    # Keep failures in the subshell so the enclosing one-shot script still writes its done marker.
    mode = "check" if check else "capture"
    return "(\n" + (INSTALL if check else "") + CAPTURE + "foreman_capture " + mode + ' > "{name}.out"\n)'
