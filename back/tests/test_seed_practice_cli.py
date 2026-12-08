"""Explicit seed command contract; every database/seeder boundary is mocked."""
import importlib
import importlib.util
import sqlite3
from unittest.mock import Mock

import pytest


def command():
    assert importlib.util.find_spec('back.tools.seed_practice') is not None, 'explicit seed CLI missing'
    return importlib.import_module('back.tools.seed_practice')


def test_seed_cli_exists():
    command()


@pytest.mark.parametrize('count', [0, 7])
def test_no_args_validates_store_then_delegates_once(monkeypatch, capsys, count):
    cli = command(); order = []
    store = object()
    def construct():
        order.append('validated-store')
        return store
    def seed(actual):
        assert actual is store
        order.append('seed')
        return count
    monkeypatch.setattr(cli, 'Store', construct)
    monkeypatch.setattr(cli, 'seed_questions', seed)
    monkeypatch.setattr('sys.argv', ['seed_practice'])
    cli.main()
    assert order == ['validated-store', 'seed']
    captured = capsys.readouterr()
    assert captured.out == str(count) + chr(10) and captured.err == ''


@pytest.mark.parametrize('args,code', [(['--help'], 0), (['--password', 'TOP_SECRET'], 2), (['--skip-validation'], 2), (['--database', 'other'], 2), (['unexpected'], 2)])
def test_argument_handling_never_opens_store_or_seeds(monkeypatch, capsys, args, code):
    cli = command()
    store = Mock(side_effect=AssertionError('must not construct Store'))
    seed = Mock(side_effect=AssertionError('must not seed'))
    monkeypatch.setattr(cli, 'Store', store); monkeypatch.setattr(cli, 'seed_questions', seed)
    monkeypatch.setattr('sys.argv', ['seed_practice', *args])
    with pytest.raises(SystemExit) as exc: cli.main()
    assert exc.value.code == code
    store.assert_not_called(); seed.assert_not_called()
    output = capsys.readouterr()
    if code == 0: assert 'usage:' in output.out


@pytest.mark.parametrize('stage', ['store', 'seed'])
@pytest.mark.parametrize('failure', [ValueError, RuntimeError, sqlite3.IntegrityError])
def test_expected_failures_are_generic_and_do_not_bypass_validation(monkeypatch, capsys, stage, failure):
    cli = command()
    error = failure('MYSQL_PASSWORD=TOP_SECRET driver host user private detail')
    store = Mock(side_effect=error) if stage == 'store' else Mock(return_value=object())
    seed = Mock(side_effect=error)
    monkeypatch.setattr(cli, 'Store', store); monkeypatch.setattr(cli, 'seed_questions', seed)
    monkeypatch.setattr('sys.argv', ['seed_practice'])
    with pytest.raises(SystemExit) as exc: cli.main()
    assert exc.value.code == 1
    store.assert_called_once_with()
    if stage == 'store': seed.assert_not_called()
    else: seed.assert_called_once_with(store.return_value)
    output = capsys.readouterr()
    assert output.out == ''
    assert output.err == 'Practice seed refused/failed; verify configuration and upgraded schema.' + chr(10)
    assert 'TOP_SECRET' not in output.err
