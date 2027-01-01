"""Lớp kết nối Gemini bằng SDK mới google-genai kèm tự động xoay vòng API Key."""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Optional, TypeVar

from google import genai
from google.genai import types

T = TypeVar("T")

_MAX_PLAN_CHARS = 12000

DEFAULT_AI_MODELS: list[str] = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-flash-latest",
    "gemini-3-flash-preview",
    "gemini-3.1-flash-lite-preview",
    "gemini-pro-latest",
]

_FALLBACK_MODEL_ALIASES: list[str] = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.1-flash-lite-preview",
    "gemini-3-flash-preview",
    "gemini-flash-latest",
    "gemini-pro-latest",
]

_EXCLUDED_MODEL_TOKENS = (
    "embedding",
    "imagen",
    "veo",
    "tts",
    "audio",
    "live",
    "aqa",
    "bison",
    "robotics",
    "computer-use",
    "deep-research",
)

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


def mask_api_key(api_key: str) -> str:
    """Che kín API Key khi hiển thị lên giao diện (không bao giờ lộ khóa đầy đủ)."""
    clean = (api_key or "").strip()
    if len(clean) < 12:
        return "***"
    return f"{clean[:6]}...{clean[-4:]}"


def _client_modes_for_key(api_key: str) -> list[bool]:
    """Xác định chế độ kết nối (vertexai=False/True) phù hợp với từng định dạng khóa Gemini.

    - Khóa mới bắt đầu bằng 'AQ.' (Google AI Studio Auth Key mới): thử trực tiếp
      Google AI Studio (vertexai=False) trước, chỉ fallback sang Vertex AI (vertexai=True)
      nếu gặp lỗi xác thực/endpoint.
    - Khóa dạng khác (ví dụ AIza... cũ): dùng trực tiếp genai.Client(api_key=...).
    """
    if api_key.startswith("AQ."):
        return [False, True]
    return [False]


def _is_quota_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(k in text for k in ("429", "resource_exhausted", "quota", "rate limit", "ratelimit", "too many requests"))


def _is_zero_limit_or_billing_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(k in text for k in ("limit: 0", "limit:0", "billing", "free_tier", "plan and billing"))


def _is_model_not_found_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(
        token in text
        for token in (
            "no longer available",
            "model not found",
            "not found for api version",
            "is not supported for generatecontent",
        )
    ) or ("404" in text and "model" in text) or ("not_found" in text and "model" in text)


def _clean_model_id(raw_name: str) -> str:
    name = (raw_name or "").strip()
    if name.startswith("models/"):
        name = name[len("models/") :]
    return name


def _model_sort_key(model_id: str) -> tuple[int, int, int, int, str]:
    low = model_id.lower()
    if low == "gemini-3.5-flash-lite":
        return (0, 0, -3, -5, low)
    if low == "gemini-flash-latest":
        return (0, 1, -9, -9, low)
    ver_match = re.search(r"gemini-(\d+)(?:\.(\d+))?", low)
    major = int(ver_match.group(1)) if ver_match else 0
    minor = int(ver_match.group(2)) if (ver_match and ver_match.group(2)) else 0
    # Ưu tiên thế hệ mới (>= 3.x) -> flash-lite -> flash -> pro
    gen_group = 1 if major >= 3 else (3 if major == 2 and minor >= 5 else 4)
    if "flash-lite" in low:
        tier = 0
    elif "flash" in low:
        tier = 1
    elif "pro" in low:
        tier = 2
    else:
        tier = 3
    return (gen_group, tier, -major, -minor, low)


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
        self.last_model_used: str = ""

    def list_available_models(self) -> list[str]:
        """Lấy danh sách model Gemini đang hoạt động trực tiếp từ tài khoản/API Key."""

        def _fetch(client: genai.Client) -> list[str]:
            found: list[str] = []
            seen: set[str] = set()
            for model_obj in client.models.list():
                raw_name = str(getattr(model_obj, "name", "") or "")
                model_id = _clean_model_id(raw_name)
                low = model_id.lower()
                if not model_id or "gemini" not in low:
                    continue
                if any(tok in low for tok in _EXCLUDED_MODEL_TOKENS):
                    continue
                supported = getattr(model_obj, "supported_actions", None) or getattr(
                    model_obj, "supported_generation_methods", None
                )
                if supported and isinstance(supported, (list, tuple)):
                    joined = " ".join(str(x).lower() for x in supported)
                    if "generatecontent" not in joined:
                        continue
                if model_id not in seen:
                    seen.add(model_id)
                    found.append(model_id)
            return sorted(found, key=_model_sort_key)

        models, _ = self._call_with_rotation(_fetch)
        return models

    def _run_with_model_fallback(
        self,
        requested_model: str,
        invoke_for_model: Callable[[genai.Client, str], T],
    ) -> tuple[T, int, str]:
        """Gọi model yêu cầu; nếu model bị 404/ngừng hỗ trợ sẽ tự dò model mới và gọi lại."""
        candidates: list[str] = []
        clean_req = _clean_model_id(requested_model)
        if clean_req:
            candidates.append(clean_req)

        tried: set[str] = set()
        last_error: Optional[AIDirectorError] = None
        discovered = False

        idx = 0
        while idx < len(candidates):
            model_id = candidates[idx]
            idx += 1
            if not model_id or model_id in tried:
                continue
            tried.add(model_id)

            try:
                result, used_key_num = self._call_with_rotation(
                    lambda client, m=model_id: invoke_for_model(client, m)
                )
                self.last_model_used = model_id
                return result, used_key_num, model_id
            except AIDirectorError as exc:
                last_error = exc
                should_try_other_model = _is_model_not_found_error(exc) or _is_zero_limit_or_billing_error(exc)
                if not should_try_other_model:
                    raise
                if not discovered:
                    discovered = True
                    # Ưu tiên model thực tế lấy trực tiếp từ Key trước, sau đó mới tới alias dự phòng
                    insert_pos = idx
                    try:
                        live_models = self.list_available_models()
                        for live_m in live_models[:8]:
                            if live_m not in tried and live_m not in candidates:
                                candidates.insert(insert_pos, live_m)
                                insert_pos += 1
                    except Exception:
                        pass
                    for alias in _FALLBACK_MODEL_ALIASES:
                        if alias not in tried and alias not in candidates:
                            candidates.append(alias)

        if last_error is not None:
            raise last_error
        raise AIDirectorError("Không tìm thấy model Gemini nào khả dụng cho API Key hiện tại.")

    def _call_with_rotation(self, fn: Callable[[genai.Client], T]) -> tuple[T, int]:
        """Thực thi lời gọi Gemini; hỗ trợ cả khóa AQ. (AI Studio Auth Key) và xoay vòng key."""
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
                    # Với khóa AQ.: thử endpoint còn lại (vertexai=True) chỉ khi gặp lỗi xác thực;
                    # không ghi đè lỗi 404 (để tự đổi model) hay lỗi 429 (để xoay key / đổi model limit:0).
                    has_fallback_mode = mode_pos < len(modes) - 1
                    err_low = str(exc).lower()
                    is_auth_or_wrong_endpoint = any(
                        tok in err_low
                        for tok in ("401", "403", "api_key_invalid", "api key not valid", "unauthenticated", "permission_denied")
                    )
                    if (
                        has_fallback_mode
                        and not _is_model_not_found_error(exc)
                        and not _is_quota_error(exc)
                        and is_auth_or_wrong_endpoint
                    ):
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
        model: str = "gemini-flash-latest",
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

        def _invoke(client: genai.Client, model_id: str) -> str:
            response = client.models.generate_content(
                model=model_id,
                contents=contents,
                config=config,
            )
            return (getattr(response, "text", None) or "").strip()

        reply_text, used_key_num, _actual_model = self._run_with_model_fallback(
            model,
            _invoke,
        )
        if not reply_text:
            reply_text = "AI không trả về nội dung văn bản nào. Vui lòng thử đặt câu hỏi rõ hơn."
        return reply_text, used_key_num, self.current_index

    def extract_kanban_tasks(
        self,
        source_text: str,
        model: str = "gemini-flash-latest",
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

        def _invoke(client: genai.Client, model_id: str) -> str:
            response = client.models.generate_content(
                model=model_id,
                contents=prompt,
                config=config,
            )
            return (getattr(response, "text", None) or "").strip()

        raw_json, used_key_num, _actual_model = self._run_with_model_fallback(
            model,
            _invoke,
        )
        tasks = _extract_json_array(raw_json)
        return tasks, used_key_num, self.current_index

    def test_keys(self, model: str = "gemini-flash-latest") -> tuple[bool, str, int]:
        """Kiểm tra nhanh khả năng kết nối Gemini (tự xoay vòng key & tự fallback model)."""
        try:
            config = types.GenerateContentConfig(max_output_tokens=16, temperature=0.0)

            def _ping(client: genai.Client, model_id: str) -> str:
                resp = client.models.generate_content(
                    model=model_id,
                    contents="Trả lời đúng 1 chữ: OK",
                    config=config,
                )
                return (getattr(resp, "text", None) or "OK").strip()

            _, used_key_num, actual_model = self._run_with_model_fallback(
                model,
                _ping,
            )
            fallback_note = ""
            if _clean_model_id(model) and actual_model != _clean_model_id(model):
                fallback_note = f" (tự chuyển từ {model} sang model khả dụng)"
            return (
                True,
                f"Kết nối Gemini OK (Key #{used_key_num}/{len(self.api_keys)}, model `{actual_model}`{fallback_note}).",
                self.current_index,
            )
        except AIDirectorError as exc:
            return False, str(exc), self.current_index


def test_single_key(
    api_key: str,
    model: str = "gemini-flash-latest",
) -> tuple[bool, str, str]:
    """Kiểm tra nhanh 1 Gemini API Key đơn lẻ, trả về (ok, thông_báo, model_thực_tế)."""
    try:
        director = AIDirector([api_key])
        ok, msg, _ = director.test_keys(model=model)
        return ok, msg, director.last_model_used or model
    except AIDirectorError as exc:
        return False, str(exc), model


def _key_format_label(api_key: str) -> str:
    clean = (api_key or "").strip()
    if clean.startswith("AQ."):
        return "Google AI Studio Auth Key (AQ.)"
    if clean.startswith("AIza"):
        return "Google AI Studio Legacy (AIza)"
    return "Định dạng khác"


def diagnose_api_key(api_key: str) -> dict[str, Any]:
    """Chẩn đoán chi tiết 1 Gemini API Key trên cả 2 chế độ endpoint & nhiều model nhẹ."""
    clean_key = (api_key or "").strip()
    if not clean_key:
        return {
            "ok": False,
            "key_masked": "***",
            "format": "Trống",
            "modes": [],
            "discovered_models": [],
            "probes": [],
            "working_model": None,
            "working_mode": None,
            "verdict": "Key đang để trống.",
        }

    key_masked = mask_api_key(clean_key)
    fmt_label = _key_format_label(clean_key)
    # Ưu tiên Google AI Studio (vertexai=False) trước cho cả key AQ. mới lẫn AIza cũ
    modes_order = [False, True]

    mode_statuses: list[dict[str, Any]] = []
    discovered: list[str] = []
    seen_models: set[str] = set()
    active_modes: list[bool] = []

    # 1. Kiểm tra liệt kê model ở từng chế độ endpoint
    for use_vertex in modes_order:
        mode_lbl = "vertexai=True (Vertex AI)" if use_vertex else "vertexai=False (Developer API)"
        try:
            client = (
                genai.Client(vertexai=True, api_key=clean_key)
                if use_vertex
                else genai.Client(api_key=clean_key)
            )
            found_here: list[str] = []
            for model_obj in client.models.list():
                mid = _clean_model_id(str(getattr(model_obj, "name", "") or ""))
                low = mid.lower()
                if not mid or "gemini" not in low:
                    continue
                if any(tok in low for tok in _EXCLUDED_MODEL_TOKENS):
                    continue
                supported = getattr(model_obj, "supported_actions", None) or getattr(
                    model_obj, "supported_generation_methods", None
                )
                if supported and isinstance(supported, (list, tuple)):
                    if "generatecontent" not in " ".join(str(x).lower() for x in supported):
                        continue
                if mid not in found_here:
                    found_here.append(mid)
                if mid not in seen_models:
                    seen_models.add(mid)
                    discovered.append(mid)
            found_here.sort(key=_model_sort_key)
            mode_statuses.append(
                {
                    "mode": mode_lbl,
                    "ok": True,
                    "detail": f"Liệt kê được {len(found_here)} model Gemini.",
                }
            )
            active_modes.append(use_vertex)
        except Exception as exc:
            mode_statuses.append(
                {
                    "mode": mode_lbl,
                    "ok": False,
                    "detail": _short_error(exc),
                }
            )

    discovered.sort(key=_model_sort_key)
    probe_pool: list[str] = []
    # Ưu tiên model THỰC TẾ lấy từ client.models.list() của chính Key trước, sau đó mới tới danh sách mặc định
    for candidate in discovered[:6] + DEFAULT_AI_MODELS:
        if candidate not in probe_pool:
            probe_pool.append(candidate)
        if len(probe_pool) >= 8:
            break

    # 2. Thử ping thật 1 từ "OK": ưu tiên Google AI Studio (vertexai=False) trước
    ping_modes = active_modes if active_modes else modes_order
    if clean_key.startswith("AQ.") and active_modes:
        ping_modes = [False] + [m for m in modes_order if m != False and m in active_modes]
        if False not in active_modes:
            ping_modes = list(active_modes)
    elif not active_modes:
        ping_modes = [False, True]
    probes: list[dict[str, Any]] = []
    working_model: Optional[str] = None
    working_mode: Optional[str] = None
    config = types.GenerateContentConfig(max_output_tokens=8, temperature=0.0)

    for use_vertex in ping_modes:
        mode_lbl = "Vertex AI" if use_vertex else "Developer API"
        for model_id in probe_pool:
            try:
                client = (
                    genai.Client(vertexai=True, api_key=clean_key)
                    if use_vertex
                    else genai.Client(api_key=clean_key)
                )
                resp = client.models.generate_content(
                    model=model_id,
                    contents="Trả lời đúng 1 chữ: OK",
                    config=config,
                )
                reply_txt = (getattr(resp, "text", None) or "OK").strip()[:30]
                probes.append(
                    {
                        "model": model_id,
                        "mode": mode_lbl,
                        "ok": True,
                        "detail": f"Phản hồi: {reply_txt}",
                    }
                )
                working_model = model_id
                working_mode = mode_lbl
                break
            except Exception as exc:
                probes.append(
                    {
                        "model": model_id,
                        "mode": mode_lbl,
                        "ok": False,
                        "detail": _short_error(exc),
                    }
                )
        if working_model:
            break

    # 3. Kết luận dễ hiểu bằng tiếng Việt
    if working_model:
        verdict = (
            f"✅ Key hoạt động tốt! Dùng được model **`{working_model}`** qua **{working_mode}**."
        )
    else:
        all_details = " ".join(p["detail"].lower() for p in probes)
        if "limit: 0" in all_details or "limit:0" in all_details or "free_tier" in all_details:
            verdict = (
                "🔴 Key đúng định dạng nhưng **hạn mức miễn phí đang là 0 (`limit: 0`)**. "
                "Thường xảy ra khi key đã hết 90 ngày dùng thử Express Mode hoặc Project chưa có quota free tier. "
                "Hãy tạo key miễn phí mới từ tài khoản Google khác tại Google AI Studio."
            )
        elif "429" in all_details or "resource_exhausted" in all_details or "quota" in all_details:
            verdict = (
                "🔴 Key xác thực được nhưng **đã chạm hạn mức `429` trên tất cả model vừa thử**. "
                "Hãy chờ reset ngày mai hoặc bổ sung key từ tài khoản Google khác."
            )
        elif any(k in all_details for k in ("401", "403", "api_key_invalid", "not valid", "permission_denied")):
            verdict = "🔴 Key không hợp lệ, đã bị thu hồi hoặc không có quyền gọi Gemini API."
        elif "404" in all_details or "not found" in all_details:
            verdict = "⚠️ Key kết nối được nhưng không tìm thấy model tương thích trong danh sách thử nghiệm."
        else:
            verdict = "⚠️ Chưa gọi được Gemini qua key này. Xem chi tiết từng model bên dưới."

    return {
        "ok": working_model is not None,
        "key_masked": key_masked,
        "format": fmt_label,
        "modes": mode_statuses,
        "discovered_models": discovered[:10],
        "probes": probes,
        "working_model": working_model,
        "working_mode": working_mode,
        "verdict": verdict,
    }
