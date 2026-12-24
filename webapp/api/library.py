"""Public, read-only access to the two configured book folders."""
import re

from fastapi import FastAPI, HTTPException, Query, Request

import catalog
import main as books

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def no_store(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.get("/api/library")
def library(path: str, folder_id: str = "", q: str = Query("", max_length=150),
            page: int = Query(0, ge=0), original: bool = False):
    if not catalog.cloud:
        raise HTTPException(503, "Thư viện chưa được kết nối.")
    if path == "sources":
        return {"mine": catalog.MYBOOK_FOLDER, "library": catalog.LIB_FOLDER}
    if path == "status":
        ok, error = catalog.check_token()
        return {
            "connected": True,
            "tokenOk": ok,
            "mine": catalog.MYBOOK_FOLDER,
            "library": catalog.LIB_FOLDER,
            "error": error,
        }
    if path == "drive/list":
        return catalog.list_folder(folder_id)
    if path == "drive/search":
        words = catalog._name(q).split()
        try:
            personal = catalog.list_folder(catalog.MYBOOK_FOLDER)
            matches = {item["id"]: item for item in catalog.search_books(q)}
            for item in personal:
                if not item["isFolder"] and all(word in catalog._name(item["name"]) for word in words):
                    matches[item["id"]] = dict(item, personal=True)
            return {"files": [dict(item, source="book") for item in matches.values()], **catalog.search_status()}
        except HTTPException as error:
            if error.status_code in (404, 502, 503):
                return {"files": [], "indexing": False, "partial": True, "driveError": error.detail}
            raise
    match = re.fullmatch(r"drive/file/([a-zA-Z0-9_-]+)/(read|chapters)", path)
    if match:
        file_id, action = match.groups()
        if action == "chapters":
            return books.chapter_list(file_id)
        return books.read(file_id, page, original)
    raise HTTPException(404, "Không tìm thấy mục này.")
