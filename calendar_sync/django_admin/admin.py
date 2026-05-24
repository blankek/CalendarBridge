from __future__ import annotations

from django.contrib import admin

from .models import (
    Account,
    CalendarBridgeSession,
    CalendarBridgeUser,
    OAuthToken,
    Profile,
    ProfileOAuthToken,
    ProfileYandexCredentials,
    SyncMirror,
    Team,
    TeamProfile,
)


class TeamProfileInline(admin.TabularInline):
    model = TeamProfile
    extra = 0
    autocomplete_fields = ["profile"]


class AccountInline(admin.TabularInline):
    model = Account
    extra = 0
    fields = ["display_name", "provider", "calendar_name", "email", "enabled", "writable"]
    readonly_fields = ["provider"]


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ["id", "display_name", "email", "role", "updated_at"]
    list_filter = ["role"]
    search_fields = ["display_name", "email"]
    inlines = [AccountInline]


@admin.register(CalendarBridgeUser)
class CalendarBridgeUserAdmin(admin.ModelAdmin):
    list_display = ["id", "login", "profile", "created_at", "updated_at"]
    search_fields = ["login", "profile__display_name"]
    autocomplete_fields = ["profile"]
    readonly_fields = ["password_salt", "password_hash", "created_at", "updated_at"]


@admin.register(CalendarBridgeSession)
class CalendarBridgeSessionAdmin(admin.ModelAdmin):
    list_display = ["user", "created_at", "expires_at"]
    search_fields = ["user__login", "token"]
    readonly_fields = ["token", "created_at", "expires_at"]
    autocomplete_fields = ["user"]


@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):
    list_display = ["id", "display_name", "provider", "profile", "calendar_name", "enabled", "writable"]
    list_filter = ["provider", "enabled", "writable"]
    search_fields = ["display_name", "calendar_name", "calendar_id", "email", "profile__display_name"]
    autocomplete_fields = ["profile"]


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = ["id", "name", "description", "updated_at"]
    search_fields = ["name", "description"]
    inlines = [TeamProfileInline]


@admin.register(TeamProfile)
class TeamProfileAdmin(admin.ModelAdmin):
    list_display = ["id", "team", "profile", "created_at"]
    search_fields = ["team__name", "profile__display_name", "profile__email"]
    autocomplete_fields = ["team", "profile"]


@admin.register(OAuthToken)
class OAuthTokenAdmin(admin.ModelAdmin):
    list_display = ["provider", "updated_at"]
    search_fields = ["provider"]
    readonly_fields = ["token_json", "updated_at"]


@admin.register(ProfileOAuthToken)
class ProfileOAuthTokenAdmin(admin.ModelAdmin):
    list_display = ["id", "profile", "provider", "updated_at"]
    list_filter = ["provider"]
    search_fields = ["profile__display_name", "provider"]
    autocomplete_fields = ["profile"]
    readonly_fields = ["token_json", "updated_at"]


@admin.register(ProfileYandexCredentials)
class ProfileYandexCredentialsAdmin(admin.ModelAdmin):
    list_display = ["profile", "username", "base_url", "updated_at"]
    search_fields = ["profile__display_name", "username"]
    autocomplete_fields = ["profile"]
    readonly_fields = ["app_password", "updated_at"]


@admin.register(SyncMirror)
class SyncMirrorAdmin(admin.ModelAdmin):
    list_display = ["id", "team", "source_account", "target_account", "source_provider", "target_provider", "updated_at"]
    list_filter = ["source_provider", "target_provider"]
    search_fields = ["team__name", "source_event_id", "target_event_id", "source_account__display_name", "target_account__display_name"]
    autocomplete_fields = ["team", "source_account", "target_account"]
    readonly_fields = [
        "source_calendar_id",
        "source_event_id",
        "target_calendar_id",
        "target_event_id",
        "content_hash",
        "updated_at",
    ]
