#!/bin/sh
set -eu

REPO="ForeverBloxian1/media-manager"

fail() {
    printf 'Error: %s\n' "$1" >&2
    exit 1
}

find_uv() {
    for candidate in "$(command -v uv 2>/dev/null || true)" "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do
        if [ -n "$candidate" ] && [ -x "$candidate" ]; then
            printf '%s\n' "$candidate"
            return
        fi
    done
}

install_uv() {
    echo "Installing uv"
    script=$(mktemp)
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL https://astral.sh/uv/install.sh -o "$script" || fail "Couldn't download uv."
    elif command -v wget >/dev/null 2>&1; then
        wget -qO "$script" https://astral.sh/uv/install.sh || fail "Couldn't download uv."
    else
        fail "Install curl or wget first."
    fi
    sh "$script" || fail "Couldn't install uv."
    rm -f "$script"
}

find_source() {
    if [ -f "$0" ]; then
        folder=$(cd "$(dirname "$0")" && pwd)
        if grep -qs '^name = "media-manager"' "$folder/pyproject.toml"; then
            printf '%s\n' "$folder"
            return
        fi
    fi
    printf 'media-manager @ https://github.com/%s/archive/refs/heads/main.tar.gz\n' "$REPO"
}

main() {
    case "$(uname -s)" in
        Linux | Darwin) ;;
        *) fail "This installer is for Linux and macOS. On Windows, use install.ps1." ;;
    esac

    uv=$(find_uv)
    if [ -z "$uv" ]; then
        install_uv
        uv=$(find_uv)
        [ -n "$uv" ] || fail "uv was installed but can't be found. Open a new terminal and try again."
    fi

    echo "Installing media-manager"
    "$uv" tool install --quiet --reinstall --managed-python --python 3.13 "$(find_source)" ||
        fail "Couldn't install media-manager."

    bin=$("$uv" tool dir --bin)
    "$bin/media-manager" doctor --fix ||
        echo "Installed, but something above still needs attention."

    found=$(command -v media-manager 2>/dev/null || true)
    if [ -z "$found" ]; then
        "$uv" tool update-shell || true
        echo "Open a new terminal, then run: media-manager --help"
    elif [ "$found" != "$bin/media-manager" ]; then
        echo "Another program called media-manager is at $found."
        echo "Run this one with: $bin/media-manager"
    else
        echo "Ready. Run: media-manager --help"
    fi
}

main
