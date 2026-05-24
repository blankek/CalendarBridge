from __future__ import annotations

from django.apps import AppConfig


class CalendarAdminConfig(AppConfig):
    default_auto_field = "django.db.models.AutoField"
    name = "calendar_sync.django_admin"
    label = "calendar_admin"
    verbose_name = "CalendarBridge"
