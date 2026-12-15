"""LLM API call manager - mobile adapted."""
import logging
import time
from typing import Callable, Optional
import requests

from backend.core.constants import API_MAX_RETRIES, API_RETRY_DELAYS, API_TIMEOUT_DEFAULT

logger = logging.getLogger(__name__)


class APICallManager:
    def __init__(self, api_key: str, base_url: str, timeout: int = API_TIMEOUT_DEFAULT):
        self.api_key = api_key
        self.base_url = base_url
        self.timeout = timeout

    def call_llm(
        self,
        model: str,
        messages: list,
        temperature: float = 0.0,
        max_tokens: int = 2048,
        stop_event=None,
        on_retry: Optional[Callable[[int, str], None]] = None,
    ) -> str:
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        last_error = None
        for attempt in range(API_MAX_RETRIES):
            if stop_event and stop_event.is_set():
                return ""
            try:
                response = requests.post(
                    self.base_url,
                    headers=headers,
                    json=payload,
                    timeout=self.timeout,
                )
                response.raise_for_status()
                result = response.json()["choices"][0]["message"]["content"]
                return result
            except requests.exceptions.Timeout:
                last_error = f"请求超时({self.timeout}s)"
            except requests.exceptions.ConnectionError as e:
                last_error = f"连接失败: {str(e)}"
            except requests.exceptions.HTTPError as e:
                status_code = e.response.status_code if hasattr(e, 'response') else None
                if status_code == 429:
                    last_error = "API配额限制，请稍后重试"
                else:
                    last_error = f"HTTP {status_code}: {str(e)}"
            except Exception as e:
                last_error = str(e)

            if attempt == API_MAX_RETRIES - 1:
                break

            delay = API_RETRY_DELAYS[min(attempt, len(API_RETRY_DELAYS) - 1)]
            if on_retry:
                on_retry(attempt + 1, f"将重试，延迟 {delay}s...")
            for _ in range(delay):
                if stop_event and stop_event.is_set():
                    return ""
                time.sleep(1)

        raise RuntimeError(f"大模型 API 请求失败（共{API_MAX_RETRIES}次尝试）: {last_error}")