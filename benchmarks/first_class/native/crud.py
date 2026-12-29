import hug

app = hug.Group(prefix="/shelves/{shelf}/items")
items = {}


@app.post("/", status=201)
def create(shelf: int, item: int, title: str):
    if (shelf, item) in items:
        return hug.Response(status=409)
    items[shelf, item] = title
    location = f"/shelves/{shelf}/items/{item}"
    return hug.Response(title, status=201, headers={"Location": location})


@app.get("/{item}")
def read(shelf: int, item: int):
    if (shelf, item) not in items:
        return hug.Response(status=404)
    return items[shelf, item]


@app.put("/{item}")
def replace(shelf: int, item: int, title: str):
    if (shelf, item) not in items:
        return hug.Response(status=404)
    items[shelf, item] = title
    return title


@app.delete("/{item}", status=204)
def delete(shelf: int, item: int):
    if items.pop((shelf, item), None) is None:
        return hug.Response(status=404)
    return hug.Response(status=204)


hug.mount(app)
