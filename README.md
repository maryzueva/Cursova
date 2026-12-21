# TactiMap — адаптивна карта оперативної обстановки

Навчальний вебзастосунок для відображення змодельованої обстановки на карті узбережжя Одеси. Серверний симулятор формує рухомі об’єкти й передає оновлення інтерфейсу через WebSocket. Дані не надходять від реальних засобів спостереження.

## Склад проєкту

- `web/` — інтерфейс карти, аналітика та Vite-конфігурація.
- `server/` — FastAPI-сервер і симулятор обстановки.
- `shared/schema/sea.schema.json` — схема повідомлень.
- `start-dev.ps1` — запуск сервера та фронтенду у Windows PowerShell.

## Вимоги

Python 3.11 або новіший, Node.js 20 або новіший.

## Встановлення і запуск

У PowerShell з кореня репозиторію:

```powershell
py -m venv server/.venv
.\server\.venv\Scripts\python.exe -m pip install -r server/requirements.txt
npm.cmd --prefix web ci
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\start-dev.ps1
```

Відкрий адресу, яку покаже Vite, зазвичай <http://localhost:5173/>.

Для ручного запуску серверної частини:

```powershell
.\server\.venv\Scripts\python.exe -m uvicorn server.main:app --reload
```

## Перевірки

Модульні тести симулятора:

```powershell
.\server\.venv\Scripts\python.exe -m unittest server.sea.test_sea -v
```

Інтеграційна перевірка WebSocket потребує запущеного сервера:

```powershell
$env:TACTIMAP_TEST_WS = 'ws://127.0.0.1:8000/ws/sea'
.\server\.venv\Scripts\python.exe -m unittest server.test_websocket -v
Remove-Item Env:TACTIMAP_TEST_WS
```

Параметр `?seed=7` фіксує початковий сценарій, а `?load=1000` додає фонові цілі для перевірки відображення під навантаженням.
