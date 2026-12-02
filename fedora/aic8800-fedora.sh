#!/usr/bin/env bash
# ==============================================================================
# aic8800-fedora.sh - AIC8800D80 Wi-Fi and Bluetooth on traditional Fedora (akmods)
#
# This folder (fedora) is inside the driver clone. The source code is
# packaged from this clone with `git archive`: nothing is downloaded from GitHub.
#
# On traditional Fedora, akmods runs on the real system with the key in
# /etc/pki/akmods and installs the module with dnf. This is the same key that
# signs NVIDIA modules.
#
# Requirement: the akmods key already exists and, with Secure Boot enabled,
# is enrolled in MOK (kmodgenca -a + mokutil --import + blue screen).
#
# Usage: bash aic8800-fedora.sh {all|build|install|status|remove}
# Optional variables: COMMIT (build this commit instead of HEAD), REPO
# ==============================================================================
set -euo pipefail

# REPO appears only in package metadata. The code comes from the local clone.
REPO="${REPO:-codebyallan/aic8800d80}"
COMMIT="${COMMIT:-}"

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SPEC_KMOD="$SCRIPT_DIR/aic8800d80-kmod.spec"
SPEC_SRC="$SCRIPT_DIR/akmod-aic8800d80.spec"
SPEC_FW="$SCRIPT_DIR/aic8800d80-firmware.spec"
RPMBUILD="$HOME/rpmbuild"

AKMODS_CERT=/etc/pki/akmods/certs/public_key.der
AKMODS_PRIV=/etc/pki/akmods/private/private_key.priv

RELOAD_BIN=/usr/local/sbin/aic8800-reload
RELOAD_UNIT=aic8800-reload.service
RELOAD_RULE=/etc/udev/rules.d/98-aic8800-reload.rules
RELOAD_STAMP=/run/aic8800-reload.stamp

say()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33mWARNING:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -ne 0 ] || die "Run as a normal user, not with sudo."

# Prints the newest file in a directory that matches the pattern.
latest_file() {
  find "$1" -maxdepth 1 -name "$2" -printf '%T@ %p\n' 2>/dev/null \
    | sort -nr | head -1 | cut -d' ' -f2-
}

# True if the kmod for the running kernel is installed.
kmod_present() {
  [ -n "$(find "/usr/lib/modules/$(uname -r)" -name 'aic8800_fdrv.ko*' -print -quit 2>/dev/null)" ]
}

# ------------------------------------------------------------------------------
# Key: it must exist and be enrolled if Secure Boot is enabled
# ------------------------------------------------------------------------------

check_key() {
  sudo test -r "$AKMODS_PRIV" \
    || die "Akmods key not found in $AKMODS_PRIV. Generate it with 'sudo kmodgenca -a' and enroll it in MOK first."
  if mokutil --sb-state 2>/dev/null | grep -qi 'enabled'; then
    # mokutil returns exit code 1 when the key is already enrolled; with pipefail,
    # that would break the check. Therefore, capture its output and ignore the code.
    local mok_out
    mok_out="$(sudo mokutil --test-key "$AKMODS_CERT" 2>&1 || true)"
    if grep -q 'is already enrolled' <<<"$mok_out"; then
      say "Secure Boot is enabled and the key is already enrolled in MOK."
    else
      die "Secure Boot is enabled, but key $AKMODS_CERT is not enrolled in MOK."
    fi
  else
    say "Secure Boot is disabled: the module is signed anyway."
  fi
}

# ------------------------------------------------------------------------------
# Build: tarball from the local clone, kmod SRPM, source package, and firmware package
# ------------------------------------------------------------------------------

do_build() {
  local s repo_dir
  for s in "$SPEC_KMOD" "$SPEC_SRC" "$SPEC_FW"; do
    [ -r "$s" ] || die "Spec file not found: $s"
  done

  say "Installing packaging tools (internet access required)..."
  sudo dnf install -y rpm-build rpmdevtools kmodtool git

  repo_dir="$(git -C "$SCRIPT_DIR" rev-parse --show-toplevel 2>/dev/null)" \
    || die "This folder must be inside the driver's git clone."
  [ -d "$repo_dir/drivers/aic8800" ] \
    || die "Could not find drivers/aic8800 in $repo_dir. This folder must be inside the driver clone."

  if [ -z "$COMMIT" ]; then
    COMMIT="$(git -C "$repo_dir" rev-parse HEAD)"
  fi
  COMMIT="$(git -C "$repo_dir" rev-parse --verify "$COMMIT^{commit}" 2>/dev/null)" \
    || die "Commit not found in this repository."
  say "Local source code: $repo_dir @ ${COMMIT:0:7} (branch $(git -C "$repo_dir" rev-parse --abbrev-ref HEAD))"

  if ! git -C "$repo_dir" diff --quiet HEAD -- drivers fw usb_modeswitch aic.rules 2>/dev/null; then
    warn "There are uncommitted changes in the driver. They will not be included in the package: only commit ${COMMIT:0:7}."
  fi

  mkdir -p "$RPMBUILD"/{SOURCES,SPECS,RPMS,SRPMS,BUILD,BUILDROOT}

  # Point the specs to the selected commit. The firmware snapdate includes the
  # time, so each build generates a newer version.
  local snap; snap="$(date +%Y%m%d%H%M)"
  sed -e "s|^%global commit .*|%global commit $COMMIT|" \
      -e "s|shenmintao/aic8800d80|$REPO|" \
      "$SPEC_KMOD" > "$RPMBUILD/SPECS/aic8800d80-kmod.spec"
  sed -e "s|shenmintao/aic8800d80|$REPO|" \
      "$SPEC_SRC" > "$RPMBUILD/SPECS/akmod-aic8800d80.spec"
  sed -e "s|^%global commit .*|%global commit $COMMIT|" \
      -e "s|^%global snapdate .*|%global snapdate $snap|" \
      -e "s|shenmintao/aic8800d80|$REPO|" \
      "$SPEC_FW" > "$RPMBUILD/SPECS/aic8800d80-firmware.spec"

  # The tarball comes from the local clone, using the folder name expected by the specs.
  local tarball="$RPMBUILD/SOURCES/aic8800d80-$COMMIT.tar.gz"
  say "Generating the source tarball from the local clone..."
  git -C "$repo_dir" archive --format=tar.gz --prefix="aic8800d80-$COMMIT/" \
    -o "$tarball" "$COMMIT"

  # .gitattributes may exclude files from git archive. Check essential files.
  local list; list="$(tar -tzf "$tarball")"
  grep -q "^aic8800d80-$COMMIT/drivers/aic8800/Makefile$" <<<"$list" \
    || die "The tarball does not contain drivers/aic8800/Makefile. Check .gitattributes (export-ignore)."
  grep -q "^aic8800d80-$COMMIT/aic.rules$" <<<"$list" \
    || die "The tarball does not contain aic.rules. Check .gitattributes (export-ignore)."
  grep -q "^aic8800d80-$COMMIT/fw/aic8800" <<<"$list" \
    || die "The tarball does not contain the fw/ folder. Check .gitattributes (export-ignore)."

  say "Packaging..."
  # kmod SRPM, which akmods builds on the system.
  rpmbuild -bs "$RPMBUILD/SPECS/aic8800d80-kmod.spec"
  cp -f "$(latest_file "$RPMBUILD/SRPMS" 'aic8800d80-kmod-*.src.rpm')" \
        "$RPMBUILD/SOURCES/aic8800d80-kmod.src.rpm"
  # Source-only package that places the SRPM in /usr/src/akmods.
  rpmbuild -bb "$RPMBUILD/SPECS/akmod-aic8800d80.spec"
  # Firmware, udev rules, and usb_modeswitch.
  rpmbuild -bb "$RPMBUILD/SPECS/aic8800d80-firmware.spec"
  say "Packages written to $RPMBUILD/RPMS/noarch/"
}

# ------------------------------------------------------------------------------
# Install: dnf, build with akmods, and help reconnect the adapter
# ------------------------------------------------------------------------------

write_reload() {
  say "Installing the hot-plug reconnect helper..."

  sudo tee "$RELOAD_BIN" >/dev/null <<'RELOAD'
#!/usr/bin/env bash
# Reload the AIC8800 driver after reconnecting the adapter if Wi-Fi is unavailable.
set -u
STAMP=/run/aic8800-reload.stamp

# Protection: ignore events for 60 seconds after the previous run.
now="$(date +%s)"
last="$(cat "$STAMP" 2>/dev/null || echo 0)"
[ $((now - last)) -lt 60 ] && exit 0
echo "$now" > "$STAMP"

wifi_dev() { ls /sys/class/net 2>/dev/null | grep '^wl' | head -1; }
wifi_ok() {
  local dev; dev="$(wifi_dev)"
  [ -n "$dev" ] || return 1
  ip link set "$dev" up 2>/dev/null || true
  if command -v iw >/dev/null; then
    iw dev "$dev" scan 2>/dev/null | grep -q '^BSS '
  else
    return 0
  fi
}

wifi_ok && exit 0

sleep 3
rmmod aic8800_fdrv aic_load_fw 2>/dev/null || true
modprobe aic8800_fdrv 2>/dev/null || true

for _ in $(seq 1 16); do [ -n "$(wifi_dev)" ] && break; sleep 1; done
systemctl restart wpa_supplicant || true
sleep 3
systemctl restart NetworkManager || true
sleep 8

if wifi_ok; then
  echo "[aic8800-reload] Wi-Fi is usable"
else
  echo "[aic8800-reload] Wi-Fi is still unusable. See: journalctl -k -b 0 | grep -i aic"
fi
exit 0
RELOAD
  sudo chmod 755 "$RELOAD_BIN"

  sudo tee "/etc/systemd/system/$RELOAD_UNIT" >/dev/null <<UNIT
[Unit]
Description=Reload AIC8800 driver after hot-plug

[Service]
Type=oneshot
ExecStart=$RELOAD_BIN
UNIT

  sudo tee "$RELOAD_RULE" >/dev/null <<'RULE'
ACTION=="add", SUBSYSTEM=="usb", ATTR{idVendor}=="a69c", ATTR{idProduct}=="8d80", RUN+="/usr/bin/systemctl --no-block start aic8800-reload.service"
RULE

  sudo systemctl daemon-reload
  sudo udevadm control --reload
}

do_install() {
  check_key

  local fw src kver
  fw="$(latest_file "$RPMBUILD/RPMS/noarch" 'aic8800d80-firmware-*.rpm')"
  src="$(latest_file "$RPMBUILD/RPMS/noarch" 'akmod-aic8800d80-*.rpm')"
  [ -n "$fw" ] && [ -n "$src" ] || die "Packages not found. Run: bash $0 build"
  kver="$(uname -r)"

  say "Installing dependencies and packages with dnf..."
  sudo dnf install -y akmods gcc make elfutils-libelf-devel "kernel-devel-$kver" "$fw" "$src"

  say "Building and signing the module for $kver (this may take several minutes)..."
  sudo akmods --force --kernels "$kver" --akmod aic8800d80 \
    || warn "akmods returned an error. See /var/cache/akmods/aic8800d80/*.failed.log"

  # If akmods did not install the RPM itself, install the generated RPM.
  if ! kmod_present; then
    local rpm_file
    rpm_file="$(sudo find /var/cache/akmods/aic8800d80 -maxdepth 1 -name 'kmod-aic8800d80-*.rpm' \
      -printf '%T@ %p\n' 2>/dev/null | sort -nr | head -1 | cut -d' ' -f2- || true)"
    [ -n "$rpm_file" ] || die "No kmod was generated. See /var/cache/akmods/aic8800d80/*.failed.log"
    say "Installing $(basename "$rpm_file")..."
    sudo dnf install -y "$rpm_file"
  fi

  kmod_present || die "The module is not installed for $kver."

  sudo depmod -a "$kver" || true
  sudo modprobe aic8800_fdrv || warn "modprobe failed. See: sudo dmesg | tail -30"

  write_reload
  sudo udevadm trigger --subsystem-match=usb --action=add || true

  say "Done. Check with: bash $0 status"
  say "If Wi-Fi does not appear, unplug and reconnect the adapter or reboot."
}

# ------------------------------------------------------------------------------
# Status and removal
# ------------------------------------------------------------------------------

do_status() {
  local kv; kv="$(uname -r)"
  echo "Kernel: $kv"
  printf '%-26s %s\n' "firmware package:" \
    "$(rpm -q aic8800d80-firmware 2>/dev/null || echo 'not installed')"
  printf '%-26s %s\n' "source package:" \
    "$(rpm -q akmod-aic8800d80 2>/dev/null || echo 'not installed')"
  printf '%-26s %s\n' "module for this kernel:" \
    "$(kmod_present && echo installed || echo 'not installed')"
  printf '%-26s %s\n' "signing key:" \
    "$(sudo test -r "$AKMODS_PRIV" && echo present || echo MISSING)"
  printf '%-26s %s\n' "loaded module:" \
    "$(lsmod | awk '{print $1}' | grep -c '^aic8800_fdrv$' || true)"
  printf '%-26s %s\n' "signed by:" \
    "$(modinfo -F signer aic8800_fdrv 2>/dev/null || echo '-')"
  printf '%-26s %s\n' "chip_mcu_id (dmesg):" \
    "$(sudo dmesg 2>/dev/null | grep -o 'chip_mcu_id=[0-9]*' | tail -1 || true)"
  echo "Wi-Fi interfaces: $(ls /sys/class/net | grep '^wl' || echo none)"
}

do_remove() {
  sudo rmmod aic8800_fdrv aic_zlp_quirk aic_load_fw 2>/dev/null || true
  sudo rm -f "/etc/systemd/system/$RELOAD_UNIT" "$RELOAD_BIN" "$RELOAD_RULE" "$RELOAD_STAMP"
  sudo systemctl daemon-reload
  sudo udevadm control --reload

  local rm_pkgs=() p
  for p in aic8800d80-firmware akmod-aic8800d80; do
    if rpm -q "$p" >/dev/null 2>&1; then rm_pkgs+=("$p"); fi
  done
  while read -r p; do
    if [ -n "$p" ]; then rm_pkgs+=("$p"); fi
  done < <(rpm -qa --qf '%{NAME}\n' | grep '^kmod-aic8800d80' || true)
  if [ "${#rm_pkgs[@]}" -gt 0 ]; then
    sudo dnf remove -y "${rm_pkgs[@]}"
  fi

  sudo rm -rf /var/cache/akmods/aic8800d80
  say "Removed. The akmods key (also used by NVIDIA) was left untouched."
}

# ------------------------------------------------------------------------------
# Dispatch
# ------------------------------------------------------------------------------

case "${1:-all}" in
  all)     do_build; do_install ;;
  build)   do_build ;;
  install) do_install ;;
  status)  do_status ;;
  remove)  do_remove ;;
  *)       echo "Usage: $0 {all|build|install|status|remove}"; exit 1 ;;
esac
