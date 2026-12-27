"""Google returns every sign-in to one address, which passes it on to the address
where it started. It must only pass it to addresses that belong to this site."""
import base64
import json

import pytest


def state(host):
    return base64.b64encode(json.dumps({'dstHost': host, 'salt': 'x'}).encode()).decode()


@pytest.fixture
def arrive(client, monkeypatch):
    monkeypatch.setenv('GOOGLE_CLOUD_PROJECT', 'glowscript')

    def go(raw_state):
        return client.get('/google/auth', query_string={'state': raw_state, 'code': 'junk'},
                          base_url='https://www.glowscript.org')
    return go


@pytest.mark.parametrize('host', [
    'glowscript.org',
    'legacy.webvpython.org',
    'localhost:8080',
    '20261227t075805-dot-glowscript.appspot.com',
])
def test_our_own_addresses_get_the_sign_in(arrive, host):
    r = arrive(state(host))
    scheme = 'http' if host.startswith('localhost') else 'https'
    assert r.status_code == 302
    assert r.headers['Location'].startswith(f'{scheme}://{host}/google/auth?')
    assert 'code=junk' in r.headers['Location']


@pytest.mark.parametrize('host', [
    'not-ours.example',
    'localhost.not-ours.example',
    'localhost:8080@not-ours.example',
    'www.glowscript.org.not-ours.example',
    'www.glowscript.org@not-ours.example',
    'not-ours.example/www.glowscript.org',
    'notglowscript.org',
    'sandbox.glowscript.org',
    'not-ours.appspot.com',
    '20261227t075805-dot-not-ours.appspot.com',
    'not-ours-dot-glowscript.appspot.com',
    '20261227t075805-dot-glowscript.appspot.com.not-ours.example',
    'glowscript.org\n',
    '',
    None,
    7,
    ['glowscript.org'],
])
def test_any_other_address_does_not(arrive, host):
    r = arrive(state(host))
    assert (r.status_code, r.headers.get('Location')) == (302, '/')


@pytest.mark.parametrize('raw', ['junk', '%%%', base64.b64encode(b'[]').decode(), base64.b64encode(b'\xff').decode()])
def test_an_unreadable_state_goes_home(arrive, raw):
    r = arrive(raw)
    assert (r.status_code, r.headers.get('Location')) == (302, '/')
