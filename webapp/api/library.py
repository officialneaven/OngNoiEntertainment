"""Private, read-only entry point for the hosted bookshelf."""
import hashlib
import hmac
import re
import time

from fastapi import FastAPI, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

import catalog
import main as books

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
COOKIE = "__Host-library"
WEEK = 7 * 86400


@app.middleware("http")
async def private(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "private, no-store"
    return response


def digest():
    if not catalog.cloud:
        raise HTTPException(503, "Thư viện chưa được kết nối.")
    return catalog.cloud["password"]


def signed(expiry):
    mac = hmac.digest(bytes.fromhex(digest()), f"library:{expiry}".encode(), "sha256")
    return f"{expiry}.{mac.hex()}"


def authenticated(request):
    cookie = request.cookies.get(COOKIE, "")
    expiry = cookie.partition(".")[0]
    return bool(re.fullmatch(r"[0-9]{10}\.[a-f0-9]{64}", cookie)
                and int(expiry) > time.time() and hmac.compare_digest(signed(expiry), cookie))


class Login(BaseModel):
    password: str = Field(default="", max_length=128)


@app.post("/api/library")
def login(request: Request, response: Response, path: str, body: Login):
    if request.headers.get("origin") != "https://" + request.headers.get("host", ""):
        raise HTTPException(403, "Hãy mở lại trang thư viện.")
    if path == "logout":
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict")
        return {"loggedIn": False}
    if path != "login" or not hmac.compare_digest(hashlib.sha256(body.password.encode()).hexdigest(), digest()):
        raise HTTPException(401, "Mật khẩu chưa đúng.")
    response.set_cookie(COOKIE, signed(int(time.time()) + WEEK), max_age=WEEK,
                        secure=True, httponly=True, samesite="strict")
    return {"loggedIn": True}


@app.get("/api/library")
def library(request: Request, path: str, folder_id: str = "", q: str = Query("", max_length=150),
            page: int = Query(0, ge=0), original: bool = False):
    digest()
    if path == "session":
        return {"loggedIn": authenticated(request)}
    if not authenticated(request):
        raise HTTPException(401, "Hãy đăng nhập để đọc sách.")
    if path == "sources":
        return {"mine": catalog.MYBOOK_FOLDER, "library": catalog.LIB_FOLDER}
    if path == "drive/list":
        return catalog.list_folder(folder_id)
    if path == "drive/search":
        personal = catalog.list_folder(catalog.MYBOOK_FOLDER)
        words = catalog._name(q).split()
        matches = {item["id"]: item for item in catalog.search_books(q)}
        for item in personal:
            if not item["isFolder"] and all(word in catalog._name(item["name"]) for word in words):
                matches[item["id"]] = dict(item, personal=True)
        return {"files": [dict(item, source="book") for item in matches.values()], **catalog.search_status()}
    match = re.fullmatch(r"drive/file/([a-zA-Z0-9_-]+)/(read|chapters)", path)
    if match:
        file_id, action = match.groups()
        if action == "chapters":
            return books.chapter_list(file_id)
        return books.read(file_id, page, original)
    raise HTTPException(404, "Không tìm thấy mục này.")
