# Учебные данные для ЛР 1

Источник — [лекция в Colab](https://colab.research.google.com/drive/1974Zo1AokSNYgkxIWSh5zW-jYVm79dNO). Файлы подготовлены по содержимому ячеек без их запуска. Код студенческих решений внутри записей служит текстом для анализа. Не исполняйте его.

## Файлы, которые создаёт код лекции

- [submissions.jsonl](https://colab.research.google.com/drive/1974Zo1AokSNYgkxIWSh5zW-jYVm79dNO#scrollTo=8a68cf79) содержит 12 записей из `PUBLIC_SUBMISSIONS`. В разделе 16 показана запись в JSONL. Все 12 записей соответствуют входной схеме. В примере sub-008 специально оставлена синтаксическая ошибка Python.
- [mixed.jsonl](https://colab.research.google.com/drive/1974Zo1AokSNYgkxIWSh5zW-jYVm79dNO#scrollTo=2eeb9a16) повторяет тест импорта из раздела 17. Импортируйте в пустое хранилище. Строки 1 и 6 принимаются, строка 3 содержит дубликат. Строка 2 намеренно содержит повреждённый JSON, строка 4 вызывает конфликт, строка 5 содержит пустой student_id.

## Файлы, собранные по примерам лекции

В лекции нет готовых файлов под следующими двумя именами. Формат их упаковки выбран при подготовке этого набора.

- [invalid_submissions.jsonl](https://colab.research.google.com/drive/1974Zo1AokSNYgkxIWSh5zW-jYVm79dNO#scrollTo=d5038caa) содержит восемь примеров из `validation_cases`. Все строки разбираются как JSON. Ошибка возникает при проверке схемы. Примеры основаны на одной записи sub-001 и предназначены для независимой проверки.
- [assignments.json](https://colab.research.google.com/drive/1974Zo1AokSNYgkxIWSh5zW-jYVm79dNO#scrollTo=3ac73f23) содержит массив с одним объектом по примеру `Assignment` из раздела 18. В лекции задана структура объекта, формат внешнего контейнера не указан.

| Строка invalid_submissions.jsonl | Ожидаемый код | Поле |
|---|---|---|
| 1 | schema_error | schema_version |
| 2 | unsupported_version | schema_version |
| 3 | schema_error | code |
| 4 | schema_error | submitted_at |
| 5 | schema_error | student_id |
| 6 | schema_error | unknown |
| 7 | schema_error | text/code |
| 8 | schema_error | ai_declaration |

## Описание форматов

[Раздел 2](https://colab.research.google.com/drive/1974Zo1AokSNYgkxIWSh5zW-jYVm79dNO#scrollTo=4945abf4) задаёт правила валидации. [Раздел 5](https://colab.research.google.com/drive/1974Zo1AokSNYgkxIWSh5zW-jYVm79dNO#scrollTo=99518f6c) показывает модели сдачи, задания и декларации. [Раздел 18](https://colab.research.google.com/drive/1974Zo1AokSNYgkxIWSh5zW-jYVm79dNO#scrollTo=3ac73f23) описывает отчёт и ссылки на исходные строки.

Набор не содержит разметки пар и rubric.json для ЛР 2 или перечня статусов для ЛР 3.
