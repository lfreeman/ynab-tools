"""Tests for `ynab budget move`."""

from unittest.mock import MagicMock, patch

from typer.testing import CliRunner

from ynab_tools.cli import app

runner = CliRunner()


def _category(cid, name, budgeted):
    c = MagicMock()
    c.id = cid
    c.name = name
    c.budgeted = budgeted
    c.balance = budgeted
    c.hidden = False
    c.deleted = False
    return c


def _setup(mock_client):
    groc = _category("groc", "Groceries", 3_000_000)
    home = _category("home", "Home Improvement", 1_000_000)
    group = MagicMock()
    group.categories = [groc, home]
    mock_client.list_categories.return_value = [group]
    month = MagicMock()
    month.categories = [groc, home]
    mock_client.get_month.return_value = month


@patch("ynab_tools.commands.budget.client")
def test_move_applies_both_sides_of_the_transfer(mock_client):
    _setup(mock_client)

    result = runner.invoke(app, ["budget", "move", "1500.50", "--from", "Groceries", "--to", "Home",
                                 "--month", "2026-11", "--apply"])

    assert result.exit_code == 0, result.output
    writes = {c.args[1]: c.args[2] for c in mock_client.update_month_category.call_args_list}
    assert writes == {"groc": 1_499_500, "home": 2_500_500}
    assert mock_client.update_month_category.call_args_list[0].args[0] == "2026-11-01"


@patch("ynab_tools.commands.budget.client")
def test_move_without_apply_writes_nothing(mock_client):
    _setup(mock_client)

    result = runner.invoke(app, ["budget", "move", "100", "--from", "Groceries", "--to", "Home"])

    assert result.exit_code == 0, result.output
    assert "--apply" in result.output
    mock_client.update_month_category.assert_not_called()


@patch("ynab_tools.commands.budget.client")
def test_move_refuses_an_unknown_category(mock_client):
    _setup(mock_client)

    result = runner.invoke(app, ["budget", "move", "100", "--from", "Nope", "--to", "Home", "--apply"])

    assert result.exit_code == 1
    mock_client.update_month_category.assert_not_called()


@patch("ynab_tools.commands.budget.client")
def test_move_refuses_the_same_category_on_both_sides(mock_client):
    _setup(mock_client)

    result = runner.invoke(app, ["budget", "move", "100", "--from", "Groceries", "--to", "Groceries", "--apply"])

    assert result.exit_code == 1
    mock_client.update_month_category.assert_not_called()


@patch("ynab_tools.commands.budget.client")
def test_move_refuses_a_zero_amount(mock_client):
    _setup(mock_client)

    result = runner.invoke(app, ["budget", "move", "0", "--from", "Groceries", "--to", "Home", "--apply"])

    assert result.exit_code == 1
    mock_client.update_month_category.assert_not_called()
