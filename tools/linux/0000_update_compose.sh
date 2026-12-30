#!/usr/bin/env bash
# RiverGuard - update to the latest version and restart the stack.
# Exits by itself when everything worked; a non-zero exit code means something went wrong.
UPDATE_URL="https://github.com/BanglaWarlock/RiverGuard/archive/refs/heads/main.zip"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

main() {
    cd "$REPO_ROOT" || exit 1

    if ! curl -fsSL --max-time 10 -I "$UPDATE_URL" >/dev/null 2>&1; then
        echo "[update] no internet connection - stack left running, nothing changed."
        return 1
    fi

    if ! curl -fsSL -o update.zip "$UPDATE_URL"; then
        echo "[update] download failed - stack left running, nothing changed."
        rm -f update.zip
        return 1
    fi

    rm -rf RiverGuard-main
    if command -v unzip >/dev/null 2>&1; then
        unzip -q -o update.zip || {
            echo "[update] extraction failed - download was corrupt or interrupted."
            rm -rf update.zip RiverGuard-main
            return 1
        }
    else
        python3 -m zipfile -e update.zip . || {
            echo "[update] extraction failed - download was corrupt or interrupted."
            rm -rf update.zip RiverGuard-main
            return 1
        }
    fi

    cp -rf RiverGuard-main/. "$REPO_ROOT/"
    rm -rf update.zip RiverGuard-main

    # A zip download drops the executable bit and may carry Windows line endings.
    sed -i 's/\r$//' "$SCRIPT_DIR"/*.sh 2>/dev/null || true
    chmod +x "$SCRIPT_DIR"/*.sh 2>/dev/null || true

    # Builds first and swaps the stack only if the build worked - see 0001_start_compose.sh.
    if ! bash "$SCRIPT_DIR/0001_start_compose.sh"; then
        echo "[update] files are updated but the stack was not restarted on the new version - see above."
        return 1
    fi

    local warn=0
    docker build -q -t riverguard-tools "$SCRIPT_DIR/../core" >/dev/null \
        || { warn=1; echo "[update] WARNING: tools image build failed - the previous tools image is kept."; }
    docker build -q -t riverguard-reporter "$REPO_ROOT/reporter" >/dev/null \
        || { warn=1; echo "[update] WARNING: reporter image build failed - the previous reporter image is kept."; }
    [[ "$warn" -eq 0 ]] || return 1

    echo "[update] repository, compose stack, tools, and reporter updated."
}

# The files of this script are overwritten by the update while it runs, so everything lives in main()
# and the call below is the last line bash reads.
main "$@"; exit $?
