from typing import Any, Dict

class Response:
    data: Any
    status: str
    headers_dict: Dict[str, str]
    content_type: str

def call(method: str, api_or_module: Any, url: str, *args: Any, **kwargs: Any) -> Response: ...
def get(api_or_module: Any, url: str, *args: Any, **kwargs: Any) -> Response: ...

post = get
put = get
patch = get
delete = get
options = get
head = get
trace = get
connect = get

def cli(method: Any, *args: Any, **kwargs: Any) -> Any: ...

class Client:
    def __init__(self, api_or_module: Any) -> None: ...
    def get(self, url: str, *args: Any, **kwargs: Any) -> Response: ...
    post = get
    put = get
    patch = get
    delete = get
    options = get
    head = get
    trace = get
    connect = get
