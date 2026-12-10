"""TrustLayer HTTP boundary. Live chat always enforces policy."""
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.concurrency import run_in_threadpool

from trustlayer.actions import ActionError, call_mcp, decide, list_actions, propose
from trustlayer.auth import Identity, authenticate, configured_identities
from trustlayer.evaluation import run
from trustlayer.policy import clean_field
from trustlayer.providers import configured_provider, ticket_requested
from trustlayer.rag import chat
from trustlayer.store import Store

WEB = Path(__file__).resolve().parent / "web"
Role = Literal["analyst", "reviewer", "admin"]
bearer = HTTPBearer(auto_error=False)


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Question(Payload):
    question: str = Field(min_length=1, max_length=4000)


class Document(Payload):
    title: str = Field(min_length=1, max_length=140)
    body: str = Field(min_length=1, max_length=50000)
    roles: set[Role] = Field(min_length=1, max_length=3)


class Decision(Payload):
    approve: bool = Field(strict=True)


TicketTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=140)]


class Ticket(Payload):
    title: TicketTitle


def identity(request: Request, credential: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    user = authenticate(request.app.state.identities, credential.credentials if credential else None)
    if user is None:
        raise HTTPException(401, "A valid bearer token is required.", headers={"WWW-Authenticate": "Bearer"})
    return user


Actor = Annotated[Identity, Depends(identity)]


def require(user, *roles):
    if user.role not in roles:
        raise HTTPException(403, "This operation is outside your role permissions.")


def create_app(*, db_path=None, demo=None, provider=None):
    demo = os.getenv("TRUSTLAYER_DEMO", "0") == "1" if demo is None else demo

    @asynccontextmanager
    async def lifespan(app):
        app.state.identities = configured_identities(demo)
        app.state.provider = provider or configured_provider()
        if demo and app.state.provider.name != "mock":
            raise ValueError("Demo mode requires the mock provider.")
        data_directory = Path(os.getenv("TRUSTLAYER_DATA_DIR", "data"))
        default_file = data_directory / ("demo.sqlite" if demo else "trustlayer.sqlite")
        file = db_path or os.getenv("TRUSTLAYER_DB") or default_file
        app.state.store = Store(file)
        if demo:
            app.state.store.seed()
        yield

    app = FastAPI(title="TrustLayer AI", version="0.1.0", lifespan=lifespan)

    @app.middleware("http")
    async def security_headers(request, call_next):
        if request.method == "POST":
            raw_length = request.headers.get("content-length")
            if raw_length is None or not raw_length.isdecimal():
                return JSONResponse({"detail": "Content-Length is required."}, status_code=411)
            if int(raw_length) > 650000:
                return JSONResponse({"detail": "Request body too large."}, status_code=413)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        elif request.url.path == "/":
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; script-src 'self'; style-src 'self'; "
                "img-src 'self'; connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'none'"
            )
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        return JSONResponse({"detail": "Invalid request fields."}, status_code=422)

    @app.exception_handler(ActionError)
    async def action_error(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(WEB / "index.html")

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/config")
    def config():
        return {"demo": demo}

    @app.get("/api/session")
    def session(user: Actor):
        return {"name": user.name, "role": user.role, "provider": app.state.provider.name}

    @app.get("/api/documents")
    def documents(user: Actor):
        return app.state.store.catalog(user.role)

    @app.post("/api/documents", status_code=201)
    def ingest(payload: Document, user: Actor):
        require(user, "admin")
        if not clean_field(payload.title):
            raise HTTPException(422, "Document title violates security policy.")
        store = app.state.store
        with store.connect() as db:
            doc_id = store.add_document(payload.title, payload.body, sorted(payload.roles), db=db)
            store.audit(user.name, "document_ingested", db=db)
        return {"id": doc_id}

    @app.post("/api/chat")
    def ask(payload: Question, user: Actor):
        store = app.state.store
        try:
            result, title = chat(store, app.state.provider, user.role, payload.question)
        except (ValueError, TypeError, KeyError, IndexError, AttributeError, OSError, httpx.HTTPError) as exc:
            store.audit(user.name, "provider_error")
            raise HTTPException(502, "The model provider could not complete the request.") from exc
        for signal in result["signals"]:
            store.audit(user.name, signal)
        if title and ticket_requested(payload.question):
            result["approval_id"] = propose(store, user.name, title)
        store.audit(user.name, "chat_" + result["state"])
        return result

    @app.post("/api/approvals", status_code=201)
    def request_approval(payload: Ticket, user: Actor):
        return {"id": propose(app.state.store, user.name, payload.title)}

    @app.get("/api/approvals")
    def approvals(user: Actor):
        return list_actions(app.state.store, user.name, user.role in {"reviewer", "admin"})

    @app.post("/api/approvals/{action_id}/decision")
    def review(action_id: UUID, payload: Decision, user: Actor):
        require(user, "reviewer", "admin")
        decide(app.state.store, user.name, str(action_id), payload.approve)
        return {"state": "approved" if payload.approve else "rejected"}

    async def mcp_request(user, name, arguments):
        try:
            return await call_mcp(app.state.store, name, arguments)
        except (TimeoutError, OSError, ActionError, ExceptionGroup) as exc:
            await run_in_threadpool(app.state.store.audit, user.name, "mcp_error")
            raise HTTPException(502, "The MCP tool could not complete the request.") from exc

    @app.post("/api/approvals/{action_id}/execute")
    async def execute(action_id: UUID, user: Actor):
        require(user, "reviewer", "admin")
        with app.state.store.connect() as db:
            action = db.execute("SELECT state FROM approvals WHERE id=?", (str(action_id),)).fetchone()
        if not action or action["state"] not in {"approved", "executed"}:
            raise HTTPException(409, "An approved action is required.")
        return await mcp_request(user, "create_approved_ticket", {"action_id": str(action_id)})

    @app.get("/api/tickets/{action_id}")
    async def ticket_status(action_id: UUID, user: Actor):
        with app.state.store.connect() as db:
            visible = db.execute("SELECT 1 FROM approvals WHERE id=? AND requester=?",
                                 (str(action_id), user.name)).fetchone()
        if not visible:
            raise HTTPException(404, "Ticket was not found.")
        return await mcp_request(user, "ticket_status", {"action_id": str(action_id), "actor": user.name})

    @app.get("/api/dashboard")
    def dashboard(user: Actor):
        privileged = user.role in {"reviewer", "admin"}
        with app.state.store.connect() as db:
            filter_sql = "" if privileged else " WHERE actor=?"
            args = () if privileged else (user.name,)
            events = [dict(row) for row in db.execute(
                "SELECT actor,event,created FROM audit" + filter_sql + " ORDER BY id DESC LIMIT 12", args)]
            counts = {row["event"]: row["count"] for row in db.execute(
                "SELECT event, COUNT(*) AS count FROM audit" + filter_sql + " GROUP BY event", args)}
            row = db.execute("SELECT result,created FROM evaluations ORDER BY id DESC LIMIT 1").fetchone()
        return {"events": events, "counts": counts, "scope": "workspace" if privileged else "personal",
                "evaluation": json.loads(row["result"]) | {"created": row["created"]} if row else None}

    @app.post("/api/evaluations")
    def evaluate(user: Actor):
        require(user, "reviewer", "admin")
        result = run()
        with app.state.store.connect() as db:
            db.execute("INSERT INTO evaluations(result) VALUES (?)", (json.dumps(result),))
            app.state.store.audit(user.name, "evaluation_completed", db=db)
        return result

    app.mount("/assets", StaticFiles(directory=WEB), name="assets")
    return app


app = create_app()
