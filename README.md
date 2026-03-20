# ai-form-tool-test

Решение для автоматического прохождения тестовой веб-формы на `https://sixmo.ru/`.

Проект оформлен как вызываемый инструмент (`tool / skill`): входные данные передаются через `input_data.json`, запуск выполняется через `main.py`, результат возвращается в структурированном JSON.

## Что делает инструмент

- автоматически открывает форму
- нажимает стартовую кнопку
- проходит этап 1
- переходит на этап 2
- загружает файл
- заполняет дополнительные поля, если они отображаются
- нажимает финальную кнопку
- дожидается экрана результата
- считывает итоговый `generated_id`
- возвращает результат в JSON

## Структура проекта

```text
ai-form-tool-test/
├─ main.py
├─ submit_form_tool.py
├─ config.py
├─ requirements.txt
├─ README.md
├─ input_data.json
├─ .gitignore
└─ artifacts/
   └─ test_upload.txt
```

## Требования

- Python 3.11
- Playwright
- Chromium для Playwright

## Установка

### Windows PowerShell

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
```

## Запуск

Из корня проекта:

```powershell
python main.py
```

## Входные данные

Инструмент читает входные данные из файла `input_data.json`.

Минимально необходимый пример:

```json
{
  "file_path": "artifacts/test_upload.txt"
}
```

Дополнительно можно передавать массив `text_answers`.

Пример:

```json
{
  "file_path": "artifacts/test_upload.txt",
  "text_answers": [
    "Гриффиндор",
    "Хогвартс",
    "Букля",
    "Лорд Волан-де-Морт"
  ]
}
```

В текущей реализации 4-й элемент `text_answers` может использоваться как резервный ответ для дополнительных текстовых полей на этапе 2.

## Выходной результат

После выполнения инструмент печатает JSON в stdout.

Пример успешного результата:

```json
{
  "status": "ok",
  "completed_at_utc": "2026-03-20 11:41:39 UTC",
  "final_submit_status": "final_result_loaded",
  "final_url": "https://sixmo.ru/#/flow/8919fbe3df5ddd9dbbd37f6b/result",
  "generated_id": "E98F935FC332",
  "body_preview": "...",
  "page_errors": [],
  "debug_log": [
    "Открываем сайт",
    "Нажимаем стартовую кнопку",
    "Ждём реальный этап 1"
  ],
  "debug_artifacts": {
    "screenshot": "artifacts/final_result_1234567890.png",
    "html": "artifacts/final_result_1234567890.html"
  },
  "received_input": {
    "file_path": "artifacts/test_upload.txt"
  }
}
```

Пример результата с ошибкой:

```json
{
  "status": "error",
  "completed_at_utc": "2026-03-20 11:50:00 UTC",
  "error": "Описание ошибки",
  "current_url": "https://sixmo.ru/",
  "body_preview": "...",
  "page_errors": [
    "Описание ошибки"
  ],
  "debug_log": [],
  "debug_artifacts": {
    "screenshot": "artifacts/stage_flow_error_1234567890.png",
    "html": "artifacts/stage_flow_error_1234567890.html"
  },
  "received_input": {
    "file_path": "artifacts/test_upload.txt"
  }
}
```

## Как это оформлено как tool / skill

Точка входа — `main.py`.

`main.py`:
- вызывает функцию `run_submit_form(...)`
- передаёт путь к входному JSON
- получает итоговый результат
- печатает структурированный JSON

Основная логика автоматизации находится в `submit_form_tool.py`.

Таким образом, решение оформлено как отдельный вызываемый инструмент, которому можно передать входные данные и получить формализованный результат.

## Отладка

При успешном завершении и при ошибках в папку `artifacts/` сохраняются диагностические артефакты:
- screenshot
- html страницы

Это помогает быстро проверить проблемный этап или финальный экран результата.

## Примечание

В текущей реализации ответы этапа 1 зафиксированы в логике инструмента:
- школа: `Хогвартс`
- сова: `Букля`
- факультет: `Гриффиндор`

Этого достаточно для прохождения тестовой формы и получения итогового результата.