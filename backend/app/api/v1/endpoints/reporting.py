import logging
from collections.abc import Callable
from functools import partial
from typing import Annotated, NoReturn

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies import require_admin_permission, require_any_role, require_role
from app.db.session import get_db
from app.models.user import User
from app.schemas.report import (
    ReportCreateRequest,
    ReportHistoryResponse,
    ReportNoteRequest,
    ReportPriorityRequest,
    ReportResolutionRequest,
    ReportResponse,
)
from app.services.report_service import (
    ReportDuplicateError,
    ReportNotFoundError,
    ReportRateLimitError,
    ReportService,
    ReportStateError,
    ReportTargetError,
    ReportTargetNotFoundError,
)


logger = logging.getLogger(__name__)

router = APIRouter(tags=["reporting"])
tenant_dependency = require_any_role("tenant", "landlord")
admin_read_dependency = require_admin_permission("reports.read")
admin_manage_dependency = require_admin_permission("reports.manage")
admin_resolve_dependency = require_admin_permission("reports.resolve")
_admin_role_dependency = require_role("admin")


def _revalidate_report_admin(
    current_admin: User,
    db: Session,
    permission_dependency: Callable[..., User],
) -> None:
    admin = db.get(User, current_admin.user_id, populate_existing=True)
    if admin is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if admin.is_suspended:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is currently restricted.",
        )
    permission_dependency(_admin_role_dependency(admin, db), db)


def get_report_service(db: Session = Depends(get_db)) -> ReportService:
    return ReportService(db)


def _raise_report_http_error(
    error: Exception,
    report_id: int | None = None,
) -> NoReturn:
    if isinstance(error, (ReportNotFoundError, ReportTargetNotFoundError)):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    if isinstance(error, ReportStateError):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    if isinstance(error, ReportDuplicateError):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    if isinstance(error, ReportRateLimitError):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(error),
        ) from error
    if isinstance(error, ReportTargetError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(error),
        ) from error
    logger.exception("Report request failed for report %s", report_id)
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Reporting is temporarily unavailable.",
    ) from error


@router.post(
    "/reports",
    response_model=ReportResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_report(
    request: ReportCreateRequest,
    current_tenant: User = Depends(tenant_dependency),
    service: ReportService = Depends(get_report_service),
) -> ReportResponse:
    try:
        return service.submit_report(current_tenant.user_id, request)
    except (
        ReportTargetError,
        ReportTargetNotFoundError,
        ReportStateError,
        ReportDuplicateError,
        ReportRateLimitError,
        SQLAlchemyError,
    ) as exc:
        _raise_report_http_error(exc)


@router.get(
    "/users/me/reports",
    response_model=list[ReportResponse],
)
def list_my_reports(
    current_tenant: User = Depends(tenant_dependency),
    service: ReportService = Depends(get_report_service),
) -> list[ReportResponse]:
    try:
        return service.list_for_tenant(current_tenant.user_id)
    except SQLAlchemyError as exc:
        _raise_report_http_error(exc)


@router.get(
    "/admin/reports",
    response_model=list[ReportResponse],
)
def list_admin_reports(
    report_status: Annotated[
        str | None,
        Query(alias="status", pattern="^(open|under_review|resolved|dismissed)$"),
    ] = None,
    reason: Annotated[
        str | None,
        Query(
            pattern=(
                "^(scam|fake_listing|inaccurate_info|abusive|misleading_price|"
                "incorrect_availability|unauthorized_property|harassment|"
                "fake_account|suspicious_payment_request|policy_violation|other)$"
            ),
        ),
    ] = None,
    priority: Annotated[
        str | None,
        Query(pattern="^(low|normal|high|urgent)$"),
    ] = None,
    query: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    current_admin: User = Depends(admin_read_dependency),
    service: ReportService = Depends(get_report_service),
) -> list[ReportResponse]:
    try:
        return service.list_for_admin(
            report_status,
            reason,
            priority,
            query,
        )
    except SQLAlchemyError as exc:
        _raise_report_http_error(exc)


@router.get(
    "/admin/reports/{report_id}/history",
    response_model=list[ReportHistoryResponse],
)
def get_report_history(
    report_id: Annotated[int, Path(gt=0)],
    current_admin: User = Depends(admin_read_dependency),
    service: ReportService = Depends(get_report_service),
) -> list[ReportHistoryResponse]:
    try:
        return service.get_history(report_id)
    except (ReportNotFoundError, SQLAlchemyError) as exc:
        _raise_report_http_error(exc, report_id)


@router.post(
    "/admin/reports/{report_id}/assign",
    response_model=ReportResponse,
)
def assign_report(
    report_id: Annotated[int, Path(gt=0)],
    current_admin: User = Depends(admin_manage_dependency),
    service: ReportService = Depends(get_report_service),
    db: Session = Depends(get_db),
) -> ReportResponse:
    try:
        return service.assign_to_self(
            report_id,
            current_admin.user_id,
            revalidate_admin=partial(
                _revalidate_report_admin, current_admin, db, admin_manage_dependency,
            ),
        )
    except (ReportNotFoundError, ReportStateError, SQLAlchemyError) as exc:
        _raise_report_http_error(exc, report_id)


@router.patch(
    "/admin/reports/{report_id}/priority",
    response_model=ReportResponse,
)
def set_report_priority(
    report_id: Annotated[int, Path(gt=0)],
    request: ReportPriorityRequest,
    current_admin: User = Depends(admin_manage_dependency),
    service: ReportService = Depends(get_report_service),
) -> ReportResponse:
    try:
        return service.set_priority(
            report_id,
            current_admin.user_id,
            request.priority,
            request.reason,
        )
    except (ReportNotFoundError, ReportStateError, SQLAlchemyError) as exc:
        _raise_report_http_error(exc, report_id)


@router.post(
    "/admin/reports/{report_id}/escalate",
    response_model=ReportResponse,
)
def escalate_report(
    report_id: Annotated[int, Path(gt=0)],
    request: ReportResolutionRequest,
    current_admin: User = Depends(admin_manage_dependency),
    service: ReportService = Depends(get_report_service),
) -> ReportResponse:
    try:
        return service.escalate_report(
            report_id,
            current_admin.user_id,
            request.note,
        )
    except (ReportNotFoundError, ReportStateError, SQLAlchemyError) as exc:
        _raise_report_http_error(exc, report_id)


@router.post(
    "/admin/reports/{report_id}/resolve",
    response_model=ReportResponse,
)
def resolve_report(
    report_id: Annotated[int, Path(gt=0)],
    request: ReportResolutionRequest,
    current_admin: User = Depends(admin_resolve_dependency),
    service: ReportService = Depends(get_report_service),
    db: Session = Depends(get_db),
) -> ReportResponse:
    try:
        return service.resolve_report(
            report_id,
            current_admin.user_id,
            request.note,
            revalidate_admin=partial(
                _revalidate_report_admin, current_admin, db, admin_resolve_dependency,
            ),
        )
    except (ReportNotFoundError, ReportStateError, SQLAlchemyError) as exc:
        _raise_report_http_error(exc, report_id)


@router.post(
    "/admin/reports/{report_id}/dismiss",
    response_model=ReportResponse,
)
def dismiss_report(
    report_id: Annotated[int, Path(gt=0)],
    request: ReportResolutionRequest,
    current_admin: User = Depends(admin_resolve_dependency),
    service: ReportService = Depends(get_report_service),
    db: Session = Depends(get_db),
) -> ReportResponse:
    try:
        return service.dismiss_report(
            report_id,
            current_admin.user_id,
            request.note,
            revalidate_admin=partial(
                _revalidate_report_admin, current_admin, db, admin_resolve_dependency,
            ),
        )
    except (ReportNotFoundError, ReportStateError, SQLAlchemyError) as exc:
        _raise_report_http_error(exc, report_id)


@router.post(
    "/admin/reports/{report_id}/notes",
    response_model=ReportResponse,
)
def add_report_note(
    report_id: Annotated[int, Path(gt=0)],
    request: ReportNoteRequest,
    current_admin: User = Depends(admin_manage_dependency),
    service: ReportService = Depends(get_report_service),
) -> ReportResponse:
    try:
        return service.add_internal_note(
            report_id,
            current_admin.user_id,
            request.note,
        )
    except (ReportNotFoundError, ReportStateError, SQLAlchemyError) as exc:
        _raise_report_http_error(exc, report_id)
