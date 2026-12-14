# Labcheck

ЛР 1, Backend. Локальный адаптер приёма работ. Нужен Python 3.12 или новее.

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test,dev]' -c requirements-dev.txt
python -m pytest -q
python -m labcheck import data/submissions.jsonl
python -m labcheck import data/mixed.jsonl
```

Команды запускаются из корня репозитория. Хранилище живёт в пределах одного запуска.
Повтор версии в одном файле возвращает исходную запись. Новая версия требует нового
`submission_id`. Повреждённая строка попадает в отчёт, и чтение продолжается.

Происхождение данных описано в [data/README.md](data/README.md).
