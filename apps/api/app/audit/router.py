import uuid

from fastapi import APIRouter

from app.audit.verify import verify_application
from app.core.auth import OfficerOrAuditor
from app.core.db import Db
from app.core.errors import not_found
from app.core.models import Application
from app.core.schemas import ChainVerification
from app.entry.router import Adapters

router = APIRouter(tags=["audit"])


@router.get("/staff/applications/{application_id}/audit/verify")
def verify_audit_chain(
    application_id: uuid.UUID, staff: OfficerOrAuditor, db: Db, providers: Adapters
) -> ChainVerification:
    if db.get(Application, application_id) is None:
        raise not_found()
    return verify_application(db, application_id, providers.ledger)
