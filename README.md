# Calendar Sync Starter

Локальное приложение-агрегатор для чтения событий из Google Calendar, Microsoft Outlook Calendar и Yandex Calendar.

## Как это устроено

- Google: OAuth 2.0 authorization code + Google Calendar API.
- Outlook/Microsoft 365: OAuth 2.0 authorization code + Microsoft Graph Calendar API.
- Yandex: CalDAV через пароль приложения Yandex ID.
- Главная страница: расписание событий из подключенных календарей.
- Профили: у каждого пользователя есть отдельный профиль, к которому привязываются его календари.
- Роли: `Разработчик`, `Менеджер`, `Руководитель`.
- Команды: профили пользователей объединяются в команды, после чего сервис создает зеркальные события в календарях остальных профилей.

Для первого запуска внешние Python-пакеты не нужны: используется стандартная библиотека.

## Быстрый старт

1. Скопируйте `.env.example` в `.env`.
2. Зарегистрируйте OAuth-приложения:
   - Google Cloud Console: включите Google Calendar API, redirect URI `http://127.0.0.1:8000/auth/google/callback`.
   - Microsoft Entra app registration: redirect URI `http://127.0.0.1:8000/auth/microsoft/callback`.
3. Для Yandex создайте пароль приложения: Yandex ID -> Безопасность -> Пароли приложений -> Календарь.
4. Заполните `.env`.
   - Google scopes: `https://www.googleapis.com/auth/calendar.readonly https://www.googleapis.com/auth/calendar.events`.
   - Microsoft write scope: `openid profile email offline_access User.Read Calendars.ReadWrite`.
   - После смены scopes отключите и заново подключите Google/Outlook в UI.
5. Запустите:

```powershell
python -m calendar_sync.web
```

Откройте `http://127.0.0.1:8000`.

## Переменные окружения

См. `.env.example`.

## Проверка

```powershell
python -m unittest discover -s tests
```

## Синхронизация

1. Подключите провайдеры.
2. Нажмите `Профиль`, создайте профиль пользователя и нажмите `Импортировать подключенные календари`.
3. Повторите это для остальных пользователей или добавьте их календари вручную.
4. В профиле менеджера или руководителя откройте раздел `Команды`, создайте команду и добавьте минимум два профиля с активными календарями.
5. Нажмите `Синхронизировать`.

Сервис создает зеркальные события с префиксом `CalendarBridge:` и хранит соответствия в SQLite, чтобы повторный запуск обновлял существующие копии вместо создания дублей.

## Роли

- `Разработчик`: подключает свои календари и участвует в синхронизации.
- `Менеджер`: управляет командами и запускает синхронизацию.
- `Руководитель`: имеет права менеджера и видит обзор профилей, календарей и команд.

## Что можно развивать дальше

- Добавить запись/редактирование событий.
- Зашифровать токены в SQLite через DPAPI/Keyring.
- Вынести веб-слой на FastAPI/Django.
- Добавить multi-user модель вместо одного локального пользователя.
- Добавить webhook/push sync для Google и Microsoft.
