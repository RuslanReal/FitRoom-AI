# FitRoom AI

Учебный Android-маркетплейс одежды с каталогом из 50 товаров, AI-стилистом и ограниченной виртуальной примеркой. Стилист обрабатывает текст и фотографии, подбирает и объясняет комплекты. Backend проверяет SKU, цены и ограничения бюджета по общему каталогу; Gemini не является источником цен.

## Архитектура

| Каталог | Содержимое |
|---|---|
| `android-app/` | Kotlin, Jetpack Compose, локальные данные и история чатов в Room, интерфейсы покупателя и продавца, ресурсы и Gradle Wrapper |
| `shared/catalog/products.json` | Общие товарные данные: Android включает их в assets, Python валидирует через Pydantic |
| `backend/app/` | FastAPI, маршруты стилиста и примерки, интеграция Gemini через серверный SDK, обработка изображений Pillow, детерминированные бюджетные проверки и контекст диалога |
| `backend/tests/` | Локальные регрессионные тесты, включая имитацию SDK без реальных запросов |
| `backend/ml/` | Датасеты и разбиения, модели намерений V1/V2, MLP совместимости со scaler, метрики, графики и архив V1 |
| `docs/ai/` | Практикумы по представлению знаний, выводу и классификации |

### Быстрый запуск backend (PowerShell)

Проверенное окружение — Windows, Python **3.11**. Для сохранённых ML-артефактов нужны версии из метаданных, включая Python **3.11.9**.

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-intent.txt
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
| [Фреймы](docs/ai/frame_system.md) | 64 фрейма: 14 прототипов и 50 экземпляров, наследование, источник свойства, редактирование экспертных слотов через локальный SQLite overlay |
| [Семантическая сеть](docs/ai/semantic_network.md) | 128 узлов и 509 связей базового графа; обход, кратчайший путь, происхождение связи |
| [Продукционный вывод](docs/ai/rule_based_inference.md) | 22 правила, прямой вывод, объяснение решения по каталожным фактам |
| [Классификаторы намерений](docs/ai/intent_classification_optimization.md) | Обученные на CPU TF-IDF + Logistic Regression, 15 классов, отказ при неуверенности. На общем новом test Macro F1 V1/V2: 0,692/0,769 |

### Как обрабатывается запрос

```text
Android (Kotlin / Jetpack Compose) → FastAPI → AI Harness: контекст и ограничения
  LOCAL  → V2 + разбор запроса → каталог, фреймы, граф → ответ или проверенный комплект
  HYBRID → локальный поиск кандидатов → интерпретация Gemini → проверка Harness
  CLOUD  → Gemini: фото или сложная консультация → проверка ответа Harness
  При подборе: продукционный вывод и MLP в shadow сравниваются с проверками и ранжированием Harness
Android → отдельный API виртуальной примерки → Generation Guard → облачная генерация
```

`LOCAL` выполняется на **Python backend**, доступном телефону; модели не работают внутри APK. В режиме `active` точные запросы не требуют ключа Gemini. Для сложной консультации или фото может понадобиться провайдер. Доступные режимы `FITROOM_LOCAL_AI_MODE`: `off`/`legacy` (по умолчанию прежнее поведение), `shadow` (сравнение без замены ответа), `active` (локальный ответ при однозначном разборе). Пример включения в PowerShell перед запуском или перезапуском backend:

```powershell
$env:FITROOM_LOCAL_AI_MODE = "active"
$env:FITROOM_COMPATIBILITY_SHADOW = "true"
```

Флаг `FITROOM_COMPATIBILITY_SHADOW` управляет только наблюдением за [MLP совместимости](docs/ai/neural_compatibility_model.md). Окончательный состав, цены и бюджет проверяет Harness. При неоднозначной ссылке требуется уточнение; наличие на складе неизвестно.

**Результат 13.6.6.2:** на Xiaomi число правильных ответов на тех же 15 запросах выросло с 12 до 15; ещё пять проверок прошли успешно. После оптимизации все **20/20** ответов обработаны локально без вызовов Gemini по логам. Это результат проверенного набора, а не гарантия для произвольного диалога. [Ручная и автоматическая проверка](docs/ai/integration_validation.md) · [Локальный маршрутизатор и границы применения](docs/ai/local_ai_processing.md).

Товарные иллюстрации созданы для учебного каталога, а не сняты с реального ассортимента магазина. См. [происхождение изображений, иконок и шрифтов](docs/assets_provenance.md). Лицензия на проект в целом не выбрана.

### Собственные обученные модели

| Модель | Задача и результат | Роль в приложении |
|---|---|---|
| [Intent V1](docs/ai/intent_classification.md) | Намерение реплики: Macro F1 0,692 на общем test V2 (720 реплик) | Эталон для сравнения |
| [Intent V2](docs/ai/intent_classification_optimization.md) | Та же задача и выборка: Macro F1 0,769 | Дополнительный сигнал маршрутизатора, с отказом при неуверенности |
| [MLPRegressor](docs/ai/neural_compatibility_model.md) | Непрерывная оценка совместимости: MAE 0,023 на синтетическом test и 0,181 на индивидуальной панели | Только shadow; не меняет состав комплекта |
| [MLPClassifier](docs/ai/neural_compatibility_classification.md) | Три класса совместимости: 136/138 на синтетическом test (Accuracy 98,55%, Balanced Accuracy 91,32%, Macro F1 94,21%) | Самостоятельный академический эксперимент, вне AI Harness и ранжирования |

Классификатор **66 → 16 → 3** имеет 1123 обучаемых параметра. Сохранённый пайплайн занимает 40 738 байт; среднее время тёплого предсказания с извлечением признаков — 0,295 мс в измеренном CPU-окружении. Из 4825 комплектов 4793 размечены экспертной формулой; ещё 32 получили индивидуальные учебные оценки ИИ-ассистента (8 в train, 24 в отдельной панели). Среди четырёх совместимых комплектов в синтетическом test сеть распознала три. На индивидуальной панели Accuracy — **41,67% (10/24)**. Logistic Regression показала лучшие результаты: Macro F1 0,948 против 0,942 на test и 0,517 против 0,433 на индивидуальной панели. Эти оценки не подтверждают профессиональное качество рекомендаций.

Из `backend/` можно проверить сохранённую модель без обучения или обращения к Gemini:

```powershell
.\.venv\Scripts\python.exe -m app.compatibility_class_cli model-info
.\.venv\Scripts\python.exe -m app.compatibility_class_cli evaluate
.\.venv\Scripts\python.exe -m app.compatibility_class_cli predict --season осень --occasion офис pants_wool shirt_oxford shoe_derby
```

[CLI и примеры ошибок](docs/ai/neural_compatibility_classification.md) · [Матрица ошибок](backend/ml/compatibility_classifier/confusion.svg) · [Кривые обучения](backend/ml/compatibility_classifier/loss.svg).

**Академическая готовность:** 31,25% в исходном аудите → 87,5% после 13.6.7 → **93,75% после 13.6.7.1**. В [матрице 16 требований](docs/ai/academic_validation.md): 15 IMPLEMENTED, 1 PARTIAL, 0 MISSING. №12 выполнено; №16 остаётся частичным до завершения презентации и подготовки защиты. Полный backend-набор — **160 тестов**, включая восемь проверок классификатора.
