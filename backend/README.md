# FitRoom AI: локальный backend стилиста

API стилиста для текста и фотографий. При пустом ключе `/health` работает, а запрос, которому нужен Gemini, получает `503 stylist_not_configured`. В [активном локальном режиме](../docs/ai/local_ai_processing.md) точные каталожные запросы обслуживаются без ключа. Debug-клиент Android может использовать backend по одному явно настроенному частному IPv4; без настройки, а также в release, стилист работает офлайн.

### Запуск на Windows (PowerShell)

Из корня проекта, Python 3.11+:

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env  # только при первой настройке
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers --no-access-log
```

Активация venv не требуется. Остановить сервер — `Ctrl+C`. Из второго окна:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

Ожидается `{"status":"ok"}`: это проверка процесса, а не доступности Gemini. Контракт OpenAPI: `/openapi.json`.

### Настройка и приватность

`backend/.env` читается независимо от рабочего каталога. Переменные процесса имеют приоритет. `.env` и `.venv/` исключены из Git. Заполнять `GEMINI_API_KEY` нужно **только для намеренного обращения к Google**; это может расходовать квоту и деньги. Ключ должен находиться на backend, не в APK. `GEMINI_MODEL` по умолчанию — `gemini-2.5-flash`.

При отправке фото backend передаёт Google очищенные пиксели вместе с текстом. Backend не сохраняет снимки на диск и не логирует тела запросов. Отправленные фото в истории Android хранятся приватно до удаления чата. Обработка на стороне Google регулируется условиями используемого сервиса.

### Контракт для будущего Android-клиента

`POST /api/ai/stylist`, `Content-Type: application/json`. Пример тела (сам по себе ничего не отправляет):

```json
{
  "message": "С чем сочетать худи?",
  "history": [
    {"role": "user", "text": "Ищу повседневный образ"},
    {"role": "assistant", "text": "Есть предпочтения по стилю?"}
  ]
}
```

Успех: контракт 2 (`reply`, `kind`, `context`, `outfits`, `introduction`). `history` можно опустить: максимум 4 завершённые пары `user → assistant` от старых к новым. Каждая реплика — непустая строка до 1500 символов. Ограничение текстового тела — 32 КиБ и 10 секунд на чтение.

`POST /api/ai/stylist/photo`, `application/octet-stream`: 4 байта длины JSON (unsigned big-endian), UTF-8 JSON до 32 КиБ, затем один JPEG/PNG/WebP до 2 МиБ, до 1600 px по длинной стороне. При отсутствии ключа `message` используется нейтральный запрос оценки. Файл определяется и декодируется по содержимому. Ответ — тот же контракт, с компактным `context.visual`.

Ошибки JSON содержат `detail` без переписки или сообщения Google:

| HTTP | Значение |
|---|---|
| 403 / 415 | Недопустимый источник / нужен JSON |
| 408 / 413 / 422 | Истекло время чтения / слишком большое тело / невалидный запрос |
| 429 | `rate_limited`, `stylist_busy` (с `Retry-After`) либо `provider_quota_exceeded` |
| 502 / 503 | Ошибка/пустой ответ провайдера, модель недоступна или нет ключа |
| 504 | Тайм-аут обращения к модели |

### Границы локального режима

Лимиты по умолчанию: 10 запросов за скользящую минуту, 2 одновременно, 20 секунд на Gemini, одна попытка SDK, максимум 1024 выходных токена. Настройки — в `.env.example`. Бюджет общий для процесса, а не для IP из заголовка клиента. Контекст четырёх товаров находится в `app/gemini.py`, основан на `LocalProductRepository.kt`; при изменении каталога его нужно синхронизировать. Инструкция модели — не проверка фактической точности её свободного ответа.

По умолчанию используйте loopback, один worker, без прокси, туннеля и публикации порта. Проверяются адрес соединения, Host и отсутствие браузерного Origin для POST. Это **не авторизация**: любой локальный процесс может вызвать API. Ниже — отдельный временный режим разработки.

### Xiaomi: временный доступ по доверенной домашней Wi-Fi сети

1. Оба устройства должны быть в одной доверенной сети без изоляции клиентов. Проверьте IPv4 Wi-Fi адаптера ПК (`ipconfig`): этот адрес указывается при сборке debug-клиента. На Xiaomi откройте **Настройки → Wi-Fi → подключённая сеть → сведения → IP-адрес**. Нужен IPv4 **телефона**, не адрес шлюза. `127.0.0.1` на телефоне указывает на сам телефон.
2. В PowerShell, из `backend/`, задайте два адреса на время этого запуска. Действующий `.env` с моделью и ключом менять не нужно.

   ```powershell
   $env:FITROOM_LAN_HOST = Read-Host 'Введите Wi-Fi IPv4 компьютера'
   $env:FITROOM_LAN_CLIENT = Read-Host 'Введите Wi-Fi IPv4 Xiaomi'
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host $env:FITROOM_LAN_HOST --port 8000 --workers 1 --no-proxy-headers --no-access-log
   ```

   Uvicorn привязан к **конкретному интерфейсу**, не к `0.0.0.0`. Без обоих адресов LAN-доступ не активируется. Сервер сверяет IP TCP-клиента и Host; `X-Forwarded-For` не даёт доступа.
3. Если Windows Firewall блокирует порт, в **отдельном PowerShell администратора** для сети профиля Private создайте узкое временное правило:

   ```powershell
   $phone = Read-Host 'Введите тот же Wi-Fi IPv4 Xiaomi'
   $pc = Read-Host 'Введите тот же Wi-Fi IPv4 компьютера'
   New-NetFirewallRule -Name FitRoomStylistDev -DisplayName 'FitRoom Stylist dev' -Direction Inbound -Action Allow -Profile Private -Protocol TCP -LocalAddress $pc -LocalPort 8000 -RemoteAddress $phone
   ```

   Не отключайте брандмауэр, не открывайте порт на роутере. Этот HTTP-режим не шифрует переписку между устройствами и не предназначен для общедоступной сети или продакшена.
4. На Xiaomi откройте `http://<IPv4-ПК>:8000/health` в браузере. Ожидается `{"status":"ok"}` без запроса к Google. Для новой debug-сборки выполните из `android-app/`:

   ```powershell
   $pc = Read-Host 'Введите Wi-Fi IPv4 компьютера'
   .\gradlew.bat "-PfitroomStylistHost=$pc" :app:assembleDebug
   ```

   Для постоянного локального выбора можно задать `fitroomStylistHost=<IPv4-ПК>` в пользовательском `%USERPROFILE%\.gradle\gradle.properties`. Свойство задаёт **и адрес HTTP-клиента, и единственное исключение для cleartext в debug**. При смене IP ПК пересоберите APK и обновите правило; при смене IP телефона обновите разрешённого клиента, правило и перезапустите backend.
5. Установите APK вручную. **Деморежим → Профиль → AI-стилист**. Если Android запросит доступ к локальной сети, разрешите его. Отправка сообщения обращается к настроенной модели; при прикреплении фото передаётся обработанная копия снимка. Модель и ключ управляются исключительно backend.
6. По окончании: `Ctrl+C`, затем `Remove-Item Env:FITROOM_LAN_HOST, Env:FITROOM_LAN_CLIENT`. Если создавали правило, удалите его в окне администратора: `Remove-NetFirewallRule -Name FitRoomStylistDev`.

### Тесты без Gemini

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Используются встроенный `unittest`, ASGI-транспорт и подмены сервиса/SDK. Реальный ключ, сеть и запущенный сервер не требуются.

### 13.1: серверная визуальная примерка

Отдельно от стилиста доступен `gemini-nano-banana-2.1` через `google-genai`.
Модель стилиста по-прежнему задаёт `GEMINI_MODEL`. Реальная примерка по умолчанию
отключена. `/health` возвращает `{"status":"ok","build":"fitroom-backend-13.1","api_contract":2}`.

| Параметр | По умолчанию | Назначение |
|---|---|---|
| `TRYON_ENABLED` | `false` | Разрешение новых платных запросов |
| `TRYON_MODEL` / `TRYON_IMAGE_SIZE` | `gemini-nano-banana-2.1` / `1K` | Единственная поддерживаемая комбинация, без fallback |
| `TRYON_DAILY_LIMIT` / `TRYON_TOTAL_LIMIT` | `10` / `50` | Максимум резервирований в сутки UTC / за срок жизни журнала |
| `TRYON_BUDGET_USD` | `5` | Предельный локальный бюджет в USD |
| `TRYON_MAX_CONCURRENT` | `1` | Одна локальная задача, один worker |
| `TRYON_TIMEOUT_SECONDS` | `180` | Общий тайм-аут вызова модели |

`POST /api/ai/tryon` принимает ровно три multipart-поля: `request_id` (UUID),
`product_id` и `photo` (бинарный файл ≤2 МиБ, JPEG/PNG/WebP, до 1600 px).
Ответ `202` означает принято, но ещё не выполнено. `GET /api/ai/tryon/{uuid}`
возвращает состояние, безопасный код ошибки, время истечения (Unix UTC) и
`warning_80_percent`. `GET /api/ai/tryon/{uuid}/image` возвращает JPEG, `409`
пока результата нет или `410` после истечения. Оба GET — только локальные чтения.
Ни `failed`, ни `uncertain` не вызывают повтор. Один UUID с другим товаром/байтами
даёт `409`. Лимиты, включая неуспешные попытки, не сбрасываются перезапуском.

`backend/.tryon/` — приватное состояние одного экземпляра, не каталог веб-сервера.
Ограничьте доступ к нему учётной записью backend (в Windows действуют ACL каталога).
Не удаляйте и не заменяйте журнал SQLite: это память расходов и идемпотентности.
Готовый файл доступен 24 часа; уборка выполняется при запуске и каждую минуту работы.
Входная фотография после разбора формы не архивируется. LAN и привязка к адресу
клиента не заменяют пользовательскую авторизацию.

**Одна намеренная платная проверка на ПК** (PowerShell, из `backend/`):

1. Проверить лимиты командой `.\.venv\Scripts\python.exe -m app.generation_guard`.
   Установить зависимости: `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`.
2. Только после решения потратить средства запустить **один** сервер на loopback
   с существующим backend-ключом (не менять `.env`; не запускать второй процесс с тем же журналом):
   ```powershell
   $env:TRYON_ENABLED = 'true'
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers --no-access-log
   ```
3. В другом окне из `backend/` создать и записать UUID **до** отправки:
   ```powershell
   $id = [guid]::NewGuid().ToString()
   $id
   $photo = Read-Host 'Путь к входному фото вне репозитория'
   $result = Join-Path $env:TEMP "fitroom-result-$id.jpg"
   .\.venv\Scripts\python.exe -m app.tryon_once --id $id --product hoodie --photo "$photo" --out "$result"
   ```
   Только ввод `PAY ONCE` разрешает один POST. Для продолжения после разрыва:
   `.\.venv\Scripts\python.exe -m app.tryon_once --resume --id $id --out "$result"`
   (только GET). Не создавайте новый UUID для автоматического восстановления.
4. Проверить статистику, завершить тестовый сервер и убрать переменную
   `Remove-Item Env:TRYON_ENABLED` в его окне. Обычный запуск остаётся с выключенной генерацией.

[Опубликованные Standard-тарифы](https://ai.google.dev/gemini-api/docs/models/gemini-nano-banana-2.1#pricing):
одно 1K изображение $0,0336 (1120 токенов), ввод $1,50/млн, текст и thinking
$7,50/млн. Пример с 700 входными и 80 thinking-токенами — **$0,03525**.
Предварительный локальный резерв **$0,258048** выше примера: полное входное окно
131072 и весь запрошенный выходной лимит 2048 по дорогой ставке $30/млн.
При полном usage резерв заменяется локальной оценкой; при неизвестном исходе
остаётся целиком. Статистика не является выпиской или балансом Google.
