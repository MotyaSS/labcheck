# Labcheck

Проверка лабораторных работ. В ЛР 1 по направлению Backend локальный адаптер
принимает JSONL, обрабатывает повторные сдачи и передаёт работы анализаторам.
Присланный код остаётся текстом.

## Запуск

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

## Импорт и ошибки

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

- [Описание эксперимента и вопросы защиты](docs/lab-1.md)
- [Происхождение данных](data/README.md)

Этап приёма отмечен тегом `lab-1-stage-a`, итоговая версия — `lab-1`.
