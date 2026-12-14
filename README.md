# Labcheck

Учебный проект Backend на Python. ЛР 1 отвечает за приём сдач, ЛР 2 добавляет
поиск похожего кода и проверку качества на размеченных парах. Код студента
анализируется как текст. Все входные данные учебные.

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

- [Описание эксперимента и вопросы защиты](docs/lab-1.md)
- [Происхождение данных](data/README.md)

Этап приёма отмечен тегом `lab-1-stage-a`, итоговая версия — `lab-1`.
