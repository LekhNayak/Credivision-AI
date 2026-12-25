"""Confirmation, documents and the income link (SDD section 8)."""

from collections.abc import Callable, Coroutine
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, Request, Response, UploadFile
from fastapi.routing import APIRoute
from starlette.types import Message, Receive, Scope

from app.core.auth import AnyMe, ApplicantMe, CoapplicantMe
from app.core.db import Db
from app.core.enums import DocumentType
from app.core.idempotency import Idem
from app.core.redis import rate_limit
from app.core.schemas import (
    ApplicationView,
    ConfirmRequest,
    DocumentList,
    DocumentView,
    FieldList,
    FieldPatch,
    FieldView,
    IncomeLinkRequest,
)
from app.entry.router import Adapters
from app.verification import documents, fields
from app.verification.files import MAX_BYTES

MAX_BODY = MAX_BYTES + 5 * 1024 * 1024  # one file, plus a few small camera frames


async def read_limited(scope: Scope, receive: Receive) -> Request:
    """Read the body, but stop as soon as it is too large.

    The form parser has no total limit. Reading first also lets both the parser and the
    idempotency check use the same bytes.
    """
    size = 0

    async def counted() -> Message:
        nonlocal size
        message = await receive()
        size += len(message.get("body", b""))
        if size > MAX_BODY:
            raise documents.too_large()
        return message

    request = Request(scope, counted)
    await request.body()
    return request


class LimitedRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handle = super().get_route_handler()

        async def limited(request: Request) -> Response:
            return await handle(await read_limited(request.scope, request.receive))

        return limited


router = APIRouter(tags=["verification"], route_class=LimitedRoute)


@router.get("/me/fields")
def list_fields(me: ApplicantMe, db: Db) -> FieldList:
    return fields.list_fields(db, me.application)


@router.patch("/me/fields/{key}")
def edit_field(key: str, body: FieldPatch, me: ApplicantMe, db: Db) -> FieldView:
    return fields.edit_field(db, me, key, body)


@router.post("/me/fields/confirm")
def confirm_fields(body: ConfirmRequest, me: ApplicantMe, db: Db, idem: Idem) -> ApplicationView:
    return idem.run(str(me.person.id), ApplicationView, lambda: fields.confirm_fields(db, me, body))


@router.get("/me/documents")
def list_documents(me: AnyMe, db: Db) -> DocumentList:
    return documents.list_documents(db, me)


@router.post("/me/documents", status_code=201)
def upload_document(
    type: Annotated[DocumentType, Form()],
    file: Annotated[UploadFile, File(description="JPEG, PNG or PDF, up to 10 MB")],
    me: AnyMe,
    db: Db,
    providers: Adapters,
    idem: Idem,
    frames: Annotated[
        list[UploadFile] | None, File(description="SELFIE only: extra live camera frames")
    ] = None,
) -> DocumentView:
    rate_limit("upload", 10, 60, str(me.person.id))
    extra = [frame.file for frame in frames or []]
    return idem.run(
        str(me.person.id),
        DocumentView,
        lambda: documents.upload_document(db, me, type, file.file, extra, providers),
    )


@router.post("/me/documents/submit")
def submit_documents(me: ApplicantMe, db: Db, idem: Idem) -> ApplicationView:
    return idem.run(str(me.person.id), ApplicationView, lambda: documents.submit_documents(db, me))


@router.post("/me/income-link")
def answer_income_link(
    body: IncomeLinkRequest, me: CoapplicantMe, db: Db, idem: Idem
) -> ApplicationView:
    """Simulated Account Aggregator approval. This is the last co-applicant task."""
    return idem.run(
        str(me.person.id),
        ApplicationView,
        lambda: documents.answer_income_link(db, me, body.approved),
    )
