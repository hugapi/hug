"""Serve a group on any WSGI server, such as gunicorn."""

from _hug_http._wsgi import Application

__all__ = ["Application"]
