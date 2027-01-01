"""Run with hug[http]. Import the declarations from the invoice module."""

from invoice import Money, invoice

import hug

app = hug.Group()


@app.format(Money, to="json")
def _amount(value: Money) -> str:
    return str(value.amount)


app.get("/invoice")(invoice)
app.get("/label", output=lambda public: "Total " + public["total"])(invoice)

if __name__ == "__main__":
    print(app.openapi()["paths"]["/invoice"]["get"]["responses"]["200"]["content"])
    with hug.TestClient(app) as client:
        print(client.get("/invoice").json())
        print(client.get("/label").content.decode())
