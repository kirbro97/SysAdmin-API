#!/bin/bash
# Запуск API на порту 8000 с автоматической перезагрузкой при изменении кода

cd "$(dirname "$0")"
uvicorn main:app --host s0.0.0.0 --port 8000 --reload