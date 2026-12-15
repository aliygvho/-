"""Constants for mobile app."""
import os

from backend.app_paths import ensure_app_dirs

_PATHS = ensure_app_dirs()
BASE_DIR = str(_PATHS["data_root"])
DB_DIR = str(_PATHS["db_dir"])
EXPORT_DIR = str(_PATHS["export_dir"])
LOG_DIR = str(_PATHS["log_dir"])

for directory in [DB_DIR, EXPORT_DIR, LOG_DIR]:
    os.makedirs(directory, exist_ok=True)

SUPPORTED_FILE_FORMATS = {".csv": "CSV", ".xlsx": "Excel", ".xls": "Excel", ".jsonl": "JSONL"}
SUPPORTED_EXPORT_FORMATS = ["CSV", "JSONL"]

API_MAX_RETRIES = 3
API_RETRY_DELAYS = [2, 4, 8]
API_TIMEOUT_DEFAULT = 60

DEFAULT_MAX_WORKERS = 5
MIN_MAX_WORKERS = 1
MAX_MAX_WORKERS = 20
BATCH_INSERT_SIZE = 50

MAX_TASK_HISTORY = 50

ERROR_MESSAGES = {
    "NO_FILE": "请先选择有效的数据文件！",
    "FILE_NOT_FOUND": "输入文件不存在或无法访问",
    "CONFIG_ERROR": "配置语法错误",
    "API_KEY_MISSING": "未配置 API Key",
    "API_ERROR": "大模型 API 请求失败",
    "MISSING_COLUMNS": "数据缺少必填列",
}

TASK_STATUS = {
    "IDLE": "idle",
    "RUNNING": "running",
    "STOPPING": "stopping",
    "COMPLETED": "completed",
    "STOPPED": "stopped",
    "ERROR": "error",
    "INTERRUPTED": "interrupted",
}

RESULT_STATUS = {
    "SUCCESS": "success",
    "FAILED": "failed",
    "PENDING": "pending",
}