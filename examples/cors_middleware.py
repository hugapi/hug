import hug

api = hug.API(__name__)
api.http.add_middleware(hug.middleware.CORSMiddleware(api, allow_origins=["https://app.example"], max_age=10))


@hug.get("/demo")
def get_demo():
    return {"result": "Hello World"}
