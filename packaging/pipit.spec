# Fedora packages for Pipit. Build with scripts/build-rpm.sh, which builds the data pack
# from your Scythebill checkout and passes it in as Source1 (pack_file), and reads the
# taxonomy code's interface number from the code (taxonomy_interface).
#
# Three RPMs from one source tree:
# - pipit: the app;
# - pipit-taxonomy: the taxonomy code (taxonomy/ in the repository), which pipit requires and
#   which other apps that read the data pack can install without pipit;
# - pipit-datapack: eBird/Clements and AviList data built from that checkout, needing neither.
#   It is for your own machine: don't publish it without checking the data's terms.

%{!?pack_file: %global pack_file pipit-pack.sqlite}
# pipit_taxonomy.INTERFACE_VERSION, which pipit-taxonomy provides as pipit-taxonomy(interface)
# for the apps built on it (docs/TAXONOMY_INTERFACE.md). It is never written here: the build
# script reads it from the code, and %%check fails if the built package has another.
%{!?taxonomy_interface: %{error:define taxonomy_interface (pipit_taxonomy.INTERFACE_VERSION): build with scripts/build-rpm.sh}}

Name:           pipit
Version:        0.1.0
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
# for %%check. Pipit's runtime dependencies are listed here, not generated (-R below): the
# generator would ask for python3dist(pipit-taxonomy), which this build itself makes.
BuildRequires:  python3dist(pytest)
BuildRequires:  python3dist(openpyxl)
BuildRequires:  python3dist(xlrd)
BuildRequires:  python3dist(rapidfuzz)
BuildRequires:  python3dist(keyring)
# The UI tests are deselected, but pytest still imports their files.
BuildRequires:  python3-pyside6

# Not in pyproject (the wheel extra is for non-Fedora installs): use the system Qt.
Requires:       python3-pyside6
# The data pack: Pipit needs one to run; this is the locally built one.
Recommends:     %{name}-datapack
# Required through the wheel's metadata too; this pins it to the same build.
Requires:       %{name}-taxonomy = %{version}-%{release}

%description
Pipit keeps your bird and wildlife lists: a day's sightings entered from the
keyboard, browsing by species, location and trip, reports, special reports and
maps, eBird import and export. It reads and writes Scythebill's .bsxm files
exactly as Scythebill does, so a list can move between the two.

%package taxonomy
Summary:        Pipit's taxonomy code: data pack reader, taxa, search, upgrade mapping, pack builder
License:        Apache-2.0
# What another app requires, exactly: `Requires: pipit-taxonomy(interface) = N`. dnf then
# refuses a breaking update of this package under an older build of that app.
Provides:       %{name}-taxonomy(interface) = %{taxonomy_interface}
# pipit-build-pack computes map outlines with shapely.
Suggests:       python3-shapely

%description taxonomy
The code every app that reads Pipit's data pack shares, so they agree on what a
species is called and what a search finds: the pack reader and where packs are
looked for, the taxon model, the species search and its ranking, what a taxon
recorded in an older taxonomy becomes in the pack's, and pipit-build-pack, which
builds a pack from a Scythebill checkout. It does not need Pipit.

%package datapack
Summary:        Pipit's taxonomy, checklist and map data, built from a Scythebill checkout
License:        LicenseRef-Scythebill-data
# Only data: it needs no app, so any app that reads the pack can recommend it.

%description datapack
The data pack Pipit runs on: the eBird/Clements and AviList taxonomies, their
checklists, the upgrade mappings between taxonomy versions, built-in locations
and map regions, built locally by pipit-build-pack from a Scythebill checkout.
Installed in /usr/share/pipit/packs, where Pipit finds it.

%prep
%autosetup -p1 -n %{name}-%{version}

%generate_buildrequires
%pyproject_buildrequires -R

%build
cd taxonomy
%pyproject_wheel
cd ..
%pyproject_wheel

%install
%pyproject_install
%pyproject_save_files -D pipit -l pipit
%pyproject_save_files -D pipit-taxonomy -l pipit_taxonomy

desk=src/pipit/ui/desktop
install -Dpm 0644 $desk/com.ericstager.Pipit.desktop \
    %{buildroot}%{_datadir}/applications/com.ericstager.Pipit.desktop
install -Dpm 0644 $desk/com.ericstager.Pipit.metainfo.xml \
    %{buildroot}%{_metainfodir}/com.ericstager.Pipit.metainfo.xml
install -Dpm 0644 src/pipit/ui/icons/com.ericstager.Pipit.svg \
    %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/com.ericstager.Pipit.svg
install -Dpm 0644 %{SOURCE1} %{buildroot}%{_datadir}/pipit/packs/%{pack_file}

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/*.desktop
appstreamcli validate --no-net --pedantic --explain \
    %{buildroot}%{_metainfodir}/*.metainfo.xml || :
%pyproject_check_import -D pipit -e 'pipit.ui*' -e pipit.app
%pyproject_check_import -D pipit-taxonomy -e pipit_taxonomy.packbuild.map_boundaries
# The interface number provided above is the one in the code that was built.
%{py3_test_envvars} %{python3} -c 'import sys, pipit_taxonomy as t; sys.exit(f"pipit-taxonomy(interface) = %{taxonomy_interface}, but INTERFACE_VERSION is {t.INTERFACE_VERSION}" if t.INTERFACE_VERSION != %{taxonomy_interface} else 0)'
# Core tests only: UI tests need a display, the oracle tests a Scythebill checkout.
%pytest -m "not ui and not scythebill and not private" tests taxonomy/tests

%files -f %{pyproject_files -D pipit}
%doc README.md docs/*.md
%{_bindir}/pipit
%{_bindir}/pipit-list
%{_datadir}/applications/com.ericstager.Pipit.desktop
%{_metainfodir}/com.ericstager.Pipit.metainfo.xml
%{_datadir}/icons/hicolor/scalable/apps/com.ericstager.Pipit.svg

%files taxonomy -f %{pyproject_files -D pipit-taxonomy}
%doc taxonomy/README.md taxonomy/NOTICE docs/TAXONOMY_INTERFACE.md
%{_bindir}/pipit-build-pack

%files datapack
%dir %{_datadir}/pipit
%dir %{_datadir}/pipit/packs
%{_datadir}/pipit/packs/%{pack_file}

%changelog
* Fri Jan 01 2027 Eric Stager - 0.1.0-1
- First release
* Tue Dec 01 2026 Eric Stager - 0.1.0~dev0-1
- First package
