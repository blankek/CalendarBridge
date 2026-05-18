# Calendar Sync Starter

Локальное приложение-агрегатор для чтения событий из Google Calendar, Microsoft Outlook Calendar и Yandex Calendar.

## Как это устроено

- Google: OAuth 2.0 authorization code + Google Calendar API.
- Outlook/Microsoft 365: OAuth 2.0 authorization code + Microsoft Graph Calendar API.
- Yandex: CalDAV через пароль приложения Yandex ID.

Для первого запуска внешние Python-пакеты не нужны: используется стандартная библиотека.

## Быстрый старт

1. Скопируйте `.env.example` в `.env`.
2. Зарегистрируйте OAuth-приложения:
   - Google Cloud Console: включите Google Calendar API, redirect URI `http://127.0.0.1:8000/auth/google/callback`.
   - Microsoft Entra app registration: redirect URI `http://127.0.0.1:8000/auth/microsoft/callback`.
3. Для Yandex создайте пароль приложения: Yandex ID -> Безопасность -> Пароли приложений -> Календарь.
4. Заполните `.env`.
5. Запустите:
