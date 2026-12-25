"""Offer, Key Fact Statement and simulated loan (SDD section 11). Task T1-C replaces the 501s."""

from fastapi import APIRouter, Response

from app.core.auth import ApplicantMe
from app.core.db import Db
from app.core.errors import not_implemented
from app.core.idempotency import Idem
from app.core.schemas import OfferView

router = APIRouter(prefix="/me", tags=["offer"])


@router.get("/offer")
def get_offer(me: ApplicantMe, db: Db) -> OfferView:
    raise not_implemented("T1-C")


@router.get(
    "/offer/kfs.pdf",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}, "description": "Demo KFS"}},
)
def get_kfs_pdf(me: ApplicantMe, db: Db) -> Response:
    raise not_implemented("T1-C")


@router.post("/offer/acknowledge")
def acknowledge_offer(me: ApplicantMe, db: Db, idem: Idem) -> OfferView:
    raise not_implemented("T1-C")


@router.post("/offer/accept")
def accept_offer(me: ApplicantMe, db: Db, idem: Idem) -> OfferView:
    raise not_implemented("T1-C")


@router.post("/loan/cooling-off-exit")
def exit_loan(me: ApplicantMe, db: Db, idem: Idem) -> OfferView:
    raise not_implemented("T1-C")
