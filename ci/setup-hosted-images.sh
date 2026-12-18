#!/bin/bash
# Disposable GitHub macOS setup only; local/self-hosted builders keep their tools.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted && $(uname -s) == Darwin ]] || {
  echo 'This setup is only for disposable GitHub-hosted macOS runners.' >&2; exit 1;
}

# Keep the selected Xcode. Reclaim other preinstalled versions and simulator data,
# which this command-line iOS cross-build never uses. Never run this on a user's Mac.
python3 - <<'PY'
from pathlib import Path
import subprocess
selected = Path(subprocess.check_output(['xcode-select', '-p'], text=True).strip()).resolve()
for app in Path('/Applications').glob('Xcode*.app'):
    if not app.is_symlink() and app.resolve() not in selected.parents:
        subprocess.run(['sudo', 'rm', '-rf', str(app)], check=True)
sim = Path('/Library/Developer/CoreSimulator')
if sim.is_dir():
    subprocess.run(['sudo', 'rm', '-rf', str(sim)], check=True)
PY
mkdir -p "$RUNNER_TEMP/image-tools"

if [[ $(uname -m) == x86_64 ]]; then
    # Homebrew no longer publishes Intel bottles for these tools. Install a pinned,
    # checksum-verified MacPorts base, then forbid source builds before syncing ports.
    [[ $(sw_vers -productVersion) == 15.* ]] || {
        echo 'The Intel hosted image expects macOS 15 (Sequoia) for its pinned MacPorts installer.' >&2
        exit 1
    }
    MACPORTS_VERSION=2.12.7
    MACPORTS_PKG="$RUNNER_TEMP/MacPorts-${MACPORTS_VERSION}-15-Sequoia.pkg"
    MACPORTS_SHA256=87b2e87ed7adc4aca947b42eb7ff991614cc0edfccb486237f2bbc75f28aae63
    curl --fail --location --retry 5 --retry-all-errors --max-time 180 \
      "https://github.com/macports/macports-base/releases/download/v${MACPORTS_VERSION}/MacPorts-${MACPORTS_VERSION}-15-Sequoia.pkg" \
      --output "$MACPORTS_PKG"
    printf '%s  %s\n' "$MACPORTS_SHA256" "$MACPORTS_PKG" | shasum -a 256 --check -
    sudo installer -pkg "$MACPORTS_PKG" -target /

    MACPORTS_CONF=/opt/local/etc/macports/macports.conf
    if ! sudo grep -Eq '^[[:space:]]*buildfromsource[[:space:]]+never([[:space:]]|$)' "$MACPORTS_CONF"; then
        printf '\nbuildfromsource never\n' | sudo tee -a "$MACPORTS_CONF" >/dev/null
    fi
    sudo /opt/local/bin/port selfupdate
    # `never` makes MacPorts fail if any requested port or dependency lacks an archive.
    # clang-23 supplies clang, LLVM tools, and lld-link from one compatible toolchain.
    sudo /opt/local/bin/port install coreutils gnutar gsed findutils bison m4 7zip llvm-23 clang-23 \
      ldid nasm acpica ninja meson cmake pkgconfig autoconf automake libtool zstd age ipsw || {
        echo '::error::A required MacPorts binary archive was unavailable; source builds are disabled.' >&2
        exit 1
    }

    LLVM_BIN=/opt/local/libexec/llvm-23/bin
    for tool in clang clang++ lld-link llvm-ar llvm-ranlib llvm-strip llvm-nm llvm-size; do
        [[ -x "$LLVM_BIN/$tool" ]] || {
            echo "::error::MacPorts LLVM tool is missing from $LLVM_BIN: $tool" >&2
            exit 1
        }
        ln -sfn "$LLVM_BIN/$tool" "$RUNNER_TEMP/image-tools/$tool"
    done
    export HACKIOS_MACPORTS=1 HACKIOS_LLVM_BIN="$LLVM_BIN"
    export PATH="$RUNNER_TEMP/image-tools:$LLVM_BIN:/opt/local/libexec/gnubin:/opt/local/bin:/opt/local/sbin:$PATH"
    printf '%s\n' "$RUNNER_TEMP/image-tools" "$LLVM_BIN" /opt/local/libexec/gnubin /opt/local/bin /opt/local/sbin >> "$GITHUB_PATH"
    printf 'HACKIOS_MACPORTS=1\nHACKIOS_LLVM_BIN=%s\n' "$LLVM_BIN" >> "$GITHUB_ENV"
elif [[ $(uname -m) == arm64 ]]; then
    # Keep the existing Apple Silicon toolchain available for hosted runners that use it.
    brew install coreutils gnu-tar gnu-sed findutils bison m4 sevenzip llvm lld ldid nasm acpica \
      ninja meson cmake pkg-config autoconf automake libtool zstd age
    brew install blacktop/tap/ipsw
    LLVM_BIN="$(brew --prefix llvm)/bin"
    LLD_BIN="$(brew --prefix lld)/bin"
    # EDK2's CLANGPDB toolchain resolves lld-link beside the real clang binary.
    # Homebrew ships clang and LLD in separate formulae, so expose the LLD driver
    # beside clang before build.py records that absolute sibling path.
    if [[ ! -x "$LLVM_BIN/lld-link" ]]; then
        [[ -x "$LLD_BIN/lld-link" ]] || {
            echo "::error::Homebrew LLD did not install lld-link at $LLD_BIN/lld-link" >&2
            exit 1
        }
        ln -sfn "$LLD_BIN/lld-link" "$LLVM_BIN/lld-link"
    fi
    export PATH="$LLVM_BIN:$LLD_BIN:$PATH"
    printf '%s\n' "$LLVM_BIN" "$LLD_BIN" >> "$GITHUB_PATH"
else
    echo "Unsupported hosted macOS architecture: $(uname -m)" >&2
    exit 1
fi
set +u
source common/macos-env.sh
set -u
if [[ ${HACKIOS_MACPORTS:-} == 1 ]]; then
    ln -sfn "$(command -v 7zz)" "$RUNNER_TEMP/image-tools/7z"
elif ! command -v 7z >/dev/null; then
    ln -s "$(command -v 7zz)" "$RUNNER_TEMP/image-tools/7z"
fi
export PATH="$RUNNER_TEMP/image-tools:$PATH"
python3 -m venv "$RUNNER_TEMP/image-python"
"$RUNNER_TEMP/image-python/bin/pip" install capstone==5.0.7 cryptography lz4 pyelftools
export PATH="$RUNNER_TEMP/image-python/bin:$PATH"
printf '%s\n' "$PATH" >> "$GITHUB_PATH"
printf 'HACKIOS_IMAGE_CACHE=%s/private-images\n' "$RUNNER_TEMP" >> "$GITHUB_ENV"
python3 - <<'PY'
import shutil
free = shutil.disk_usage('.').free / 1024**3
print(f'Hosted disk free after tool setup: {free:.1f} GiB')
if free < 45:
    raise SystemExit('Full images need at least 45 GiB free after setup; this runner is too small. No partial package will be uploaded.')
PY
# Also prepares the pinned SDK and lzbitmap sources needed by sysimage/fetch.sh.
bash xnu-deps/setup.sh --stage1
