#
# Code for OAuth2 support for flask
#

from google.cloud import secretmanager

from flask import Flask, url_for, session, request, make_response, redirect
from flask import render_template, redirect
from authlib.integrations.flask_client import OAuth
from authlib.integrations.base_client.errors import OAuthError
from authlib.common.security import generate_token
from requests.exceptions import RequestException
import json, base64
import os
import re
from urllib.parse import urlparse, urlunparse

from . import app
from . import routes
from . import models

from . import session_key

CONF_URL = 'https://accounts.google.com/.well-known/openid-configuration'

authNamespace = {} # we need to create the oauth object lazily, this is a "cache" that let's us build the oauth object only when needed.

def getSetting(name, default=None, returnObject=False):
    """
    Grab some setting from the datastore. If it's not a string, it should be stored as a JSON representation.
    Set returnObject to True to force a JSON load. Otherwise use the type of the default to trigger JSON conversion
    """
    app.logger.info("Getting setting for:" + str(name))
    result = models.Setting.get(name).value
    if result == 'NOT SET':
        result = default
    elif ((default is not None) and (type(default) != type(''))) or returnObject:
        # assume it's a JSON representation of an object, decode it and return that.
        try:
            result = json.loads(result)
        except json.decoder.JSONDecodeError:
            pass # maybe not?

    app.logger.info("Got result:" + str(result))
    return result

def get_preview_users():
    """
    Get the email addresses of users who are permitted to authenticate with a preview version of the app.
    """
    return getSetting('preview_users', ['spicklemire@uindy.edu','basherwo@ncsu.edu'])

def get_preview_suffixes():
    """
    Get the last domain parts of domains permitted for testing.
    """
    return getSetting('preview_domain_suffixes',['appspot.com'])

def check_auth_host_for_preview(auth_host):
    """
    Check to see of the current auth_host has one of the preview domains as a "suffix".
    """

    parts = auth_host.split('.')
    auth_host = '.'.join(parts[-2:]) # just keep last two components

    for phost in get_preview_suffixes():
        if auth_host.endswith(phost):
            return True
    
    return False

def get_project_name():
    """
    Get the project name from the Datastore.
    """
    return getSetting('google_project_name','glowscript') 

def get_redirect_uri():
    return get_base_url() + '/google/auth'  # get the valid redirect URL from the datastore setting

def get_base_url():
    """
    Get the base_url from the datastore
    """
    return getSetting('auth_base_url', default='http://localhost:8080')
#
# Robust way to check for running locally. Also easy to modify.
#
GRL = os.environ.get("GLOWSCRIPT_RUNNING_LOCALLY")
GRL = GRL and GRL.lower()        # let's keep it case insenstive
GRL = GRL not in (None, 'false') # Anything but None or 'false'

# Deployed, the session key comes from Secret Manager (or ide/flask_secret.py),
# and the app will not start without one; see ide/session_key.py.
app.secret_key = session_key.choose_key(
    GRL,
    from_secret_manager=lambda: session_key.read_secret_manager(
        os.environ.get('GOOGLE_CLOUD_PROJECT') or 'glowscript', session_key.SECRET_NAME),
    from_file=session_key.read_key_file)

class SecretCache:
    """
    We need to cache the client_id and the client_secret.
    """

    def __init__(self):
        self.cache = {}

    def fillCache(self):
        if (not GRL):
            #
            # If we're not running locally, we should get the secrets from the secret manager.
            #
            # this got much more complicated by storing the project id in the datastore.
            # we cannot accesss the datastore unless we are in application context but that
            # means it's got to be cached somehow if we don't want to have to keep pulling 
            # it from the datastore on every request. Bleah.
            #

            GOOGLE_PROJECT_ID=get_project_name()
            CLIENT_SECRET_VERSION=os.environ.get('CLIENT_SECRET_VERSION') or '1'
            from google.cloud import secretmanager
            secrets = secretmanager.SecretManagerServiceClient()
            secret_path = f"projects/{GOOGLE_PROJECT_ID}/secrets/OAUTH_CLIENT_SECRETS/versions/{CLIENT_SECRET_VERSION}"
            theSecret = secrets.access_secret_version(name=secret_path).payload.data.decode("utf-8")
            client_secrets = json.loads(theSecret)
            CLIENT_ID = client_secrets.get("FN_CLIENT_ID")
            CLIENT_SECRET = client_secrets.get("FN_CLIENT_SECRET")
            if CLIENT_ID is None:
                raise RuntimeError("We are not running locally, but CLIENT_ID is not set. Dang. Did you mean to set GLOWSCRIPT_RUNNING_LOCALLY?")
        else:
            CLIENT_ID = ''
            CLIENT_SECRET = ''

        self.cache['CLIENT_ID'] = CLIENT_ID
        self.cache['CLIENT_SECRET'] = CLIENT_SECRET

    def getID(self):
        theID = self.cache.get('CLIENT_ID')
        if theID is None:
            self.fillCache()
            theID = self.cache.get('CLIENT_ID')
        return theID

    def getSecret(self):
        theSecret = self.cache.get('CLIENT_SECRET')
        if theSecret is None:
            self.fillCache()
            theSecret = self.cache.get('CLIENT_SECRET')
        return theSecret

secret_cache = SecretCache()

def fillAuthNamespace():
    """
    We've got to get the oath object lazily since the client_id and client_secret are stored in the cloud.
    """
    app.config.update(GOOGLE_CLIENT_ID=secret_cache.getID(), GOOGLE_CLIENT_SECRET=secret_cache.getSecret())

    oauth = OAuth(app)
    oauth.register(
        name='google',
        server_metadata_url=CONF_URL,
        client_kwargs={
            'scope': 'openid email profile'
        }
    )
    authNamespace['oauth'] = oauth
    return oauth

def is_logged_in():
    return ('user' in session) or (routes.is_running_locally())

def get_user_info():
    if routes.is_running_locally():
        return {'email':'localuser@local.host'}

    return session.get('user') or {}

OUR_HOSTS = ('glowscript.org', 'www.glowscript.org', 'legacy.webvpython.org')

def is_our_host(host):
    """
    May a sign-in be passed on to this host? Whoever receives it can finish it, so only exact
    names will do: the site itself, a developer's own machine, or a deployed version of this
    project. Those start with a digit, which a project's name can't, so no other project fits.
    """
    if not isinstance(host, str):
        return False
    project = re.escape(os.environ.get('GOOGLE_CLOUD_PROJECT') or 'glowscript')
    return (host in OUR_HOSTS
            or re.fullmatch(r'localhost(:[0-9]+)?', host) is not None
            or re.fullmatch(r'[0-9]{8}t[0-9]{6}-dot-' + project + r'\.appspot\.com', host) is not None)

def get_return_host(state):
    """
    The host where a sign-in started, from the state that login() made, or None if unreadable.
    """
    try:
        return json.loads(base64.b64decode(state)).get('dstHost')
    except (ValueError, AttributeError):
        return None

@app.route('/google/login')
def login():
    """
    This is a bit too tricky, but I couldn't find another way. Google only allows specific 
    redirect URLs to use OAuth2. We want to be able to test with alternative version specific servers
    (e.g., 20201227t175543-dot-py38-glowscript.uc.r.appspot.com). The solution here is to embed
    the real hostname in the state parameter and have the 'approved' server redirect back 
    to the host we're actually testing.
    """
    redirect_uri = get_redirect_uri()
    stateDict = {'dstHost':routes.get_auth_host_name(), 'salt':generate_token()}
    state = base64.b64encode(json.dumps(stateDict).encode()).decode()
    oauth = authNamespace.get('oauth') or fillAuthNamespace()
    return oauth.google.authorize_redirect(redirect_uri, state=state)

@app.route('/google/auth')
def auth():
    auth_host = routes.get_auth_host_name()
    stateEncoded = request.args.get('state')

    if stateEncoded:
        dstHost = get_return_host(stateEncoded)
        if dstHost != auth_host:                  # check to see if we are the final server
            if not is_our_host(dstHost):          # never hand a sign-in to anyone else
                app.logger.warning("Sign-in not passed on to %r", dstHost)
                return redirect('/')
            oldURL = urlparse(request.url)        # we must be the Google Listed server, redirect
            if dstHost.startswith('localhost'):
                scheme = 'http'                   # no ssl for localhost
            else:
                scheme = oldURL[0]
            newURL = urlunparse((scheme,dstHost) + oldURL[2:])  # build the final URL
            return redirect(newURL)
    else:
        # A bare /google/auth with no state — a bookmark or a manually edited
        # URL. Processing it can only crash; send them home to start over.
        app.logger.info("Yikes! No state found. This shouldn't happen.")
        return redirect('/')

    #
    # If we get to here it means we're the final server. Go ahead and process.
    #
        
    oauth = authNamespace.get('oauth') or fillAuthNamespace()
    try:
        token = oauth.google.authorize_access_token()
    except RequestException as err:
        # The outbound token exchange to Google failed at the NETWORK level, so
        # this never became an OAuthError and escaped the handler below as a
        # bare GAE 500. Reported 2026-09-05 (one request hung 13.2s before the
        # far end dropped it) as two Error Reporting alerts — RemoteDisconnected
        # and the requests/urllib3 wrapper of it, one event split by stack
        # signature. Rare next to the replay case, and just as unrecoverable
        # here: the single-use state is spent either way, so retrying THIS URL
        # cannot work. Send them somewhere they can start over.
        app.logger.warning("OAuth token exchange failed to reach Google (%s); sending user home to retry", err)
        return redirect('/')
    except OAuthError as err:
        # The state is single-use and lives in the session cookie, so this is
        # reached by two real populations, both harmless and both unrecoverable
        # on THIS request:
        #   - a refresh/replay of the callback URL (the state was consumed on
        #     the first attempt) — observed live as one machine retrying a dead
        #     callback 68 times, each retry a bare GAE 500 page;
        #   - a browser that refused the session cookie, so no state exists.
        # Production ran at a steady 1-2% of sign-ins failing this way. A retry
        # of the same URL can never succeed, so the only useful answer is a
        # clean landing where the user can simply sign in again.
        app.logger.warning("OAuth callback failed (%s); sending user home to retry", err.error)
        return redirect('/')
    user = token['userinfo']
    
    if check_auth_host_for_preview(auth_host): # are we in a preview version?
        if user.get('email') not in get_preview_users():  # only finish login for these guys
            return redirect('/')

    session['user'] = user
    return redirect('/')

@app.route('/google/logout')
def logout():
    session.pop('user', None)
    return redirect('/')
