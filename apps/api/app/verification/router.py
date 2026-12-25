"""Confirmation, documents and the income link (SDD section 8). Task T1-D replaces the 501s."""

from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile

from app.core.auth import AnyMe, ApplicantMe, CoapplicantMe
from app.core.db import Db
from app.core.enums import DocumentType
from app.core.errors import not_implemented
from app.core.idempotency import Idem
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
from app.verification import fields

router = APIRouter(tags=["verification"])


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
    raise not_implemented("T1-D")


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
    raise not_implemented("T1-D")


@router.post("/me/documents/submit")
def submit_documents(me: ApplicantMe, db: Db, idem: Idem) -> ApplicationView:
    raise not_implemented("T1-D")


@router.post("/me/income-link")
def answer_income_link(
    body: IncomeLinkRequest, me: CoapplicantMe, db: Db, idem: Idem
) -> ApplicationView:
    """Simulated Account Aggregator approval. This is the last co-applicant task."""
    raise not_implemented("T1-D")
