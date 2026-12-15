#!/bin/bash
#
# Build, install, verify, and remove the Fedora akmods packaging for AIC8800D80.
#
# Usage:
#   sudo ./fedora/aic8800-fedora.sh install [--kernel <kver>]
#   ./fedora/aic8800-fedora.sh build [--output-dir <dir>]
#   sudo ./fedora/aic8800-fedora.sh uninstall
#   ./fedora/aic8800-fedora.sh status [--kernel <kver>]

set -euo pipefail

FEDORA_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${FEDORA_DIR}/.." && pwd)"
readonly FEDORA_DIR REPO_DIR

readonly AKMODS_SRC_DIR="${AIC8800_AKMODS_SRC_DIR:-/usr/src/akmods}"
readonly AKMODS_CACHE_DIR="${AIC8800_AKMODS_CACHE_DIR:-/var/cache/akmods/aic8800d80}"
readonly AKMODS_PKI_CERT="${AIC8800_AKMODS_PKI_CERT:-/etc/pki/akmods/certs/public_key.der}"
readonly SYS_MODULE_DIR="${AIC8800_SYS_MODULE_DIR:-/sys/module}"
readonly EFI_VARS_DIR="${AIC8800_EFI_VARS_DIR:-/sys/firmware/efi/efivars}"
readonly KERNELS_DIR="${AIC8800_KERNELS_DIR:-/usr/src/kernels}"
readonly MODULES_DIR="${AIC8800_MODULES_DIR:-/lib/modules}"
readonly -a DRIVER_MODULES=(aic8800_fdrv aic_load_fw aic_zlp_quirk)
readonly -a UNLOAD_ORDER=(aic8800_fdrv aic_zlp_quirk aic_load_fw)
WORK_DIR=""

cleanup_work_dir() {
    if [ -n "${WORK_DIR:-}" ] && [ -d "$WORK_DIR" ]; then
        rm -rf -- "$WORK_DIR"
    fi
}

info()  { printf '[INFO] %s\n' "$*"; }
warn()  { printf '[WARNING] %s\n' "$*" >&2; }
error() { printf '[ERROR] %s\n' "$*" >&2; }
die()   { error "$*"; exit 1; }

usage() {
    cat <<'EOF'
Usage:
  sudo ./fedora/aic8800-fedora.sh install [--kernel <kver>]
  ./fedora/aic8800-fedora.sh build [--output-dir <dir>]
  sudo ./fedora/aic8800-fedora.sh uninstall
  ./fedora/aic8800-fedora.sh status [--kernel <kver>]

Commands:
  install     Build RPMs from the local checkout, install them, run akmods,
              and verify that the new kmod RPM and signed modules are installed.
  build       Build the firmware RPM, kmod SRPM, and akmod RPM without installing.
  uninstall   Unload modules, remove all aic8800d80/akmod/kmod RPMs, and clean
              akmods cache files.
  status      Show installed packages, module files, signing, and Secure Boot status.
EOF
}

require_root() {
    if [ "${EUID:-$(id -u)}" -ne 0 ] && [ "${AIC8800_ASSUME_ROOT:-0}" != "1" ]; then
        die "This command must be run as root (use sudo)."
    fi
}

normalize_epoch() {
    local epoch="${1:-}"
    if [ -z "$epoch" ] || [ "$epoch" = "(none)" ]; then
        printf '0'
    else
        printf '%s' "$epoch"
    fi
}

rpm_query_evr() {
    local mode="$1" target="$2" raw epoch ver_rel
    if [ "$mode" = "file" ]; then
        raw=$(rpm -qp --qf '%{EPOCH}|%{VERSION}-%{RELEASE}' "$target" 2>/dev/null) || return 1
    else
        raw=$(rpm -q --qf '%{EPOCH}|%{VERSION}-%{RELEASE}' "$target" 2>/dev/null) || return 1
    fi
    epoch=$(normalize_epoch "${raw%%|*}")
    ver_rel="${raw#*|}"
    printf '%s:%s' "$epoch" "$ver_rel"
}

akmods_verrel_from_srpm() {
    local srpm="$1" ver_rel
    ver_rel=$(rpm -qp --qf '%{VERSION}-%{RELEASE}' "$srpm" 2>/dev/null) || return 1
    # Match /usr/bin/akmods log naming: strip .fcN/.elN/.lvnN dist tag.
    printf '%s' "$ver_rel" | sed 's!\.\(fc\|el\|lvn\)[0-9]*!!g'
}

secure_boot_enabled() {
    if command -v mokutil >/dev/null 2>&1; then
        if mokutil --sb-state 2>/dev/null | grep -qi "SecureBoot enabled"; then
            return 0
        fi
    fi
    local sb_files=("${EFI_VARS_DIR}"/SecureBoot-*)
    if [ -f "${sb_files[0]}" ]; then
        local sb_value
        sb_value=$(od -An -t u1 "${sb_files[0]}" 2>/dev/null | awk '{print $NF}')
        if [ "$sb_value" = "1" ]; then
            return 0
        fi
    fi
    return 1
}

check_dkms_conflict() {
    local kver="$1"
    if command -v dkms >/dev/null 2>&1; then
        if dkms status 2>/dev/null | grep -q '^aic8800/'; then
            die "DKMS registration 'aic8800' is still present. Run 'sudo ./uninstall.sh' before switching to Fedora akmods."
        fi
    fi
    local mod
    for mod in "${DRIVER_MODULES[@]}"; do
        if compgen -G "${MODULES_DIR}/${kver}/updates/dkms/${mod}.ko*" >/dev/null; then
            die "DKMS module found under ${MODULES_DIR}/${kver}/updates/dkms/${mod}.ko*. Run 'sudo ./uninstall.sh' first."
        fi
    done
}

ensure_build_tools() {
    local tool
    for tool in rpmbuild tar gzip sed; do
        command -v "$tool" >/dev/null 2>&1 || die "Required build tool not found: $tool"
    done
    if ! command -v kmodtool >/dev/null 2>&1; then
        die "kmodtool not found. Install 'kmodtool' and 'rpm-build' first."
    fi
}

ensure_install_dependencies() {
    local kver="$1"
    local -a missing_pkgs=()

    command -v rpmbuild >/dev/null 2>&1 || missing_pkgs+=(rpm-build)
    command -v kmodtool >/dev/null 2>&1 || missing_pkgs+=(kmodtool)
    command -v akmods >/dev/null 2>&1 || missing_pkgs+=(akmods)
    command -v gcc >/dev/null 2>&1 || missing_pkgs+=(gcc)
    command -v make >/dev/null 2>&1 || missing_pkgs+=(make)
    command -v mokutil >/dev/null 2>&1 || missing_pkgs+=(mokutil)
    command -v usb_modeswitch >/dev/null 2>&1 || missing_pkgs+=(usb_modeswitch)
    command -v eject >/dev/null 2>&1 || missing_pkgs+=(util-linux)

    if [ ! -r "${KERNELS_DIR}/${kver}/Makefile" ] && [ ! -r "${MODULES_DIR}/${kver}/build/Makefile" ]; then
        missing_pkgs+=("kernel-devel-uname-r == ${kver}")
    fi

    if [ "${#missing_pkgs[@]}" -gt 0 ]; then
        info "Installing required packages: ${missing_pkgs[*]}"
        dnf install -y "${missing_pkgs[@]}"
    fi
}

resolve_source_metadata() {
    if command -v git >/dev/null 2>&1 && git -C "$REPO_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
        COMMIT=$(git -C "$REPO_DIR" rev-parse HEAD)
        SNAPDATE=$(git -C "$REPO_DIR" show -s --format=%cd --date=format:%Y%m%d HEAD)
    else
        COMMIT=$(sed -nE 's/.*commit ([0-9a-f]{7,40}).*/\1/p' "${FEDORA_DIR}/aic8800d80-firmware.spec" | head -n1)
        SNAPDATE=$(sed -nE 's/.*snapdate ([0-9]{8}).*/\1/p' "${FEDORA_DIR}/aic8800d80-firmware.spec" | head -n1)
    fi
    RELEASE_NUM="${AIC8800_RELEASE_NUM:-1}"
}

create_source_tarball() {
    local dest_tar="$1"
    tar --exclude=.git --exclude='fedora/*.rpm' --exclude='fedora/*.tar.gz' \
        -C "$REPO_DIR" --transform="s,^\.,aic8800d80-${COMMIT}," \
        -czf "$dest_tar" .
}

prepare_spec() {
    local src_spec="$1" dest_spec="$2"
    sed -E \
        -e "s|^%\\{!\\?commit:%global commit .*\\}|%global commit ${COMMIT}|" \
        -e "s|^%\\{!\\?snapdate:%global snapdate .*\\}|%global snapdate ${SNAPDATE}|" \
        -e "s|^%\\{!\\?release_num:%global release_num .*\\}|%global release_num ${RELEASE_NUM}|" \
        "$src_spec" > "$dest_spec"
}

build_packages() {
    local topdir="$1"
    mkdir -p "${topdir}"/{BUILD,BUILDROOT,RPMS,SOURCES,SPECS,SRPMS,tmp}

    resolve_source_metadata
    local tarball="${topdir}/SOURCES/aic8800d80-${COMMIT}.tar.gz"
    info "Creating source archive for commit ${COMMIT:0:7} (snapdate ${SNAPDATE})"
    create_source_tarball "$tarball"

    # Stamp commit/snapdate/release_num into temporary spec copies so that
    # aic8800d80-kmod.src.rpm embeds them when rebuilt later by akmodsbuild.
    local fw_spec="${topdir}/SPECS/aic8800d80-firmware.spec"
    local kmod_spec="${topdir}/SPECS/aic8800d80-kmod.spec"
    local akmod_spec="${topdir}/SPECS/akmod-aic8800d80.spec"
    prepare_spec "${FEDORA_DIR}/aic8800d80-firmware.spec" "$fw_spec"
    prepare_spec "${FEDORA_DIR}/aic8800d80-kmod.spec" "$kmod_spec"
    prepare_spec "${FEDORA_DIR}/akmod-aic8800d80.spec" "$akmod_spec"

    local -a rpm_defs=(
        --define "_topdir ${topdir}"
        --define "_tmppath ${topdir}/tmp"
    )

    info "Building aic8800d80-firmware RPM"
    rpmbuild "${rpm_defs[@]}" -bb "$fw_spec"

    info "Building aic8800d80-kmod SRPM"
    rpmbuild "${rpm_defs[@]}" -bs "$kmod_spec"

    local kmod_srpm
    kmod_srpm=$(find "${topdir}/SRPMS" -maxdepth 1 -name 'aic8800d80-kmod-*.src.rpm' | head -n1)
    [ -n "$kmod_srpm" ] || die "Failed to locate built aic8800d80-kmod SRPM"
    cp -f "$kmod_srpm" "${topdir}/SOURCES/aic8800d80-kmod.src.rpm"

    info "Building akmod-aic8800d80 RPM"
    rpmbuild "${rpm_defs[@]}" -bb "$akmod_spec"

    BUILT_FIRMWARE_RPM=$(find "${topdir}/RPMS" -name 'aic8800d80-firmware-*.rpm' | head -n1)
    BUILT_AKMOD_RPM=$(find "${topdir}/RPMS" -name 'akmod-aic8800d80-*.rpm' | head -n1)
    BUILT_KMOD_SRPM="$kmod_srpm"

    [ -n "$BUILT_FIRMWARE_RPM" ] || die "Failed to locate built aic8800d80-firmware RPM"
    [ -n "$BUILT_AKMOD_RPM" ] || die "Failed to locate built akmod-aic8800d80 RPM"
}

preflight_build_kmod() {
    local topdir="$1" kmod_srpm="$2" kver="$3"
    local preflight_dir="${topdir}/preflight"
    local preflight_log="${topdir}/preflight-kmod.log"
    mkdir -p "${preflight_dir}"/{BUILD,BUILDROOT,RPMS,SOURCES,SPECS,SRPMS,tmp}

    info "Test-building kmod SRPM for ${kver} before replacing installed packages..."
    if ! rpmbuild \
            --define "_topdir ${preflight_dir}" \
            --define "_tmppath ${preflight_dir}/tmp" \
            --define "kernels ${kver}" \
            --rebuild "$kmod_srpm" > "$preflight_log" 2>&1; then
        error "Preflight kmod build failed for kernel ${kver}. Existing firmware, akmod, and kmod packages were not modified."
        error "Preflight build log (last 30 lines):"
        tail -n 30 "$preflight_log" >&2 || true
        return 1
    fi
    info "Preflight kmod build succeeded for ${kver}."
}

ensure_signing_key() {
    if ! secure_boot_enabled; then
        return 0
    fi
    if [ ! -r "$AKMODS_PKI_CERT" ] && command -v kmodgenca >/dev/null 2>&1; then
        info "Generating akmods MOK signing keypair with kmodgenca"
        kmodgenca -a
    fi
}

install_base_rpms() {
    local fw_rpm="$1" akmod_rpm="$2"
    local fw_target akmod_target fw_installed akmod_installed

    fw_target=$(rpm_query_evr file "$fw_rpm") || die "Failed to inspect $fw_rpm"
    akmod_target=$(rpm_query_evr file "$akmod_rpm") || die "Failed to inspect $akmod_rpm"
    fw_installed=$(rpm_query_evr db aic8800d80-firmware 2>/dev/null || true)
    akmod_installed=$(rpm_query_evr db akmod-aic8800d80 2>/dev/null || true)

    if [ "$fw_installed" = "$fw_target" ] && [ "$akmod_installed" = "$akmod_target" ]; then
        info "Reinstalling aic8800d80-firmware and akmod-aic8800d80 (${fw_target})"
        dnf reinstall -y "$fw_rpm" "$akmod_rpm"
    else
        info "Installing aic8800d80-firmware and akmod-aic8800d80 (${fw_target})"
        dnf install -y "$fw_rpm" "$akmod_rpm"
    fi
}

print_akmods_failure_log() {
    local failed_log="$1"
    if [ -f "$failed_log" ]; then
        error "akmods build log: ${failed_log}"
        tail -n 30 "$failed_log" >&2 || true
    elif [ -f "${AKMODS_CACHE_DIR}/.last.log" ]; then
        error "akmods last log: ${AKMODS_CACHE_DIR}/.last.log"
        tail -n 30 "${AKMODS_CACHE_DIR}/.last.log" >&2 || true
    fi
}

build_and_verify_kmod() {
    local kver="$1"
    local kmod_latest="${AKMODS_SRC_DIR}/aic8800d80-kmod.latest"
    [ -r "$kmod_latest" ] || die "Missing akmods source RPM link: ${kmod_latest}"

    local expected_evr akmods_verrel
    expected_evr=$(rpm_query_evr file "$kmod_latest") || die "Failed to read EVR from ${kmod_latest}"
    akmods_verrel=$(akmods_verrel_from_srpm "$kmod_latest") || die "Failed to read version-release from ${kmod_latest}"

    local kmod_pkg="kmod-aic8800d80-${kver}"
    local prev_evr=""
    prev_evr=$(rpm_query_evr db "$kmod_pkg" 2>/dev/null || true)

    local -a akmods_args=(--force --kernels "$kver" --akmod aic8800d80)
    if [ "$prev_evr" = "$expected_evr" ]; then
        akmods_args+=(--rebuild)
    fi

    local build_log="${AKMODS_CACHE_DIR}/${akmods_verrel}-for-${kver}.log"
    local failed_log="${AKMODS_CACHE_DIR}/${akmods_verrel}-for-${kver}.failed.log"
    rm -f "$build_log" "$failed_log"

    local pre_build_epoch
    pre_build_epoch=$(date +%s)

    info "Building kernel modules for ${kver} via akmods (${expected_evr})"
    # /usr/bin/akmods exits 0 even when akmodsbuild fails, so never rely on its exit status alone.
    akmods "${akmods_args[@]}" || true

    local failure_reason=""
    if [ -f "$failed_log" ]; then
        failure_reason="akmods reported a build/install failure (${failed_log})."
    elif [ ! -f "$build_log" ]; then
        failure_reason="akmods did not produce expected success log (${build_log})."
    else
        local installed_evr="" installed_buildtime=""
        installed_evr=$(rpm_query_evr db "$kmod_pkg" 2>/dev/null || true)
        installed_buildtime=$(rpm -q --qf '%{BUILDTIME}' "$kmod_pkg" 2>/dev/null || true)

        if [ -z "$installed_evr" ]; then
            failure_reason="${kmod_pkg} is not installed after running akmods."
        elif [ "$installed_evr" != "$expected_evr" ]; then
            failure_reason="${kmod_pkg} is at ${installed_evr}, expected ${expected_evr}."
        elif ! [[ "$installed_buildtime" =~ ^[0-9]+$ ]] || [ "$installed_buildtime" -lt "$pre_build_epoch" ]; then
            failure_reason="${kmod_pkg} (${installed_evr}) was not rebuilt during this run (buildtime ${installed_buildtime:-unknown} < ${pre_build_epoch})."
        fi
    fi

    if [ -n "$failure_reason" ]; then
        error "Building/installing the new kmod (${expected_evr}) for ${kver} failed: ${failure_reason}"
        local remaining_evr=""
        remaining_evr=$(rpm_query_evr db "$kmod_pkg" 2>/dev/null || true)
        if [ -n "$remaining_evr" ]; then
            warn "An older/existing module package (${kmod_pkg} ${remaining_evr}) remains installed, but the new build failed."
        fi
        print_akmods_failure_log "$failed_log"
        return 1
    fi

    local sb_active=0
    if secure_boot_enabled; then
        sb_active=1
    fi

    local mod mod_path owner signer
    for mod in "${DRIVER_MODULES[@]}"; do
        mod_path=$(modinfo -k "$kver" -n "$mod" 2>/dev/null || true)
        if [ -z "$mod_path" ]; then
            die "Module ${mod} was not found for kernel ${kver} after installation."
        fi
        owner=$(rpm -qf "$mod_path" 2>/dev/null || true)
        case "$owner" in
            "${kmod_pkg}-"*) ;;
            *) die "Module ${mod} (${mod_path}) is owned by '${owner:-untracked}', expected '${kmod_pkg}'." ;;
        esac
        if [ "$sb_active" -eq 1 ]; then
            signer=$(modinfo -k "$kver" -F signer "$mod" 2>/dev/null || true)
            if [ -z "$signer" ]; then
                die "Secure Boot is enabled, but ${mod} (${mod_path}) is unsigned."
            fi
        fi
    done

    info "Verified ${kmod_pkg} (${expected_evr}) and kernel modules for ${kver}."
}

print_post_install_notes() {
    if secure_boot_enabled && [ -r "$AKMODS_PKI_CERT" ]; then
        if command -v mokutil >/dev/null 2>&1; then
            if mokutil --test-key "$AKMODS_PKI_CERT" >/dev/null 2>&1; then
                warn "Secure Boot is enabled and ${AKMODS_PKI_CERT} is not yet enrolled in MOK."
                warn "Enroll it with: sudo mokutil --import ${AKMODS_PKI_CERT}"
                warn "Then reboot and complete enrollment in the MOK Manager screen."
            fi
        fi
    fi
    info "Reloading udev rules..."
    udevadm control --reload-rules >/dev/null 2>&1 || true
}

cmd_build() {
    local out_dir=""
    while [ "$#" -gt 0 ]; do
        case "$1" in
            --output-dir)
                [ "$#" -ge 2 ] || die "Missing value for --output-dir"
                out_dir="$2"
                shift 2
                ;;
            -h|--help)
                usage
                exit 0
                ;;
            *)
                die "Unknown option for build: $1"
                ;;
        esac
    done

    ensure_build_tools
    WORK_DIR=$(mktemp -d "${TMPDIR:-/tmp}/aic8800-fedora-build.XXXXXX")
    trap cleanup_work_dir EXIT

    build_packages "$WORK_DIR"

    if [ -n "$out_dir" ]; then
        mkdir -p "$out_dir"
        cp -f "$BUILT_FIRMWARE_RPM" "$BUILT_AKMOD_RPM" "$BUILT_KMOD_SRPM" "$out_dir/"
        info "Artifacts saved to ${out_dir}:"
        ls -1 "$out_dir"/aic8800d80-*.rpm "$out_dir"/akmod-aic8800d80-*.rpm
    else
        info "Built:"
        printf '  %s\n' "$BUILT_FIRMWARE_RPM" "$BUILT_AKMOD_RPM" "$BUILT_KMOD_SRPM"
        trap - EXIT
        info "Build directory kept at ${WORK_DIR}"
        WORK_DIR=""
    fi
}

cmd_install() {
    local kver
    kver=$(uname -r)
    while [ "$#" -gt 0 ]; do
        case "$1" in
            --kernel)
                [ "$#" -ge 2 ] || die "Missing value for --kernel"
                kver="$2"
                shift 2
                ;;
            -h|--help)
                usage
                exit 0
                ;;
            *)
                die "Unknown option for install: $1"
                ;;
        esac
    done

    require_root
    check_dkms_conflict "$kver"
    ensure_install_dependencies "$kver"
    ensure_build_tools

    WORK_DIR=$(mktemp -d "${TMPDIR:-/tmp}/aic8800-fedora-install.XXXXXX")
    trap cleanup_work_dir EXIT

    build_packages "$WORK_DIR"
    preflight_build_kmod "$WORK_DIR" "$BUILT_KMOD_SRPM" "$kver"
    ensure_signing_key
    install_base_rpms "$BUILT_FIRMWARE_RPM" "$BUILT_AKMOD_RPM"
    build_and_verify_kmod "$kver"
    print_post_install_notes
    info "Installation complete."
}

cmd_uninstall() {
    while [ "$#" -gt 0 ]; do
        case "$1" in
            -h|--help)
                usage
                exit 0
                ;;
            *)
                die "Unknown option for uninstall: $1"
                ;;
        esac
    done

    require_root

    info "Unloading kernel modules if active..."
    local mod
    for mod in "${UNLOAD_ORDER[@]}"; do
        if [ -d "${SYS_MODULE_DIR}/${mod}" ]; then
            modprobe -r "$mod" || warn "Could not unload ${mod}; it will be cleared on reboot."
        fi
    done

    local -a installed_pkgs=()
    mapfile -t installed_pkgs < <(rpm -qa 'aic8800d80*' 'akmod-aic8800d80*' 'kmod-aic8800d80*' 2>/dev/null | sort -u)

    if [ "${#installed_pkgs[@]}" -eq 0 ]; then
        info "No aic8800d80 Fedora packages are installed."
    else
        info "Removing packages: ${installed_pkgs[*]}"
        dnf remove -y "${installed_pkgs[@]}"
    fi

    local -a leftover_pkgs=()
    mapfile -t leftover_pkgs < <(rpm -qa 'aic8800d80*' 'akmod-aic8800d80*' 'kmod-aic8800d80*' 2>/dev/null | sort -u)
    if [ "${#leftover_pkgs[@]}" -gt 0 ]; then
        die "Packages remain installed after removal: ${leftover_pkgs[*]}"
    fi

    if [ -d "$AKMODS_CACHE_DIR" ]; then
        info "Removing akmods cache directory: ${AKMODS_CACHE_DIR}"
        rm -rf "$AKMODS_CACHE_DIR"
    fi

    udevadm control --reload-rules >/dev/null 2>&1 || true
    info "Removal complete."
}

cmd_status() {
    local kver
    kver=$(uname -r)
    while [ "$#" -gt 0 ]; do
        case "$1" in
            --kernel)
                [ "$#" -ge 2 ] || die "Missing value for --kernel"
                kver="$2"
                shift 2
                ;;
            -h|--help)
                usage
                exit 0
                ;;
            *)
                die "Unknown option for status: $1"
                ;;
        esac
    done

    printf 'Target kernel: %s\n' "$kver"
    printf '\nInstalled packages:\n'
    rpm -qa 'aic8800d80*' 'akmod-aic8800d80*' 'kmod-aic8800d80*' 2>/dev/null | sort || true

    printf '\nModules for %s:\n' "$kver"
    local mod mod_path signer loaded
    for mod in "${DRIVER_MODULES[@]}"; do
        mod_path=$(modinfo -k "$kver" -n "$mod" 2>/dev/null || true)
        signer=$(modinfo -k "$kver" -F signer "$mod" 2>/dev/null || true)
        loaded="no"
        [ -d "${SYS_MODULE_DIR}/${mod}" ] && loaded="yes"
        printf '  %s: path=%s signer=%s loaded=%s\n' \
            "$mod" "${mod_path:-missing}" "${signer:-unsigned}" "$loaded"
    done

    printf '\nSecure Boot: '
    if secure_boot_enabled; then
        printf 'enabled\n'
    else
        printf 'disabled or unavailable\n'
    fi
}

main() {
    local cmd="${1:-install}"
    case "$cmd" in
        install|build|uninstall|status)
            shift
            ;;
        remove)
            cmd="uninstall"
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        --*)
            # Allow `aic8800-fedora.sh --kernel ...` to default to install.
            cmd="install"
            ;;
        *)
            die "Unknown command: $cmd (use --help for usage)"
            ;;
    esac

    case "$cmd" in
        install)   cmd_install "$@" ;;
        build)     cmd_build "$@" ;;
        uninstall) cmd_uninstall "$@" ;;
        status)    cmd_status "$@" ;;
    esac
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
    main "$@"
fi
