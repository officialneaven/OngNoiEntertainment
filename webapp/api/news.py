"""Public RSS feed shared by the Vercel home page and the local app."""
from fastapi import FastAPI, Response

import hub

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/api/news")
def news(response: Response):
    response.headers["Cache-Control"] = "public, max-age=60, s-maxage=300, stale-while-revalidate=60"
    return hub.news()
