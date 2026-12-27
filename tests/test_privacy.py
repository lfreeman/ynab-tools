"""Tests for the private-data check that guards commits and pushes."""

import json
from unittest.mock import patch

from typer.testing import CliRunner

from ynab_tools.cli import app
from ynab_tools.privacy import PrivateData, added_lines, scan

runner = CliRunner()

# Every value below is made up; none comes from a real budget.
DATA = PrivateData(
    terms=["Zelda", "Acme Lender"],
    card_last4={"4321"},
    secrets=["tok_made_up_0123456789abcdef"],
    amounts={1_234_560, 98_760},
)


def _kinds(text, data=DATA):
    return [f.kind for f in scan([("f.py", 7, text)], data)]


# ── terms ────────────────────────────────────────────────────────────────────


def test_a_listed_name_is_found_in_any_case():
    assert _kinds('payee = "zelda rent"') == ["private term"]


def test_a_name_inside_a_longer_word_is_not_a_match():
    assert _kinds("zeldarian = 1") == []


def test_a_multi_word_term_is_found():
    assert _kinds("# paid ACME LENDER today") == ["private term"]


# ── card digits ──────────────────────────────────────────────────────────────


def test_card_digits_next_to_card_wording_are_found():
    assert _kinds("Payment to Chase card ending in 4321") == ["card number"]


def test_card_digits_alone_are_not_a_match():
    assert _kinds('version = "4321"') == []


# ── amounts ──────────────────────────────────────────────────────────────────


def test_a_real_amount_is_found_in_every_written_form():
    for text in ("x = -1_234_560", "x = 1234560", "amount: 1234.56", "owe $1,234.56"):
        assert _kinds(text) == ["real amount"], text


def test_an_amount_followed_by_a_comma_is_still_found():
    assert _kinds('_tx("checking", -1_234_560, "2026-10-01")') == ["real amount"]


def test_round_made_up_amounts_pass():
    data = PrivateData(amounts={2_000_000, 10_000_000})
    for text in ("x = 2_000_000", "x = 10_000_000", "had $2,000.00"):
        assert _kinds(text, data) == [], text


def test_a_real_amount_under_one_hundred_dollars_passes():
    assert _kinds("x = 98_760") == []


def test_small_whole_dollar_numbers_are_not_evidence():
    """A line length of 120 must not match a category that holds exactly $120.00."""
    data = PrivateData(amounts={120_000, 1_250_000})
    assert _kinds("line-length = 120", data) == []
    assert _kinds("x = 1_250_000", data) == ["real amount"]


def test_full_history_findings_name_their_commit():
    diff = "commit abc1234\n+++ b/t.py\n@@ -0,0 +1 @@\n+Zelda\n"

    assert [str(f) for f in scan(added_lines(diff), DATA)] == ["abc1234:t.py:1: private term"]


# ── secrets and output ───────────────────────────────────────────────────────


def test_the_owner_token_is_found():
    assert _kinds('KEY = "tok_made_up_0123456789abcdef"') == ["secret"]


def test_a_finding_names_the_place_but_never_the_value():
    (finding,) = scan([("tests/t.py", 12, "Zelda")], DATA)

    assert str(finding) == "tests/t.py:12: private term"


# ── diff parsing ─────────────────────────────────────────────────────────────


DIFF = """diff --git a/tests/t.py b/tests/t.py
--- a/tests/t.py
+++ b/tests/t.py
@@ -10,2 +10,3 @@ def f():
-old = "Zelda"
+new = 1
+again = 2
 context
@@ -40 +41 @@
+late = 3
"""


def test_only_added_lines_are_read_with_their_new_line_numbers():
    assert added_lines(DIFF) == [
        ("tests/t.py", 10, "new = 1"),
        ("tests/t.py", 11, "again = 2"),
        ("tests/t.py", 41, "late = 3"),
    ]


def test_a_removed_line_with_a_private_term_is_not_reported():
    assert scan(added_lines(DIFF), DATA) == []


# ── command ──────────────────────────────────────────────────────────────────


def _config(tmp_path, monkeypatch, terms):
    (tmp_path / "private.json").write_text(json.dumps({"terms": terms}))
    monkeypatch.setattr("ynab_tools.config.PRIVATE_FILE", tmp_path / "private.json")
    monkeypatch.setattr("ynab_tools.config.PROFILE_FILE", tmp_path / "profile.json")
    monkeypatch.setattr("ynab_tools.config.ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr("ynab_tools.config.SNAPSHOT_DIR", tmp_path / "snapshots")
    monkeypatch.delenv("YNAB_API_KEY", raising=False)


def test_check_blocks_a_staged_private_term_without_printing_it(tmp_path, monkeypatch):
    _config(tmp_path, monkeypatch, ["Zelda"])
    staged = "+++ b/a.py\n@@ -0,0 +1 @@\n+who = 'Zelda'\n"

    with patch("ynab_tools.commands.privacy._git", return_value=staged):
        result = runner.invoke(app, ["privacy", "check"])

    assert result.exit_code == 1
    assert "a.py:1: private term" in result.output
    assert "Zelda" not in result.output


def test_check_passes_a_clean_change(tmp_path, monkeypatch):
    _config(tmp_path, monkeypatch, ["Zelda"])

    with patch("ynab_tools.commands.privacy._git", return_value="+++ b/a.py\n@@ -0,0 +1 @@\n+x = 1\n"):
        result = runner.invoke(app, ["privacy", "check"])

    assert result.exit_code == 0, result.output


def test_check_reads_amounts_from_saved_snapshots(tmp_path, monkeypatch):
    _config(tmp_path, monkeypatch, [])
    (tmp_path / "snapshots").mkdir()
    (tmp_path / "snapshots" / "s.json").write_text(json.dumps({
        "months": {"2026-11": {"ready_to_assign": 0, "categories": {"c": {"name": "x", "balance": -1_234_560}}}},
        "accounts": {"a": {"name": "y", "balance": 5_555_550}},
    }))
    staged = "+++ b/t.py\n@@ -0,0 +1,2 @@\n+a = 1_234_560\n+b = '$5,555.55'\n"

    with patch("ynab_tools.commands.privacy._git", return_value=staged):
        result = runner.invoke(app, ["privacy", "check"])

    assert result.exit_code == 1
    assert "t.py:1: real amount" in result.output and "t.py:2: real amount" in result.output


def test_check_reads_card_digits_from_the_profile(tmp_path, monkeypatch):
    _config(tmp_path, monkeypatch, [])
    (tmp_path / "profile.json").write_text(json.dumps({"card_last4": {"4321": "Travel Card"}}))
    staged = "+++ b/a.py\n@@ -0,0 +1,2 @@\n+x = 'card ending in 4321'\n+y = 'Travel Card'\n"

    with patch("ynab_tools.commands.privacy._git", return_value=staged):
        result = runner.invoke(app, ["privacy", "check"])

    assert "a.py:1: card number" in result.output
    assert "a.py:2" not in result.output


def test_check_without_a_private_list_warns_and_still_checks_the_rest(tmp_path, monkeypatch):
    _config(tmp_path, monkeypatch, [])
    (tmp_path / "private.json").unlink()
    (tmp_path / ".env").write_text("YNAB_API_KEY=tok_made_up_0123456789abcdef\n")
    staged = "+++ b/a.py\n@@ -0,0 +1 @@\n+k = 'tok_made_up_0123456789abcdef'\n"

    with patch("ynab_tools.commands.privacy._git", return_value=staged):
        result = runner.invoke(app, ["privacy", "check"])

    assert result.exit_code == 1
    assert "private.json" in result.output
    assert "a.py:1: secret" in result.output
    assert "tok_made_up" not in result.output
