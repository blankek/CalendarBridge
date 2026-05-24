# CalendarBridge

CalendarBridge - локальное Python-приложение для объединения календарей команды из Google Calendar, Outlook Calendar и Yandex Calendar.

Сервис позволяет пользователям подключать личные календари, объединяться в команды и синхронизировать события между участниками команды. Основной backend построен на FastAPI, а для администрирования данных подключена Django Admin.

## Архитектура

```text
Frontend
   |
   v
FastAPI
   |
   |-- регистрация и вход
   |-- профили пользователей
   |-- подключение Google / Outlook / Yandex
   |-- команды
   |-- получение расписания
   |-- синхронизация событий
   |
   v
SQLite database
   ^
   |
Django Admin
   |
   |-- роли
   |-- пользователи
   |-- профили
   |-- команды
   |-- календари
   |-- токены
   |-- зеркала синхронизации
```

## Почему FastAPI и Django

FastAPI используется как основной backend приложения:

- удобно писать JSON API для фронтенда;
- есть встроенная документация `/docs`;
- удобно работать с OAuth redirect, cookies и API-интеграциями;
- хорошо подходит для сервисной логики синхронизации календарей;
- не навязывает тяжелую структуру для основного приложения.

Django используется как административная панель:

- Django Admin уже готова из коробки;
- можно управлять ролями, профилями, командами и календарями;
- можно смотреть токены, Yandex-доступы и зеркала событий;
- не нужно вручную открывать SQLite и править таблицы.

Итого: FastAPI отвечает за работу приложения, Django отвечает за управление данными.

## Возможности

- регистрация и вход по логину и паролю;
- личный профиль для каждого пользователя;
- роли: `Разработчик`, `Менеджер`, `Руководитель`;
- первый зарегистрированный пользователь становится руководителем;
- новые пользователи по умолчанию становятся разработчиками;
- руководитель назначает менеджеров и других руководителей;
- Google Calendar через OAuth и Google Calendar API;
- Outlook Calendar через OAuth и Microsoft Graph API;
- Yandex Calendar через CalDAV и пароль приложения;
- команды пользователей;
- просмотр расписания выбранной команды;
- синхронизация событий между календарями участников команды;
- Django Admin для ручного администрирования данных.

## Установка

Перейдите в папку проекта:

Создайте виртуальное окружение

```powershell
python -m venv .venv
```

Установите зависимости:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Настройка `.env`

В корне проекта должен быть файл `.env`.

Основные параметры:

```env
APP_HOST=127.0.0.1
APP_PORT=8000
APP_BASE_URL=http://localhost:8000
APP_SECRET=change-me-to-a-long-random-string
TOKEN_DB_PATH=data/calendar_tokens.sqlite3
```

Google:

```env
GOOGLE_CLIENT_ID=your-google-client-id
GOOGLE_CLIENT_SECRET=your-google-client-secret
GOOGLE_SCOPES=https://www.googleapis.com/auth/calendar.readonly https://www.googleapis.com/auth/calendar.events
```

Microsoft:

```env
MICROSOFT_CLIENT_ID=your-microsoft-client-id
MICROSOFT_CLIENT_SECRET=your-microsoft-client-secret
MICROSOFT_TENANT=common
MICROSOFT_SCOPES=openid profile email offline_access User.Read Calendars.ReadWrite
```

Yandex:

```env
YANDEX_CALDAV_BASE_URL=https://caldav.yandex.ru
```

Yandex-логин и пароль приложения пользователь вводит уже в личном профиле внутри интерфейса.

## OAuth redirect URI

В Google Cloud Console укажите:

```text
http://localhost:8000/auth/google/callback
```

В Microsoft Entra App Registration:

```text
http://localhost:8000/auth/microsoft/callback
```

Важно: `APP_BASE_URL` в `.env` должен совпадать с redirect URI. Если в `.env` стоит `http://localhost:8000`, то и в Google/Microsoft должен быть именно `localhost`, а не `127.0.0.1`.

## Подготовка базы и Django Admin

Выполните миграции Django:

```powershell
.\.venv\Scripts\python.exe -m calendar_sync.django_admin.manage migrate
```

Создайте администратора Django:

```powershell
.\.venv\Scripts\python.exe -m calendar_sync.django_admin.manage createsuperuser
```

Это отдельный администратор для Django Admin. Он не совпадает с обычными пользователями CalendarBridge.

## Запуск

```powershell
.\.venv\Scripts\python.exe -m calendar_sync.web
```

После запуска откройте:

```text
http://localhost:8000
```

Django Admin:

```text
http://localhost:8000/admin/
```

## Как пользоваться

1. Откройте `http://localhost:8000`.
2. Зарегистрируйте первого пользователя.
3. Первый пользователь автоматически станет руководителем.
4. В профиле подключите Google, Outlook или Yandex.
5. Импортируйте подключенные календари.
6. Создайте других пользователей.
7. Через Django Admin или интерфейс руководителя назначьте роли.
8. Создайте команду и добавьте участников.
9. На главной странице выберите команду и смотрите ее расписание.
10. Менеджер или руководитель может нажать `Синхронизировать`.

## Роли

`Разработчик`:

- подключает свои календари;
- видит команды, в которых состоит;
- видит расписание своей команды;
- участвует в синхронизации через свои подключенные календари.

`Менеджер`:

- управляет командами;
- добавляет и удаляет участников команд;
- запускает синхронизацию.

`Руководитель`:

- имеет права менеджера;
- назначает роли пользователям;
- видит административный обзор;
- может управлять данными через Django Admin.

## Что можно делать в Django Admin

В Django Admin можно:

- смотреть и редактировать профили;
- менять роли пользователей;
- смотреть пользователей CalendarBridge;
- управлять календарями;
- включать и отключать календари;
- создавать и редактировать команды;
- добавлять профили в команды;
- смотреть OAuth-токены и Yandex-доступы;
- смотреть зеркала синхронизированных событий.

## Проверка

Запуск тестов:

```powershell
.\.venv\Scripts\python.exe -m unittest
```

Проверка JavaScript:

```powershell
C:\Users\Komba\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe --check static\app.js
```

Проверка Django:

```powershell
.\.venv\Scripts\python.exe -m calendar_sync.django_admin.manage check
```

## Важные файлы

- `calendar_sync/web.py` - FastAPI-приложение, API-роуты, OAuth-роуты, подключение Django Admin.
- `calendar_sync/app.py` - бизнес-логика: профили, роли, команды, синхронизация.
- `calendar_sync/storage.py` - работа с SQLite.
- `calendar_sync/providers/google.py` - Google Calendar API.
- `calendar_sync/providers/microsoft.py` - Microsoft Graph Calendar API.
- `calendar_sync/providers/yandex_caldav.py` - Yandex CalDAV.
- `calendar_sync/django_admin/` - настройки, модели и админка Django.
- `static/app.js` - frontend-логика.
- `static/style.css` - стили интерфейса.
- `data/calendar_tokens.sqlite3` - локальная база данных.

