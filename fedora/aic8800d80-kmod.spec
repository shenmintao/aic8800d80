# Kernel module source RPM for akmods. Only the SRPM is built from this spec;
# akmods compiles and signs the modules on the host for each installed kernel.
%{!?commit:%global commit 12ee411369f36330c57db7bb77e55a3a31792208}
%global shortcommit %(echo %{commit} | cut -c1-7)
%{!?snapdate:%global snapdate 20261203}
%{!?release_num:%global release_num 1}
%global kmodname aic8800d80
%global debug_package %{nil}
# Stripping would remove the module signature.
%global __strip /bin/true
%global __brp_strip %{nil}
%global buildforkernels akmod

Name:           %{kmodname}-kmod
Epoch:          1
Version:        1.0.0^%{snapdate}git%{shortcommit}
Release:        %{release_num}%{?dist}
Summary:        AIC8800D80 Wi-Fi and Bluetooth kernel modules, built by akmods
License:        GPL-2.0-only
URL:            https://github.com/shenmintao/aic8800d80
Source0:        %{url}/archive/%{commit}/%{kmodname}-%{commit}.tar.gz

BuildRequires:  kmodtool
BuildRequires:  gcc
BuildRequires:  make

%{expand:%(kmodtool --target %{_target_cpu} --kmodname %{kmodname} --%{buildforkernels} %{?kernels:--for-kernels "%{?kernels}"} 2>/dev/null) }

%description
Out-of-tree AIC8800D80 modules (aic8800_fdrv, aic_load_fw, aic_zlp_quirk).
akmods builds them for each installed kernel and signs them with the key in
/etc/pki/akmods.

%prep
%{?kmodtool_check}
kmodtool --target %{_target_cpu} --kmodname %{kmodname} --%{buildforkernels} %{?kernels:--for-kernels "%{?kernels}"} 2>/dev/null

%setup -q -c -T -a 0

for kernel_version in %{?kernel_versions} ; do
  cp -a %{kmodname}-%{commit} _kmod_build_${kernel_version%%___*}
done

%build
for kernel_version in %{?kernel_versions} ; do
  kver="${kernel_version%%___*}"
  kdir="${kernel_version##*___}"
  make -C _kmod_build_${kver}/drivers/aic8800 KVER=${kver} KDIR=${kdir} %{?_smp_mflags}
done
# kmodtool runs brp-kmodsign during __spec_install_post when /etc/pki/akmods
# keys are present; aic8800-fedora.sh verifies module signatures afterward.

%install
for kernel_version in %{?kernel_versions} ; do
  kver="${kernel_version%%___*}"
  for m in aic8800_fdrv aic_load_fw aic_zlp_quirk; do
    install -Dpm0644 _kmod_build_${kver}/drivers/aic8800/${m}/${m}.ko \
      %{buildroot}%{kmodinstdir_prefix}/${kver}/%{kmodinstdir_postfix}/${m}.ko
  done
done
%{?akmod_install}
