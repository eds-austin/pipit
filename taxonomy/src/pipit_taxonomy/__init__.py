"""Pipit's taxonomy code, shared by the apps that read its data pack (no Qt, no Pipit).

Other apps are built on the calls and fields docs/TAXONOMY_INTERFACE.md lists, and on nothing
else in here. ``INTERFACE_VERSION`` goes up when one of those is removed, renamed or changes
meaning; new calls and fields don't raise it. ``tests/test_interface.py`` pins the list, and the
pipit-taxonomy RPM provides the number as ``pipit-taxonomy(interface)``. The data pack's format
(``datapack.schema.PACK_FORMAT``) is a separate number.
"""

INTERFACE_VERSION = 1
