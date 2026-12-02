"""Camada de acesso a dados. Use como `crud.automation.create(...)`."""

from app.crud import (
    access_request,
    account,
    automation,
    contact,
    flow_run,
    invite,
    message,
    message_log,
    user,
    webhook_event,
)

__all__ = [
    "access_request",
    "account",
    "automation",
    "contact",
    "flow_run",
    "invite",
    "message",
    "message_log",
    "user",
    "webhook_event",
]
