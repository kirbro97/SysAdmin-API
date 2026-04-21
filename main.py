import os
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Optional, List

from fastapi import FastAPI, Query, HTTPException
from pydantic import BaseModel

# Импортируем новый роутер
from routes.system_monitor import router as system_router

# ============================================
# НАСТРОЙКИ
# ============================================
app = FastAPI(
    title="SysAdmin Log API",
    description="API для сбора и просмотра логов системы",
    version="1.0.0"
)

# Создаём папку для хранения логов
LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True)

# ПОДКЛЮЧАЕМ НОВЫЙ РОУТЕР ДЛЯ СИСТЕМНЫХ ЛОГОВ
app.include_router(system_router)

# ============================================
# МОДЕЛИ ДАННЫХ
# ============================================
class LogEntry(BaseModel):
    """Модель для отправки лога"""
    service: str
    level: str  # INFO, WARNING, ERROR
    message: str
    timestamp: Optional[datetime] = None

# ============================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ============================================
def get_log_file(service: str, date: Optional[str] = None) -> Path:
    """Определяет путь к файлу лога"""
    if not date:
        date = datetime.now().strftime("%Y-%m-%d")
    
    # Очищаем имя сервиса от спецсимволов
    safe_name = "".join(c for c in service if c.isalnum() or c in "._-")
    filename = f"{safe_name}_{date}.log"
    return LOG_DIR / filename

def write_log(service: str, level: str, message: str, timestamp: datetime):
    """Записывает лог в файл"""
    log_file = get_log_file(service)
    
    # Форматируем строку лога
    log_line = f"[{timestamp.isoformat()}] [{level}] {message}\n"
    
    # Записываем в файл
    with open(log_file, "a", encoding="utf-8") as f:
        f.write(log_line)
    
    return log_file

# ============================================
# API ЭНДПОИНТЫ
# ============================================

@app.get("/")
def root():
    """Проверка работоспособности API"""
    return {
        "api": "SysAdmin Log API",
        "status": "running",
        "version": "1.0.0",
        "endpoints": {
            "application_logs": [
                "GET  /                          - информация об API",
                "GET  /logs/{service}            - просмотр логов сервиса",
                "GET  /logs/{service}/tail       - последние N строк лога",
                "POST /logs/{service}            - добавить запись в лог",
                "GET  /services                  - список сервисов с логами",
            ],
            "system_monitoring": [
                "GET  /system/info               - характеристики ПК",
                "GET  /system/logs/windows       - системные логи Windows",
                "GET  /system/metrics            - живые метрики системы",
                "GET  /system/processes          - топ процессов",
                "POST /system/collect-all        - собрать всё в архив"
            ]
        }
    }

# ... остальные ваши эндпоинты (services, add_log, get_logs, tail_logs, search_logs) ...
# Они остаются без изменений
@app.get("/services")
def list_services():
    """Возвращает список сервисов, для которых есть логи"""
    log_files = list(LOG_DIR.glob("*.log"))
    services = {}
    
    for log_file in log_files:
        # Извлекаем имя сервиса из имени файла
        name_parts = log_file.stem.split("_")
        if name_parts:
            service = name_parts[0]
            if service not in services:
                services[service] = {
                    "log_files": [],
                    "total_lines": 0
                }
            
            # Подсчитываем строки в файле
            with open(log_file, "r", encoding="utf-8") as f:
                line_count = sum(1 for _ in f)
            
            services[service]["log_files"].append({
                "date": name_parts[1] if len(name_parts) > 1 else "today",
                "size": log_file.stat().st_size,
                "lines": line_count
            })
            services[service]["total_lines"] += line_count
    
    return {"services": services}

@app.post("/logs/{service}")
def add_log(service: str, entry: LogEntry):
    """
    Добавляет запись в лог сервиса
    
    Пример запроса:
    POST /logs/nginx
    {
        "service": "nginx",
        "level": "ERROR",
        "message": "Connection timeout"
    }
    """
    timestamp = entry.timestamp or datetime.now()
    log_file = write_log(service, entry.level, entry.message, timestamp)
    
    return {
        "status": "success",
        "service": service,
        "file": str(log_file),
        "message": "Log entry added"
    }

@app.get("/logs/{service}")
def get_logs(
    service: str,
    date: Optional[str] = Query(None, description="Дата в формате YYYY-MM-DD"),
    level: Optional[str] = Query(None, description="Фильтр по уровню (INFO, WARNING, ERROR)"),
    limit: int = Query(100, ge=1, le=10000, description="Максимум строк")
):
    """
    Просмотр логов сервиса
    
    Пример:
    GET /logs/nginx?date=2026-04-21&level=ERROR&limit=50
    """
    log_file = get_log_file(service, date)
    
    if not log_file.exists():
        raise HTTPException(status_code=404, detail=f"Лог не найден: {log_file}")
    
    # Читаем лог
    with open(log_file, "r", encoding="utf-8") as f:
        lines = f.readlines()
    
    # Фильтруем по уровню, если нужно
    if level:
        level_upper = level.upper()
        lines = [l for l in lines if f"[{level_upper}]" in l]
    
    # Ограничиваем количество
    lines = lines[-limit:]
    
    # Парсим строки в структурированный вид
    parsed_logs = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        
        # Пример строки: [2026-04-21T10:30:00] [ERROR] message
        parts = line.split("] [")
        if len(parts) >= 2:
            timestamp = parts[0].strip("[")
            level_part = parts[1].split("]")[0]
            message = "] [".join(parts[2:]) if len(parts) > 2 else parts[1].split("]", 1)[1].strip()
            
            parsed_logs.append({
                "timestamp": timestamp,
                "level": level_part,
                "message": message
            })
        else:
            parsed_logs.append({"raw": line})
    
    return {
        "service": service,
        "date": date or datetime.now().strftime("%Y-%m-%d"),
        "file": str(log_file),
        "total_lines": len(parsed_logs),
        "logs": parsed_logs
    }

@app.get("/logs/{service}/tail")
def tail_logs(
    service: str,
    lines: int = Query(50, ge=1, le=500, description="Количество последних строк"),
    date: Optional[str] = None
):
    """
    Возвращает последние N строк лога (аналог команды tail)
    
    Пример:
    GET /logs/nginx/tail?lines=20
    """
    log_file = get_log_file(service, date)
    
    if not log_file.exists():
        raise HTTPException(status_code=404, detail=f"Лог не найден: {log_file}")
    
    # Читаем последние строки
    with open(log_file, "r", encoding="utf-8") as f:
        all_lines = f.readlines()
        last_lines = all_lines[-lines:] if len(all_lines) >= lines else all_lines
    
    return {
        "service": service,
        "file": str(log_file),
        "lines_requested": lines,
        "lines_returned": len(last_lines),
        "logs": [l.strip() for l in last_lines]
    }

@app.get("/logs/{service}/search")
def search_logs(
    service: str,
    query: str = Query(..., min_length=1, description="Поисковый запрос"),
    date: Optional[str] = None,
    case_sensitive: bool = Query(False, description="Учитывать регистр")
):
    """
    Поиск в логах сервиса
    
    Пример:
    GET /logs/nginx/search?query=timeout
    """
    log_file = get_log_file(service, date)
    
    if not log_file.exists():
        raise HTTPException(status_code=404, detail=f"Лог не найден: {log_file}")
    
    with open(log_file, "r", encoding="utf-8") as f:
        lines = f.readlines()
    
    # Поиск
    if not case_sensitive:
        query_lower = query.lower()
        results = [l.strip() for l in lines if query_lower in l.lower()]
    else:
        results = [l.strip() for l in lines if query in l]
    
    return {
        "service": service,
        "query": query,
        "case_sensitive": case_sensitive,
        "matches": len(results),
        "results": results[:100]
    }