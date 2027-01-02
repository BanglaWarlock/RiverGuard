#!/usr/bin/env bash
# RiverGuard - update to the latest version and restart the stack.
# Exits by itself when everything worked; a non-zero exit code means something went wrong.
UPDATE_URL="https://github.com/BanglaWarlock/RiverGuard/archive/refs/heads/main.zip"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

main() {
    cd "$REPO_ROOT" || exit 1

    # A git clone is updated with git; unzipping over it would destroy uncommitted work.
    if [[ -e .git ]]; then
        echo "[update] this folder is a git clone - use 'git pull' instead. Nothing changed."
        return 1
    fi

    if ! curl -fsSL --max-time 10 -I "$UPDATE_URL" >/dev/null 2>&1; then
        echo "[update] cannot reach the download - check the internet connection. Nothing changed."
        return 1
    fi

    if ! curl -fsSL -o update.zip "$UPDATE_URL"; then
        echo "[update] download failed - stack left running, nothing changed."
        rm -f update.zip
        return 1
    fi

    rm -rf RiverGuard-main
    if command -v unzip >/dev/null 2>&1; then
        unzip -q -o update.zip
    else
        python3 -m zipfile -e update.zip .
    fi || {
        echo "[update] extraction failed - download was corrupt or interrupted."
        rm -rf update.zip RiverGuard-main
        return 1
    }

    cp -rf RiverGuard-main/. "$REPO_ROOT/" || {
        echo "[update] copying the new files failed - the update is incomplete."
        rm -rf update.zip RiverGuard-main
        return 1
    }
    rm -rf update.zip RiverGuard-main

    # A zip download drops the executable bit and may carry Windows line endings.
    sed -i 's/\r$//' "$SCRIPT_DIR"/*.sh 2>/dev/null || true
    chmod +x "$SCRIPT_DIR"/*.sh 2>/dev/null || true

    # The stack cannot start without these three files (they are never part of the download).
    local s missing=0
    for s in parser api reporter; do
        [[ -f "$REPO_ROOT/$s/.env.docker" ]] || { echo "[update] missing: $s/.env.docker"; missing=1; }
    done
    if [[ "$missing" -eq 1 ]]; then
        echo "[update] Files are updated, but the stack was NOT started."
        echo "[update] In each folder above, copy .env.example to .env.docker and set the Docker values,"
        echo "[update] then run 0001_start_compose.sh"
        return 1
    fi

    # Builds first and swaps the stack only if the build worked - see 0001_start_compose.sh.
    if ! bash "$SCRIPT_DIR/0001_start_compose.sh"; then
        echo "[update] files are updated but the stack was not restarted on the new version - see above."
        return 1
    fi

    local DOCKER="docker"
    docker info >/dev/null 2>&1 || DOCKER="sudo docker"
    if ! $DOCKER build -q -t riverguard-tools "$SCRIPT_DIR/../core" >/dev/null; then
        echo "[update] WARNING: tools image build failed - the previous tools image is kept."
        return 1
    fi

    echo "[update] repository, compose stack and tools updated."
}

# The files of this script are overwritten by the update while it runs, so everything lives in main()
# and the call below is the last line bash reads.
main "$@"; exit $?
