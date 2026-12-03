import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, require_admin_permission
from app.db.session import get_db
from app.models.user import User
from app.schemas.abuse import (
    AbuseIndicatorAssignmentRequest,
    AbuseIndicatorHistoryResponse,
    AbuseIndicatorNoteRequest,
    AbuseIndicatorResponse,
    AbuseIndicatorStatus,
    AbuseIndicatorUpdateRequest,
)
from app.schemas.support import (
    AdminSupportCaseResponse,
    SupportCaseAssignmentRequest,
    SupportCaseCreateRequest,
    SupportCaseHistoryResponse,
    SupportCaseNoteRequest,
    SupportCasePriority,
    SupportCaseResponse,
    SupportCaseStatus,
    SupportCaseUpdateRequest,
)
from app.services.abuse_indicator_service import (
    AbuseIndicatorForbiddenError,
    AbuseIndicatorNotFoundError,
    AbuseIndicatorService,
    AbuseIndicatorStateError,
)
from app.services.support_case_service import (
    SupportCaseForbiddenError,
    SupportCaseNotFoundError,
    SupportCaseRateLimitError,
    SupportCaseService,
    SupportCaseStateError,
)


logger = logging.getLogger(__name__)

support_router = APIRouter(prefix="/support", tags=["support"])
admin_router = APIRouter(prefix="/admin", tags=["administration"])

abuse_read_dependency = require_admin_permission("abuse.read")
abuse_manage_dependency = require_admin_permission("abuse.manage")
support_read_dependency = require_admin_permission("support.read")
support_manage_dependency = require_admin_permission("support.manage")


def get_support_case_service(
    db: Session = Depends(get_db),
) -> SupportCaseService:
    return SupportCaseService(db)


def get_abuse_indicator_service(
    db: Session = Depends(get_db),
) -> AbuseIndicatorService:
    return AbuseIndicatorService(db)


@support_router.post(
    "/cases",
    response_model=SupportCaseResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_support_case(
    request: SupportCaseCreateRequest,
    current_user: User = Depends(get_current_user),
    service: SupportCaseService = Depends(get_support_case_service),
) -> SupportCaseResponse:
    try:
        return service.create(current_user.user_id, request)
    except SupportCaseRateLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Support case could not be created")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Support requests are temporarily unavailable.",
        ) from exc


@support_router.get("/cases", response_model=list[SupportCaseResponse])
def list_my_support_cases(
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    current_user: User = Depends(get_current_user),
    service: SupportCaseService = Depends(get_support_case_service),
) -> list[SupportCaseResponse]:
    try:
        return service.list_for_user(
            current_user.user_id,
            limit=limit,
            offset=offset,
        )
    except SQLAlchemyError as exc:
        logger.exception("Support cases could not be listed for user")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Support requests are temporarily unavailable.",
        ) from exc


@support_router.get(
    "/cases/{case_id}",
    response_model=SupportCaseResponse,
)
def get_my_support_case(
    case_id: Annotated[int, Path(gt=0)],
    current_user: User = Depends(get_current_user),
    service: SupportCaseService = Depends(get_support_case_service),
) -> SupportCaseResponse:
    try:
        return service.get_for_user(case_id, current_user.user_id)
    except SupportCaseNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Support case not found.",
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Support case could not be retrieved")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Support requests are temporarily unavailable.",
        ) from exc


@admin_router.get(
    "/abuse-indicators",
    response_model=list[AbuseIndicatorResponse],
)
def list_abuse_indicators(
    status_filter: Annotated[AbuseIndicatorStatus | None, Query(alias="status")] = None,
    signal_type: Annotated[str | None, Query(min_length=1, max_length=48)] = None,
    priority: Annotated[str | None, Query(min_length=1, max_length=16)] = None,
    subject_type: Annotated[str | None, Query(min_length=1, max_length=24)] = None,
    subject_id: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    _current_admin: User = Depends(abuse_read_dependency),
    service: AbuseIndicatorService = Depends(get_abuse_indicator_service),
) -> list[AbuseIndicatorResponse]:
    try:
        return service.list_indicators(
            status_filter=status_filter,
            signal_type=signal_type,
            priority=priority,
            subject_type=subject_type,
            subject_id=subject_id,
            limit=limit,
            offset=offset,
        )
    except SQLAlchemyError as exc:
        logger.exception("Abuse indicators could not be listed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Abuse indicators are temporarily unavailable.",
        ) from exc


@admin_router.get(
    "/abuse-indicators/{indicator_id}",
    response_model=AbuseIndicatorResponse,
)
def get_abuse_indicator(
    indicator_id: Annotated[int, Path(gt=0)],
    _current_admin: User = Depends(abuse_read_dependency),
    service: AbuseIndicatorService = Depends(get_abuse_indicator_service),
) -> AbuseIndicatorResponse:
    try:
        return service.get_indicator(indicator_id)
    except AbuseIndicatorNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Abuse indicator not found.",
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Abuse indicator could not be retrieved")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Abuse indicators are temporarily unavailable.",
        ) from exc


@admin_router.get(
    "/abuse-indicators/{indicator_id}/history",
    response_model=list[AbuseIndicatorHistoryResponse],
)
def get_abuse_indicator_history(
    indicator_id: Annotated[int, Path(gt=0)],
    _current_admin: User = Depends(abuse_read_dependency),
    service: AbuseIndicatorService = Depends(get_abuse_indicator_service),
) -> list[AbuseIndicatorHistoryResponse]:
    try:
        return service.get_history(indicator_id)
    except AbuseIndicatorNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Abuse indicator not found.",
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Abuse indicator history could not be retrieved")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Abuse indicators are temporarily unavailable.",
        ) from exc


@admin_router.post(
    "/abuse-indicators/{indicator_id}/assign",
    response_model=AbuseIndicatorResponse,
)
def assign_abuse_indicator(
    request: AbuseIndicatorAssignmentRequest,
    indicator_id: Annotated[int, Path(gt=0)],
    current_admin: User = Depends(abuse_manage_dependency),
    service: AbuseIndicatorService = Depends(get_abuse_indicator_service),
) -> AbuseIndicatorResponse:
    try:
        return service.assign(
            indicator_id,
            current_admin.user_id,
            request.assigned_admin_user_id,
            request.note,
        )
    except AbuseIndicatorNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Abuse indicator not found.",
        ) from exc
    except AbuseIndicatorForbiddenError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except AbuseIndicatorStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Abuse indicator assignment failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Abuse indicators are temporarily unavailable.",
        ) from exc


@admin_router.post(
    "/abuse-indicators/{indicator_id}/notes",
    response_model=list[AbuseIndicatorHistoryResponse],
)
def add_abuse_indicator_note(
    request: AbuseIndicatorNoteRequest,
    indicator_id: Annotated[int, Path(gt=0)],
    current_admin: User = Depends(abuse_manage_dependency),
    service: AbuseIndicatorService = Depends(get_abuse_indicator_service),
) -> list[AbuseIndicatorHistoryResponse]:
    try:
        return service.add_note(
            indicator_id,
            current_admin.user_id,
            request.note,
        )
    except AbuseIndicatorNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Abuse indicator not found.",
        ) from exc
    except AbuseIndicatorStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Abuse investigation note could not be added")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Abuse indicators are temporarily unavailable.",
        ) from exc


@admin_router.patch(
    "/abuse-indicators/{indicator_id}/status",
    response_model=AbuseIndicatorResponse,
)
def update_abuse_indicator(
    request: AbuseIndicatorUpdateRequest,
    indicator_id: Annotated[int, Path(gt=0)],
    current_admin: User = Depends(abuse_manage_dependency),
    service: AbuseIndicatorService = Depends(get_abuse_indicator_service),
) -> AbuseIndicatorResponse:
    try:
        return service.update_status(
            indicator_id,
            current_admin.user_id,
            request.status,
            request.note,
        )
    except AbuseIndicatorNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Abuse indicator not found.",
        ) from exc
    except AbuseIndicatorStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Abuse indicator status update failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Abuse indicators are temporarily unavailable.",
        ) from exc


@admin_router.get(
    "/support-cases",
    response_model=list[AdminSupportCaseResponse],
)
def list_support_cases(
    status_filter: Annotated[SupportCaseStatus | None, Query(alias="status")] = None,
    category: Annotated[str | None, Query(min_length=1, max_length=40)] = None,
    priority: Annotated[SupportCasePriority | None, Query()] = None,
    query: Annotated[str | None, Query(min_length=1, max_length=160)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    _current_admin: User = Depends(support_read_dependency),
    service: SupportCaseService = Depends(get_support_case_service),
) -> list[AdminSupportCaseResponse]:
    try:
        return service.list_for_admin(
            status_filter=status_filter,
            category_filter=category,
            priority_filter=priority,
            query=query,
            limit=limit,
            offset=offset,
        )
    except SQLAlchemyError as exc:
        logger.exception("Support cases could not be listed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Support cases are temporarily unavailable.",
        ) from exc


@admin_router.get(
    "/support-cases/{case_id}",
    response_model=AdminSupportCaseResponse,
)
def get_support_case(
    case_id: Annotated[int, Path(gt=0)],
    _current_admin: User = Depends(support_read_dependency),
    service: SupportCaseService = Depends(get_support_case_service),
) -> AdminSupportCaseResponse:
    try:
        return service.get_for_admin(case_id)
    except SupportCaseNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Support case not found.",
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Support case could not be retrieved")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Support cases are temporarily unavailable.",
        ) from exc


@admin_router.get(
    "/support-cases/{case_id}/history",
    response_model=list[SupportCaseHistoryResponse],
)
def get_support_case_history(
    case_id: Annotated[int, Path(gt=0)],
    _current_admin: User = Depends(support_read_dependency),
    service: SupportCaseService = Depends(get_support_case_service),
) -> list[SupportCaseHistoryResponse]:
    try:
        return service.get_history(case_id)
    except SupportCaseNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Support case not found.",
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Support case history could not be retrieved")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Support cases are temporarily unavailable.",
        ) from exc


@admin_router.post(
    "/support-cases/{case_id}/notes",
    response_model=list[SupportCaseHistoryResponse],
)
def add_support_case_note(
    request: SupportCaseNoteRequest,
    case_id: Annotated[int, Path(gt=0)],
    current_admin: User = Depends(support_manage_dependency),
    service: SupportCaseService = Depends(get_support_case_service),
) -> list[SupportCaseHistoryResponse]:
    try:
        return service.add_internal_note(
            case_id,
            current_admin.user_id,
            request.note,
        )
    except SupportCaseNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Support case not found.",
        ) from exc
    except SupportCaseStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Support case note could not be added")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Support cases are temporarily unavailable.",
        ) from exc


@admin_router.post(
    "/support-cases/{case_id}/assign",
    response_model=AdminSupportCaseResponse,
)
def assign_support_case(
    request: SupportCaseAssignmentRequest,
    case_id: Annotated[int, Path(gt=0)],
    current_admin: User = Depends(support_manage_dependency),
    service: SupportCaseService = Depends(get_support_case_service),
) -> AdminSupportCaseResponse:
    try:
        return service.assign(
            case_id,
            current_admin.user_id,
            request.assigned_admin_user_id,
            request.note,
        )
    except SupportCaseNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Support case not found.",
        ) from exc
    except SupportCaseForbiddenError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except SupportCaseStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Support case assignment failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Support cases are temporarily unavailable.",
        ) from exc


@admin_router.patch(
    "/support-cases/{case_id}",
    response_model=AdminSupportCaseResponse,
)
def update_support_case(
    request: SupportCaseUpdateRequest,
    case_id: Annotated[int, Path(gt=0)],
    current_admin: User = Depends(support_manage_dependency),
    service: SupportCaseService = Depends(get_support_case_service),
) -> AdminSupportCaseResponse:
    try:
        return service.update(
            case_id,
            current_admin.user_id,
            request,
        )
    except SupportCaseNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Support case not found.",
        ) from exc
    except SupportCaseStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Support case update failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Support cases are temporarily unavailable.",
        ) from exc
