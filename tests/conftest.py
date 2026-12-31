"""Shared fixtures: keep every test away from the real ~/.config/ynab-cli."""

import pytest


@pytest.fixture(autouse=True)
def _isolated_deleted_schedules(monkeypatch, tmp_path):
    """Commands that delete schedules record them; never write the owner's record."""
    monkeypatch.setattr("ynab_tools.config.DELETED_SCHEDULES_FILE", tmp_path / "deleted_schedules.json")


@pytest.fixture(autouse=True)
def _isolated_profile(monkeypatch, tmp_path):
    """Commands that read the profile see none unless a test writes one."""
    monkeypatch.setattr("ynab_tools.config.PROFILE_FILE", tmp_path / "profile.json")
