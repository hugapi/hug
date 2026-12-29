import inventory

import hug
from hug.asgi import Application

routes = hug.Group()
routes.post("/get_product")(inventory.get_product)
routes.post("/reserve")(inventory.reserve)
app = Application(routes, host="127.0.0.1:8080")
