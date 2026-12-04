# FitRoom AI

Учебный Android-маркетплейс одежды с каталогом из 50 товаров, AI-стилистом и ограниченной виртуальной примеркой. Стилист обрабатывает текст и фотографии, подбирает и объясняет комплекты. Backend проверяет SKU, цены и ограничения бюджета по общему каталогу; Gemini не является источником цен.

## Архитектура

| Каталог | Содержимое |
|---|---|
| `android-app/` | Kotlin, Jetpack Compose, локальные данные и история чатов в Room, интерфейсы покупателя и продавца, ресурсы и Gradle Wrapper |
| `shared/catalog/products.json` | Общие товарные данные: Android включает их в assets, Python валидирует через Pydantic |
| `backend/app/` | FastAPI, маршруты стилиста и примерки, интеграция Gemini через серверный SDK, обработка изображений Pillow, детерминированные бюджетные проверки и контекст диалога |
| `backend/tests/` | Локальные регрессионные тесты, включая имитацию SDK без реальных запросов |
| `backend/ml/` | Синтетические русскоязычные данные, разбиения, модели намерений V1/V2, метрики и архив воспроизведения V1 |
| `docs/ai/` | Практикумы по представлению знаний, выводу и классификации |

### Быстрый запуск backend (PowerShell)

Проверенное окружение — Windows, Python **3.11**. Для сохранённых ML-артефактов нужны версии из метаданных, включая Python **3.11.9**.

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers --no-access-log
```

Из другого окна: `Invoke-RestMethod http://127.0.0.1:8000/health`. Это проверка процесса без обращения к Google. Для **реальных** облачных запросов укажите собственный `GEMINI_API_KEY` в локальном `backend/.env`, затем перезапустите сервер. Ключ не нужен для тестов и не должен попадать в приложение или Git. Примерка имеет отдельные ограничения и защиту генерации. Подробности, включая подключение debug-клиента к своему компьютеру: [руководство backend](backend/README.md).

### Android

Нужны Android Studio/Android SDK Platform **37** и совместимый с AGP 9.4.1 JDK (**17+**); используйте Gradle Wrapper проекта. Минимальный Android API — 26. Из корня:

```powershell
cd android-app
.\gradlew.bat :app:assembleDebug
.\gradlew.bat :app:testDebugUnitTest
```

APK появляется в `app/build/outputs/apk/debug/`. Без локальной конфигурации адреса сборка не подключается к облачному стилисту через домашнюю сеть. Для проверки с телефона используйте инструкцию LAN в `backend/README.md`; фактические адреса устройств в репозиторий добавлять не нужно.

### Backend-тесты и академические модули

Из `backend/`, в созданном окружении:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-intent.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m app.frame_cli stats
.\.venv\Scripts\python.exe -m app.semantic_cli stats
.\.venv\Scripts\python.exe -m app.inference_cli explain shoe_boot --season зима --budget 28000
.\.venv\Scripts\python.exe -m app.intent_v2_cli predict --version v2 "Замени только обувь"
```

ML-зависимости нужны для полного набора тестов и эксперимента, но не для запуска API. Сохранённые Joblib-модели предназначены только для доверенных локальных файлов проекта; повторное обучение для демонстрации не требуется.

| Реализованный модуль | Что можно проверить |
|---|---|
| [Фреймы](docs/ai/frame_system.md) | 14 прототипов и 50 экземпляров, наследование, источник свойства, редактирование экспертных слотов через локальный SQLite overlay |
| [Семантическая сеть](docs/ai/semantic_network.md) | 128 узлов и 509 связей базового графа; обход, кратчайший путь, происхождение связи |
| [Продукционный вывод](docs/ai/rule_based_inference.md) | 22 правила, прямой вывод, объяснение решения по каталожным фактам |
| [Классификаторы намерений](docs/ai/intent_classification_optimization.md) | Обученные на CPU TF-IDF + Logistic Regression, 15 классов, отказ при неуверенности. На общем новом test Macro F1 V1/V2: 0,692/0,769 |

**Статус: завершён этап 13.6.5.** [Собственная нейросеть совместимости](docs/ai/neural_compatibility_model.md) оценивает пары и комплекты через локальные Python API и CLI. На отдельной редакционной панели из 24 примеров средняя абсолютная ошибка — 0,181 по шкале 0–1. Модель и классификатор намерений V2 работают отдельно от маршрутизации стилиста. Каталог демонстрационный, часть изображений использует категорийные заглушки.

Товарные иллюстрации созданы для учебного каталога, а не сняты с реального ассортимента магазина. См. [происхождение изображений, иконок и шрифтов](docs/assets_provenance.md). Лицензия на проект в целом не выбрана.
