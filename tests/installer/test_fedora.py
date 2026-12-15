#!/usr/bin/env python3
"""Regression tests for fedora/aic8800-fedora.sh with mocked system tools.

Usage: python3 tests/installer/test_fedora.py
Runs as a normal user without modifying system packages or kernel modules.
"""

from pathlib import Path
import os
import shlex
import shutil
import subprocess
import tempfile
import textwrap
import time
import unittest


REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "fedora" / "aic8800-fedora.sh"
HOST_TOOLS = ("bash", "awk", "cat", "cp", "date", "dirname", "find", "grep",
              "gzip", "head", "id", "ln", "ls", "mkdir", "mktemp", "od", "rm",
              "sed", "sort", "tail", "tar", "touch", "uname")


class FedoraInstallerTests(unittest.TestCase):
    def setUp(self):
        if os.geteuid() == 0:
            self.fail("run as a normal user, not root")
        temp = tempfile.TemporaryDirectory(prefix="aic-fedora-test-")
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.root = base / "root"
        self.stubs = base / "stubs"
        self.state = base / "state"
        self.calls = base / "calls.log"
        for d in (self.root, self.stubs, self.state,
                  self.root / "usr/src/akmods",
                  self.root / "var/cache/akmods/aic8800d80",
                  self.root / "sys/module",
                  self.root / "sys/firmware/efi/efivars",
                  self.root / "etc/pki/akmods/certs",
                  self.root / "usr/src/kernels/7.3.7-300.fc45.x86_64"):
            d.mkdir(parents=True, exist_ok=True)
        (self.root / "usr/src/kernels/7.3.7-300.fc45.x86_64/Makefile").write_text("", encoding="utf-8")
        (self.root / "etc/pki/akmods/certs/public_key.der").write_text("cert", encoding="utf-8")
        self.calls.touch()

        for tool in HOST_TOOLS:
            resolved = shutil.which(tool)
            if resolved:
                (self.stubs / tool).symlink_to(resolved)

        self.kver = "7.3.7-300.fc45.x86_64"
        self.new_ver = "1.0.0^20261203git12ee411"
        self.new_rel = "1.fc45"
        self.new_verrel = f"{self.new_ver}-1"
        self.old_ver = "1.0.0^20261112git1a2ce4e"
        self.old_rel = "1.fc45"
        self.install_default_stubs()

    def stub(self, name, body):
        path = self.stubs / name
        if path.is_symlink():
            path.unlink()
        path.write_text(
            "#!/bin/bash\n"
            f'printf "%s\\n" "{name} $*" >> {shlex.quote(str(self.calls))}\n'
            + textwrap.dedent(body) + "\n",
            encoding="utf-8",
        )
        path.chmod(0o755)

    def install_default_stubs(self):
        self.stub("uname", f'echo "{self.kver}"')
        self.stub("gcc", "exit 0")
        self.stub("make", "exit 0")
        self.stub("kmodtool", "exit 0")
        self.stub("usb_modeswitch", "exit 0")
        self.stub("eject", "exit 0")
        self.stub("kmodgenca", "exit 0")
        self.stub("udevadm", "exit 0")
        self.stub("modprobe", "exit 0")
        self.stub("dkms", "exit 0")
        self.stub("mokutil", 'if [ "$1" = "--sb-state" ]; then echo "SecureBoot disabled"; fi\nexit 1')

        # rpmbuild creates dummy RPM/SRPM files matching the spec EVR.
        self.stub("rpmbuild", f"""
topdir=""
mode=""
spec=""
while [ $# -gt 0 ]; do
    case "$1" in
        --define)
            case "$2" in
                _topdir\\ *) topdir="${{2#_topdir }}" ;;
            esac
            shift 2 ;;
        -bb|-bs) mode="$1"; spec="$2"; shift 2 ;;
        *) shift ;;
    esac
done
if [ "$mode" = "-bb" ] && [[ "$spec" == *firmware.spec ]]; then
    touch "$topdir/RPMS/aic8800d80-firmware-{self.new_ver}-{self.new_rel}.noarch.rpm"
elif [ "$mode" = "-bs" ] && [[ "$spec" == *kmod.spec ]]; then
    touch "$topdir/SRPMS/aic8800d80-kmod-{self.new_ver}-{self.new_rel}.src.rpm"
elif [ "$mode" = "-bb" ] && [[ "$spec" == *akmod-aic8800d80.spec ]]; then
    touch "$topdir/RPMS/akmod-aic8800d80-{self.new_ver}-{self.new_rel}.noarch.rpm"
fi
""")

        state_dir = shlex.quote(str(self.state))
        akmods_src = shlex.quote(str(self.root / "usr/src/akmods"))
        cache_dir = shlex.quote(str(self.root / "var/cache/akmods/aic8800d80"))

        self.stub("dnf", f"""
cmd="$1"
shift
if [ "$cmd" = "install" ] || [ "$cmd" = "reinstall" ]; then
    for arg in "$@"; do
        case "$arg" in
            *aic8800d80-firmware*)
                printf '1|{self.new_ver}-{self.new_rel}\\n' > {state_dir}/pkg_fw
                ;;
            *akmod-aic8800d80*)
                printf '1|{self.new_ver}-{self.new_rel}\\n' > {state_dir}/pkg_akmod
                ln -sf aic8800d80-kmod.src.rpm {akmods_src}/aic8800d80-kmod.latest
                touch {akmods_src}/aic8800d80-kmod.src.rpm
                ;;
        esac
    done
elif [ "$cmd" = "remove" ]; then
    for arg in "$@"; do
        case "$arg" in
            aic8800d80-firmware*) rm -f {state_dir}/pkg_fw ;;
            akmod-aic8800d80*) rm -f {state_dir}/pkg_akmod ;;
            kmod-aic8800d80-*) rm -f {state_dir}/pkg_kmod ;;
        esac
    done
fi
""")

        self.stub("rpm", f"""
if [ "$1" = "-qp" ]; then
    shift
    qf=""
    if [ "$1" = "--qf" ]; then qf="$2"; shift 2; fi
    if [ "$qf" = "%{{VERSION}}-%{{RELEASE}}" ]; then
        printf '%s' "{self.new_ver}-{self.new_rel}"
    else
        printf '1|{self.new_ver}-{self.new_rel}'
    fi
    exit 0
elif [ "$1" = "-qa" ]; then
    [ -f {state_dir}/pkg_fw ] && echo "aic8800d80-firmware-{self.new_ver}-{self.new_rel}.noarch"
    [ -f {state_dir}/pkg_akmod ] && echo "akmod-aic8800d80-{self.new_ver}-{self.new_rel}.noarch"
    if [ -f {state_dir}/pkg_kmod ]; then
        evr=$(cat {state_dir}/pkg_kmod)
        echo "kmod-aic8800d80-{self.kver}-${{evr#*|}}.x86_64"
    fi
    exit 0
elif [ "$1" = "-qf" ]; then
    if [ -f {state_dir}/pkg_kmod ]; then
        evr=$(cat {state_dir}/pkg_kmod)
        echo "kmod-aic8800d80-{self.kver}-${{evr#*|}}.x86_64"
        exit 0
    fi
    exit 1
elif [ "$1" = "-q" ]; then
    shift
    qf=""
    if [ "$1" = "--qf" ]; then qf="$2"; shift 2; fi
    pkg="$1"
    case "$pkg" in
        aic8800d80-firmware)
            [ -f {state_dir}/pkg_fw ] || exit 1
            cat {state_dir}/pkg_fw
            ;;
        akmod-aic8800d80)
            [ -f {state_dir}/pkg_akmod ] || exit 1
            cat {state_dir}/pkg_akmod
            ;;
        kmod-aic8800d80-*)
            [ -f {state_dir}/pkg_kmod ] || exit 1
            if [ "$qf" = "%{{BUILDTIME}}" ]; then
                cat {state_dir}/pkg_kmod_buildtime
            else
                cat {state_dir}/pkg_kmod
            fi
            ;;
        *) exit 1 ;;
    esac
fi
""")

        self.stub("akmods", f"""
# Real /usr/bin/akmods exits 0 even on build failure.
printf '1|{self.new_ver}-{self.new_rel}\\n' > {state_dir}/pkg_kmod
date +%s > {state_dir}/pkg_kmod_buildtime
echo "akmods build succeeded" > {cache_dir}/{self.new_verrel}-for-{self.kver}.log
exit 0
""")

        self.stub("modinfo", f"""
if [ "$3" = "-n" ]; then
    echo "/lib/modules/{self.kver}/extra/aic8800d80/$4.ko.xz"
elif [ "$3" = "-F" ] && [ "$4" = "signer" ]; then
    echo "fedora_akmods_key"
fi
""")

    def run_fedora(self, *args):
        env = {
            "PATH": str(self.stubs),
            "HOME": str(self.root),
            "TMPDIR": str(self.root),
            "LANG": "C",
            "AIC8800_ASSUME_ROOT": "1",
            "AIC8800_AKMODS_SRC_DIR": str(self.root / "usr/src/akmods"),
            "AIC8800_AKMODS_CACHE_DIR": str(self.root / "var/cache/akmods/aic8800d80"),
            "AIC8800_AKMODS_PKI_CERT": str(self.root / "etc/pki/akmods/certs/public_key.der"),
            "AIC8800_SYS_MODULE_DIR": str(self.root / "sys/module"),
            "AIC8800_EFI_VARS_DIR": str(self.root / "sys/firmware/efi/efivars"),
            "AIC8800_KERNELS_DIR": str(self.root / "usr/src/kernels"),
            "AIC8800_MODULES_DIR": str(self.root / "lib/modules"),
        }
        return subprocess.run(
            ["bash", str(SCRIPT), *args],
            text=True, capture_output=True, timeout=30, env=env,
        )

    def test_fresh_install_succeeds(self):
        result = self.run_fedora("install")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Installation complete.", result.stdout)
        self.assertIn(f"Verified kmod-aic8800d80-{self.kver}", result.stdout)

    def test_preflight_build_failure_preserves_existing_firmware_akmod_and_kmod(self):
        (self.state / "pkg_fw").write_text(f"1|{self.old_ver}-{self.old_rel}\n", encoding="utf-8")
        (self.state / "pkg_akmod").write_text(f"1|{self.old_ver}-{self.old_rel}\n", encoding="utf-8")
        (self.state / "pkg_kmod").write_text(f"1|{self.old_ver}-{self.old_rel}\n", encoding="utf-8")
        (self.state / "pkg_kmod_buildtime").write_text(str(int(time.time()) - 3600), encoding="utf-8")

        self.stub("rpmbuild", f"""
topdir=""
mode=""
spec=""
while [ $# -gt 0 ]; do
    case "$1" in
        --define)
            case "$2" in
                _topdir\\ *) topdir="${{2#_topdir }}" ;;
            esac
            shift 2 ;;
        -bb|-bs|--rebuild) mode="$1"; spec="$2"; shift 2 ;;
        *) shift ;;
    esac
done
if [ "$mode" = "-bb" ] && [[ "$spec" == *firmware.spec ]]; then
    touch "$topdir/RPMS/aic8800d80-firmware-{self.new_ver}-{self.new_rel}.noarch.rpm"
elif [ "$mode" = "-bs" ] && [[ "$spec" == *kmod.spec ]]; then
    touch "$topdir/SRPMS/aic8800d80-kmod-{self.new_ver}-{self.new_rel}.src.rpm"
elif [ "$mode" = "-bb" ] && [[ "$spec" == *akmod-aic8800d80.spec ]]; then
    touch "$topdir/RPMS/akmod-aic8800d80-{self.new_ver}-{self.new_rel}.noarch.rpm"
elif [ "$mode" = "--rebuild" ]; then
    echo "error: preflight compile failure in aic8800_fdrv"
    exit 1
fi
""")
        result = self.run_fedora("install")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        combined = result.stdout + result.stderr
        self.assertIn("Existing firmware, akmod, and kmod packages were not modified", combined)
        self.assertIn("preflight compile failure in aic8800_fdrv", combined)

        calls = self.calls.read_text(encoding="utf-8").splitlines()
        self.assertFalse(any(c.startswith("dnf install ") or c.startswith("dnf reinstall ") for c in calls), calls)
        self.assertFalse(any(c.startswith("akmods ") for c in calls), calls)
        self.assertEqual((self.state / "pkg_fw").read_text(encoding="utf-8").strip(), f"1|{self.old_ver}-{self.old_rel}")
        self.assertEqual((self.state / "pkg_akmod").read_text(encoding="utf-8").strip(), f"1|{self.old_ver}-{self.old_rel}")
        self.assertEqual((self.state / "pkg_kmod").read_text(encoding="utf-8").strip(), f"1|{self.old_ver}-{self.old_rel}")

    def test_failed_akmods_build_with_older_module_installed_must_fail(self):
        # Pre-seed an older kmod package already installed on the host.
        (self.state / "pkg_kmod").write_text(f"1|{self.old_ver}-{self.old_rel}\n", encoding="utf-8")
        (self.state / "pkg_kmod_buildtime").write_text(str(int(time.time()) - 3600), encoding="utf-8")

        cache_dir = shlex.quote(str(self.root / "var/cache/akmods/aic8800d80"))
        # Simulate akmods failing to compile the new module while exiting 0 (like real /usr/bin/akmods).
        self.stub("akmods", f"""
echo "error: compile failure in aic8800_fdrv" > {cache_dir}/{self.new_verrel}-for-{self.kver}.failed.log
exit 0
""")
        result = self.run_fedora("install")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        combined = result.stdout + result.stderr
        self.assertIn("failed", combined.lower())
        self.assertIn("remains installed", combined)
        self.assertIn("compile failure in aic8800_fdrv", combined)

    def test_failed_akmods_rebuild_same_evr_fails_on_stale_buildtime(self):
        (self.state / "pkg_kmod").write_text(f"1|{self.new_ver}-{self.new_rel}\n", encoding="utf-8")
        (self.state / "pkg_kmod_buildtime").write_text(str(int(time.time()) - 3600), encoding="utf-8")

        cache_dir = shlex.quote(str(self.root / "var/cache/akmods/aic8800d80"))
        # Simulate akmods failing or not rebuilding even if log exists without updating RPM.
        self.stub("akmods", f"""
echo "stale" > {cache_dir}/{self.new_verrel}-for-{self.kver}.log
exit 0
""")
        result = self.run_fedora("install")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("was not rebuilt during this run", result.stderr)

    def test_secure_boot_unsigned_module_fails(self):
        self.stub("mokutil", 'if [ "$1" = "--sb-state" ]; then echo "SecureBoot enabled"; fi\nexit 0')
        self.stub("modinfo", f"""
if [ "$3" = "-n" ]; then
    echo "/lib/modules/{self.kver}/extra/aic8800d80/$4.ko.xz"
elif [ "$3" = "-F" ] && [ "$4" = "signer" ]; then
    exit 0
fi
""")
        result = self.run_fedora("install")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("is unsigned", result.stderr)

    def test_dkms_conflict_blocks_install(self):
        self.stub("dkms", f'if [ "$1" = "status" ]; then echo "aic8800/1.0.0, {self.kver}, x86_64: installed"; fi')
        result = self.run_fedora("install")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("uninstall.sh", result.stderr)

    def test_uninstall_unloads_removes_packages_and_cleans_cache(self):
        (self.state / "pkg_fw").write_text(f"1|{self.new_ver}-{self.new_rel}\n", encoding="utf-8")
        (self.state / "pkg_akmod").write_text(f"1|{self.new_ver}-{self.new_rel}\n", encoding="utf-8")
        (self.state / "pkg_kmod").write_text(f"1|{self.new_ver}-{self.new_rel}\n", encoding="utf-8")
        (self.root / "sys/module/aic8800_fdrv").mkdir()
        (self.root / "sys/module/aic_load_fw").mkdir()
        (self.root / "var/cache/akmods/aic8800d80/sample.log").write_text("log", encoding="utf-8")

        result = self.run_fedora("uninstall")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Removal complete.", result.stdout)
        calls = self.calls.read_text(encoding="utf-8").splitlines()
        self.assertIn("modprobe -r aic8800_fdrv", calls)
        self.assertIn("modprobe -r aic_load_fw", calls)
        self.assertTrue(any(c.startswith("dnf remove -y ") for c in calls), calls)
        self.assertFalse((self.root / "var/cache/akmods/aic8800d80").exists())

    def test_uninstall_when_nothing_installed_succeeds(self):
        result = self.run_fedora("uninstall")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("No aic8800d80 Fedora packages are installed.", result.stdout)


if __name__ == "__main__":
    unittest.main()
