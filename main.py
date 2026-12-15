"""
SilkLoom Mobile - 批量文本 LLM 处理工具 (Android)
基于 Flet 框架，复用桌面版后端核心逻辑。
"""
import os
import sys
import json
import threading
import time
from pathlib import Path

import flet as ft
from flet import (
    AppBar, BottomNavigationBar, BottomNavigationBarItem, Card,
    ElevatedButton, Icon, Icons, ListView, Text, TextButton, TextField,
    TextStyle, Theme, Colors, padding, Row, Column, Divider,
    AlertDialog, FilledButton, SnackBar, LinearProgressIndicator,
    ScrollMode, MainAxisAlignment, FontWeight, TextAlign,
    Dropdown, DropdownOption, RoundedRectangleBorder, ButtonStyle,
    TextFieldStyle, DropdownStyle, ResponsiveRow,
)

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.core.app_info import APP_NAME, APP_VERSION
from backend.config_io import load_default_yaml, save_yaml
from backend.core.model_repository import (
    init_model_db, list_models, get_model_by_name,
    get_default_model, upsert_model, delete_model,
)
from backend.core.template_tools import analyze_template_requirements
from backend.services.analysis_service import FileAnalysisService
from backend.services.runtime_service import RuntimeService
from backend.core.data_io import universal_read_data, get_task_hash
from backend.core.constants import DB_DIR, EXPORT_DIR

init_model_db()


class AppState:
    def __init__(self):
        self.file_path = ""
        self.yaml_content = ""
        self.current_model = None
        self.analysis_result = ""
        self.runtime = RuntimeService()
        self.file_analyzer = FileAnalysisService()
        self.page = None


state = AppState()


def get_theme():
    return ft.Theme(
        color_scheme_seed=Colors.TEAL,
        use_material3=True,
        font_family="Roboto",
    )


def build_home_page():
    return ft.Column([
        Text(f"{APP_NAME}", size=28, weight=FontWeight.BOLD),
        Text(f"v{APP_VERSION} - 批量文本 LLM 处理", size=14, color=ft.colors.ON_SURFACE_VARIANT),
        Divider(height=1),
        Text("1. 选择数据文件", size=18, weight=FontWeight.W500),
        Text("支持格式: CSV, Excel, JSONL", size=12, color=ft.colors.ON_SURFACE_VARIANT),
        ElevatedButton("选择数据文件", icon=Icons.UPLOAD_FILE, on_click=lambda e: on_pick_file(e)),
                       style=ft.ButtonStyle(padding=padding.all(16), shape=ft.RoundedRectangleBorder(radius=12))),
        Text(state.file_path or "未选择文件", size=12, selectable=True, text_align=TextAlign.START),
        Divider(height=1),
        Text("2. 选择模型", size=18, weight=FontWeight.W500),
        build_model_dropdown(),
        Divider(height=1),
        Text("3. 提示词模板", size=18, weight=FontWeight.W500),
        TextField(label="提示词模板", multiline=True, min_lines=8, max_lines=20, value=state.yaml_content,
                  on_change=lambda e: setattr(state, 'yaml_content', e.control.value)),
        Divider(height=1),
        Text("4. 输出字段 (JSON)", size=18, weight=FontWeight.W500),
        TextField(label="输出字段 (JSON)", multiline=True, min_lines=3, max_lines=10, value=get_schema_from_yaml(),
                  on_change=lambda e: update_schema_in_yaml(e.control.value)),
        Divider(height=1),
        ElevatedButton("分析数据列", icon=Icons.ANALYZE, on_click=lambda e: on_analyze(e),
                       style=ft.ButtonStyle(padding=padding.all(12), shape=ft.RoundedRectangleBorder(radius=12))),
        Text(state.analysis_result or "", size=12, selectable=True, text_align=TextAlign.START),
        Divider(height=1),
        ElevatedButton("开始运行", icon=Icons.PLAY_ARROW, on_click=lambda e: on_run(e),
                       style=ft.ButtonStyle(padding=padding.all(16), shape=ft.RoundedRectangleBorder(radius=12),
                                            bgcolor=ft.colors.TEAL, color=ft.colors.ON_PRIMARY),
                       disabled=not state.file_path),
        Divider(height=1),
        Text("运行日志", size=16, weight=FontWeight.W500),
        TextField(label="", multiline=True, min_lines=5, max_lines=15, read_only=True, value="等待运行..."),
    ], scroll=ScrollMode.AUTO, expand=True)


def build_model_dropdown():
    models = list_models()
    options = [ft.DropdownOption(key=m["name"], text=m["name"]) for m in models]
    return Dropdown(label="模型",
                    value=state.current_model["name"] if state.current_model else (options[0].key if options else None),
                    options=options, on_change=lambda e: on_model_change(e))


def build_models_page():
    models = list_models()
    model_cards = []
    for m in models:
        is_default = m.get("is_default", 0) == 1
        card = Card(content=ft.Column([
            Text(m["name"], size=16, weight=FontWeight.W500),
            Text(f"模型: {m['model']}", size=12, color=ft.colors.ON_SURFACE_VARIANT),
            Text(f"地址: {m['base_url'][:50]}", size=11, color=ft.colors.ON_SURFACE_VARIANT, selectable=True),
            Text(f"API Key: {m['api_key'][:8]}***" if m['api_key'] and len(m['api_key']) > 8 else "未设置", size=11),
            ResponsiveRow([
                TextButton("编辑", on_click=lambda e, model=m: show_edit_model_dialog(e, model)),
                TextButton("设为默认", on_click=lambda e, model=m: set_default_model(e, model), visible=not is_default),
                TextButton("删除", on_click=lambda e, model=m: delete_model_action(e, model), style=ft.ButtonStyle(color=ft.colors.ERROR)),
            ]),
        ], tight=True), elevation=2 if is_default else 1)
        model_cards.append(card)
    return ft.Column([
        Text("模型管理", size=24, weight=FontWeight.BOLD),
        ElevatedButton("+ 添加模型", icon=Icons.ADD, on_click=lambda e: show_edit_model_dialog(e, None)),
        ListView(controls=model_cards, expand=True, spacing=8) if model_cards else Text("暂无模型"),
    ], scroll=ScrollMode.AUTO, expand=True)


def build_results_page():
    from backend.core.task_repository import list_all_tasks
    tasks = list_all_tasks()
    task_cards = []
    for t in tasks[:20]:
        card = Card(content=ft.Column([
            Text(t["task_name"], size=16, weight=FontWeight.W500),
            Text(f"状态: {t['status']}", size=12),
            Text(f"成功: {t['success']} | 失败: {t['failed']}", size=12),
            ResponsiveRow([
                TextButton("导出CSV", on_click=lambda e, task=t: export_results(e, task, "CSV")),
                TextButton("导出JSONL", on_click=lambda e, task=t: export_results(e, task, "JSONL")),
            ]),
        ], tight=True), elevation=1)
        task_cards.append(card)
    return ft.Column([
        Text("任务历史", size=24, weight=FontWeight.BOLD),
        ListView(controls=task_cards, expand=True, spacing=8) if task_cards else Text("暂无任务记录"),
    ], scroll=ScrollMode.AUTO, expand=True)


def on_pick_file(e):
    def _pick():
        try:
            result = state.page.get_file_path(allowed_extensions=['csv', 'xlsx', 'xls', 'jsonl'])
            if result and isinstance(result, list) and len(result) > 0:
                path = result[0] if isinstance(result[0], str) else result[0].get('path', '')
                if path:
                    state.file_path = path
                    state.page.update()
        except Exception as ex:
            state.page.add(SnackBar(f"选择文件失败: {ex}"))
    threading.Thread(target=_pick, daemon=True).start()


def on_model_change(e):
    name = e.control.value
    if name:
        state.current_model = get_model_by_name(name)
        state.page.update()


def on_analyze(e):
    if not state.file_path or not state.yaml_content:
        state.page.add(SnackBar("请先选择数据文件和提示词模板"))
        return
    def _analyze():
        try:
            result = state.file_analyzer.analyze(state.yaml_content, state.file_path)
            state.analysis_result = result.get("message", "")
            state.page.update()
        except Exception as ex:
            state.analysis_result = f"分析失败: {ex}"
            state.page.update()
    threading.Thread(target=_analyze, daemon=True).start()


def on_run(e):
    if not state.file_path or not state.yaml_content:
        state.page.add(SnackBar("请先选择数据文件和提示词模板"))
        return
    if state.runtime.is_running():
        state.page.add(SnackBar("已有任务在运行中"))
        return
    def _run():
        try:
            for event in state.runtime.start_processing(state.yaml_content, state.file_path):
                state.page.run_task(lambda evt=event: _handle_runtime_event(evt))
        except Exception as ex:
            state.page.run_task(lambda: state.page.add(SnackBar(f"运行失败: {ex}")))
    threading.Thread(target=_run, daemon=True).start()


def _handle_runtime_event(event):
    event_type = event.get("type", "")
    if event_type == "initialized":
        state.page.add(SnackBar(event.get("status", "")))
    elif event_type == "progress":
        shared = event.get("shared", {})
        state.page.add(SnackBar(f"进度: {shared.get('processed', 0)}/{shared.get('total', 0)} | 成功: {shared.get('success', 0)} | 失败: {shared.get('failed', 0)}"))
    elif event_type == "finished":
        state.page.add(SnackBar(event.get("status", "运行完成")))
    elif event_type == "error":
        state.page.add(SnackBar(event.get("status", "运行出错")))


def show_edit_model_dialog(e, model=None):
    is_edit = model is not None
    name_field = TextField(label="模型名称", value=model["name"] if model else "")
    api_key_field = TextField(label="API Key", value="", password=True, can_reveal_password=True)
    base_url_field = TextField(label="API 地址", value=model["base_url"] if model else "https://open.bigmodel.cn/api/paas/v4/chat/completions")
    model_id_field = TextField(label="模型 ID", value=model["model"] if model else "glm-4-flash")

    def _save(e2):
        name = name_field.value.strip()
        api_key = api_key_field.value.strip()
        base_url = base_url_field.value.strip()
        model_id = model_id_field.value.strip()
        if not name or not api_key or not base_url or not model_id:
            state.page.add(SnackBar("请填写所有字段"))
            return
        row_id = model.get("row_id", "") if model else ""
        success = upsert_model(name, api_key, base_url, model_id, row_id=row_id, make_default=not is_edit)
        if success:
            state.page.close_dialog()
            state.page.add(SnackBar("模型已保存"))
            state.page.update()
        else:
            state.page.add(SnackBar("保存失败"))

    state.page.dialog = AlertDialog(
        title=Text("编辑模型" if is_edit else "添加模型"),
        content=ft.Column([name_field, api_key_field, base_url_field, model_id_field], tight=True),
        actions=[TextButton("取消", on_click=lambda e2: state.page.close_dialog()), FilledButton("保存", on_click=_save)],
    )
    state.page.update()


def set_default_model(e, model):
    upsert_model(model["name"], model["api_key"], model["base_url"], model["model"], row_id=model["row_id"], make_default=True)
    state.page.add(SnackBar(f"已设置默认模型: {model['name']}"))
    state.page.update()


def delete_model_action(e, model):
    def _confirm(e2):
        if delete_model(model["row_id"]):
            state.page.add(SnackBar(f"已删除模型: {model['name']}"))
            state.page.update()
    state.page.dialog = AlertDialog(
        title=Text("确认删除"),
        content=Text(f"确定要删除模型 \"{model['name']}\" 吗？"),
        actions=[TextButton("取消", on_click=lambda e2: state.page.close_dialog()), FilledButton("删除", on_click=_confirm)],
    )
    state.page.update()


def export_results(e, task, format_type):
    from backend.core.extractor import export_results_to_file
    yaml_str = task.get("yaml_config", "")
    file_path = task.get("file_path", "")
    export_path = export_results_to_file(yaml_str, file_path, format_type)
    if export_path:
        state.page.add(SnackBar(f"已导出: {export_path}"))
    else:
        state.page.add(SnackBar("导出失败"))
    state.page.update()


def get_schema_from_yaml():
    import yaml
    try:
        config = yaml.safe_load(state.yaml_content) if state.yaml_content else {}
        if config and isinstance(config, dict):
            schema = config.get("task", {}).get("target_schema", {})
            if schema:
                return json.dumps(schema, ensure_ascii=False, indent=2)
    except Exception:
        pass
    return '{}'


def update_schema_in_yaml(new_value):
    import yaml
    try:
        config = yaml.safe_load(state.yaml_content) if state.yaml_content else {}
        if not isinstance(config, dict):
            config = {}
        schema = json.loads(new_value) if new_value else {}
        config.setdefault("task", {})["target_schema"] = schema
        state.yaml_content = yaml.dump(config, allow_unicode=True, default_flow_style=False)
    except Exception:
        pass


def main(page):
    state.page = page
    page.title = f"{APP_NAME} v{APP_VERSION}"
    page.theme = get_theme()
    page.padding = padding.all(16)
    page.scroll = ScrollMode.AUTO
    state.yaml_content = load_default_yaml()
    state.current_model = get_default_model()

    current_index = [0]

    def on_nav_change(e):
        current_index[0] = e.control.selected_index
        update_page()

    nav = BottomNavigationBar(current_index=0, on_change=on_nav_change, destinations=[
        BottomNavigationBarItem(icon=Icons.HOME, label="主页", selected_icon=Icons.HOME),
        BottomNavigationBarItem(icon=Icons.SETTINGS, label="模型", selected_icon=Icons.SETTINGS),
        BottomNavigationBarItem(icon=Icons.HISTORY, label="历史", selected_icon=Icons.HISTORY),
    ])

    def update_page():
        idx = current_index[0]
        if idx == 0:
            page.content = build_home_page()
        elif idx == 1:
            page.content = build_models_page()
        elif idx == 2:
            page.content = build_results_page()
        page.update()

    update_page()
    page.overlay.append(nav)
    page.update()


if __name__ == "__main__":
    ft.app(target=main)