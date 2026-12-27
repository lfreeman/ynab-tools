"""Tests for the YNAB API client wrapper."""

from unittest.mock import patch

import pytest

from ynab_tools.api import client

LISTERS = [
    ("list_transactions", (), "get_transactions"),
    ("list_transactions_by_account", ("acct-1",), "get_transactions_by_account"),
    ("list_transactions_by_category", ("cat-1",), "get_transactions_by_category"),
    ("list_transactions_by_payee", ("payee-1",), "get_transactions_by_payee"),
]


@pytest.fixture(autouse=True)
def _no_real_client():
    with patch.object(client, "_get_client"), patch.object(client, "_budget_id", return_value="budget-1"):
        yield


@pytest.mark.parametrize("func, args, endpoint", LISTERS)
def test_no_start_date_asks_for_the_full_history(func, args, endpoint):
    """Without since_date the API returns only the last 12 months."""
    with patch("ynab.TransactionsApi") as api:
        getattr(client, func)(*args)

    kwargs = getattr(api.return_value, endpoint).call_args.kwargs
    assert kwargs["since_date"] == client.FULL_HISTORY_SINCE


@pytest.mark.parametrize("func, args, endpoint", LISTERS)
def test_a_given_start_date_is_passed_through(func, args, endpoint):
    with patch("ynab.TransactionsApi") as api:
        getattr(client, func)(*args, since_date="2026-11-01")

    kwargs = getattr(api.return_value, endpoint).call_args.kwargs
    assert kwargs["since_date"] == "2026-11-01"


def test_type_filter_keeps_the_full_history_default():
    with patch("ynab.TransactionsApi") as api:
        client.list_transactions(type="unapproved")

    kwargs = api.return_value.get_transactions.call_args.kwargs
    assert kwargs == {"since_date": client.FULL_HISTORY_SINCE, "type": "unapproved"}
