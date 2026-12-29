import hug

app = hug.Group()
items = {}


@app.post("/shelves/{shelf}/items", status=201)
def create(shelf: int, item: int, title: str):
    if (shelf, item) in items:
        return hug.Response(status=409)
    items[shelf, item] = title
    location = f"/shelves/{shelf}/items/{item}"
    return hug.Response(title, status=201, headers={"Location": location})


@app.get("/shelves/{shelf}/items/{item}")
def read(shelf: int, item: int):
    if (shelf, item) not in items:
        return hug.Response(status=404)
    return items[shelf, item]


@app.put("/shelves/{shelf}/items/{item}")
def replace(shelf: int, item: int, title: str):
    if (shelf, item) not in items:
        return hug.Response(status=404)
    items[shelf, item] = title
    return title


@app.delete("/shelves/{shelf}/items/{item}", status=204)
def delete(shelf: int, item: int):
    if items.pop((shelf, item), None) is None:
        return hug.Response(status=404)
    return hug.Response(status=204)


hug.mount(app)
