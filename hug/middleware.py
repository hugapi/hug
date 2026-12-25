"""hug/middleware.py

A collection of useful middlewares to automate common hug functionality

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation
the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and
to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or
substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED
TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL
THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF
CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR
OTHER DEALINGS IN THE SOFTWARE.

"""
from __future__ import absolute_import

import logging
import re
import uuid
from copy import deepcopy
from hug.exceptions import StoreKeyNotFound
from datetime import datetime, timezone


class SessionMiddleware(object):
    """Simple session middleware.

    Injects a session dictionary into the context of a request, sets a session cookie,
    and stores/restores data via a coupled store object.

    A session store object must implement the following methods:
    * get(session_id) - return session data
    * exists(session_id) - return boolean if session ID exists or not
    * set(session_id, session_data) - save session data for given session ID

    The name of the context key can be set via the 'context_name' argument.
    The cookie arguments are the same as for falcons set_cookie() function, just prefixed with 'cookie_'.
    """

    __slots__ = (
        "store",
        "context_name",
        "cookie_name",
        "cookie_expires",
        "cookie_max_age",
        "cookie_domain",
        "cookie_path",
        "cookie_secure",
        "cookie_http_only",
    )

    def __init__(
        self,
        store,
        context_name="session",
        cookie_name="sid",
        cookie_expires=None,
        cookie_max_age=None,
        cookie_domain=None,
        cookie_path=None,
        cookie_secure=True,
        cookie_http_only=True,
    ):
        self.store = store
        self.context_name = context_name
        self.cookie_name = cookie_name
        self.cookie_expires = cookie_expires
        self.cookie_max_age = cookie_max_age
        self.cookie_domain = cookie_domain
        self.cookie_path = cookie_path
        self.cookie_secure = cookie_secure
        self.cookie_http_only = cookie_http_only

    def generate_sid(self):
        """Generate a UUID4 string."""
        return str(uuid.uuid4())

    def process_request(self, request, response):
        """Get session ID from cookie, load corresponding session data from coupled store and inject session data into
            the request context.
        """
        sid = request.cookies.get(self.cookie_name, None)
        data = {}
        if sid and self.store.exists(sid):
            try:
                data = self.store.get(sid)
            except StoreKeyNotFound:
                pass
            else:
                request.env["hug.session.{}".format(id(self))] = (sid, deepcopy(data))
        request.context[self.context_name] = data

    def process_response(self, request, response, resource, req_succeeded):
        """Persist before sending a cookie. Never reuse a missing or invalidated session."""
        sid, original = request.env.pop("hug.session.{}".format(id(self)), (None, None))
        data = request.context.get(self.context_name, {})
        if sid is not None and hasattr(self.store, "commit_session"):
            try:
                self.store.commit_session(sid, original, data)
            except StoreKeyNotFound:
                sid, data = None, {}
        elif sid is not None:
            if self.store.exists(sid):
                self.store.set(sid, data)
            else:
                sid, data = None, {}
        if sid is None:
            sid = self.generate_sid()
            self.store.set(sid, data)
        response.set_cookie(
            self.cookie_name,
            sid,
            expires=self.cookie_expires,
            max_age=self.cookie_max_age,
            domain=self.cookie_domain,
            path=self.cookie_path,
            secure=self.cookie_secure,
            http_only=self.cookie_http_only,
        )


class LogMiddleware(object):
    """A middleware that logs all incoming requests and outgoing responses that make their way through the API"""

    __slots__ = ("logger", "exclude_methods")

    def __init__(self, logger=None, exclude_methods=()):
        self.exclude_methods = {method.upper() for method in exclude_methods}
        self.logger = logger if logger is not None else logging.getLogger("hug")

    def _generate_combined_log(self, request, response):
        """Given a request/response pair, generate a logging format similar to the NGINX combined style."""
        current_time = datetime.now(timezone.utc)
        data_len = "-" if response.data is None else len(response.data)
        return "{0} - - [{1}] {2} {3} {4} {5} {6}".format(
            request.remote_addr,
            current_time,
            request.method,
            request.relative_uri,
            response.status,
            data_len,
            request.user_agent,
        )

    def process_request(self, request, response):
        """Logs the basic endpoint requested"""
        if request.method in self.exclude_methods:
            return
        self.logger.info(
            "Requested: {0} {1} {2}".format(
                request.method, request.relative_uri, request.content_type
            )
        )

    def process_response(self, request, response, resource, req_succeeded):
        """Logs the basic data returned by the API"""
        if request.method in self.exclude_methods:
            return
        self.logger.info(self._generate_combined_log(request, response))


class CORSMiddleware(object):
    """A middleware for allowing cross-origin request sharing (CORS)

    Adds appropriate Access-Control-* headers to the HTTP responses returned from the hug API,
    especially for HTTP OPTIONS responses used in CORS preflighting.
    No origins are allowed by default. List exact origins for credentialed requests.
    A wildcard allows public access without credentials.
    """

    __slots__ = ("api", "allow_origins", "allow_credentials", "max_age")

    def __init__(
        self, api, allow_origins: list = None, allow_credentials: bool = True, max_age: int = None
    ):
        if isinstance(allow_origins, str):
            allow_origins = [allow_origins]
        self.api = api
        self.allow_origins = [] if allow_origins is None else allow_origins
        self.allow_credentials = allow_credentials
        self.max_age = max_age

    def _match_methods(self, reqpath):
        """Resolve preflights even when Falcon has no resource for a versioned URL."""
        path = reqpath.rstrip("/") or "/"
        for base, routes in self.api.http.routes.items():
            if base and path != base and not path.startswith(base + "/"):
                continue
            relative = path[len(base):] or "/"
            unversioned = re.sub(r"^/v[0-9]+(?=/|$)", "", relative) or "/"
            for candidate in (relative, unversioned) if relative != unversioned else (relative,):
                for route in sorted(routes, key=lambda key: "{" in key):
                    template = route.rstrip("/") or "/"
                    parts = re.split(r"({[^{}]+})", template)
                    pattern = "".join(
                        "[^/]+" if i % 2 else re.escape(part) for i, part in enumerate(parts)
                    )
                    if re.fullmatch(pattern, candidate):
                        return route, routes[route]
        return None, {}

    def match_route(self, reqpath):
        """Return the registered route template matching the request path."""
        return self._match_methods(reqpath)[0]

    def process_response(self, request, response, resource, req_succeeded):
        """Add CORS headers to the response"""
        if self.allow_origins:
            response.append_header("Vary", "Origin")
        origin = request.get_header("ORIGIN")
        if origin and "*" in self.allow_origins:
            response.set_header("Access-Control-Allow-Origin", "*")
        elif origin and origin in self.allow_origins:
            response.set_header("Access-Control-Allow-Origin", origin)
            if self.allow_credentials:
                response.set_header("Access-Control-Allow-Credentials", "true")

        if request.method == "OPTIONS":  # check if we are handling a preflight request
            if resource is not None and hasattr(resource, "_fields"):
                allowed_methods = {
                    name[3:].upper() for name in resource._fields if name.startswith("on_")
                }
            else:
                allowed_methods = set(self._match_methods(request.path)[1])
            allowed_methods.add("OPTIONS")

            # return allowed methods
            response.set_header("Access-Control-Allow-Methods", ", ".join(allowed_methods))
            response.set_header("Allow", ", ".join(allowed_methods))

            # get all requested headers and echo them back
            requested_headers = request.get_header("Access-Control-Request-Headers")
            response.set_header("Access-Control-Allow-Headers", requested_headers or "")

            # return valid caching time
            if self.max_age is not None:
                response.set_header("Access-Control-Max-Age", str(self.max_age))
