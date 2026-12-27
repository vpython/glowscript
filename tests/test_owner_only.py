"""Requests that change or copy someone's programs must come from the owner."""
from unittest.mock import MagicMock, patch

import pytest

COPY = '/api/user/owner/folder/MyPrograms/program/taken/option/%s/oldfolder/Private/oldprogram/secret'
FOLDER = '/api/user/owner/folder/Empty'
OWNER = 'owner@example.com'


@pytest.fixture
def store():
    """What is in the database, by key path. Yields it with the mocked Program class."""
    owner = MagicMock(email=OWNER, secret='owner-token')
    entities = {
        ('User', 'owner'): owner,
        ('User', 'owner', 'Folder', 'MyPrograms'): MagicMock(),
        ('User', 'owner', 'Folder', 'Empty'): MagicMock(),
        ('User', 'owner', 'Folder', 'Private', 'Program', 'secret'): MagicMock(source='private source'),
    }

    def key(*path):
        return MagicMock(**{'get.return_value': entities.get(path)})

    with patch('ide.routes.authorize_host', return_value=True), \
         patch('ide.routes.ndb.Key', side_effect=key), \
         patch('ide.routes.Program') as program:
        program.query.return_value = []
        yield entities, program


def sign_in(mocker, email):
    mocker.patch('ide.auth.is_logged_in', return_value=email is not None)
    mocker.patch('ide.auth.get_user_info', return_value={'email': email} if email else None)


NOT_THE_OWNER = [
    pytest.param(None, None, id='signed out'),
    pytest.param(None, 'owner-token', id='signed out, with the token'),
    pytest.param('other@example.com', 'owner-token', id='someone else'),
    pytest.param(OWNER, None, id='owner, no token'),
    pytest.param(OWNER, 'wrong', id='owner, wrong token'),
]


def headers(token):
    return {'X-CSRF-Token': token} if token else {}


@pytest.mark.parametrize('option', ['copy', 'rename'])
@pytest.mark.parametrize('email,token', NOT_THE_OWNER)
def test_only_the_owner_can_copy_or_rename(client, mocker, store, email, token, option):
    entities, program = store
    sign_in(mocker, email)
    response = client.put(COPY % option, headers=headers(token))
    assert response.status_code == 401
    program.return_value.put.assert_not_called()
    entities['User', 'owner', 'Folder', 'Private', 'Program', 'secret'].key.delete.assert_not_called()


@pytest.mark.parametrize('email,token', NOT_THE_OWNER)
def test_only_the_owner_can_delete_a_folder(client, mocker, store, email, token):
    entities, _ = store
    sign_in(mocker, email)
    response = client.delete(FOLDER, headers=headers(token))
    assert response.status_code == 401
    entities['User', 'owner', 'Folder', 'Empty'].key.delete.assert_not_called()


@pytest.mark.parametrize('option', ['copy', 'rename'])
def test_the_owner_can_copy_and_rename(client, mocker, store, option):
    entities, program = store
    sign_in(mocker, OWNER)
    response = client.put(COPY % option, headers=headers('owner-token'))
    assert response.status_code == 200
    program.return_value.put.assert_called_once()
    old = entities['User', 'owner', 'Folder', 'Private', 'Program', 'secret']
    assert old.key.delete.called == (option == 'rename')


def test_the_owner_can_delete_an_empty_folder(client, mocker, store):
    entities, _ = store
    sign_in(mocker, OWNER)
    assert client.delete(FOLDER, headers=headers('owner-token')).status_code == 200
    entities['User', 'owner', 'Folder', 'Empty'].key.delete.assert_called_once()


def test_an_unknown_user_is_refused_without_an_error(client, mocker, store):
    sign_in(mocker, 'other@example.com')
    response = client.delete('/api/user/nobody/folder/Empty', headers=headers('x'))
    assert response.status_code == 401


def test_refusals_do_not_log_email_addresses(client, mocker, store, capsys):
    sign_in(mocker, 'other@example.com')
    client.delete(FOLDER, headers=headers('x'))
    assert '@example.com' not in capsys.readouterr().out
