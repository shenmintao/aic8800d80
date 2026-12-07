# Ships the kmod source RPM where akmods expects it. Nothing is built or run at
# install time: aic8800-fedora.sh runs akmods itself and checks the result.
%{!?commit:%global commit 12ee411369f36330c57db7bb77e55a3a31792208}
%global shortcommit %(echo %{commit} | cut -c1-7)
%{!?snapdate:%global snapdate 20261203}
%{!?release_num:%global release_num 1}

Name:           akmod-aic8800d80
Epoch:          1
Version:        1.0.0^%{snapdate}git%{shortcommit}
Release:        %{release_num}%{?dist}
Summary:        AIC8800D80 kmod source for akmods (no build at install time)
License:        GPL-2.0-only
URL:            https://github.com/shenmintao/aic8800d80
BuildArch:      noarch
Source0:        aic8800d80-kmod.src.rpm

Requires:       akmods
# Provided by aic8800d80-firmware; the built kmod packages require it too.
Requires:       aic8800d80-kmod-common = %{epoch}:%{version}-%{release}

%description
Installs the source RPM that akmods uses to build the AIC8800D80 kernel modules
on the host. Installing this package compiles nothing and runs no scripts.

%install
install -Dpm0644 %{SOURCE0} %{buildroot}/usr/src/akmods/aic8800d80-kmod.src.rpm
# akmods finds the kmod source through this .latest link.
ln -s aic8800d80-kmod.src.rpm %{buildroot}/usr/src/akmods/aic8800d80-kmod.latest

%files
/usr/src/akmods/aic8800d80-kmod.src.rpm
/usr/src/akmods/aic8800d80-kmod.latest
