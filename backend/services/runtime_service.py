"""Runtime service - mobile adapted (threading, no Qt)."""
import os
import threading
import time
import yaml
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from backend.config_io import save_yaml
from backend.core.data_io import get_task_hash, universal_read_data
from backend.core.extractor import UniversalExtractor
from backend.core.task_repository import get_task_config, update_task_metadata


@dataclass
class RuntimeSnapshot:
    running: bool
    starting: bool
    task_hash: Optional[str]
    shared_state: dict
    latest_log: str
    status_text: str
    final_message: str
    stopping: bool


@dataclass
class RuntimeStore:
    task_hash: Optional[str] = None
    thread: Optional[threading.Thread] = None
    starting: bool = False
    stop_event: Optional[threading.Event] = None
    shared_state: dict = field(default_factory=lambda: {"processed": 0, "total": 0, "success": 0, "failed": 0})
    latest_log: str = ""
    status_text: str = "等待启动..."
    final_message: str = ""


class RuntimeService:
    def __init__(self):
        self._lock = threading.Lock()
        self._store = RuntimeStore()
        self._df_cache = {}

    def _console_log(self, stage, message):
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(f"[{ts}] [{stage}] {message}", flush=True)

    def get_or_read_data(self, file_path):
        if not file_path or not os.path.exists(file_path):
            return None
        try:
            mtime = os.path.getmtime(file_path)
            if file_path in self._df_cache:
                cached_mtime, cached_df = self._df_cache[file_path]
                if cached_mtime == mtime:
                    return cached_df.copy()
            df = universal_read_data(file_path)
            self._df_cache[file_path] = (mtime, df)
            return df
        except Exception:
            return None

    def _is_running_unlocked(self):
        thread = self._store.thread
        return thread is not None and thread.is_alive()

    def is_running(self):
        with self._lock:
            return self._is_running_unlocked()

    def active_task_hash(self):
        with self._lock:
            return self._store.task_hash

    def snapshot(self):
        with self._lock:
            return RuntimeSnapshot(
                running=self._is_running_unlocked(),
                starting=bool(self._store.starting),
                task_hash=self._store.task_hash,
                shared_state=dict(self._store.shared_state),
                latest_log=self._store.latest_log,
                status_text=self._store.status_text,
                final_message=self._store.final_message,
                stopping=self._store.stop_event is not None and self._store.stop_event.is_set(),
            )

    def start_processing(self, yaml_content, input_file_path):
        self._console_log("START", f"收到启动请求，file_path={input_file_path}")
        save_yaml(yaml_content)

        configured_task_name = None
        try:
            cfg = yaml.safe_load(yaml_content) or {}
            if isinstance(cfg, dict):
                task_cfg = cfg.get("task", {})
                if isinstance(task_cfg, dict):
                    name = str(task_cfg.get("task_name", "") or "").strip()
                    if name:
                        configured_task_name = name
        except Exception:
            configured_task_name = None

        if not input_file_path or not os.path.exists(input_file_path):
            with self._lock:
                self._store.starting = False
                self._store.task_hash = None
                self._store.status_text = "请先选择有效的数据文件！"
                self._store.final_message = "请先选择有效的数据文件！"
            yield {"type": "invalid-input", "status": "请先选择有效的数据文件！",
                   "log": "请选择有效文件后重试。",
                   "shared": {"processed": 0, "total": 0, "success": 0, "failed": 0}}
            return

        task_hash = get_task_hash(yaml_content, input_file_path)
        self._console_log("START", f"计算任务哈希完成，task_hash={task_hash[:8]}")

        with self._lock:
            if self._is_running_unlocked() or self._store.starting:
                active_hash = self._store.task_hash
                same_task = active_hash == task_hash
                if self._store.starting and not self._is_running_unlocked():
                    status = "任务正在初始化，请稍候再试。"
                else:
                    status = "同一任务已在运行中，请勿重复启动。" if same_task else f"已有任务在运行中（{str(active_hash)[:8]}），请先停止。"
                yield {"type": "already-running", "status": f"⚠️ {status}",
                       "log": self._store.latest_log, "shared": dict(self._store.shared_state)}
                return

            self._store.starting = True
            self._store.task_hash = task_hash
            self._store.status_text = "⏳ 任务初始化中..."
            self._store.final_message = ""
            self._store.latest_log = ""

        local_stop_event = threading.Event()
        latest_log = [""]
        log_buffer = []
        log_buffer_time = [time.time()]
        shared_state = {"processed": 0, "total": 0, "success": 0, "failed": 0}

        def log_callback(msg):
            log_buffer.append(msg)
            now = time.time()
            if now - log_buffer_time[0] > 0.5 and log_buffer:
                combined = "\n".join(log_buffer[-10:])
                latest_log[0] = combined
                with self._lock:
                    self._store.latest_log = combined
                log_buffer.clear()
                log_buffer_time[0] = now

        try:
            extractor = UniversalExtractor(yaml_content, input_file_path)
            try:
                input_df = self.get_or_read_data(input_file_path)
                input_rows = len(input_df) if input_df is not None else 0
            except Exception:
                input_rows = 0
            update_task_metadata(task_hash, task_name=configured_task_name, status="running", input_rows=input_rows)

            with self._lock:
                self._store.task_hash = task_hash
                self._store.stop_event = local_stop_event
                self._store.shared_state = shared_state
                self._store.latest_log = ""
                self._store.status_text = "🚀 引擎准备就绪..."
                self._store.final_message = ""
                self._store.starting = False

            yield {"type": "initialized", "status": "🚀 引擎准备就绪...",
                   "log": "连接到数据库...",
                   "shared": {"processed": 0, "total": max(1, input_rows), "success": 0, "failed": 0}}

            final_result = [""]

            def run_thread():
                final_result[0] = extractor.run(stop_event=local_stop_event, shared_state=shared_state, log_callback=log_callback)

            thread = threading.Thread(target=run_thread, daemon=True)
            with self._lock:
                self._store.thread = thread
            thread.start()

            last_progress = (-1, -1, -1, -1)
            last_log = ""
            while thread.is_alive():
                progress_now = (shared_state["processed"], shared_state["total"],
                                shared_state["success"], shared_state["failed"])
                log_changed = latest_log[0] != last_log
                progress_changed = progress_now != last_progress
                if log_changed or progress_changed:
                    status_str = (f"⏳ 提取中... [进度: {shared_state['processed']} / {shared_state['total']}] | "
                                  f"成功: {shared_state['success']} | 失败: {shared_state['failed']}")
                    with self._lock:
                        self._store.status_text = status_str
                    yield {"type": "progress", "status": status_str, "log": latest_log[0],
                           "shared": dict(shared_state)}
                    if progress_changed:
                        last_progress = progress_now
                    if log_changed:
                        last_log = latest_log[0]
                time.sleep(0.05)

            thread.join()
            output_rows = shared_state["success"]
            final_status = "completed" if not local_stop_event.is_set() else "stopped"
            update_task_metadata(task_hash, status=final_status, output_rows=output_rows)

            final_log = (latest_log[0] + "\n\n🏁 运行已结束，可进行导出。") if latest_log[0] else "🏁 运行已结束，可进行导出。"
            with self._lock:
                self._store.thread = None
                self._store.stop_event = None
                self._store.status_text = final_result[0]
                self._store.final_message = final_result[0]
                self._store.latest_log = final_log
                self._store.starting = False
                self._store.task_hash = None

            yield {"type": "finished", "status": final_result[0], "log": final_log,
                   "shared": dict(shared_state), "final_status": final_status}

        except Exception as e:
            try:
                update_task_metadata(task_hash, status="error", output_rows=shared_state.get("success", 0))
            except Exception:
                pass
            with self._lock:
                self._store.thread = None
                self._store.stop_event = None
                self._store.status_text = f"❌ 运行报错: {str(e)}"
                self._store.final_message = f"❌ 运行报错: {str(e)}"
                self._store.starting = False
                self._store.task_hash = None
            yield {"type": "error", "status": f"❌ 运行报错: {str(e)}",
                   "log": self._store.latest_log, "shared": dict(shared_state)}

    def trigger_stop(self):
        with self._lock:
            if not self._is_running_unlocked() or self._store.stop_event is None:
                return {"ok": False, "status": "当前无运行任务。",
                        "log": self._store.latest_log,
                        "shared": {"processed": 0, "total": 0, "success": 0, "failed": 0},
                        "stopping": False}
            self._store.stop_event.set()
            self._store.status_text = "🛑 正在安全中断..."
            shared = dict(self._store.shared_state)
            task_hash = self._store.task_hash
        if task_hash:
            update_task_metadata(task_hash, status="stopping")
        return {"ok": True, "status": "🛑 正在安全中断...",
                "log": "已发送停止信号，等待当前批次安全退出...",
                "shared": shared, "stopping": True}