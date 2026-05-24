from __future__ import annotations

from django.contrib import admin
from django.urls import path


admin.site.site_header = "CalendarBridge admin"
admin.site.site_title = "CalendarBridge"
admin.site.index_title = "Управление CalendarBridge"

urlpatterns = [
    path("", admin.site.urls),
]
