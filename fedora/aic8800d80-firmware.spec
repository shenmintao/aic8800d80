%{!?commit:%global commit 12ee411369f36330c57db7bb77e55a3a31792208}
%global shortcommit %(echo %{commit} | cut -c1-7)
%{!?snapdate:%global snapdate 20261203}
%{!?release_num:%global release_num 1}
%global debug_package %{nil}

Name:           aic8800d80-firmware
Epoch:          1
Version:        1.0.0^%{snapdate}git%{shortcommit}
Release:        %{release_num}%{?dist}
Summary:        AIC8800 firmware, usb_modeswitch config and udev rules
BuildArch:      noarch
License:        GPL-2.0-only
URL:            https://github.com/shenmintao/aic8800d80
Source0:        %{url}/archive/%{commit}/aic8800d80-%{commit}.tar.gz

Requires:       /usr/bin/eject
Requires:       usb_modeswitch
# The kmod packages built by akmods require <name>-kmod-common.
Provides:       aic8800d80-kmod-common = %{epoch}:%{version}-%{release}

%description
Firmware files, usb_modeswitch configuration and udev mode-switch rules for
the AIC8800D80 Wi-Fi and Bluetooth adapter. The kernel modules are in the
separate akmod-aic8800d80 package.

%prep
%autosetup -n aic8800d80-%{commit}

%build

%install
install -Dpm0644 aic.rules \
  %{buildroot}/usr/lib/udev/rules.d/90-aic8800-mode-switch.rules

install -Dpm0644 usb_modeswitch/1111_1111 \
  %{buildroot}/etc/usb_modeswitch.d/1111:1111

install -d -m 0755 %{buildroot}/usr/lib/firmware
cp -a fw/aic8800* %{buildroot}/usr/lib/firmware/

%files
/usr/lib/udev/rules.d/90-aic8800-mode-switch.rules
%config(noreplace) /etc/usb_modeswitch.d/1111:1111
/usr/lib/firmware/aic8800*
