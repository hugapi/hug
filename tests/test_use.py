"""tests/test_use.py.

Tests to ensure hugs service consuming classes, that are the backbone of the seamless micro-service concept,
work as intended

Copyright (C) 2016 Timothy Edmund Crosley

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
import socket
import struct

import pytest
import requests

import hug
from hug import use


class TestService(object):
    """Test to ensure the base Service object works as a base Abstract service runner"""

    service = use.Service(version=1, timeout=100, raise_on=(500,))

    def test_init(self):
        """Test to ensure base service instantiation populates expected attributes"""
        assert self.service.version == 1
        assert self.service.raise_on == (500,)
        assert self.service.timeout == 100

    def test_request(self):
        """Test to ensure the abstract service request method raises NotImplementedError to show its abstract nature"""
        with pytest.raises(NotImplementedError):
            self.service.request("POST", "endpoint")

    def test_get(self):
        """Test to ensure the abstract service get method raises NotImplementedError to show its abstract nature"""
        with pytest.raises(NotImplementedError):
            self.service.get("endpoint")

    def test_post(self):
        """Test to ensure the abstract service post method raises NotImplementedError to show its abstract nature"""
        with pytest.raises(NotImplementedError):
            self.service.post("endpoint")

    def test_delete(self):
        """Test to ensure the abstract service delete method raises NotImplementedError to show its abstract nature"""
        with pytest.raises(NotImplementedError):
            self.service.delete("endpoint")

    def test_put(self):
        """Test to ensure the abstract service put method raises NotImplementedError to show its abstract nature"""
        with pytest.raises(NotImplementedError):
            self.service.put("endpoint")

    def test_trace(self):
        """Test to ensure the abstract service trace method raises NotImplementedError to show its abstract nature"""
        with pytest.raises(NotImplementedError):
            self.service.trace("endpoint")

    def test_patch(self):
        """Test to ensure the abstract service patch method raises NotImplementedError to show its abstract nature"""
        with pytest.raises(NotImplementedError):
            self.service.patch("endpoint")

    def test_options(self):
        """Test to ensure the abstract service options method raises NotImplementedError to show its abstract nature"""
        with pytest.raises(NotImplementedError):
            self.service.options("endpoint")

    def test_head(self):
        """Test to ensure the abstract service head method raises NotImplementedError to show its abstract nature"""
        with pytest.raises(NotImplementedError):
            self.service.head("endpoint")

    def test_connect(self):
        """Test to ensure the abstract service connect method raises NotImplementedError to show its abstract nature"""
        with pytest.raises(NotImplementedError):
            self.service.connect("endpoint")


class TestHTTP(object):
    """Test to ensure the HTTP Service object enables pulling data from external HTTP services"""

    service = use.HTTP("http://www.google.com/", raise_on=(404, 400))
    url_service = use.HTTP("http://www.google.com/", raise_on=(404, 400), json_transport=False)

    def test_init(self):
        """Test to ensure HTTP service instantiation populates expected attributes"""
        assert self.service.endpoint == "http://www.google.com/"
        assert self.service.raise_on == (404, 400)

    @pytest.mark.parametrize(
        "method",
        ("get", "post", "delete", "put", "trace", "patch", "options", "head", "connect"),
    )
    def test_url_params_and_timeout(self, method, monkeypatch):
        """Test to ensure the url_params and timeout arguments are used for the request"""
        service = use.HTTP("http://localhost/", version=1, timeout=5)
        calls = []

        def request(method, url, **kwargs):
            calls.append((method, url, kwargs["timeout"], kwargs["json"]))
            response = requests.Response()
            response.status_code = 200
            return response

        monkeypatch.setattr(service.session, "request", request)
        getattr(service, method)("users/{id}", url_params={"id": 3}, name="hug")
        getattr(service, method)("users", timeout=1)
        assert calls == [
            (method.upper(), "http://localhost/1/users/3", 5, {"name": "hug"}),
            (method.upper(), "http://localhost/1/users", 1, {}),
        ]

    def test_url_template_compatibility(self, monkeypatch):
        service = use.HTTP("https://example.org/", json_transport=False)
        calls = []

        def request(method, url, **kwargs):
            calls.append((url, kwargs["params"], kwargs["timeout"]))
            response = requests.Response()
            response.status_code = 200
            return response

        monkeypatch.setattr(service.session, "request", request)
        service.request("GET", "users/{0[id]}", url_params={"id": 3})
        service.get("users/{id}", url_params={"id": 4}, page=2, timeout=(1, 3))
        service.request("GET", "users/{}", url_params=5)
        with pytest.raises(KeyError):
            service.get("users/{id}", url_params={"name": "Ann"})
        assert calls == [
            ("https://example.org/users/3", {}, None),
            ("https://example.org/users/4", {"page": 2}, (1, 3)),
            ("https://example.org/users/5", {}, None),
        ]

    @pytest.mark.extnetwork
    def test_request(self):
        """Test so ensure the HTTP service can successfully be used to pull data from an external service"""
        response = self.url_service.request("GET", "search", query="api")
        assert response
        assert response.data

        with pytest.raises(requests.HTTPError):
            response = self.service.request("GET", "search", query="api")

        with pytest.raises(requests.HTTPError):
            self.url_service.request("GET", "not_found", query="api")


class TestLocal(object):
    """Test to ensure the Local Service object enables pulling data from internal hug APIs with minimal overhead"""

    service = use.Local(__name__)

    def test_init(self):
        """Test to ensure the Local service instantiation populates the expected attributes"""
        assert isinstance(self.service.api, hug.API)

    def test_request(self):
        """Test to ensure requesting data from a local service works as expected"""
        assert self.service.get("hello_world").data == "Hi!"
        assert self.service.get("not_there").status_code == 404
        assert self.service.get("validation_error").status_code == 400
        assert self.service.get("greet", url_params={"name": "Ann"}).data == "Hi Ann!"

        self.service.raise_on = (404, 500)
        with pytest.raises(requests.HTTPError):
            assert self.service.get("not_there")

        with pytest.raises(requests.HTTPError):
            assert self.service.get("exception")


class TestSocket(object):
    """Test to ensure the Socket Service object enables sending/receiving data from arbitrary server/port sockets"""

    on_unix = getattr(socket, "AF_UNIX", False)
    tcp_service = use.Socket(connect_to=("www.google.com", 80), proto="tcp", timeout=60)
    udp_service = use.Socket(connect_to=("8.8.8.8", 53), proto="udp", timeout=60)

    def test_init(self):
        """Test to ensure the Socket service instantiation populates the expected attributes"""
        assert isinstance(self.tcp_service, use.Service)

    def test_protocols(self):
        """Test to ensure all supported protocols are present"""
        protocols = sorted(["tcp", "udp", "unix_stream", "unix_dgram"])
        if self.on_unix:
            assert sorted(self.tcp_service.protocols) == protocols
        else:
            protocols.remove("unix_stream")
            protocols.remove("unix_dgram")
            assert sorted(self.tcp_service.protocols) == protocols

    def test_streams(self):
        if self.on_unix:
            assert set(self.tcp_service.streams) == set(("tcp", "unix_stream"))
        else:
            assert set(self.tcp_service.streams) == set(("tcp",))

    def test_datagrams(self):
        if self.on_unix:
            assert set(self.tcp_service.datagrams) == set(("udp", "unix_dgram"))
        else:
            assert set(self.tcp_service.datagrams) == set(("udp",))

    def test_inet(self):
        assert set(self.tcp_service.inet) == set(("tcp", "udp"))

    def test_unix(self):
        if self.on_unix:
            assert set(self.tcp_service.unix) == set(("unix_stream", "unix_dgram"))
        else:
            assert set(self.tcp_service.unix) == set()

    def test_connection(self):
        assert self.tcp_service.connection.connect_to == ("www.google.com", 80)
        assert self.tcp_service.connection.proto == "tcp"
        assert set(self.tcp_service.connection.sockopts) == set()

    def test_settimeout(self):
        self.tcp_service.settimeout(60)
        assert self.tcp_service.timeout == 60

    def test_connection_sockopts_unit(self):
        self.tcp_service.connection.sockopts.clear()
        self.tcp_service.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        assert self.tcp_service.connection.sockopts == {(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)}

    def test_connection_sockopts_batch(self):
        self.tcp_service.setsockopt(
            (
                (socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1),
                (socket.SOL_SOCKET, socket.SO_REUSEADDR, 1),
            )
        )
        assert self.tcp_service.connection.sockopts == {
            (socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1),
            (socket.SOL_SOCKET, socket.SO_REUSEADDR, 1),
        }

    @pytest.mark.extnetwork
    def test_datagram_request(self):
        """Test to ensure requesting data from a socket service works as expected"""
        packet = struct.pack("!HHHHHH", 0x0001, 0x0100, 1, 0, 0, 0)
        for name in ("www", "google", "com"):
            header = b"!b"
            header += bytes(str(len(name)), "utf-8") + b"s"
            query = struct.pack(header, len(name), name.encode("utf-8"))
            packet = packet + query

        dns_query = packet + struct.pack("!bHH", 0, 1, 1)
        assert (
            len(self.udp_service.request(dns_query.decode("utf-8"), buffer_size=4096).data.read())
            > 0
        )


@hug.get()
def hello_world():
    return "Hi!"


@hug.get("/greet/{name}")
def greet(name):
    return "Hi {0}!".format(name)


@hug.get()
def exception(response):
    response.status = hug.HTTP_500


@hug.get()
def validation_error(data):
    return data
