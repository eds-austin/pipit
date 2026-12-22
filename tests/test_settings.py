"""App settings load, validate and save atomically."""

from __future__ import annotations

from pathlib import Path

import pytest

from pipit.config.settings import (
    MAX_UI_SCALE,
    MIN_UI_SCALE,
    AppSettings,
    SettingsStore,
    load_settings,
    save_settings,
)


def test_missing_file_gives_defaults(tmp_path: Path) -> None:
    assert load_settings(tmp_path / "missing.toml") == AppSettings()


def test_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    settings = AppSettings(ui_scale=1.3, sidebar_collapsed=True, last_list="/lists/a.pipit")
    save_settings(settings, path)
    assert load_settings(path) == settings
    assert not path.with_suffix(".tmp").exists()


def test_invalid_values_fall_back_or_clamp(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_text(
        '[settings]\nui_scale = 9\nsidebar_collapsed = "yes"\nunknown = 1\n', encoding="utf-8"
    )
    settings = load_settings(path)
    assert settings.ui_scale == MAX_UI_SCALE
    assert settings.sidebar_collapsed is False


def test_integer_scale_is_accepted_and_clamped(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_text("[settings]\nui_scale = 0\n", encoding="utf-8")
    assert load_settings(path).ui_scale == MIN_UI_SCALE


def test_corrupt_file_gives_defaults(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_text("[settings\n", encoding="utf-8")
    assert load_settings(path) == AppSettings()


def test_store_keeps_every_change() -> None:
    saved: list[AppSettings] = []
    store = SettingsStore(AppSettings(), saved.append)
    store.update(last_list="/lists/a.pipit")
    store.update(sidebar_collapsed=True)
    assert store.current == AppSettings(last_list="/lists/a.pipit", sidebar_collapsed=True)
    assert saved[-1] == store.current


def test_store_corrects_invalid_values() -> None:
    saved: list[AppSettings] = []
    store = SettingsStore(AppSettings(), saved.append)
    store.update(ui_scale=9.0)
    assert store.current.ui_scale == saved[-1].ui_scale == MAX_UI_SCALE


def test_store_refuses_unknown_names() -> None:
    with pytest.raises(TypeError):
        SettingsStore(AppSettings(), lambda _: None).update(no_such_setting=1)


def test_store_does_not_save_when_nothing_changed() -> None:
    saved: list[AppSettings] = []
    store = SettingsStore(AppSettings(last_list="/lists/a.pipit"), saved.append)
    store.update(last_list="/lists/a.pipit")
    assert saved == []


def test_store_keeps_a_change_it_could_not_save_and_saves_it_with_the_next() -> None:
    saved: list[AppSettings] = []
    failed: list[OSError] = []
    full = OSError(28, "No space left on device")

    def save(settings: AppSettings) -> None:
        if full not in failed:
            raise full
        saved.append(settings)

    store = SettingsStore(AppSettings(), save)
    store.on_save_failed = failed.append
    store.update(last_list="/lists/a.pipit")
    assert store.current.last_list == "/lists/a.pipit"
    assert (failed, saved) == ([full], [])
    store.update(sidebar_collapsed=True)
    assert saved == [AppSettings(last_list="/lists/a.pipit", sidebar_collapsed=True)]
