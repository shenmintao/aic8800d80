# Fedora akmods Packaging

This directory provides RPM spec files and a helper script for building,
installing, verifying, and removing the AIC8800D80 driver on Fedora using
`akmods`.

## Contents

- `aic8800d80-firmware.spec` — installs the firmware files (`fw/aic8800*`),
  `usb_modeswitch` configuration (`/etc/usb_modeswitch.d/1111:1111`), and udev
  mode-switch rules (`/usr/lib/udev/rules.d/90-aic8800-mode-switch.rules`),
  and provides `aic8800d80-kmod-common`.
- `aic8800d80-kmod.spec` — source RPM spec used by `akmods` (`kmodtool`) to
  build `aic8800_fdrv`, `aic_load_fw`, and `aic_zlp_quirk` for each installed
  kernel.
- `akmod-aic8800d80.spec` — `noarch` package that installs the kmod SRPM into
  `/usr/src/akmods/`. Nothing is compiled or executed in RPM scriptlets;
  `aic8800-fedora.sh` runs `akmods` explicitly and verifies the result.
- `aic8800-fedora.sh` — builds the RPMs from the local checkout, installs or
  removes them, and verifies the resulting `kmod-aic8800d80-<kernel>` package.

> [!IMPORTANT]
> Choose the Git branch matching your hardware (`main` for `chip_mcu_id=0` or
> unknown, `legacy-mcu1` for `chip_mcu_id=1`) before building and installing.
> If you previously installed via DKMS (`sudo ./install.sh`), run
> `sudo ./uninstall.sh` first so DKMS modules under `updates/dkms/` do not
> shadow the `akmods` modules under `extra/aic8800d80/`.

## Quick Start

### Install

```bash
sudo ./fedora/aic8800-fedora.sh install
```

This builds `aic8800d80-firmware`, `aic8800d80-kmod` SRPM, and
`akmod-aic8800d80` from the local checkout, test-builds the `kmod` SRPM for the
target kernel before modifying any installed RPMs (so a failed build leaves the
existing firmware, `akmod`, and `kmod` packages untouched), installs
`aic8800d80-firmware` and `akmod-aic8800d80` with `dnf`, invokes `akmods` for
the target kernel, and verifies that:

1. `akmods` did not produce a `.failed.log` and wrote the expected build log
   under `/var/cache/akmods/aic8800d80/` (since `/usr/bin/akmods` itself exits
   `0` even on build failures).
2. `kmod-aic8800d80-<kernel>` is installed at the exact expected `EVR` with a
   `BUILDTIME` from the current run, so a failed build never reports success
   even when an older `kmod-aic8800d80` package is already installed.
3. All three modules (`aic8800_fdrv`, `aic_load_fw`, `aic_zlp_quirk`) resolve to
   files owned by `kmod-aic8800d80-<kernel>`, and are signed when Secure Boot is
   enabled.

### Secure Boot

If Secure Boot is enabled, `akmods` signs modules using
`/etc/pki/akmods/private/private_key.priv` and
`/etc/pki/akmods/certs/public_key.der`. If the certificate is not yet enrolled
in MOK, enroll it and reboot:

```bash
sudo mokutil --import /etc/pki/akmods/certs/public_key.der
```

### Build Only (No Root Required)

```bash
./fedora/aic8800-fedora.sh build --output-dir ./fedora-rpms
```

### Status

```bash
./fedora/aic8800-fedora.sh status
```

### Removal

```bash
sudo ./fedora/aic8800-fedora.sh uninstall
```

This unloads active `aic8800_fdrv`, `aic_zlp_quirk`, and `aic_load_fw` modules
when possible, removes `akmod-aic8800d80`, `aic8800d80-firmware`, and all
`kmod-aic8800d80-*` packages with `dnf remove`, deletes
`/var/cache/akmods/aic8800d80`, and reloads udev rules.
