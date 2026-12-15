"""Mobile-adapted app paths using Flet's documents directory."""
import os
from pathlib import Path

APP_DIR_NAME = "SilkLoom"


def _app_documents_dir() -> Path:
    """Get app documents directory - works on Android, iOS, desktop."""
    try:
        import flet as ft
        base = Path(ft.app_storage_path) if hasattr(ft, 'app_storage_path') else Path.home()
    except Exception:
        base = Path.home()

    return base / APP_DIR_NAME


def ensure_app_dirs() -> dict:
    config_root = _app_documents_dir()
    data_root = _app_documents_dir()

    config_root.mkdir(parents=True, exist_ok=True)
    data_root.mkdir(parents=True, exist_ok=True)

    db_dir = data_root / "db_cache"
    export_dir = db_dir / "exports"
    log_dir = data_root / "logs"

    db_dir.mkdir(parents=True, exist_ok=True)
    export_dir.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)

    return {
        "config_root": config_root,
        "config_file": config_root / "config.yml",
        "data_root": data_root,
        "db_dir": db_dir,
        "export_dir": export_dir,
        "log_dir": log_dir,
    }