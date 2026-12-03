from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class NotificationWorkerInstanceResponse(BaseModel):
    worker_id: str
    status: Literal["running", "stopping", "stopped", "stale"]
    started_at: datetime
    heartbeat_at: datetime
    stopped_at: datetime | None
    processed_events: int
    notifications_sent: int
    notifications_failed: int
    notifications_recovered: int
    last_error: str | None


class NotificationWorkerHealthResponse(BaseModel):
    status: Literal["healthy", "stale", "unavailable"]
    heartbeat_at: datetime | None


class NotificationWorkerMetricsResponse(BaseModel):
    due_notifications: int
    processing_notifications: int
    failed_notifications: int
    oldest_due_at: datetime | None
    oldest_due_age_seconds: int | None = Field(default=None, ge=0)
    workers: list[NotificationWorkerInstanceResponse]
    pending_notifications: int = 0
    successfully_delivered_notifications: int = 0
    channel_performance: list[NotificationChannelPerformanceResponse] = Field(
        default_factory=list,
    )
    common_failure_reasons: list[NotificationFailureReasonResponse] = Field(
        default_factory=list,
    )
    pending_outbox_events: int = 0
    processing_outbox_events: int = 0
    failed_outbox_events: int = 0
    stuck_processing_notifications: int = Field(default=0, ge=0)
    failed_delivery_attempts_15m: int = Field(default=0, ge=0)
    delivery_attempts_15m: int = Field(default=0, ge=0)


class NotificationChannelPerformanceResponse(BaseModel):
    channel: str
    attempts: int
    succeeded: int
    failed: int
    pending: int
    success_rate: float


class NotificationFailureReasonResponse(BaseModel):
    reason: str
    count: int


class NotificationDeliveryAttemptResponse(BaseModel):
    channel: str
    attempt_number: int
    outcome: str
    provider_reference: str | None
    provider_status: str | None
    provider_status_at: datetime | None
    error_details: str | None
    attempted_at: datetime


class FailedNotificationResponse(BaseModel):
    notification_id: int
    event_type: str
    notification_type: str
    status: str
    whatsapp_delivery_status: str
    scheduled_at: datetime
    created_at: datetime
    attempts: int
    last_error: str | None
    delivery_attempts: list[NotificationDeliveryAttemptResponse]


class AdminNotificationResponse(BaseModel):
    notification_id: int
    event_type: str
    notification_type: str
    status: str
    in_app_visible: bool
    whatsapp_delivery_status: str
    scheduled_at: datetime
    created_at: datetime
    sent_at: datetime | None
    attempts: int
    last_error: str | None
    delivery_attempts: list[NotificationDeliveryAttemptResponse]


class AdminNotificationOutboxEventResponse(BaseModel):
    outbox_event_id: int
    event_type: str
    status: Literal["pending", "processing", "processed", "failed"]
    available_at: datetime
    created_at: datetime
    attempts: int
    failure_recorded: bool
