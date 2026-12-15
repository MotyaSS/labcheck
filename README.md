# Labcheck 1.0

Учебный Backend для приёма лабораторных работ. Сервис проверяет входные данные,
находит совпадения, сохраняет историю проверок и даёт преподавателю возможность
принять решение. Присланный код обрабатывается как текст.

## Отчёты по лабораторным работам на Python

Направление Backend. В каждом отчёте приведены цель работы, ход выполнения, результаты
испытаний, команды для повторной проверки и выводы.

| Отчёт | Версия | Проверенный результат |
|---|---|---|
| [ЛР 1. Приём работ и расширяемые анализаторы](docs/lab-1.md) | `lab-1` | 12 сдач, 24 отчёта. Импорт продолжается после ошибочной строки |
| [ЛР 2. Анализ сходства и оценка качества](docs/lab-2.md) | `lab-2` | 113 размеченных пар. Сравнение полного перебора и индекса |
| [ЛР 3. Конкурентная обработка и состояние системы](docs/lab-3.md) | `lab-3` | 20 заданий при лимите 3. Проверены отмена, откат и перезапуск |
| [ЛР 4. Надёжность сервиса и релиз](docs/lab-4.md) | `lab-4`, `release-1.0` | После двух аварий сохранились один отчёт и два решения преподавателя |

Отчёты относятся к указанным тегам. Количество пройденных тестов отражает
весь проект на соответствующем этапе. Для проверки ранней версии можно
из корня репозитория создать отдельную локальную копию по тегу.

```bash
git clone --branch lab-1 --single-branch . ../labcheck-lab-1
cd ../labcheck-lab-1
```

При выборе другой работы замените номер в теге и имени каталога.
Команды установки зависимостей выполняйте по README выбранной версии.

[Схема данных и переходы](docs/schema.md) · [Независимый запуск релиза](docs/reproduction.md)

## ЛР 4. Быстрая проверка всего релиза

Для Docker нужны Python 3.9 или новее на хосте, Compose v2 и доступ к Docker Hub и PyPI
при первой сборке. Команды выполняются в корне репозитория. Сторонние Python-пакеты
на компьютере для этого сценария не нужны.

```bash
python3 scripts/verify_release.py
```

Команда собирает образы, применяет миграции, выполняет тесты и демонстрирует две
аварии, восстановление, решение преподавателя и выдачу комментариев студенту.
Затем она останавливает временную базу, проверяет доступность процесса и снова
запускает БД. В конце скрипт удаляет только свой случайно названный Compose-проект
с его временным томом и образами. Протокол с результатом `PASS` сохраняется в
`build/check-*.txt`. Имя файла печатается перед запуском. Путь можно задать
аргументом `--out`. Уже существующий файл не заменяется.

## Постоянный локальный стенд

Если нужен API для ручной проверки, один раз создайте локальный `.env`.
Скрипт генерирует случайные значения и не перезаписывает существующий файл.
Порт по умолчанию 8000, для другого порта используйте `--port` при создании.

```bash
python3 scripts/setup_env.py
docker compose up -d --build --wait api
docker compose ps
```

Откройте [Swagger UI](http://127.0.0.1:8000/docs). Для Authorize используйте
значение `LAB_STUDENT` или `LAB_TEACHER` из своего `.env`. Не публикуйте файл
или скриншоты с ключами. Студенту соответствует `student-001`, преподавателю
доступны три задания. Для первой сдачи подходит первая строка
[data/submissions.jsonl](data/submissions.jsonl). API привязан только к localhost.
База не публикует порт. Alembic выполняется перед запуском API.

| Что сделать | Маршрут |
|---|---|
| Отправить сдачу за студента | `POST /submissions` |
| Запустить проверку | `POST /submissions/sub-001/analysis` |
| Получить статус или отменить | `GET /jobs/{jid}`, `POST /jobs/{jid}/cancel` |
| Открыть отчёт | `GET /submissions/sub-001/reports` |
| Внести решение преподавателя | `POST /reports/{rid}/decisions` |
| Прочитать историю преподавателя | `GET /reports/{rid}/decisions` |
| Посмотреть комментарии за студента | `GET /reports/{rid}/feedback` |
| Проверить процесс и готовность | `GET /health/live`, `GET /health/ready` |
| Получить сводку за преподавателя | `GET /diagnostics` |

Для запуска проверки передайте, например, такой JSON.

```json
{"analyzer_id":"template","idempotency_key":"demo-01"}
```

После статуса `succeeded` возьмите `report_id` из списка отчётов. Для принятия
решения переключитесь на токен преподавателя. Поле `rationale` остаётся внутренним,
а `feedback` видит автор сдачи.

```json
{"outcome":"no_issue","rationale":"Совпал разрешённый импорт","feedback":"Работа принята."}
```

Для запуска только тестов и демонстрации есть отдельный профиль. У него своя
тестовая PostgreSQL. Демонстрация использует отдельную временную схему.

```bash
docker compose --profile checks build checks
docker compose --profile checks run --rm checks
docker compose --profile checks run --rm checks python scripts/demo_release.py
docker compose --profile checks down
```

Последняя команда сохраняет том основной БД. Для следующего запуска оставьте
прежний `.env`. Параметры, границы работы и ограничения описаны
в [отчёте ЛР 4](docs/lab-4.md). Теги — `lab-4-stage-a`, `lab-4`, `release-1.0`.

## Запуск Python без Docker

Нужен Python 3.12 или новее. Ниже команды для Python 3.14 в macOS или Linux.
Выполняйте их из корня репозитория.

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test,dev]' -c requirements-dev.txt
python -m pytest -q
python -m labcheck demo sub-001
```

Последняя команда выводит JSON с итогами импорта и двумя отчётами. Для
`sub-001` ожидаются одна непустая строка текста, три строки кода и разрешённое
совпадение на первой строке кода. У обоих наблюдений `score` равен `null`.

## ЛР 3. FastAPI и PostgreSQL без Compose

[Отчёт, жизненный цикл и защита](docs/lab-3.md) · [Результаты измерений](results/lab3/timing.json)

Для демонстрации нужны PostgreSQL 16 и две отдельные базы. Если локальный сервер
уже настроен, укажите его адреса в `LABCHECK_DATABASE_URL` и `LABCHECK_TEST_URL`.
Формат адреса — `postgresql+psycopg://user:password@host:port/database`.
Имя второй базы должно оканчиваться на `_test`. Роль должна иметь право создавать
схемы. Не используйте рабочие базы с чужими данными.

Один из вариантов для чистого старта на macOS или Linux с Docker — выполнить
следующие команды в том же терминале после активации окружения. Контейнер
временный, при остановке данные этой демонстрации удалятся.

```bash
export POSTGRES_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')"
docker run -d --rm --name labcheck-pg -p 127.0.0.1:55439:5432 \
  -e POSTGRES_PASSWORD -e POSTGRES_DB=labcheck postgres:16-alpine
until docker exec labcheck-pg pg_isready -h 127.0.0.1 -U postgres -d labcheck; do sleep 1; done
docker exec labcheck-pg createdb -U postgres labcheck_test
export LABCHECK_DATABASE_URL="postgresql+psycopg://postgres:${POSTGRES_PASSWORD}@127.0.0.1:55439/labcheck"
export LABCHECK_TEST_URL="${LABCHECK_DATABASE_URL}_test"
```

### Миграция, тесты и защита

```bash
alembic upgrade head
alembic check
python -m pytest -q
python scripts/demo_api.py
python scripts/demo_release.py
python scripts/measure_jobs.py --out build/jobs.json
```

Без `LABCHECK_TEST_URL` интеграционные тесты PostgreSQL будут пропущены.
Для каждого такого теста создаётся и затем удаляется отдельная случайная схема.
Только для демонстрации используйте одну выделенную БД без других запущенных
экземпляров API. Скрипт на macOS или Linux сам запускает и останавливает два
процесса Uvicorn по очереди и оставляет учебный пример в БД.

### Отдельный запуск сервиса

В тестовой конфигурации токен студента связан с `student-001`, преподавателю
доступно задание `assignment-01`. Локальные ключи создаются при запуске.
Не сохраняйте их в репозитории.

```bash
export LAB_STUDENT="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')"
export LAB_TEACHER="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')"
export LABCHECK_AUTH="$(python - <<'PY'
import json
import os
print(json.dumps({
    os.environ["LAB_STUDENT"]: {"role": "student", "subject": "student-001"},
    os.environ["LAB_TEACHER"]: {
        "role": "teacher", "subject": "teacher-1", "assignments": ["assignment-01"]
    }
}))
PY
)"
python -m uvicorn labcheck.backend.api:from_env --factory --workers 1 --host 127.0.0.1 --port 8000
```

Откройте [локальную документацию](http://127.0.0.1:8000/docs) и введите один из
сгенерированных токенов через Authorize. Для импорта студента подходит первая
строка [учебного набора](data/submissions.jsonl). После завершения остановите
Uvicorn сочетанием Ctrl+C. Если использовали временный контейнер, после проверки
сохранности отчётов его можно остановить командой `docker stop labcheck-pg`.

Теги ЛР 3 — `lab-3-stage-a` и `lab-3`.

## ЛР 2. Сравнение работ

```bash
python -m labcheck.similarity sub-001 -k 3 --assignment assignment-01 --threshold 0.30
python -m labcheck.similarity sub-001 -k 3 --method index --threshold 0.30
python -m labcheck.similarity words-5a --with words-6a --threshold 0.30
```

Первая команда выполняет полный поиск, вторая — приближённый по индексу.
По умолчанию выбран полный перебор. Индекс быстрее, но на отложенной выборке
сохранил только 26 из 116 позиций полной выдачи. Третья команда запрашивает
конкретную пару в обход отбора кандидатов. JSON содержит границы исходных строк,
сведения о шаблоне и флаг для ручного разбора.

Для повторного эксперимента с сохранением результатов в отдельный каталог
выполните команды ниже. Запуск без `--out` обновляет файлы в `results/lab2`.

```bash
python scripts/evaluate.py --out build/check
PYTHONHASHSEED=0 python scripts/benchmark.py --out build/check/load.json
```

- [Отчёт, ошибки и сценарий защиты ЛР 2](docs/lab-2.md)
- [Описание выборки](data/lab2/README.md)
- [Качество](results/lab2/quality.json), [пары и строки](results/lab2/pairs.jsonl), [нагрузка](results/lab2/load.json)

Теги ЛР 2 — `lab-2-stage-a` и `lab-2`.

## ЛР 1. Импорт и ошибки

```bash
python -m labcheck import data/submissions.jsonl
python -m labcheck import data/invalid_submissions.jsonl
python -m labcheck import data/mixed.jsonl
```

| Вход | Приняты | Дубликаты | Ошибки |
|---|---:|---:|---:|
| submissions.jsonl | 12 | 0 | 0 |
| invalid_submissions.jsonl | 0 | 0 | 8 |
| mixed.jsonl | 2 | 1 | 3 |

Для просмотра конфликта найдите строку 4 в `errors` смешанного файла. Повтор
того же ID с исходным содержимым попадает в `duplicate`. Для новой версии нужен
новый ID. Хранилище существует только в пределах одного запуска.

## Демонстрация расширения

```bash
python -m labcheck demo sub-003
python -m labcheck demo sub-003 --config config/defense.json
python -m pytest -q tests/test_declaration.py tests/test_app.py
```

При втором запуске добавится проверка декларации. Реализация находится в
[declaration.py](src/labcheck/declaration.py). В точке входа экземпляр передаётся
в `build_app` через параметр `extensions`. Список `analyzers` в конфигурации
выбирает активные проверки. Сервис анализа остаётся прежним.

Пути внутри конфигурации разрешаются относительно самого JSON-файла.
Опечатка в имени анализатора останавливает запуск до чтения сдач.
Команда `import` проверяет только входные записи и не требует конфигурации анализа.

## Дополнительные проверки

```bash
ruff check src tests scripts
ruff format --check src tests scripts
mypy src scripts
python scripts/measure.py
```

- [Приём работ и результаты испытаний ЛР 1](docs/lab-1.md)
- [Происхождение данных](data/README.md)
- [Использование ИИ](AI_USAGE.md)

Этап приёма отмечен тегом `lab-1-stage-a`, итоговая версия — `lab-1`.
