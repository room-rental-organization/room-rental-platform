import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies import require_admin_permission
from app.db.session import get_db
from app.schemas.notification_operations import (
    AdminNotificationResponse,
    AdminNotificationOutboxEventResponse,
    FailedNotificationResponse,
    NotificationWorkerHealthResponse,
    NotificationWorkerMetricsResponse,
)
from app.services.notification_operations_service import (
    NotificationOperationsService,
)


logger = logging.getLogger(__name__)

router = APIRouter(tags=["notification operations"])
admin_notifications_read_dependency = require_admin_permission(
    "notifications.read",
)


def get_notification_operations_service(
    db: Session = Depends(get_db),
) -> NotificationOperationsService:
    return NotificationOperationsService(db)


@router.get(
    "/health/worker",
    response_model=NotificationWorkerHealthResponse,
)
def notification_worker_health(
    service: NotificationOperationsService = Depends(
        get_notification_operations_service,
    ),
) -> NotificationWorkerHealthResponse:
    try:
        health = service.get_worker_health()
    except SQLAlchemyError as exc:
        logger.error(
            "Notification worker health check failed (%s)",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notification worker health is unavailable.",
        ) from exc
    if health.status != "healthy":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=health.model_dump(mode="json"),
        )
    return health


@router.get(
    "/admin/notifications/metrics",
    response_model=NotificationWorkerMetricsResponse,
    dependencies=[Depends(admin_notifications_read_dependency)],
)
def notification_worker_metrics(
    service: NotificationOperationsService = Depends(
        get_notification_operations_service,
    ),
) -> NotificationWorkerMetricsResponse:
    try:
        return service.get_metrics()
    except SQLAlchemyError as exc:
        logger.error(
            "Notification worker metrics query failed (%s)",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notification worker metrics are unavailable.",
        ) from exc


@router.get(
    "/admin/notifications",
    response_model=list[AdminNotificationResponse],
    dependencies=[Depends(admin_notifications_read_dependency)],
)
def list_notifications(
    status_filter: Annotated[
        Literal["pending", "processing", "sent", "failed", "cancelled"]
        | None,
        Query(alias="status"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    service: NotificationOperationsService = Depends(
        get_notification_operations_service,
    ),
) -> list[AdminNotificationResponse]:
    try:
        return service.list_notifications(
            status_filter=status_filter,
            limit=limit,
            offset=offset,
        )
    except SQLAlchemyError as exc:
        logger.error(
            "Notification administration query failed (%s)",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notification records are temporarily unavailable.",
        ) from exc


@router.get(
    "/admin/notifications/events",
    response_model=list[AdminNotificationOutboxEventResponse],
    dependencies=[Depends(admin_notifications_read_dependency)],
)
def list_notification_outbox_events(
    status_filter: Annotated[
        Literal["pending", "processing", "processed", "failed"] | None,
        Query(alias="status"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    service: NotificationOperationsService = Depends(
        get_notification_operations_service,
    ),
) -> list[AdminNotificationOutboxEventResponse]:
    try:
        return service.list_outbox_events(
            status_filter=status_filter,
            limit=limit,
            offset=offset,
        )
    except SQLAlchemyError as exc:
        logger.error(
            "Notification event inspection query failed (%s)",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notification events are temporarily unavailable.",
        ) from exc


@router.get(
    "/admin/notifications/failed",
    response_model=list[FailedNotificationResponse],
    dependencies=[Depends(admin_notifications_read_dependency)],
)
def list_failed_notifications(
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    service: NotificationOperationsService = Depends(
        get_notification_operations_service,
    ),
) -> list[FailedNotificationResponse]:
    try:
        return service.list_failed_notifications(
            limit=limit,
            offset=offset,
        )
    except SQLAlchemyError as exc:
        logger.error(
            "Failed notification inspection query failed (%s)",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Failed notifications are temporarily unavailable.",
        ) from exc
