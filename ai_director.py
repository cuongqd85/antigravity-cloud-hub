"""Lớp kết nối Gemini bằng SDK mới google-genai kèm tự động xoay vòng API Key."""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Optional, TypeVar

from google import genai
from google.genai import types

T = TypeVar("T")

_MAX_PLAN_CHARS = 12000

_ROTATABLE_KEYWORDS = (
    "429",
    "resource_exhausted",
    "quota",
    "rate limit",
    "ratelimit",
    "too many requests",
    "timeout",
    "timed out",
    "connection",
    "unavailable",
    "overloaded",
    "deadline_exceeded",
    "internal",
    "500",
    "502",
    "503",
    "504",
    "401",
    "403",
    "api_key_invalid",
    "api key not valid",
    "permission_denied",
    "unauthenticated",
)


class AIDirectorError(Exception):
    """Lỗi khi gọi Phòng Giám đốc AI (Gemini) sau khi đã thử xoay vòng toàn bộ key."""


def parse_api_keys(raw_keys: Any) -> list[str]:
    """Tách danh sách Gemini API Key từ chuỗi (xuống dòng, dấu phẩy, chấm phẩy) hoặc list."""
    candidates: list[str] = []
    if raw_keys is None:
        return []
    if isinstance(raw_keys, (list, tuple, set)):
        for item in raw_keys:
            candidates.extend(parse_api_keys(str(item)))
    else:
        parts = re.split(r"[\r\n,;]+", str(raw_keys))
        candidates.extend(p.strip().strip('"').strip("'") for p in parts)

    unique_keys: list[str] = []
    seen: set[str] = set()
    for key in candidates:
        if key and key not in seen:
            seen.add(key)
            unique_keys.append(key)
    return unique_keys


def _client_modes_for_key(api_key: str) -> list[bool]:
    """Xác định chế độ kết nối (vertexai=True/False) phù hợp với từng định dạng khóa Gemini.

    - Khóa mới bắt đầu bằng 'AQ.' (Vertex AI Express Mode / Gemini API mới): thử
      vertexai=True trước, nếu bị từ chối endpoint sẽ tự fallback sang vertexai=False.
    - Khóa dạng khác (ví dụ AIza... cũ): dùng trực tiếp genai.Client(api_key=...).
    """
    if api_key.startswith("AQ."):
        return [True, False]
    return [False]


def _is_quota_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(k in text for k in ("429", "resource_exhausted", "quota", "rate limit", "ratelimit", "too many requests"))


def _is_rotatable_error(exc: Exception) -> bool:
    if isinstance(exc, (ConnectionError, TimeoutError, OSError)):
        return True
    text = str(exc).lower()
    return any(keyword in text for keyword in _ROTATABLE_KEYWORDS)


def _short_error(exc: Exception) -> str:
    text = " ".join(str(exc).split())
    if len(text) > 160:
        return text[:157] + "..."
    return text or exc.__class__.__name__


def _extract_json_array(raw_text: str) -> list[dict[str, str]]:
    """Làm sạch JSON trả về từ Gemini và chuẩn hóa thành danh sách {title, description}."""
    text = (raw_text or "").strip()
    if not text:
        return []

    # Gỡ markdown code fence nếu mô hình bọc ```json ... ```
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, flags=re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()

    parsed: Any = None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        # Thử cắt đoạn [...] hoặc {...} đầu tiên
        arr_match = re.search(r"\[[\s\S]*\]", text)
        obj_match = re.search(r"\{[\s\S]*\}", text)
        for candidate in (arr_match.group(0) if arr_match else None, obj_match.group(0) if obj_match else None):
            if not candidate:
                continue
            try:
                parsed = json.loads(candidate)
                break
            except json.JSONDecodeError:
                continue

    if parsed is None:
        raise AIDirectorError(
            "Không thể đọc được danh sách đầu việc dạng JSON từ phản hồi của AI. "
            "Vui lòng thử lại hoặc yêu cầu AI liệt kê rõ các đầu việc."
        )

    if isinstance(parsed, dict):
        for wrapper_key in ("tasks", "items", "data", "todos", "cong_viec"):
            if isinstance(parsed.get(wrapper_key), list):
                parsed = parsed[wrapper_key]
                break
        else:
            parsed = [parsed]

    if not isinstance(parsed, list):
        return []

    tasks: list[dict[str, str]] = []
    for entry in parsed:
        if isinstance(entry, str):
            title = entry.strip()
            if title:
                tasks.append({"title": title, "description": ""})
        elif isinstance(entry, dict):
            title = str(
                entry.get("title")
                or entry.get("name")
                or entry.get("task")
                or entry.get("tieu_de")
                or ""
            ).strip()
            description = str(
                entry.get("description")
                or entry.get("detail")
                or entry.get("details")
                or entry.get("mo_ta")
                or ""
            ).strip()
            if title:
                tasks.append({"title": title, "description": description})

    return tasks


class AIDirector:
    """Điều phối gọi Gemini bằng google-genai, tự động xoay vòng nhiều API Key."""

    def __init__(self, api_keys: list[str], start_index: int = 0) -> None:
        self.api_keys = parse_api_keys(api_keys)
        if not self.api_keys:
            raise AIDirectorError(
                "Chưa có Gemini API Key nào hợp lệ trong st.secrets['GEMINI_API_KEYS']."
            )
        self.current_index = start_index % len(self.api_keys)

    def _call_with_rotation(self, fn: Callable[[genai.Client], T]) -> tuple[T, int]:
        """Thực thi lời gọi Gemini; hỗ trợ cả khóa AQ. (vertexai=True) và xoay vòng key."""
        total = len(self.api_keys)
        errors: list[str] = []

        for offset in range(total):
            idx = (self.current_index + offset) % total
            api_key = self.api_keys[idx]
            modes = _client_modes_for_key(api_key)
            last_exc: Optional[Exception] = None

            for mode_pos, use_vertex in enumerate(modes):
                try:
                    if use_vertex:
                        client = genai.Client(vertexai=True, api_key=api_key)
                    else:
                        client = genai.Client(api_key=api_key)
                    result = fn(client)
                    self.current_index = idx
                    return result, idx + 1
                except Exception as exc:
                    last_exc = exc
                    # Với khóa AQ.: nếu lỗi do hạn mức thì xoay thẳng sang key khác;
                    # nếu lỗi endpoint/khác thì thử chế độ còn lại (vertexai=False).
                    has_fallback_mode = mode_pos < len(modes) - 1
                    if has_fallback_mode and not _is_quota_error(exc):
                        continue
                    break

            if last_exc is not None:
                reason = _short_error(last_exc)
                errors.append(f"Key #{idx + 1}: {reason}")
                if not _is_rotatable_error(last_exc) and offset == total - 1:
                    break
                # Vẫn xoay sang key khác nếu còn key để tránh 1 key lỗi làm gián đoạn

        summary = "\n".join(f"- {line}" for line in errors)
        raise AIDirectorError(
            f"Đã thử xoay vòng toàn bộ {total} Gemini API Key nhưng đều thất bại:\n{summary}"
        )

    @staticmethod
    def build_system_instruction(
        project: Optional[dict[str, Any]] = None,
        plan_md: Optional[str] = None,
        repo_tree: Optional[list[str]] = None,
    ) -> str:
        """Tạo system_instruction giúp Giám đốc AI hiểu sát dự án và trả lời bằng tiếng Việt."""
        sections: list[str] = [
            "Bạn là **Giám đốc Kỹ thuật AI** của hệ thống **Antigravity Cloud Hub**.",
            "Hãy luôn trả lời bằng **tiếng Việt** rõ ràng, ngắn gọn, thực tế, dễ hiểu với người không chuyên lập trình.",
            "Khi đề xuất giải pháp hoặc chia nhỏ công việc, hãy sắp xếp theo từng bước ưu tiên rõ ràng, "
            "cụ thể để dễ tách thành thẻ việc Kanban hoặc bàn giao cho agent Antigravity thực thi.",
        ]

        if project:
            sections.extend(
                [
                    "",
                    "### Thông tin dự án hiện tại",
                    f"- Tên dự án: {project.get('name', 'Chưa rõ')}",
                    f"- Kho GitHub: {project.get('github_repo', 'Chưa rõ')} (nhánh: {project.get('branch', 'main')})",
                ]
            )
            if project.get("live_url"):
                sections.append(f"- Link web live: {project['live_url']}")
            if project.get("notes"):
                sections.append(f"- Ghi chú dự án: {project['notes']}")

        if plan_md is not None:
            trimmed_plan = plan_md.strip()
            if len(trimmed_plan) > _MAX_PLAN_CHARS:
                trimmed_plan = (
                    trimmed_plan[:_MAX_PLAN_CHARS]
                    + "\n...(đã rút gọn phần cuối để vừa ngữ cảnh)..."
                )
            if trimmed_plan:
                sections.extend(
                    [
                        "",
                        "### Nội dung PLAN.md hiện tại trên GitHub",
                        "```markdown",
                        trimmed_plan,
                        "```",
                    ]
                )
            else:
                sections.extend(
                    [
                        "",
                        "### Nội dung PLAN.md hiện tại trên GitHub",
                        "(File PLAN.md hiện đang trống hoặc chưa được tạo.)",
                    ]
                )

        if repo_tree:
            capped_tree = repo_tree[:150]
            sections.extend(
                [
                    "",
                    f"### Cây thư mục kho GitHub ({len(capped_tree)} tệp nguồn tiêu biểu)",
                    "```text",
                    "\n".join(capped_tree),
                    "```",
                ]
            )

        return "\n".join(sections)

    def chat(
        self,
        history: list[dict[str, str]],
        user_message: str,
        model: str = "gemini-2.5-flash",
        system_instruction: str = "",
    ) -> tuple[str, int, int]:
        """Gửi tin nhắn hội thoại kèm lịch sử tới Gemini.

        Trả về (nội_dung_trả_lời, số_thứ_tự_key_1_based, vị_trí_key_0_based_mới).
        """
        contents: list[types.Content] = []
        for msg in history:
            role = "model" if msg.get("role") == "assistant" else "user"
            text = str(msg.get("content") or "").strip()
            if not text:
                continue
            contents.append(
                types.Content(
                    role=role,
                    parts=[types.Part.from_text(text=text)],
                )
            )

        contents.append(
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=user_message.strip())],
            )
        )

        config = types.GenerateContentConfig(
            system_instruction=system_instruction or None,
            temperature=0.6,
        )

        def _invoke(client: genai.Client) -> str:
            response = client.models.generate_content(
                model=model,
                contents=contents,
                config=config,
            )
            return (getattr(response, "text", None) or "").strip()

        reply_text, used_key_num = self._call_with_rotation(_invoke)
        if not reply_text:
            reply_text = "AI không trả về nội dung văn bản nào. Vui lòng thử đặt câu hỏi rõ hơn."
        return reply_text, used_key_num, self.current_index

    def extract_kanban_tasks(
        self,
        source_text: str,
        model: str = "gemini-2.5-flash",
    ) -> tuple[list[dict[str, str]], int, int]:
        """Trích xuất danh sách đầu việc Kanban dạng JSON từ câu trả lời của AI."""
        prompt = (
            "Hãy đọc nội dung bên dưới và trích xuất các đầu việc cụ thể, khả thi để đưa vào "
            "bảng việc Kanban.\n"
            "Yêu cầu BẮT BUỘC:\n"
            '- Chỉ trả về một mảng JSON hợp lệ theo đúng cấu trúc: '
            '[{"title": "Tên việc ngắn gọn", "description": "Mô tả chi tiết cách thực hiện"}]\n'
            "- Toàn bộ nội dung bằng tiếng Việt.\n"
            "- Tối đa 10 đầu việc quan trọng nhất, không trùng lặp, không giải thích ngoài JSON.\n\n"
            f"NỘI DUNG CẦN TRÍCH XUẤT:\n{source_text.strip()}"
        )

        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.2,
        )

        def _invoke(client: genai.Client) -> str:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config=config,
            )
            return (getattr(response, "text", None) or "").strip()

        raw_json, used_key_num = self._call_with_rotation(_invoke)
        tasks = _extract_json_array(raw_json)
        return tasks, used_key_num, self.current_index

    def test_keys(self, model: str = "gemini-2.5-flash") -> tuple[bool, str, int]:
        """Kiểm tra nhanh khả năng kết nối Gemini (tự xoay vòng key)."""
        try:
            config = types.GenerateContentConfig(max_output_tokens=16, temperature=0.0)

            def _ping(client: genai.Client) -> str:
                resp = client.models.generate_content(
                    model=model,
                    contents="Trả lời đúng 1 chữ: OK",
                    config=config,
                )
                return (getattr(resp, "text", None) or "OK").strip()

            _, used_key_num = self._call_with_rotation(_ping)
            return (
                True,
                f"Kết nối Gemini OK (đang sẵn sàng dùng Key #{used_key_num}/{len(self.api_keys)}, model {model}).",
                self.current_index,
            )
        except AIDirectorError as exc:
            return False, str(exc), self.current_index
