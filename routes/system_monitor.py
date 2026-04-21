# routes/system_monitor.py
from fastapi import APIRouter, HTTPException, Query
from datetime import datetime
import platform
import psutil
import json
import os
from typing import Optional

router = APIRouter(prefix="/system", tags=["system"])

# ============================================
# ХАРАКТЕРИСТИКИ ПК
# ============================================
@router.get("/info")
async def get_system_info():
    """Получить полную информацию о ПК"""
    try:
        info = {
            "timestamp": datetime.now().isoformat(),
            "os": {
                "system": platform.system(),
                "release": platform.release(),
                "version": platform.version(),
                "machine": platform.machine(),
                "processor": platform.processor(),
                "hostname": platform.node()
            },
            "cpu": {
                "physical_cores": psutil.cpu_count(logical=False),
                "total_cores": psutil.cpu_count(logical=True),
                "max_frequency": psutil.cpu_freq().max if psutil.cpu_freq() else None,
                "current_frequency": psutil.cpu_freq().current if psutil.cpu_freq() else None,
                "usage_percent": psutil.cpu_percent(interval=1),
                "usage_per_core": psutil.cpu_percent(interval=1, percpu=True)
            },
            "memory": {
                "total": psutil.virtual_memory().total,
                "available": psutil.virtual_memory().available,
                "used": psutil.virtual_memory().used,
                "percent": psutil.virtual_memory().percent
            },
            "disk": [],
            "network": {},
            "boot_time": datetime.fromtimestamp(psutil.boot_time()).isoformat()
        }
        
        # Информация о дисках
        for partition in psutil.disk_partitions():
            try:
                usage = psutil.disk_usage(partition.mountpoint)
                info["disk"].append({
                    "device": partition.device,
                    "mountpoint": partition.mountpoint,
                    "file_system": partition.fstype,
                    "total_gb": round(usage.total / (1024**3), 2),
                    "used_gb": round(usage.used / (1024**3), 2),
                    "free_gb": round(usage.free / (1024**3), 2),
                    "percent": usage.percent
                })
            except:
                continue
        
        # Сетевая информация
        net_io = psutil.net_io_counters()
        info["network"] = {
            "bytes_sent_mb": round(net_io.bytes_sent / (1024**2), 2),
            "bytes_recv_mb": round(net_io.bytes_recv / (1024**2), 2),
            "packets_sent": net_io.packets_sent,
            "packets_recv": net_io.packets_recv
        }
        
        # GPU для Windows
        if platform.system() == "Windows":
            try:
                import wmi
                w = wmi.WMI()
                for gpu in w.Win32_VideoController():
                    info["gpu"] = {
                        "name": gpu.Name,
                        "memory_mb": round(gpu.AdapterRAM / (1024**2), 2) if gpu.AdapterRAM else None,
                        "driver_version": gpu.DriverVersion
                    }
                    break
            except:
                info["gpu"] = None
        
        return info
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================
# СИСТЕМНЫЕ ЛОГИ WINDOWS
# ============================================
@router.get("/logs/windows")
async def get_windows_logs(
    log_type: str = Query("Application", description="Application, System, Security"),
    limit: int = Query(100, ge=1, le=1000),
    event_type: Optional[str] = Query(None, description="Error, Warning, Information"),
    hours_back: int = Query(24, ge=1, le=168)
):
    """Получить логи Windows Event Log"""
    if platform.system() != "Windows":
        raise HTTPException(status_code=400, detail="Доступно только на Windows")
    
    try:
        import win32evtlog
        import win32evtlogutil
        from datetime import timedelta
        
        hand = win32evtlog.OpenEventLog(None, log_type)
        flags = win32evtlog.EVENTLOG_BACKWARDS_READ | win32evtlog.EVENTLOG_SEQUENTIAL_READ
        events = win32evtlog.ReadEventLog(hand, flags, 0)
        
        cutoff_time = datetime.now() - timedelta(hours=hours_back)
        
        event_type_map = {
            1: "Error",
            2: "Warning",
            4: "Information",
            8: "Audit Success",
            16: "Audit Failure"
        }
        
        logs = []
        for event in events:
            event_time = datetime.fromtimestamp(event.TimeGenerated)
            if event_time < cutoff_time:
                continue
            
            if event_type:
                event_type_name = event_type_map.get(event.EventType, "Unknown")
                if event_type_name.lower() != event_type.lower():
                    continue
            
            logs.append({
                "timestamp": event_time.isoformat(),
                "source": event.SourceName,
                "event_id": event.EventID,
                "type": event_type_map.get(event.EventType, "Unknown"),
                "computer": event.ComputerName,
                "message": win32evtlogutil.SafeFormatMessage(event, log_type)[:500]
            })
            
            if len(logs) >= limit:
                break
        
        win32evtlog.CloseEventLog(hand)
        
        return {
            "total": len(logs),
            "log_type": log_type,
            "hours_back": hours_back,
            "logs": logs
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================
# ЖИВЫЕ МЕТРИКИ
# ============================================
@router.get("/metrics")
async def get_live_metrics():
    """Получить текущие метрики системы"""
    return {
        "timestamp": datetime.now().isoformat(),
        "cpu_percent": psutil.cpu_percent(interval=1),
        "memory_percent": psutil.virtual_memory().percent,
        "memory_used_mb": round(psutil.virtual_memory().used / (1024**2), 2),
        "disk_usage": [],
        "network_speed": {
            "bytes_sent_per_sec": 0,
            "bytes_recv_per_sec": 0
        },
        "processes_count": len(psutil.pids())
    }


# ============================================
# ТОП ПРОЦЕССОВ
# ============================================
@router.get("/processes")
async def get_top_processes(
    limit: int = Query(20, ge=1, le=100),
    sort_by: str = Query("cpu", regex="^(cpu|memory)$")
):
    """Получить топ процессов по CPU или памяти"""
    processes = []
    
    for proc in psutil.process_iter(['pid', 'name', 'cpu_percent', 'memory_percent', 'status']):
        try:
            proc_info = proc.info
            proc_info['cpu_percent'] = proc_info['cpu_percent'] or 0
            proc_info['memory_percent'] = proc_info['memory_percent'] or 0
            processes.append(proc_info)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    
    if sort_by == "cpu":
        processes.sort(key=lambda x: x['cpu_percent'], reverse=True)
    else:
        processes.sort(key=lambda x: x['memory_percent'], reverse=True)
    
    return {
        "timestamp": datetime.now().isoformat(),
        "sort_by": sort_by,
        "limit": limit,
        "processes": processes[:limit]
    }


# ============================================
# СОБРАТЬ ВСЁ В АРХИВ
# ============================================
@router.post("/collect-all")
async def collect_all_system_info():
    """Собрать все системные логи и характеристики в архив"""
    import zipfile
    import json
    from pathlib import Path
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    archive_name = f"system_report_{timestamp}.zip"
    
    # Собираем все данные
    report = {
        "timestamp": datetime.now().isoformat(),
        "system_info": await get_system_info(),
        "metrics": await get_live_metrics(),
        "top_processes": await get_top_processes(limit=30)
    }
    
    # Добавляем логи Windows
    if platform.system() == "Windows":
        windows_logs = {}
        for log_type in ["Application", "System"]:
            try:
                logs = await get_windows_logs(log_type=log_type, limit=200, hours_back=24)
                windows_logs[log_type] = logs
            except:
                windows_logs[log_type] = {"error": "Не удалось получить логи"}
        report["windows_logs"] = windows_logs
    
    # Сохраняем JSON
    json_file = f"temp_report_{timestamp}.json"
    with open(json_file, "w", encoding='utf-8') as f:
        json.dump(report, f, indent=2, ensure_ascii=False, default=str)
    
    # Создаем ZIP
    with zipfile.ZipFile(archive_name, 'w', zipfile.ZIP_DEFLATED) as zipf:
        zipf.write(json_file, arcname="system_report.json")
    
    # Удаляем временный файл
    Path(json_file).unlink()
    
    return {
        "message": "Отчет собран",
        "archive": archive_name,
        "size_bytes": Path(archive_name).stat().st_size
    }