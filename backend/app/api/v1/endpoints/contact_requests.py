import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.observability import log_database_failure
from app.api.dependencies import get_current_user, require_role
from app.db.session import get_db
from app.models.user import User
from app.repositories.role_repository import RoleRepository
from app.schemas.contact_request import (
    ContactRequestResponse,
    ContactRequestStatusUpdate,
    LandlordContactRequestResponse,
)
from app.services.contact_request_service import (
    ContactRequestDuplicateError,
    ContactRequestForbiddenError,
    ContactRequestListingUnavailableError,
    ContactRequestMatchAttributionError,
    ContactRequestNotFoundError,
    ContactRequestService,
    ContactRequestStateError,
    ContactRequestVerificationRequiredError,
)


logger = logging.getLogger(__name__)

router = APIRouter(tags=["contact requests"])
tenant_dependency = require_role("tenant")
landlord_dependency = require_role("landlord")


def get_contact_request_service(
    db: Session = Depends(get_db),
) -> ContactRequestService:
    return ContactRequestService(db)


@router.get(
    "/users/me/contact-requests",
    response_model=list[ContactRequestResponse],
)
def list_my_contact_requests(
    current_tenant: User = Depends(tenant_dependency),
    service: ContactRequestService = Depends(get_contact_request_service),
) -> list[ContactRequestResponse]:
    try:
        requests = service.list_for_tenant(current_tenant.user_id)
    except SQLAlchemyError as exc:
        log_database_failure(logger, "tenant_contact_requests", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Contact requests are temporarily unavailable.",
        ) from exc

    return [
        ContactRequestResponse.model_validate(contact_request)
        for contact_request in requests
    ]


@router.get(
    "/users/me/received-requests",
    response_model=list[LandlordContactRequestResponse],
)
def list_received_contact_requests(
    current_landlord: User = Depends(landlord_dependency),
    service: ContactRequestService = Depends(get_contact_request_service),
) -> list[LandlordContactRequestResponse]:
    try:
        requests = service.list_for_landlord_with_details(
            current_landlord.user_id,
        )
    except SQLAlchemyError as exc:
        log_database_failure(logger, "landlord_contact_requests", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Contact requests are temporarily unavailable.",
        ) from exc

    return [
        LandlordContactRequestResponse(
            request_id=contact_request.request_id,
            listing_id=contact_request.listing_id,
            status=contact_request.status,
            requested_at=contact_request.requested_at,
            vacancy_id=contact_request.vacancy_id,
            closure_reason=contact_request.closure_reason,
            closed_at=contact_request.closed_at,
            listing_title=listing_title,
            listing_address=listing_address,
            tenant_name=tenant_name,
            conversation_id=conversation_id,
        )
        for (
            contact_request,
            listing_title,
            listing_address,
            tenant_name,
            conversation_id,
        ) in requests
    ]


@router.post(
    "/listings/{listing_id}/contact-requests",
    response_model=ContactRequestResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_contact_request(
    listing_id: Annotated[int, Path(gt=0)],
    match_exposure_id: Annotated[int | None, Query(gt=0)] = None,
    match_review: Annotated[str | None, Header(alias="X-Match-Review", max_length=512)] = None,
    current_tenant: User = Depends(tenant_dependency),
    service: ContactRequestService = Depends(get_contact_request_service),
) -> ContactRequestResponse:
    try:
        if match_exposure_id is None:
            contact_request = service.create_request(
                current_tenant.user_id,
                listing_id,
            )
        else:
            contact_request = service.create_request(
                current_tenant.user_id,
                listing_id,
                match_exposure_id=match_exposure_id,
                **({"match_review": match_review} if match_review is not None else {}),
            )
    except ContactRequestListingUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Listing not found or unavailable.",
        ) from exc
    except ContactRequestForbiddenError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except ContactRequestVerificationRequiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except ContactRequestDuplicateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except ContactRequestMatchAttributionError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        log_database_failure(logger, "create_contact_request", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Contact request could not be created right now.",
        ) from exc

    return ContactRequestResponse.model_validate(contact_request)


@router.patch(
    "/contact-requests/{request_id}",
    response_model=ContactRequestResponse,
)
def update_contact_request_status(
    changes: ContactRequestStatusUpdate,
    request_id: Annotated[int, Path(gt=0)],
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: ContactRequestService = Depends(get_contact_request_service),
) -> ContactRequestResponse:
    required_role = (
        "tenant" if changes.status == "cancelled" else "landlord"
    )
    try:
        roles = RoleRepository(db).list_for_user(current_user.user_id)
    except SQLAlchemyError as exc:
        log_database_failure(logger, "contact_request_update_permissions", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Contact request could not be updated right now.",
        ) from exc

    if not any(role.name == required_role for role in roles):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to perform this action.",
        )

    try:
        contact_request = service.update_status(
            current_user.user_id,
            request_id,
            changes.status,
        )
    except ContactRequestNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contact request not found.",
        ) from exc
    except ContactRequestForbiddenError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except ContactRequestStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        log_database_failure(logger, "update_contact_request", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Contact request could not be updated right now.",
        ) from exc

    return ContactRequestResponse.model_validate(contact_request)
