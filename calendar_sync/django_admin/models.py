from __future__ import annotations

from django.db import models


ROLE_CHOICES = [
    ("developer", "Разработчик"),
    ("manager", "Менеджер"),
    ("leader", "Руководитель"),
]

PROVIDER_CHOICES = [
    ("google", "Google"),
    ("microsoft", "Outlook"),
    ("yandex", "Yandex"),
]


class UnixTimestampModel(models.Model):
    created_at = models.IntegerField("Создано")

    class Meta:
        abstract = True


class Profile(UnixTimestampModel):
    display_name = models.CharField("Имя", max_length=255)
    email = models.CharField("Email", max_length=255, blank=True)
    role = models.CharField("Роль", max_length=32, choices=ROLE_CHOICES, default="developer")
    updated_at = models.IntegerField("Обновлено")

    class Meta:
        managed = False
        db_table = "profiles"
        verbose_name = "Профиль"
        verbose_name_plural = "Профили"

    def __str__(self) -> str:
        return self.display_name


class CalendarBridgeUser(UnixTimestampModel):
    login = models.CharField("Логин", max_length=255, unique=True)
    password_salt = models.CharField("Соль пароля", max_length=255)
    password_hash = models.CharField("Хэш пароля", max_length=255)
    profile = models.ForeignKey(Profile, db_column="profile_id", on_delete=models.DO_NOTHING, verbose_name="Профиль")
    updated_at = models.IntegerField("Обновлено")

    class Meta:
        managed = False
        db_table = "users"
        verbose_name = "Пользователь приложения"
        verbose_name_plural = "Пользователи приложения"

    def __str__(self) -> str:
        return self.login


class CalendarBridgeSession(models.Model):
    token = models.CharField("Токен", max_length=255, primary_key=True)
    user = models.ForeignKey(CalendarBridgeUser, db_column="user_id", on_delete=models.DO_NOTHING, verbose_name="Пользователь")
    created_at = models.IntegerField("Создано")
    expires_at = models.IntegerField("Истекает")

    class Meta:
        managed = False
        db_table = "sessions"
        verbose_name = "Сессия приложения"
        verbose_name_plural = "Сессии приложения"

    def __str__(self) -> str:
        return f"{self.user} session"


class Account(UnixTimestampModel):
    profile = models.ForeignKey(Profile, db_column="profile_id", null=True, blank=True, on_delete=models.DO_NOTHING, verbose_name="Профиль")
    display_name = models.CharField("Название", max_length=255)
    provider = models.CharField("Провайдер", max_length=32, choices=PROVIDER_CHOICES)
    email = models.CharField("Email", max_length=255, blank=True)
    calendar_id = models.CharField("Calendar ID", max_length=1024)
    calendar_name = models.CharField("Название календаря", max_length=255, blank=True)
    color = models.CharField("Цвет", max_length=32, null=True, blank=True)
    writable = models.BooleanField("Можно писать")
    enabled = models.BooleanField("Активен")
    updated_at = models.IntegerField("Обновлено")

    class Meta:
        managed = False
        db_table = "accounts"
        verbose_name = "Календарь"
        verbose_name_plural = "Календари"

    def __str__(self) -> str:
        return f"{self.display_name} ({self.provider})"


class Team(UnixTimestampModel):
    name = models.CharField("Название", max_length=255, unique=True)
    description = models.CharField("Описание", max_length=1024, blank=True)
    updated_at = models.IntegerField("Обновлено")

    class Meta:
        managed = False
        db_table = "teams"
        verbose_name = "Команда"
        verbose_name_plural = "Команды"

    def __str__(self) -> str:
        return self.name


class TeamProfile(models.Model):
    team = models.ForeignKey(Team, db_column="team_id", on_delete=models.DO_NOTHING, verbose_name="Команда")
    profile = models.ForeignKey(Profile, db_column="profile_id", on_delete=models.DO_NOTHING, verbose_name="Профиль")
    created_at = models.IntegerField("Создано")

    class Meta:
        managed = False
        db_table = "team_profiles"
        verbose_name = "Участник команды"
        verbose_name_plural = "Участники команд"
        constraints = [
            models.UniqueConstraint(fields=["team", "profile"], name="team_profile_unique_admin")
        ]

    def __str__(self) -> str:
        return f"{self.team} / {self.profile}"


class OAuthToken(models.Model):
    provider = models.CharField("Провайдер", max_length=32, primary_key=True)
    token_json = models.TextField("Токен")
    updated_at = models.IntegerField("Обновлено")

    class Meta:
        managed = False
        db_table = "oauth_tokens"
        verbose_name = "Глобальный OAuth токен"
        verbose_name_plural = "Глобальные OAuth токены"

    def __str__(self) -> str:
        return self.provider


class ProfileOAuthToken(models.Model):
    profile = models.ForeignKey(Profile, db_column="profile_id", on_delete=models.DO_NOTHING, verbose_name="Профиль")
    provider = models.CharField("Провайдер", max_length=32, choices=PROVIDER_CHOICES)
    token_json = models.TextField("Токен")
    updated_at = models.IntegerField("Обновлено")

    class Meta:
        managed = False
        db_table = "profile_oauth_tokens"
        verbose_name = "OAuth токен профиля"
        verbose_name_plural = "OAuth токены профилей"
        constraints = [
            models.UniqueConstraint(fields=["profile", "provider"], name="profile_oauth_unique_admin")
        ]

    def __str__(self) -> str:
        return f"{self.profile} / {self.provider}"


class ProfileYandexCredentials(models.Model):
    profile = models.OneToOneField(Profile, db_column="profile_id", primary_key=True, on_delete=models.DO_NOTHING, verbose_name="Профиль")
    username = models.CharField("Yandex email", max_length=255)
    app_password = models.CharField("Пароль приложения", max_length=255)
    base_url = models.CharField("CalDAV URL", max_length=1024)
    updated_at = models.IntegerField("Обновлено")

    class Meta:
        managed = False
        db_table = "profile_yandex_credentials"
        verbose_name = "Доступ Yandex"
        verbose_name_plural = "Доступы Yandex"

    def __str__(self) -> str:
        return f"{self.profile} / {self.username}"


class SyncMirror(models.Model):
    team = models.ForeignKey(Team, db_column="team_id", on_delete=models.DO_NOTHING, verbose_name="Команда")
    source_account = models.ForeignKey(Account, db_column="source_account_id", related_name="+", on_delete=models.DO_NOTHING, verbose_name="Источник")
    target_account = models.ForeignKey(Account, db_column="target_account_id", related_name="+", on_delete=models.DO_NOTHING, verbose_name="Цель")
    source_provider = models.CharField("Провайдер источника", max_length=32)
    source_calendar_id = models.CharField("Календарь источника", max_length=1024)
    source_event_id = models.CharField("Событие источника", max_length=1024)
    target_provider = models.CharField("Провайдер цели", max_length=32)
    target_calendar_id = models.CharField("Календарь цели", max_length=1024)
    target_event_id = models.CharField("Событие цели", max_length=1024)
    content_hash = models.CharField("Хэш", max_length=255)
    updated_at = models.IntegerField("Обновлено")

    class Meta:
        managed = False
        db_table = "sync_mirrors"
        verbose_name = "Зеркало события"
        verbose_name_plural = "Зеркала событий"

    def __str__(self) -> str:
        return f"{self.source_account} -> {self.target_account}"
