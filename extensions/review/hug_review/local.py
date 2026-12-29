"""One confirmed request to a trusted local chat-completions socket."""

import http.client
import json
import socket


def ask(address, payload):
    body = payload.encode()
    try:
        with socket.socket(socket.AF_UNIX) as connection:
            connection.settimeout(90)
            connection.connect(str(address))
            headers = (
                "POST /v1/chat/completions HTTP/1.1\r\n"
                "Host: localhost\r\nConnection: close\r\n"
                "Content-Type: application/json\r\n"
                f"Content-Length: {len(body)}\r\n\r\n"
            )
            connection.sendall(headers.encode() + body)
            with http.client.HTTPResponse(connection) as response:
                response.begin()
                if response.status != 200:
                    raise ValueError("The local provider refused the request")
                data = response.read(65537)
        if len(data) > 65536:
            raise ValueError("Response is too large")
        answer = json.loads(data)["choices"][0]["message"]["content"]
        if not isinstance(answer, str):
            raise TypeError("Expected a text answer")
    except (
        http.client.HTTPException,
        ValueError,
        IndexError,
        TypeError,
        KeyError,
        OSError,
        RecursionError,
    ):
        raise ValueError(
            "Local review failed. Check the provider before deciding whether to try again."
        ) from None
    return answer
