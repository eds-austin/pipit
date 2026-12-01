# Fedora package for Pipit. Build with scripts/build-rpm.sh, which builds the data pack
# from your Scythebill checkout and passes it in as Source1 (pack_file).
#
# The pipit-datapack subpackage holds eBird/Clements and AviList data built from that
# checkout: it is for your own machine. Don't publish it without checking the data's terms.

%{!?pack_file: %global pack_file pipit-pack.sqlite}

Name:           pipit
Version:        0.1.0~dev0
Release:        1%{?dist}
Summary:        Fast, keyboard-first bird and wildlife lists, compatible with Scythebill

# Pipit is Apache-2.0; the bundled Inter and JetBrains Mono fonts are OFL-1.1 and the
# bundled Lucide icons are ISC.
License:        Apache-2.0 AND OFL-1.1 AND ISC
Source0:        %{name}-%{version}.tar.gz
Source1:        %{pack_file}

BuildArch:      noarch

BuildRequires:  python3-devel
BuildRequires:  pyproject-rpm-macros
BuildRequires:  desktop-file-utils
BuildRequires:  appstream
# for %%check
BuildRequires:  python3dist(pytest)

# Not in pyproject (the wheel extra is for non-Fedora installs): use the system Qt.
Requires:       python3-pyside6
# The data pack: Pipit needs one to run; this is the locally built one.
Recommends:     %{name}-datapack
# pipit-build-pack computes map outlines with shapely.
Suggests:       python3-shapely

%description
Pipit keeps your bird and wildlife lists: a day's sightings entered from the
keyboard, browsing by species, location and trip, reports, special reports and
maps, eBird import and export. It reads and writes Scythebill's .bsxm files
exactly as Scythebill does, so a list can move between the two.

%package datapack
Summary:        Pipit's taxonomy, checklist and map data, built from a Scythebill checkout
License:        LicenseRef-Scythebill-data
Requires:       %{name} = %{version}-%{release}

%description datapack
The data pack Pipit runs on: the eBird/Clements and AviList taxonomies, their
checklists, the upgrade mappings between taxonomy versions, built-in locations
and map regions, built locally by pipit-build-pack from a Scythebill checkout.
Installed in /usr/share/pipit/packs, where Pipit finds it.

%prep
%autosetup -p1 -n %{name}-%{version}

%generate_buildrequires
%pyproject_buildrequires

%build
%pyproject_wheel

%install
%pyproject_install
%pyproject_save_files -l pipit

desk=src/pipit/ui/desktop
install -Dpm 0644 $desk/io.github.pipit.Pipit.desktop \
    %{buildroot}%{_datadir}/applications/io.github.pipit.Pipit.desktop
install -Dpm 0644 $desk/io.github.pipit.Pipit.metainfo.xml \
    %{buildroot}%{_metainfodir}/io.github.pipit.Pipit.metainfo.xml
install -Dpm 0644 src/pipit/ui/icons/io.github.pipit.Pipit.svg \
    %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/io.github.pipit.Pipit.svg
install -Dpm 0644 %{SOURCE1} %{buildroot}%{_datadir}/pipit/packs/%{pack_file}

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/*.desktop
appstreamcli validate --no-net --pedantic --explain \
    %{buildroot}%{_metainfodir}/*.metainfo.xml || :
%pyproject_check_import -e 'pipit.ui*' -e pipit.app -e pipit.packbuild.map_boundaries
# Core tests only: UI tests need a display, the oracle tests a Scythebill checkout.
%pytest -m "not ui and not scythebill and not private" tests

%files -f %{pyproject_files}
%doc README.md docs/*.md
%{_bindir}/pipit
%{_bindir}/pipit-build-pack
%{_bindir}/pipit-list
%{_datadir}/applications/io.github.pipit.Pipit.desktop
%{_metainfodir}/io.github.pipit.Pipit.metainfo.xml
%{_datadir}/icons/hicolor/scalable/apps/io.github.pipit.Pipit.svg

%files datapack
%dir %{_datadir}/pipit
%dir %{_datadir}/pipit/packs
%{_datadir}/pipit/packs/%{pack_file}

%changelog
* Tue Dec 01 2026 Eric Stager - 0.1.0~dev0-1
- First package
