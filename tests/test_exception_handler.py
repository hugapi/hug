"""Selection of directly registered and inherited HTTP exception handlers."""
import pytest

import hug


@pytest.mark.parametrize("exact", [True, False])
def test_handler_direct_exception(hug_api, exact):
    class FriendlyError(ValueError):
        pass

    @hug.get("/test", api=hug_api)
    def test():
        raise FriendlyError()

    def handle(request, response, exception):
        response.data = hug.output_format.json("friendly")

    def fallback(request, response, exception):
        response.data = hug.output_format.json("fallback")

    error_type = FriendlyError if exact else ValueError
    hug_api.http.add_exception_handler(error_type, fallback)
    hug_api.http.add_exception_handler(error_type, handle)
    hug_api.http.add_exception_handler(Exception, fallback)
    assert hug.test.get(hug_api, "/test").data == "friendly"
