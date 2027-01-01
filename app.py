"""Antigravity Cloud Hub — Trung tâm Điều hành Đa Dự án & Đa Tài khoản Antigravity.

Ứng dụng web chạy 100% trên đám mây (Streamlit Community Cloud), đồng bộ dữ liệu
qua Supabase, GitHub REST API và Gemini (SDK google-genai).
"""

from __future__ import annotations

import hmac
import html
import importlib
from typing import Any, Optional

import streamlit as st

import ai_director as _ai_mod
import db as _db_mod
import github_sync as _gh_mod

# Tự nạp lại module nếu Streamlit Cloud giữ cache bản cũ khi hot-reload sau git push
if (
    not hasattr(_ai_mod, "diagnose_api_key")
    or not hasattr(_ai_mod, "mask_api_key")
    or not getattr(_ai_mod, "DEFAULT_AI_MODELS", None)
    or _ai_mod.DEFAULT_AI_MODELS[0] != "gemini-2.5-flash"
):
    _ai_mod = importlib.reload(_ai_mod)
if not hasattr(_db_mod, "Database") or not hasattr(_db_mod.Database, "list_gemini_keys"):
    _db_mod = importlib.reload(_db_mod)
if not hasattr(_gh_mod, "GitHubClient") or not hasattr(_gh_mod.GitHubClient, "list_user_repos"):
    _gh_mod = importlib.reload(_gh_mod)

AIDirector = _ai_mod.AIDirector
AIDirectorError = _ai_mod.AIDirectorError
DEFAULT_AI_MODELS = _ai_mod.DEFAULT_AI_MODELS
diagnose_api_key = _ai_mod.diagnose_api_key
mask_api_key = _ai_mod.mask_api_key
parse_api_keys = _ai_mod.parse_api_keys
test_single_key = _ai_mod.test_single_key

Database = _db_mod.Database
DatabaseError = _db_mod.DatabaseError
format_remaining_cooldown = _db_mod.format_remaining_cooldown
now_utc = _db_mod.now_utc
to_vn_str = _db_mod.to_vn_str

GitHubClient = _gh_mod.GitHubClient
GitHubError = _gh_mod.GitHubError
build_plan_markdown = _gh_mod.build_plan_markdown
normalize_repo = _gh_mod.normalize_repo

# ---------------------------------------------------------------------------
# Hằng số giao diện & trạng thái
# ---------------------------------------------------------------------------
ANTIGRAVITY_WEB_URL = "https://antigravity.google.com"
HANDOFF_PROMPT = (
    "Hãy đọc file PLAN.md ở thư mục gốc và kiểm tra commit mới nhất trên kho GitHub này. "
    "Tiếp tục thực hiện nốt các đầu việc ở mục Đang làm, sau đó cập nhật lại trạng thái "
    "và đẩy code lên nhánh hiện tại."
)
START_SHIFT_PROMPT_TEMPLATE = (
    "Bắt đầu ca làm việc mới cho dự án **{project_name}** ({repo}, nhánh `{branch}`). "
    "Hãy đọc file PLAN.md ở thư mục gốc, kiểm tra commit mới nhất, ưu tiên xử lý các "
    "đầu việc trong mục **Đang làm (Ưu tiên)** (hoặc lấy việc từ mục **Cần làm**), "
    "cập nhật lại tiến độ và đẩy code lên nhánh `{branch}`."
)
AFTER_PLAN_UPDATE_PROMPT = (
    "Tôi vừa cập nhật file PLAN.md trên GitHub. Hãy kéo phiên bản mới nhất, đọc kỹ "
    "mục Đang làm và Cần làm rồi triển khai theo thứ tự ưu tiên."
)
AI_MODELS = list(DEFAULT_AI_MODELS)
REQUIRED_SECRET_KEYS = (
    "APP_PASSWORD",
    "SUPABASE_URL",
    "SUPABASE_KEY",
    "GITHUB_TOKEN",
)
WORK_STATUS_META: dict[str, tuple[str, str]] = {
    "active": ("🚀 Đang triển khai", "ag-ws-active"),
    "planning": ("📝 Lên kế hoạch", "ag-ws-planning"),
    "paused": ("⏸️ Tạm dừng", "ag-ws-paused"),
    "completed": ("✅ Hoàn thành", "ag-ws-completed"),
}
SECRETS_EXAMPLE_TOML = """APP_PASSWORD = "doi-mat-khau-cua-ban-tai-day"
SUPABASE_URL = "https://your-project-id.supabase.co"
SUPABASE_KEY = "your-supabase-service-role-key"
GITHUB_TOKEN = "ghp_your_github_personal_access_token"
GEMINI_API_KEYS = \"\"\"
AQ.your_gemini_api_key_1
AQ.your_gemini_api_key_2
\"\"\"
"""

# ---------------------------------------------------------------------------
# Cấu hình trang & CSS thích ứng sáng/tối, không vỡ khung trên màn hình hẹp
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="Antigravity Cloud Hub",
    page_icon="🚀",
    layout="wide",
    initial_sidebar_state="auto",
)

st.markdown(
    """
    <style>
    .block-container {
        padding-top: 4.25rem;
        padding-bottom: 2.5rem;
        max-width: 1280px;
    }
    div[data-testid="stTabs"] {
        margin-top: 0.35rem;
    }
    /* Lưới thống kê nhỏ gọn trong Sidebar */
    .ag-side-stats {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 6px;
        margin: 6px 0 8px 0;
    }
    .ag-side-stat {
        border: 1px solid rgba(128, 128, 128, 0.25);
        border-radius: 8px;
        padding: 7px 4px;
        text-align: center;
        background: rgba(128, 128, 128, 0.06);
    }
    .ag-side-stat-num {
        font-size: 1.15rem;
        font-weight: 700;
        line-height: 1.2;
    }
    .ag-side-stat-lbl {
        font-size: 0.72rem;
        opacity: 0.82;
        margin-top: 2px;
        white-space: nowrap;
    }
    /* Lưới KPI thích ứng tự động mọi kích thước màn hình */
    .ag-kpi-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(145px, 1fr));
        gap: 10px;
        margin: 8px 0 14px 0;
    }
    .ag-kpi-card {
        border: 1px solid rgba(128, 128, 128, 0.25);
        border-radius: 10px;
        padding: 10px 12px;
        background: rgba(128, 128, 128, 0.06);
    }
    .ag-kpi-val {
        font-size: 1.35rem;
        font-weight: 700;
        line-height: 1.2;
    }
    .ag-kpi-lbl {
        font-size: 0.8rem;
        opacity: 0.8;
        margin-top: 2px;
    }
    /* Header thẻ flexbox tự xuống dòng mượt trên di động */
    .ag-card-header {
        display: flex;
        flex-wrap: wrap;
        align-items: flex-start;
        justify-content: space-between;
        gap: 8px;
        margin-bottom: 6px;
    }
    .ag-card-title {
        font-size: 1.08rem;
        font-weight: 700;
        line-height: 1.3;
        word-break: break-word;
    }
    .ag-muted {
        font-size: 0.84rem;
        opacity: 0.8;
        word-break: break-word;
    }
    .ag-dot {
        display: inline-block;
        width: 10px;
        height: 10px;
        border-radius: 50%;
        margin-right: 6px;
        vertical-align: middle;
        border: 1px solid rgba(128, 128, 128, 0.35);
    }
    .ag-pill {
        display: inline-block;
        padding: 2px 9px;
        border-radius: 999px;
        font-size: 0.79rem;
        font-weight: 600;
        line-height: 1.45;
        white-space: nowrap;
    }
    .ag-pill-ready {
        background-color: rgba(34, 197, 94, 0.16);
        color: #16a34a;
        border: 1px solid rgba(34, 197, 94, 0.38);
    }
    .ag-pill-busy {
        background-color: rgba(59, 130, 246, 0.16);
        color: #2563eb;
        border: 1px solid rgba(59, 130, 246, 0.4);
    }
    .ag-pill-cooldown {
        background-color: rgba(239, 68, 68, 0.16);
        color: #dc2626;
        border: 1px solid rgba(239, 68, 68, 0.38);
    }
    .ag-ws-active {
        background-color: rgba(14, 165, 233, 0.16);
        color: #0284c7;
        border: 1px solid rgba(14, 165, 233, 0.38);
    }
    .ag-ws-planning {
        background-color: rgba(168, 85, 247, 0.16);
        color: #7c3aed;
        border: 1px solid rgba(168, 85, 247, 0.38);
    }
    .ag-ws-paused {
        background-color: rgba(245, 158, 11, 0.18);
        color: #b45309;
        border: 1px solid rgba(245, 158, 11, 0.42);
    }
    .ag-ws-completed {
        background-color: rgba(34, 197, 94, 0.16);
        color: #15803d;
        border: 1px solid rgba(34, 197, 94, 0.38);
    }
    .ag-conflict-banner {
        padding: 7px 11px;
        border-radius: 8px;
        background-color: rgba(59, 130, 246, 0.14);
        border-left: 4px solid #2563eb;
        font-size: 0.9rem;
        font-weight: 600;
        margin: 6px 0 8px 0;
        word-break: break-word;
    }
    /* Thanh phần trăm token */
    .ag-token-wrap {
        margin: 6px 0 8px 0;
    }
    .ag-token-head {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 8px;
        font-size: 0.84rem;
        margin-bottom: 4px;
        flex-wrap: wrap;
    }
    .ag-token-track {
        width: 100%;
        height: 9px;
        border-radius: 999px;
        background-color: rgba(128, 128, 128, 0.2);
        overflow: hidden;
    }
    .ag-token-fill {
        height: 100%;
        border-radius: 999px;
        transition: width 0.25s ease;
    }
    .ag-task-strip {
        font-size: 0.85rem;
        margin: 6px 0 4px 0;
        opacity: 0.92;
    }
    .ag-doing-list {
        font-size: 0.82rem;
        opacity: 0.86;
        margin: 2px 0 6px 0;
        padding-left: 16px;
    }
    .stButton > button, .stLinkButton > a {
        white-space: normal;
        line-height: 1.25;
        min-height: 2.35rem;
    }
    @media (max-width: 768px) {
        .block-container {
            padding-top: 3.85rem;
            padding-left: 0.7rem;
            padding-right: 0.7rem;
        }
        .ag-pill {
            white-space: normal;
        }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# Hàm tiện ích an toàn cho Secrets, HTML, URL và Token %
# ---------------------------------------------------------------------------
def esc(text: Any) -> str:
    return html.escape(str(text or ""))


def token_pct_of(account: dict[str, Any]) -> int:
    try:
        return max(0, min(100, int(account.get("token_used_pct") or 0)))
    except (TypeError, ValueError):
        return 0


def token_bar_color(pct: int) -> str:
    if pct <= 60:
        return "#16a34a"
    if pct <= 85:
        return "#d97706"
    return "#dc2626"


def render_token_bar_html(pct: int, note: str = "") -> str:
    safe_pct = max(0, min(100, int(pct)))
    remain = 100 - safe_pct
    color = token_bar_color(safe_pct)
    note_html = f'<span class="ag-muted"> · {esc(note)}</span>' if note else ""
    return (
        f'<div class="ag-token-wrap">'
        f'<div class="ag-token-head">'
        f'<span>🔋 Token đã dùng: <strong style="color:{color};">{safe_pct}%</strong>'
        f' (còn lại {remain}%){note_html}</span>'
        f'</div>'
        f'<div class="ag-token-track">'
        f'<div class="ag-token-fill" style="width:{safe_pct}%;background-color:{color};"></div>'
        f'</div></div>'
    )


def work_status_pill_html(work_status: str) -> str:
    label, cls = WORK_STATUS_META.get(work_status or "active", WORK_STATUS_META["active"])
    return f'<span class="ag-pill {cls}">{esc(label)}</span>'


def load_app_secrets() -> tuple[Optional[dict[str, Any]], list[str]]:
    """Đọc cấu hình từ st.secrets. GEMINI_API_KEYS là tùy chọn (có thể thêm trực tiếp trên Web)."""
    missing: list[str] = []
    values: dict[str, Any] = {}

    try:
        secrets_obj = st.secrets
        for key in REQUIRED_SECRET_KEYS:
            if key not in secrets_obj:
                missing.append(key)
                continue
            text_val = str(secrets_obj[key] or "").strip()
            if not text_val:
                missing.append(key)
            else:
                values[key] = text_val

        raw_gemini = secrets_obj["GEMINI_API_KEYS"] if "GEMINI_API_KEYS" in secrets_obj else ""
        values["GEMINI_API_KEYS"] = parse_api_keys(raw_gemini)
    except Exception:
        return None, list(REQUIRED_SECRET_KEYS)

    if missing:
        return None, missing
    return values, []


def render_missing_secrets_guide(missing_keys: list[str]) -> None:
    """Hiển thị hướng dẫn cấu hình Secrets rõ ràng bằng tiếng Việt."""
    st.title("🚀 Antigravity Cloud Hub")
    st.warning("Ứng dụng chưa được cấu hình đầy đủ khóa kết nối trong **Streamlit Secrets**.")
    if missing_keys:
        st.markdown(
            "**Các khóa còn thiếu hoặc đang để trống:** "
            + ", ".join(f"`{k}`" for k in missing_keys)
        )
    st.markdown(
        """
        ### Cách cài đặt nhanh (30 giây)
        1. Trên **Streamlit Community Cloud**, mở **Manage app → ⋮ → Settings → Secrets**.
        2. Nếu chạy thử trên máy cá nhân, tạo file `.streamlit/secrets.toml` trong thư mục dự án.
        3. Dán mẫu bên dưới, thay bằng thông tin thật của bạn rồi nhấn **Save** và tải lại trang:
        """
    )
    st.code(SECRETS_EXAMPLE_TOML, language="toml")
    st.info(
        "💡 Lưu ý: `SUPABASE_KEY` dùng khóa **`service_role`** (trong Supabase → Settings → API Keys → Legacy) "
        "để ứng dụng đọc/ghi được các bảng đã bật Row Level Security (RLS)."
    )


def ensure_http_url(raw_url: str) -> str:
    clean = (raw_url or "").strip()
    if not clean:
        return ""
    if clean.lower().startswith(("http://", "https://")):
        return clean
    return f"https://{clean}"


def account_badge_html(account: dict[str, Any], include_pct: bool = False) -> str:
    color = esc(account.get("color") or "#22c55e")
    label = esc(account.get("label") or "Không rõ")
    pct_txt = f" ({token_pct_of(account)}%)" if include_pct else ""
    return (
        f'<span class="ag-dot" style="background-color:{color};"></span>'
        f"<strong>{label}{pct_txt}</strong>"
    )


def init_session_defaults() -> None:
    defaults: dict[str, Any] = {
        "authenticated": False,
        "active_project_id": None,
        "selected_model": AI_MODELS[0],
        "available_ai_models": list(AI_MODELS),
        "latest_commits": {},
        "scanned_repos": None,
        "handoff_prompts": {},
        "ai_chats": {},
        "ai_contexts": {},
        "ai_use_context": True,
        "gemini_key_index": 0,
        "use_secrets_gemini_keys": True,
        "key_test_results": {},
        "key_diag_results": {},
        "health_results": None,
        "confirm_delete_project": None,
        "confirm_delete_account": None,
        "confirm_delete_task": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def render_login_gate(expected_password: str) -> None:
    st.markdown("<div style='height: 5vh;'></div>", unsafe_allow_html=True)
    _, center, _ = st.columns([1, 1.5, 1])
    with center:
        with st.container(border=True):
            st.markdown("## 🔐 Antigravity Cloud Hub")
            st.caption(
                "Trung tâm Điều hành Đa Dự án & Đa Tài khoản Antigravity — "
                "Vui lòng nhập mật khẩu quản trị để truy cập."
            )
            with st.form("login_form", clear_on_submit=False):
                entered = st.text_input(
                    "Mật khẩu truy cập",
                    type="password",
                    placeholder="Nhập APP_PASSWORD đã cài trong Secrets...",
                )
                submitted = st.form_submit_button(
                    "🚀 Đăng nhập",
                    use_container_width=True,
                    type="primary",
                )
            if submitted:
                ok = hmac.compare_digest(
                    (entered or "").encode("utf-8"),
                    expected_password.encode("utf-8"),
                )
                if ok:
                    st.session_state["authenticated"] = True
                    st.rerun()
                else:
                    st.error("Mật khẩu không chính xác. Vui lòng thử lại.")


def queue_plan_editor_value(project_id: str, text: str) -> None:
    st.session_state[f"plan_pending_{project_id}"] = text


def apply_pending_plan_editor_value(project_id: str) -> None:
    pending_key = f"plan_pending_{project_id}"
    editor_key = f"plan_editor_{project_id}"
    if pending_key in st.session_state:
        st.session_state[editor_key] = st.session_state.pop(pending_key)
    elif editor_key not in st.session_state:
        st.session_state[editor_key] = ""


def build_effective_gemini_keys(
    db_gemini_keys: list[dict[str, Any]],
    secrets_gemini_keys: list[str],
    use_secrets_keys: bool,
) -> tuple[list[str], int, int]:
    """Gộp danh sách Gemini API Key đang hoạt động (giữ key Secrets làm gốc, bổ sung key Web khi cần)."""
    combined: list[str] = []
    seen: set[str] = set()
    web_count = 0
    sec_count = 0

    if use_secrets_keys:
        for k in secrets_gemini_keys:
            clean = str(k or "").strip()
            if clean and clean not in seen:
                seen.add(clean)
                combined.append(clean)
                sec_count += 1

    for row in db_gemini_keys:
        if not row.get("is_active", True):
            continue
        k = str(row.get("api_key") or "").strip()
        if k and k not in seen:
            seen.add(k)
            combined.append(k)
            web_count += 1

    return combined, web_count, sec_count


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------
def render_sidebar(
    db: Database,
    gh: GitHubClient,
    gemini_keys: list[str],
    web_key_count: int,
    sec_key_count: int,
    projects: list[dict[str, Any]],
    accounts: list[dict[str, Any]],
) -> Optional[dict[str, Any]]:
    with st.sidebar:
        st.markdown("## 🚀 Antigravity Cloud Hub")
        st.caption("Điều hành đa dự án, theo dõi % token & Giám đốc AI.")

        ready_count = sum(1 for a in accounts if a.get("status") == "ready")
        busy_count = sum(1 for a in accounts if a.get("status") == "busy")
        cool_count = sum(1 for a in accounts if a.get("status") == "cooldown")

        st.markdown(
            f"""
            <div class="ag-side-stats">
                <div class="ag-side-stat">
                    <div class="ag-side-stat-num" style="color:#16a34a;">{ready_count}</div>
                    <div class="ag-side-stat-lbl">🟢 Sẵn</div>
                </div>
                <div class="ag-side-stat">
                    <div class="ag-side-stat-num" style="color:#2563eb;">{busy_count}</div>
                    <div class="ag-side-stat-lbl">🔵 Chạy</div>
                </div>
                <div class="ag-side-stat">
                    <div class="ag-side-stat-num" style="color:#dc2626;">{cool_count}</div>
                    <div class="ag-side-stat-lbl">🔴 Hồi</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.divider()

        active_project: Optional[dict[str, Any]] = None
        if projects:
            proj_map = {p["id"]: p for p in projects}
            proj_ids = list(proj_map.keys())
            current_pid = st.session_state.get("active_project_id")
            if current_pid not in proj_map:
                current_pid = proj_ids[0]
                st.session_state["active_project_id"] = current_pid

            selected_pid = st.selectbox(
                "📂 Dự án đang làm việc",
                options=proj_ids,
                index=proj_ids.index(current_pid),
                format_func=lambda pid: proj_map[pid]["name"],
                help="Áp dụng chung cho Tab 2 (Kanban & PLAN.md) và Tab 4 (Phòng Giám đốc AI).",
            )
            st.session_state["active_project_id"] = selected_pid
            active_project = proj_map[selected_pid]
        else:
            st.info("Chưa có dự án nào. Hãy quét GitHub hoặc thêm dự án ở **Tab 1**.")
            st.session_state["active_project_id"] = None

        if st.button("🔄 Làm mới dữ liệu", use_container_width=True):
            try:
                unlocked = db.release_expired_cooldowns()
                if unlocked > 0:
                    st.toast(f"Đã mở khóa {unlocked} tài khoản hết hồi token (reset 0%)!", icon="🟢")
                else:
                    st.toast("Đã đồng bộ dữ liệu mới nhất từ Supabase.", icon="✅")
            except DatabaseError as exc:
                st.error(str(exc))
            st.rerun()

        model_options: list[str] = st.session_state.get("available_ai_models") or list(AI_MODELS)
        current_model = st.session_state.get("selected_model", model_options[0])
        if current_model not in model_options:
            current_model = model_options[0]
        selected_model = st.selectbox(
            "🧠 Model Giám đốc AI",
            options=model_options,
            index=model_options.index(current_model),
            help="Ưu tiên gemini-flash-latest (nhanh, tiết kiệm) hoặc gemini-pro-latest (suy luận sâu). Hệ thống tự đổi model nếu model cũ ngừng hỗ trợ.",
        )
        st.session_state["selected_model"] = selected_model

        if st.button("🔄 Tải model khả dụng từ Key", use_container_width=True, disabled=not bool(gemini_keys)):
            with st.spinner("Đang đọc danh sách model từ Gemini API Key..."):
                try:
                    director = AIDirector(
                        gemini_keys,
                        start_index=st.session_state.get("gemini_key_index", 0),
                    )
                    live_models = director.list_available_models()
                    if live_models:
                        merged = list(dict.fromkeys(list(AI_MODELS) + live_models))
                        st.session_state["available_ai_models"] = merged
                        st.session_state["selected_model"] = live_models[0]
                        st.toast(f"Đã tải {len(live_models)} model khả dụng!", icon="✅")
                        st.rerun()
                    else:
                        st.warning("Key không trả về danh sách model nào.")
                except AIDirectorError as exc:
                    st.error(str(exc))

        with st.expander("🔌 Kiểm tra kết nối", expanded=False):
            st.caption(
                f"Đã nạp **{len(gemini_keys)}** Gemini API Key đang hoạt động "
                f"({web_key_count} trên Web · {sec_key_count} từ Secrets)."
            )
            if not gemini_keys:
                st.warning("Chưa có Gemini Key hoạt động. Mở **Tab 4 → Quản lý Kho Gemini API Key** để thêm trực tiếp.")
            if st.button("Chạy kiểm tra ngay", use_container_width=True):
                with st.spinner("Đang kiểm tra Supabase, GitHub và Gemini..."):
                    sb_ok, sb_msg = db.test_connection()
                    gh_ok, gh_msg = gh.test_connection()
                    if not gemini_keys:
                        gm_ok, gm_msg = (
                            False,
                            "Chưa có Gemini Key nào đang bật. Hãy thêm ở Tab 4 → Quản lý Kho Gemini API Key.",
                        )
                    else:
                        try:
                            director = AIDirector(
                                gemini_keys,
                                start_index=st.session_state.get("gemini_key_index", 0),
                            )
                            gm_ok, gm_msg, new_idx = director.test_keys(model=selected_model)
                            st.session_state["gemini_key_index"] = new_idx
                            if gm_ok and director.last_model_used:
                                if director.last_model_used not in model_options:
                                    st.session_state["available_ai_models"] = [
                                        director.last_model_used
                                    ] + model_options
                                st.session_state["selected_model"] = director.last_model_used
                        except AIDirectorError as exc:
                            gm_ok, gm_msg = False, str(exc)

                    st.session_state["health_results"] = [
                        ("Supabase", sb_ok, sb_msg),
                        ("GitHub", gh_ok, gh_msg),
                        ("Gemini AI", gm_ok, gm_msg),
                    ]

            results = st.session_state.get("health_results")
            if results:
                for name, ok, msg in results:
                    if ok:
                        st.success(f"**{name}:** {msg}")
                    else:
                        st.error(f"**{name}:** {msg}")

        st.divider()
        if st.button("🚪 Đăng xuất", use_container_width=True):
            st.session_state["authenticated"] = False
            st.session_state["health_results"] = None
            st.rerun()

    return active_project


# ---------------------------------------------------------------------------
# Tab 1: Điều hành Dự án, Tự quét GitHub & Trạng thái công việc
# ---------------------------------------------------------------------------
def render_tab_projects(
    db: Database,
    gh: GitHubClient,
    projects: list[dict[str, Any]],
    accounts: list[dict[str, Any]],
    all_tasks: list[dict[str, Any]],
) -> None:
    st.subheader("🚀 Điều hành Dự án & Bàn giao ca")
    st.caption(
        "Tự quét & đồng bộ toàn bộ kho GitHub, theo dõi trạng thái công việc, "
        "và gán/đổi tài khoản nhanh ngay trên từng dự án."
    )

    acc_map = {a["id"]: a for a in accounts}
    acc_options = [""] + [a["id"] for a in accounts]

    # Thống kê công việc theo từng project
    tasks_by_proj: dict[str, list[dict[str, Any]]] = {}
    for task in all_tasks:
        tasks_by_proj.setdefault(task.get("project_id", ""), []).append(task)

    total_projects = len(projects)
    active_projects_count = sum(
        1 for p in projects if (p.get("work_status") or "active") == "active"
    )
    total_doing = sum(1 for t in all_tasks if t.get("status") == "doing")
    total_done = sum(1 for t in all_tasks if t.get("status") == "done")

    st.markdown(
        f"""
        <div class="ag-kpi-grid">
            <div class="ag-kpi-card">
                <div class="ag-kpi-val">{total_projects}</div>
                <div class="ag-kpi-lbl">📂 Tổng dự án</div>
            </div>
            <div class="ag-kpi-card">
                <div class="ag-kpi-val" style="color:#0284c7;">{active_projects_count}</div>
                <div class="ag-kpi-lbl">🚀 Đang triển khai</div>
            </div>
            <div class="ag-kpi-card">
                <div class="ag-kpi-val" style="color:#d97706;">{total_doing}</div>
                <div class="ag-kpi-lbl">⚡ Việc đang làm</div>
            </div>
            <div class="ag-kpi-card">
                <div class="ag-kpi-val" style="color:#16a34a;">{total_done}</div>
                <div class="ag-kpi-lbl">✅ Việc đã xong</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    def _fmt_acc_option(aid: str) -> str:
        if not aid:
            return "— Chưa gán nick —"
        acc = acc_map.get(aid)
        if not acc:
            return "— Không xác định —"
        status_icon = {"ready": "🟢", "busy": "🔵", "cooldown": "🔴"}.get(
            acc.get("status", "ready"), "⚪"
        )
        return f"{status_icon} {acc['label']} (dùng {token_pct_of(acc)}%)"

    # Khu vực Tự quét & Đồng bộ từ GitHub
    with st.expander("🔄 Tự quét & Đồng bộ tất cả dự án từ GitHub", expanded=not bool(projects)):
        inc_arch = st.checkbox(
            "Bao gồm cả kho lưu trữ (archived)",
            value=False,
            key="scan_include_archived",
        )
        sc1, sc2 = st.columns(2)
        with sc1:
            if st.button(
                "🔍 Quét toàn bộ kho GitHub",
                use_container_width=True,
                type="primary",
            ):
                with st.spinner("Đang quét danh sách kho GitHub của tài khoản..."):
                    try:
                        found = gh.list_user_repos(include_archived=inc_arch, max_repos=100)
                        st.session_state["scanned_repos"] = found
                        st.toast(f"Đã tìm thấy {len(found)} kho trên GitHub!", icon="🔍")
                    except GitHubError as exc:
                        st.error(str(exc))

        with sc2:
            active_list = [p for p in projects if (p.get("work_status") or "active") == "active"]
            if st.button(
                f"📡 Quét commit {len(active_list)} dự án đang triển khai",
                use_container_width=True,
                disabled=not bool(active_list),
            ):
                ok_n = 0
                fail_list: list[str] = []
                with st.spinner("Đang cập nhật commit mới nhất của các dự án đang triển khai..."):
                    for proj in active_list:
                        try:
                            info = gh.get_latest_commit(
                                proj["github_repo"],
                                proj.get("branch") or "main",
                            )
                            st.session_state["latest_commits"][proj["id"]] = info
                            ok_n += 1
                        except GitHubError as exc:
                            fail_list.append(f"{proj['name']}: {exc}")
                st.success(f"Đã quét thành công commit của **{ok_n}/{len(active_list)}** dự án.")
                if fail_list:
                    with st.expander(f"⚠️ {len(fail_list)} kho chưa đọc được commit"):
                        for item in fail_list:
                            st.caption(f"- {item}")

        scanned = st.session_state.get("scanned_repos")
        if scanned is not None:
            existing_set = {
                str(p.get("github_repo") or "").strip().lower() for p in projects
            }
            new_repos = [
                r for r in scanned if r["full_name"].lower() not in existing_set
            ]
            synced_repos = [
                r for r in scanned if r["full_name"].lower() in existing_set
            ]
            st.caption(
                f"Tìm thấy **{len(scanned)}** kho GitHub · "
                f"**{len(new_repos)}** kho mới chưa có trên Hub · "
                f"**{len(synced_repos)}** kho đã có (sẽ cập nhật nhánh/mô tả nếu trống)."
            )
            if scanned:
                repo_by_name = {r["full_name"]: r for r in scanned}
                default_picks = [r["full_name"] for r in new_repos] or [
                    r["full_name"] for r in synced_repos
                ]
                selected_names = st.multiselect(
                    "Chọn các kho muốn đồng bộ vào Hub",
                    options=list(repo_by_name.keys()),
                    default=default_picks,
                    format_func=lambda fn: (
                        f"{'🆕' if fn.lower() not in existing_set else '✅'} {fn} "
                        f"({'🔒 Private' if repo_by_name[fn]['private'] else '🌐 Public'} · "
                        f"nhánh {repo_by_name[fn]['default_branch']} · "
                        f"push {repo_by_name[fn]['pushed_at_vn']})"
                    ),
                )
                if st.button(
                    f"⚡ Đồng bộ {len(selected_names)} kho đã chọn vào Hub",
                    type="primary",
                    use_container_width=True,
                    disabled=not bool(selected_names),
                ):
                    with st.spinner("Đang đồng bộ danh sách kho vào Supabase..."):
                        try:
                            to_sync = [repo_by_name[n] for n in selected_names]
                            created_n, updated_n = db.sync_github_repos(to_sync, projects)
                            st.success(
                                f"Đồng bộ hoàn tất: thêm mới **{created_n}** dự án, "
                                f"cập nhật thông tin **{updated_n}** dự án."
                            )
                            st.rerun()
                        except DatabaseError as exc:
                            st.error(str(exc))

    # Form thêm dự án thủ công
    with st.expander("➕ Thêm dự án thủ công", expanded=False):
        with st.form("create_project_form", clear_on_submit=True):
            c1, c2 = st.columns(2)
            p_name = c1.text_input("Tên dự án *", placeholder="VD: Web Quản lý Kho v2")
            p_repo = c2.text_input(
                "Kho GitHub (owner/repo) *",
                placeholder="VD: username/my-project",
            )
            c3, c4 = st.columns(2)
            p_branch = c3.text_input("Nhánh mặc định", value="main")
            p_ws = c4.selectbox(
                "Trạng thái công việc",
                options=list(WORK_STATUS_META.keys()),
                format_func=lambda s: WORK_STATUS_META[s][0],
            )
            c5, c6 = st.columns(2)
            p_live = c5.text_input(
                "Link web live (nếu có)",
                placeholder="https://my-app.streamlit.app",
            )
            p_primary = c6.selectbox(
                "Tài khoản phụ trách chính",
                options=acc_options,
                format_func=_fmt_acc_option,
            )
            p_notes = st.text_area(
                "Ghi chú / Mục tiêu dự án",
                placeholder="Ghi ngắn gọn công nghệ, lưu ý hoặc mục tiêu hiện tại...",
                height=70,
            )
            if st.form_submit_button("💾 Lưu dự án mới", type="primary", use_container_width=True):
                try:
                    norm_repo = normalize_repo(p_repo)
                    created = db.create_project(
                        name=p_name,
                        github_repo=norm_repo,
                        branch=p_branch,
                        live_url=p_live,
                        primary_account_id=p_primary or None,
                        notes=p_notes,
                        work_status=p_ws,
                    )
                    if created.get("id"):
                        st.session_state["active_project_id"] = created["id"]
                    st.success(f"Đã thêm dự án **{p_name.strip()}** (`{norm_repo}`).")
                    st.rerun()
                except (GitHubError, DatabaseError) as exc:
                    st.error(str(exc))

    if not projects:
        st.info(
            "Chưa có dự án nào. Hãy bấm **Quét toàn bộ kho GitHub** ở trên hoặc thêm thủ công."
        )
        return

    # Bộ lọc nhanh theo trạng thái & tìm kiếm
    fc1, fc2 = st.columns([1.1, 1.4])
    with fc1:
        filter_ws = st.selectbox(
            "Lọc theo trạng thái",
            options=["all"] + list(WORK_STATUS_META.keys()),
            format_func=lambda s: (
                "📂 Tất cả trạng thái" if s == "all" else WORK_STATUS_META[s][0]
            ),
            key="proj_filter_ws",
        )
    with fc2:
        search_q = st.text_input(
            "Tìm tên dự án / repo",
            placeholder="Gõ tên dự án hoặc repo để lọc nhanh...",
            key="proj_search_q",
        ).strip().lower()

    filtered_projects = [
        p
        for p in projects
        if (filter_ws == "all" or (p.get("work_status") or "active") == filter_ws)
        and (
            not search_q
            or search_q in str(p.get("name") or "").lower()
            or search_q in str(p.get("github_repo") or "").lower()
        )
    ]

    if not filtered_projects:
        st.info("Không tìm thấy dự án nào khớp bộ lọc hiện tại.")
        return

    st.caption(f"Đang hiển thị **{len(filtered_projects)}/{len(projects)}** dự án.")

    # Danh sách dự án dạng thẻ responsive (KHÔNG dùng nested st.columns)
    for project in filtered_projects:
        pid = project["id"]
        repo = project.get("github_repo", "")
        branch = project.get("branch") or "main"
        live_url = ensure_http_url(project.get("live_url") or "")
        work_status = project.get("work_status") or "active"
        primary_id = project.get("primary_account_id")
        primary_acc = acc_map.get(primary_id) if primary_id else None

        busy_accs = [
            a for a in accounts if a.get("status") == "busy" and a.get("current_project_id") == pid
        ]
        # Ưu tiên nick sẵn sàng có % token thấp nhất lên đầu
        ready_accs = sorted(
            [a for a in accounts if a.get("status") == "ready"],
            key=lambda a: (token_pct_of(a), str(a.get("label") or "").lower()),
        )

        p_tasks = tasks_by_proj.get(pid, [])
        t_todo = [t for t in p_tasks if t.get("status") == "todo"]
        t_doing = [t for t in p_tasks if t.get("status") == "doing"]
        t_done = [t for t in p_tasks if t.get("status") == "done"]
        t_total = len(p_tasks)

        with st.container(border=True):
            right_html = (
                f"Nick chính: {account_badge_html(primary_acc, include_pct=True)}"
                if primary_acc
                else '<span class="ag-muted">Chưa gán nick chính</span>'
            )
            st.markdown(
                f"""
                <div class="ag-card-header">
                    <div>
                        <div class="ag-card-title">{esc(project['name'])} {work_status_pill_html(work_status)}</div>
                        <div class="ag-muted">GitHub: <code>{esc(repo)}</code> · Nhánh: <code>{esc(branch)}</code></div>
                    </div>
                    <div style="text-align:right;">{right_html}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            if busy_accs:
                busy_desc = ", ".join(
                    f"{esc(a['label'])} (đã dùng {token_pct_of(a)}% token)" for a in busy_accs
                )
                st.markdown(
                    f'<div class="ag-conflict-banner">🔵 Đang chạy bởi: {busy_desc}</div>',
                    unsafe_allow_html=True,
                )

            if project.get("notes"):
                st.caption(f"📝 {project['notes']}")

            # Tiến độ công việc (Kanban)
            if t_total > 0:
                pct_done = int(round((len(t_done) / t_total) * 100))
                st.markdown(
                    f'<div class="ag-task-strip">📊 Tiến độ: <strong>{len(t_done)}/{t_total}</strong> '
                    f'({pct_done}%) · 📋 Cần làm: <strong>{len(t_todo)}</strong> · '
                    f'⚡ Đang làm: <strong>{len(t_doing)}</strong> · '
                    f'✅ Đã xong: <strong>{len(t_done)}</strong></div>',
                    unsafe_allow_html=True,
                )
                st.progress(len(t_done) / t_total)
                if t_doing:
                    bullets = "".join(
                        f"<li>⚡ {esc(item['title'])}</li>" for item in t_doing[:2]
                    )
                    more = f"<li><em>...và {len(t_doing) - 2} việc khác đang làm</em></li>" if len(t_doing) > 2 else ""
                    st.markdown(f'<ul class="ag-doing-list">{bullets}{more}</ul>', unsafe_allow_html=True)
            else:
                st.caption("📊 Chưa có thẻ việc Kanban (mở Tab 2 để thêm việc hoặc tách từ Giám đốc AI).")

            # Hàng liên kết nhanh 2x2 (thoáng trên cả màn hình hẹp)
            lc1, lc2 = st.columns(2)
            with lc1:
                st.link_button(
                    "🌐 Antigravity Web",
                    ANTIGRAVITY_WEB_URL,
                    use_container_width=True,
                )
            with lc2:
                st.link_button(
                    "📂 Mở kho GitHub",
                    f"https://github.com/{repo}/tree/{branch}",
                    use_container_width=True,
                )
            lc3, lc4 = st.columns(2)
            with lc3:
                if live_url:
                    st.link_button("🌍 Mở web live", live_url, use_container_width=True)
                else:
                    st.button(
                        "🌍 Chưa có web live",
                        disabled=True,
                        key=f"nolive_{pid}",
                        use_container_width=True,
                    )
            with lc4:
                if st.button(
                    "🔍 Xem commit mới nhất",
                    key=f"btn_commit_{pid}",
                    use_container_width=True,
                ):
                    with st.spinner("Đang kiểm tra commit mới nhất trên GitHub..."):
                        try:
                            commit_info = gh.get_latest_commit(repo, branch)
                            st.session_state["latest_commits"][pid] = commit_info
                        except GitHubError as exc:
                            st.error(str(exc))

            commit = st.session_state["latest_commits"].get(pid)
            if commit:
                st.info(
                    f"**Commit mới nhất (`{commit['sha']}`)** — {commit['message']}\n\n"
                    f"👤 {commit['author']} · 🕒 **{commit['date_vn']}** (giờ VN) · "
                    f"[Xem chi tiết]({commit['url']})"
                )

            # Điều khiển nhanh Gán/Đổi trạng thái, Nick chính & Chạy ca
            with st.expander("🎛️ Gán / Đổi tài khoản, Trạng thái & Điều phối ca", expanded=False):
                # 1. Đổi nhanh trạng thái công việc
                ws_keys = list(WORK_STATUS_META.keys())
                cur_ws_idx = ws_keys.index(work_status) if work_status in ws_keys else 0
                w_sel_col, w_btn_col = st.columns([2, 1], vertical_alignment="bottom")
                new_ws = w_sel_col.selectbox(
                    "Trạng thái công việc",
                    options=ws_keys,
                    index=cur_ws_idx,
                    format_func=lambda s: WORK_STATUS_META[s][0],
                    key=f"qws_{pid}",
                )
                if w_btn_col.button("💾 Lưu trạng thái", key=f"qws_btn_{pid}", use_container_width=True):
                    try:
                        db.update_project(pid, work_status=new_ws)
                        st.toast("Đã cập nhật trạng thái công việc.", icon="✅")
                        st.rerun()
                    except DatabaseError as exc:
                        st.error(str(exc))

                # 2. Gán / Đổi nick chính ngay trên thẻ
                cur_p_idx = acc_options.index(primary_id) if primary_id in acc_options else 0
                pa_sel_col, pa_btn_col = st.columns([2, 1], vertical_alignment="bottom")
                new_primary = pa_sel_col.selectbox(
                    "Gán / Đổi nick phụ trách chính",
                    options=acc_options,
                    index=cur_p_idx,
                    format_func=_fmt_acc_option,
                    key=f"qprim_{pid}",
                )
                if pa_btn_col.button("💾 Gán nick chính", key=f"qprim_btn_{pid}", use_container_width=True):
                    try:
                        db.update_project(pid, primary_account_id=new_primary or None)
                        st.toast("Đã cập nhật nick phụ trách chính.", icon="👤")
                        st.rerun()
                    except DatabaseError as exc:
                        st.error(str(exc))

                # 3. Bắt đầu ca bằng Nick chính hoặc gọi Nick chi viện (ưu tiên % token thấp nhất)
                st.divider()
                if st.button(
                    "▶️ Bắt đầu ca (Nick chính)",
                    key=f"btn_start_{pid}",
                    use_container_width=True,
                    type="primary" if not busy_accs else "secondary",
                ):
                    if not primary_acc:
                        st.warning("Dự án chưa gán **Nick chính**. Hãy chọn ở ô phía trên trước.")
                    elif primary_acc.get("status") == "cooldown":
                        rem, ready_vn = format_remaining_cooldown(primary_acc.get("ready_at"))
                        st.warning(
                            f"Nick chính **{primary_acc['label']}** đang hồi token "
                            f"(còn {rem}, sẵn sàng lúc {ready_vn} giờ VN)."
                        )
                    else:
                        try:
                            db.set_account_busy(primary_acc["id"], pid)
                            st.session_state["handoff_prompts"][pid] = {
                                "title": f"Lệnh Bắt đầu ca cho nick {primary_acc['label']}:",
                                "text": START_SHIFT_PROMPT_TEMPLATE.format(
                                    project_name=project["name"],
                                    repo=repo,
                                    branch=branch,
                                ),
                            }
                            st.toast(
                                f"Đã chuyển {primary_acc['label']} sang Đang chạy {project['name']}.",
                                icon="🔵",
                            )
                            st.rerun()
                        except DatabaseError as exc:
                            st.error(str(exc))

                if ready_accs:
                    backup_ids = [a["id"] for a in ready_accs]
                    chosen_backup_id = st.selectbox(
                        "🆘 Gọi nick chi viện / Đổi nick chạy ngay (sắp xếp % token thấp nhất)",
                        options=backup_ids,
                        format_func=lambda aid: (
                            f"🟢 {acc_map[aid]['label']} (đã dùng {token_pct_of(acc_map[aid])}% token)"
                        ),
                        key=f"backup_select_{pid}",
                    )
                    old_action = "none"
                    cooldown_minutes = 60
                    if busy_accs:
                        old_action = st.radio(
                            "Xử lý nick đang chạy cũ",
                            options=["cooldown", "ready"],
                            format_func=lambda v: (
                                "🔴 Chuyển hồi token (đặt 100%)"
                                if v == "cooldown"
                                else "🟢 Trả về Sẵn sàng"
                            ),
                            key=f"old_action_{pid}",
                            horizontal=True,
                        )
                        if old_action == "cooldown":
                            cooldown_minutes = int(
                                st.number_input(
                                    "Số phút hồi token cho nick cũ",
                                    min_value=1,
                                    max_value=1440,
                                    value=60,
                                    step=15,
                                    key=f"old_cool_min_{pid}",
                                )
                            )
                    if st.button(
                        "🔄 Xác nhận Bàn giao ca sang nick mới",
                        key=f"confirm_handoff_{pid}",
                        use_container_width=True,
                    ):
                        try:
                            for old_acc in busy_accs:
                                if old_acc["id"] == chosen_backup_id:
                                    continue
                                if old_action == "cooldown":
                                    db.set_account_cooldown(old_acc["id"], cooldown_minutes)
                                elif old_action == "ready":
                                    db.set_account_ready(old_acc["id"], reset_token=False)
                            db.set_account_busy(chosen_backup_id, pid)
                            backup_label = acc_map[chosen_backup_id]["label"]
                            st.session_state["handoff_prompts"][pid] = {
                                "title": f"Lệnh Bàn giao ca chuẩn cho nick {backup_label}:",
                                "text": HANDOFF_PROMPT,
                            }
                            st.toast(f"Đã bàn giao ca sang nick {backup_label}!", icon="🔄")
                            st.rerun()
                        except DatabaseError as exc:
                            st.error(str(exc))
                else:
                    st.caption("⚠️ Hiện không còn tài khoản nào đang Sẵn sàng để chi viện.")

                if busy_accs:
                    st.divider()
                    st.caption("✅ **Chốt ca / Giải phóng nick đang chạy:**")
                    default_end_pct = max(token_pct_of(a) for a in busy_accs)
                    end_pct = st.slider(
                        "Cập nhật % token đã dùng của nick đang chốt ca",
                        min_value=0,
                        max_value=100,
                        value=default_end_pct,
                        step=5,
                        key=f"rel_pct_{pid}",
                    )
                    release_cool_min = int(
                        st.number_input(
                            "Số phút hồi token (nếu chọn Hồi token)",
                            min_value=1,
                            max_value=1440,
                            value=60,
                            step=15,
                            key=f"rel_cool_min_{pid}",
                        )
                    )
                    rc1, rc2 = st.columns(2)
                    with rc1:
                        if st.button(
                            "🟢 Trả về Sẵn sàng",
                            key=f"btn_rel_ready_{pid}",
                            use_container_width=True,
                        ):
                            try:
                                for a in busy_accs:
                                    db.set_account_token_usage(a["id"], end_pct)
                                    db.set_account_ready(a["id"], reset_token=False)
                                st.toast("Đã chốt ca và lưu % token.", icon="🟢")
                                st.rerun()
                            except DatabaseError as exc:
                                st.error(str(exc))
                    with rc2:
                        if st.button(
                            "🔴 Chuyển hồi token",
                            key=f"btn_rel_cool_{pid}",
                            use_container_width=True,
                        ):
                            try:
                                for a in busy_accs:
                                    db.set_account_cooldown(a["id"], release_cool_min)
                                st.toast(
                                    f"Đã chuyển nick sang hồi token ({release_cool_min} phút, 100%).",
                                    icon="🔴",
                                )
                                st.rerun()
                            except DatabaseError as exc:
                                st.error(str(exc))

            # Khung copy lệnh 1-click sau khi bấm Bắt đầu ca / Bàn giao ca
            prompt_info = st.session_state["handoff_prompts"].get(pid)
            if prompt_info:
                st.markdown(f"**📋 {prompt_info['title']}**")
                st.code(prompt_info["text"], language="markdown")

            # Sửa / Xóa dự án
            with st.expander("⚙️ Sửa / Xóa dự án", expanded=False):
                with st.form(f"edit_proj_form_{pid}"):
                    ec1, ec2 = st.columns(2)
                    e_name = ec1.text_input("Tên dự án", value=project["name"])
                    e_repo = ec2.text_input("Kho GitHub", value=repo)
                    ec3, ec4 = st.columns(2)
                    e_branch = ec3.text_input("Nhánh", value=branch)
                    ws_keys = list(WORK_STATUS_META.keys())
                    e_ws = ec4.selectbox(
                        "Trạng thái công việc",
                        options=ws_keys,
                        index=ws_keys.index(work_status) if work_status in ws_keys else 0,
                        format_func=lambda s: WORK_STATUS_META[s][0],
                    )
                    ec5, ec6 = st.columns(2)
                    e_live = ec5.text_input("Link web live", value=project.get("live_url") or "")
                    cur_prim_idx = acc_options.index(primary_id) if primary_id in acc_options else 0
                    e_primary = ec6.selectbox(
                        "Nick chính",
                        options=acc_options,
                        index=cur_prim_idx,
                        format_func=_fmt_acc_option,
                    )
                    e_notes = st.text_area("Ghi chú", value=project.get("notes") or "", height=70)
                    if st.form_submit_button("💾 Cập nhật dự án", use_container_width=True):
                        try:
                            norm_e_repo = normalize_repo(e_repo)
                            db.update_project(
                                pid,
                                name=e_name,
                                github_repo=norm_e_repo,
                                branch=e_branch,
                                live_url=e_live,
                                primary_account_id=e_primary or None,
                                work_status=e_ws,
                                notes=e_notes,
                            )
                            st.success("Đã cập nhật thông tin dự án.")
                            st.rerun()
                        except (GitHubError, DatabaseError) as exc:
                            st.error(str(exc))

                if st.session_state.get("confirm_delete_project") == pid:
                    st.warning(
                        f"Bạn chắc chắn muốn xóa dự án **{project['name']}** "
                        "và toàn bộ thẻ việc Kanban của dự án này?"
                    )
                    dc1, dc2 = st.columns(2)
                    if dc1.button(
                        "🗑️ Xác nhận xóa hẳn",
                        key=f"del_proj_yes_{pid}",
                        type="primary",
                        use_container_width=True,
                    ):
                        try:
                            db.delete_project(pid)
                            st.session_state["confirm_delete_project"] = None
                            if st.session_state.get("active_project_id") == pid:
                                st.session_state["active_project_id"] = None
                            st.success("Đã xóa dự án.")
                            st.rerun()
                        except DatabaseError as exc:
                            st.error(str(exc))
                    if dc2.button("Hủy", key=f"del_proj_no_{pid}", use_container_width=True):
                        st.session_state["confirm_delete_project"] = None
                        st.rerun()
                else:
                    if st.button("🗑️ Xóa dự án này", key=f"del_proj_ask_{pid}"):
                        st.session_state["confirm_delete_project"] = pid
                        st.rerun()


# ---------------------------------------------------------------------------
# Tab 2: Bảng việc Kanban & Trí nhớ dùng chung (PLAN.md trên GitHub)
# ---------------------------------------------------------------------------
def render_tab_kanban(
    db: Database,
    gh: GitHubClient,
    active_project: Optional[dict[str, Any]],
) -> None:
    st.subheader("📋 Bảng việc Kanban & Trí nhớ dùng chung (`PLAN.md`)")
    if not active_project:
        st.info("Hãy chọn hoặc tạo một dự án ở **Tab 1** trước khi dùng bảng Kanban.")
        return

    pid = active_project["id"]
    repo = active_project["github_repo"]
    branch = active_project.get("branch") or "main"
    st.caption(
        f"Dự án đang chọn: **{active_project['name']}** · "
        f"Kho: `{repo}` (nhánh `{branch}`)"
    )

    try:
        tasks = db.list_tasks(pid)
    except DatabaseError as exc:
        st.error(str(exc))
        return

    if tasks:
        done_n = sum(1 for t in tasks if t.get("status") == "done")
        pct = int(round((done_n / len(tasks)) * 100))
        st.caption(f"Tiến độ dự án: **{done_n}/{len(tasks)}** việc hoàn thành (**{pct}%**)")
        st.progress(done_n / len(tasks))

    with st.expander("➕ Thêm thẻ việc mới", expanded=False):
        with st.form(f"add_task_form_{pid}", clear_on_submit=True):
            tc1, tc2 = st.columns([2, 1])
            t_title = tc1.text_input("Tiêu đề công việc *", placeholder="VD: Thêm chức năng xuất Excel")
            t_status = tc2.selectbox(
                "Cột ban đầu",
                options=["todo", "doing", "done"],
                format_func=lambda s: {
                    "todo": "📋 Cần làm",
                    "doing": "⚡ Đang làm",
                    "done": "✅ Đã xong",
                }[s],
            )
            t_desc = st.text_area(
                "Mô tả chi tiết",
                placeholder="Ghi rõ yêu cầu, file liên quan hoặc tiêu chí hoàn thành...",
                height=75,
            )
            if st.form_submit_button("➕ Thêm vào bảng Kanban", type="primary", use_container_width=True):
                try:
                    db.create_task(pid, t_title, t_desc, t_status)
                    st.toast("Đã thêm thẻ việc mới!", icon="✅")
                    st.rerun()
                except DatabaseError as exc:
                    st.error(str(exc))

    # 3 cột Kanban (KHÔNG nested st.columns bên trong thẻ để tránh vỡ giao diện)
    columns_meta = [
        ("todo", "📋 Cần làm", None, "doing"),
        ("doing", "⚡ Đang làm", "todo", "done"),
        ("done", "✅ Đã xong", "doing", None),
    ]
    label_short = {"todo": "Cần làm", "doing": "Đang làm", "done": "Đã xong"}
    ui_cols = st.columns(3)

    for ui_col, (status_key, heading, prev_status, next_status) in zip(ui_cols, columns_meta):
        col_tasks = [t for t in tasks if t.get("status") == status_key]
        with ui_col:
            st.markdown(f"#### {heading} ({len(col_tasks)})")
            if not col_tasks:
                st.caption("_Chưa có đầu việc._")
                continue

            for task in col_tasks:
                tid = task["id"]
                with st.container(border=True):
                    st.markdown(f"**{task['title']}**")
                    if task.get("description"):
                        st.caption(task["description"])

                    if next_status and st.button(
                        f"➡️ Sang {label_short[next_status]}",
                        key=f"move_next_{tid}",
                        use_container_width=True,
                    ):
                        try:
                            db.update_task(tid, status=next_status)
                            st.rerun()
                        except DatabaseError as exc:
                            st.error(str(exc))
                    if prev_status and st.button(
                        f"⬅️ Về {label_short[prev_status]}",
                        key=f"move_prev_{tid}",
                        use_container_width=True,
                    ):
                        try:
                            db.update_task(tid, status=prev_status)
                            st.rerun()
                        except DatabaseError as exc:
                            st.error(str(exc))

                    with st.expander("Sửa / Xóa"):
                        with st.form(f"edit_task_{tid}"):
                            nt = st.text_input("Tiêu đề", value=task["title"])
                            nd = st.text_area("Mô tả", value=task.get("description") or "", height=70)
                            if st.form_submit_button("💾 Lưu", use_container_width=True):
                                try:
                                    db.update_task(tid, title=nt, description=nd)
                                    st.toast("Đã cập nhật thẻ việc.", icon="💾")
                                    st.rerun()
                                except DatabaseError as exc:
                                    st.error(str(exc))

                        if st.session_state.get("confirm_delete_task") == tid:
                            if st.button(
                                "🗑️ Xác nhận xóa hẳn",
                                key=f"del_t_yes_{tid}",
                                type="primary",
                                use_container_width=True,
                            ):
                                try:
                                    db.delete_task(tid)
                                    st.session_state["confirm_delete_task"] = None
                                    st.rerun()
                                except DatabaseError as exc:
                                    st.error(str(exc))
                            if st.button("Hủy", key=f"del_t_no_{tid}", use_container_width=True):
                                st.session_state["confirm_delete_task"] = None
                                st.rerun()
                        else:
                            if st.button("🗑️ Xóa thẻ", key=f"del_t_ask_{tid}", use_container_width=True):
                                st.session_state["confirm_delete_task"] = tid
                                st.rerun()

    st.divider()
    st.markdown("### 🔄 Đồng bộ `PLAN.md` trực tiếp lên GitHub")

    if st.button(
        "🚀 Đẩy bảng Kanban thành PLAN.md lên GitHub",
        type="primary",
        use_container_width=True,
    ):
        with st.spinner("Đang tạo Markdown và commit PLAN.md lên GitHub..."):
            try:
                plan_text = build_plan_markdown(
                    active_project,
                    tasks,
                    updated_vn_str=to_vn_str(now_utc()),
                )
                result = gh.upsert_file(
                    repo=repo,
                    content=plan_text,
                    path="PLAN.md",
                    branch=branch,
                )
                queue_plan_editor_value(pid, plan_text)
                st.success(
                    f"Đã đẩy `PLAN.md` lên `{repo}` (commit `{result['commit_sha']}`). "
                    f"[Xem file trên GitHub]({result['html_url']})"
                )
                st.rerun()
            except GitHubError as exc:
                st.error(str(exc))

    st.markdown("**📋 Lệnh nhanh dán cho Antigravity sau khi cập nhật `PLAN.md`:**")
    st.code(AFTER_PLAN_UPDATE_PROMPT, language="markdown")

    st.markdown("### 📝 Xem & Sửa trực tiếp `PLAN.md` trên GitHub")
    apply_pending_plan_editor_value(pid)

    if st.button("📥 Tải PLAN.md từ GitHub", use_container_width=True):
        with st.spinner("Đang đọc PLAN.md từ GitHub..."):
            try:
                content, sha = gh.get_file_content(repo, "PLAN.md", branch)
                if content is None:
                    st.warning(
                        "Kho GitHub chưa có file `PLAN.md`. "
                        "Bạn có thể bấm nút **Đẩy bảng Kanban thành PLAN.md** ở trên để tạo mới."
                    )
                else:
                    queue_plan_editor_value(pid, content)
                    st.toast(f"Đã tải PLAN.md (sha: {sha[:7] if sha else '—'}).", icon="📥")
                    st.rerun()
            except GitHubError as exc:
                st.error(str(exc))

    editor_content = st.text_area(
        "Nội dung PLAN.md (Markdown UTF-8)",
        key=f"plan_editor_{pid}",
        height=280,
        placeholder="Nhấn 'Tải PLAN.md từ GitHub' hoặc 'Đẩy bảng Kanban thành PLAN.md' để bắt đầu...",
    )

    if st.button("💾 Lưu & Đẩy PLAN.md lên GitHub", use_container_width=True):
        if not (editor_content or "").strip():
            st.warning("Nội dung PLAN.md đang trống. Hãy nhập nội dung trước khi lưu.")
        else:
            with st.spinner("Đang commit bản sửa PLAN.md lên GitHub..."):
                try:
                    res = gh.upsert_file(
                        repo=repo,
                        content=editor_content,
                        path="PLAN.md",
                        branch=branch,
                        commit_message=f"docs: chỉnh sửa trực tiếp PLAN.md ({to_vn_str(now_utc())})",
                    )
                    st.success(
                        f"Đã lưu `PLAN.md` lên GitHub (commit `{res['commit_sha']}`). "
                        f"[Xem trên GitHub]({res['html_url']})"
                    )
                except GitHubError as exc:
                    st.error(str(exc))


# ---------------------------------------------------------------------------
# Tab 3: Kho Tài khoản, % Token & Gán/Đổi dự án nhanh
# ---------------------------------------------------------------------------
def render_tab_accounts(
    db: Database,
    projects: list[dict[str, Any]],
    accounts: list[dict[str, Any]],
) -> None:
    st.subheader("👥 Kho Tài khoản, `% Token` & Gán Dự án")
    st.caption(
        "Theo dõi % token đã dùng của từng tài khoản, tự động đặt 100% khi báo hết token "
        "và tự reset về 0% khi hết giờ hồi (UTC+7). Có thể gán/đổi dự án ngay trên từng nick."
    )

    proj_map = {p["id"]: p for p in projects}
    proj_ids = [p["id"] for p in projects]

    with st.expander("➕ Thêm tài khoản Google mới", expanded=not bool(accounts)):
        with st.form("create_account_form", clear_on_submit=True):
            ac1, ac2 = st.columns(2)
            a_label = ac1.text_input("Tên gợi nhớ *", placeholder="VD: Nick 01 (Pro)")
            a_email = ac2.text_input("Email ghi chú", placeholder="nick01@gmail.com")
            ac3, ac4 = st.columns([0.8, 1.8])
            a_color = ac3.color_picker("Màu nhãn", value="#22c55e")
            a_pct = ac4.slider("% token đang sử dụng ban đầu", min_value=0, max_value=100, value=0, step=5)
            a_note = st.text_input(
                "Ghi chú chu kỳ reset (tùy chọn)",
                placeholder="VD: Reset sau 5h hoặc reset lúc 22:00",
            )
            if st.form_submit_button("💾 Thêm tài khoản", type="primary", use_container_width=True):
                try:
                    db.create_account(
                        a_label,
                        a_email,
                        a_color,
                        token_used_pct=a_pct,
                        token_note=a_note,
                    )
                    st.success(f"Đã thêm tài khoản **{a_label.strip()}**.")
                    st.rerun()
                except DatabaseError as exc:
                    st.error(str(exc))

    if not accounts:
        st.info("Chưa có tài khoản nào trong kho. Hãy thêm tài khoản ở khung bên trên.")
        return

    avg_pct = int(round(sum(token_pct_of(a) for a in accounts) / len(accounts)))
    st.markdown(
        f"""
        <div class="ag-kpi-grid">
            <div class="ag-kpi-card">
                <div class="ag-kpi-val">{len(accounts)}</div>
                <div class="ag-kpi-lbl">👥 Tổng tài khoản</div>
            </div>
            <div class="ag-kpi-card">
                <div class="ag-kpi-val" style="color:#16a34a;">{sum(1 for a in accounts if a.get('status') == 'ready')}</div>
                <div class="ag-kpi-lbl">🟢 Sẵn sàng</div>
            </div>
            <div class="ag-kpi-card">
                <div class="ag-kpi-val" style="color:#2563eb;">{sum(1 for a in accounts if a.get('status') == 'busy')}</div>
                <div class="ag-kpi-lbl">🔵 Đang chạy</div>
            </div>
            <div class="ag-kpi-card">
                <div class="ag-kpi-val" style="color:#dc2626;">{sum(1 for a in accounts if a.get('status') == 'cooldown')}</div>
                <div class="ag-kpi-lbl">🔴 Đang hồi token</div>
            </div>
            <div class="ag-kpi-card">
                <div class="ag-kpi-val" style="color:{token_bar_color(avg_pct)};">{avg_pct}%</div>
                <div class="ag-kpi-lbl">🔋 TB token đã dùng</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    for acc in accounts:
        aid = acc["id"]
        status = acc.get("status") or "ready"
        color = acc.get("color") or "#22c55e"
        email = acc.get("email") or ""
        cur_pid = acc.get("current_project_id")
        cur_proj_name = proj_map[cur_pid]["name"] if cur_pid in proj_map else "Dự án khác"
        pct = token_pct_of(acc)
        token_note = str(acc.get("token_note") or "").strip()

        with st.container(border=True):
            if status == "ready":
                pill_html = '<span class="ag-pill ag-pill-ready">🟢 Sẵn sàng</span>'
            elif status == "busy":
                pill_html = f'<span class="ag-pill ag-pill-busy">🔵 Đang chạy {esc(cur_proj_name)}</span>'
            else:
                remaining, ready_hhmm = format_remaining_cooldown(acc.get("ready_at"))
                pill_html = (
                    f'<span class="ag-pill ag-pill-cooldown">'
                    f'🔴 Hồi token (còn {esc(remaining)} — xong {esc(ready_hhmm)} giờ VN)</span>'
                )

            email_html = f'<div class="ag-muted">✉️ {esc(email)}</div>' if email else ""
            st.markdown(
                f"""
                <div class="ag-card-header">
                    <div>
                        <div class="ag-card-title">
                            <span class="ag-dot" style="background-color:{esc(color)};"></span>{esc(acc['label'])}
                        </div>
                        {email_html}
                    </div>
                    <div>{pill_html}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            # Thanh % token đang sử dụng
            st.markdown(render_token_bar_html(pct, token_note), unsafe_allow_html=True)

            # Chỉnh nhanh % token 1-click (hàng phẳng 5 cột, KHÔNG lồng)
            t1, t2, t3, t4, t5 = st.columns(5)
            for col_t, val in ((t1, 0), (t2, 25), (t3, 50), (t4, 75), (t5, 100)):
                with col_t:
                    if st.button(
                        f"{val}%",
                        key=f"pct_{val}_{aid}",
                        use_container_width=True,
                        type="primary" if pct == val else "secondary",
                    ):
                        try:
                            db.set_account_token_usage(aid, val)
                            st.toast(f"{acc['label']}: đã đặt mức dùng {val}%.", icon="🔋")
                            st.rerun()
                        except DatabaseError as exc:
                            st.error(str(exc))

            # Gán / Đổi dự án trực tiếp ngay trên thẻ tài khoản
            if projects:
                asg_col, asg_btn = st.columns([2, 1], vertical_alignment="bottom")
                default_proj_idx = proj_ids.index(cur_pid) if cur_pid in proj_ids else 0
                chosen_pid = asg_col.selectbox(
                    "Gán / Đổi dự án cho tài khoản này",
                    options=proj_ids,
                    index=default_proj_idx,
                    format_func=lambda p_id: proj_map[p_id]["name"],
                    key=f"acc_assign_proj_{aid}",
                )
                if asg_btn.button(
                    "🔵 Gán chạy dự án",
                    key=f"acc_assign_btn_{aid}",
                    use_container_width=True,
                ):
                    try:
                        db.set_account_busy(aid, chosen_pid)
                        st.toast(
                            f"Đã gán {acc['label']} chạy dự án {proj_map[chosen_pid]['name']}.",
                            icon="🔵",
                        )
                        st.rerun()
                    except DatabaseError as exc:
                        st.error(str(exc))

            # Báo hết token (tự đặt 100%)
            st.caption("⏱️ **Báo hết token (tự đặt 100% và hẹn giờ tự mở khóa):**")
            q1, q2, q3, q4 = st.columns(4)
            for col_btn, label_txt, mins in (
                (q1, "30 phút", 30),
                (q2, "60 phút", 60),
                (q3, "90 phút", 90),
                (q4, "3 giờ", 180),
            ):
                with col_btn:
                    if st.button(label_txt, key=f"cool_{mins}_{aid}", use_container_width=True):
                        try:
                            db.set_account_cooldown(aid, mins)
                            st.toast(f"{acc['label']}: hồi token {label_txt} (100%).", icon="🔴")
                            st.rerun()
                        except DatabaseError as exc:
                            st.error(str(exc))

            cm_col, cm_btn = st.columns([1.4, 1], vertical_alignment="bottom")
            custom_min = cm_col.number_input(
                "Số phút hồi token tùy chỉnh",
                min_value=1,
                max_value=1440,
                value=45,
                step=15,
                label_visibility="collapsed",
                key=f"custom_min_{aid}",
            )
            if cm_btn.button("⏱️ Đặt phút hồi", key=f"set_custom_{aid}", use_container_width=True):
                try:
                    db.set_account_cooldown(aid, int(custom_min))
                    st.toast(f"{acc['label']}: hồi token {int(custom_min)} phút.", icon="🔴")
                    st.rerun()
                except DatabaseError as exc:
                    st.error(str(exc))

            # Nút mở khóa sớm / giải phóng
            if status == "cooldown":
                if st.button(
                    "🟢 Mở khóa sớm (đưa về Sẵn sàng & reset 0% token)",
                    key=f"unlock_{aid}",
                    use_container_width=True,
                ):
                    try:
                        db.set_account_ready(aid, reset_token=True)
                        st.toast(f"Đã mở khóa sớm & reset 0% token cho {acc['label']}!", icon="🟢")
                        st.rerun()
                    except DatabaseError as exc:
                        st.error(str(exc))
            elif status == "busy":
                if st.button(
                    "🟢 Giải phóng khỏi dự án (giữ nguyên % token đã dùng)",
                    key=f"free_{aid}",
                    use_container_width=True,
                ):
                    try:
                        db.set_account_ready(aid, reset_token=False)
                        st.toast(f"Đã đưa {acc['label']} về Sẵn sàng.", icon="🟢")
                        st.rerun()
                    except DatabaseError as exc:
                        st.error(str(exc))

            # Chỉnh chi tiết % token, ghi chú & Sửa/Xóa tài khoản
            with st.expander("⚙️ Chỉnh chi tiết % Token / Sửa / Xóa tài khoản", expanded=False):
                with st.form(f"edit_acc_{aid}"):
                    ec1, ec2 = st.columns(2)
                    el = ec1.text_input("Tên gợi nhớ", value=acc["label"])
                    ee = ec2.text_input("Email ghi chú", value=email)
                    ec3, ec4 = st.columns([0.8, 1.8])
                    ecol = ec3.color_picker("Màu nhãn", value=color)
                    epct = ec4.slider("% token đã sử dụng", min_value=0, max_value=100, value=pct, step=1)
                    enote = st.text_input("Ghi chú chu kỳ reset / hạn mức", value=token_note)
                    if st.form_submit_button("💾 Cập nhật tài khoản", use_container_width=True):
                        try:
                            db.update_account(
                                aid,
                                label=el,
                                email=ee,
                                color=ecol,
                                token_used_pct=epct,
                                token_note=enote,
                            )
                            st.success("Đã cập nhật tài khoản.")
                            st.rerun()
                        except DatabaseError as exc:
                            st.error(str(exc))

                if st.session_state.get("confirm_delete_account") == aid:
                    st.warning(f"Xác nhận xóa tài khoản **{acc['label']}** khỏi kho?")
                    dc1, dc2 = st.columns(2)
                    if dc1.button(
                        "🗑️ Xóa hẳn",
                        key=f"del_acc_yes_{aid}",
                        type="primary",
                        use_container_width=True,
                    ):
                        try:
                            db.delete_account(aid)
                            st.session_state["confirm_delete_account"] = None
                            st.rerun()
                        except DatabaseError as exc:
                            st.error(str(exc))
                    if dc2.button("Hủy", key=f"del_acc_no_{aid}", use_container_width=True):
                        st.session_state["confirm_delete_account"] = None
                        st.rerun()
                else:
                    if st.button("🗑️ Xóa tài khoản này", key=f"del_acc_ask_{aid}"):
                        st.session_state["confirm_delete_account"] = aid
                        st.rerun()


# ---------------------------------------------------------------------------
# Tab 4: Phòng Giám đốc AI (Tự xoay vòng Gemini API Key, hỗ trợ AQ.)
# ---------------------------------------------------------------------------
def render_key_diagnostic_box(diag: dict[str, Any]) -> None:
    """Hiển thị kết quả chẩn đoán chi tiết của 1 Gemini API Key (đã che kín key)."""
    if diag.get("ok"):
        st.success(diag.get("verdict", "Key hoạt động tốt."))
    else:
        st.error(diag.get("verdict", "Chưa gọi được Gemini qua key này."))

    st.caption(f"Định dạng: **{diag.get('format', '—')}** · Key: `{diag.get('key_masked', '***')}`")
    modes = diag.get("modes") or []
    if modes:
        st.markdown("**Kiểm tra endpoint:**")
        for m in modes:
            icon = "✅" if m.get("ok") else "❌"
            st.caption(f"{icon} **{m.get('mode')}**: {m.get('detail')}")

    discovered = diag.get("discovered_models") or []
    if discovered:
        st.caption(
            f"**Model Gemini tìm thấy ({len(discovered)}):** "
            + ", ".join(f"`{m}`" for m in discovered[:10])
        )

    probes = diag.get("probes") or []
    if probes:
        st.markdown("**Kết quả thử gọi từng model:**")
        for p in probes:
            icon = "✅" if p.get("ok") else "❌"
            st.caption(f"{icon} `{p.get('model')}` ({p.get('mode')}): {p.get('detail')}")


def render_tab_ai_director(
    db: Database,
    gh: GitHubClient,
    gemini_keys: list[str],
    db_gemini_keys: list[dict[str, Any]],
    secrets_gemini_keys: list[str],
    active_project: Optional[dict[str, Any]],
) -> None:
    st.subheader("🧠 Phòng Giám đốc AI")
    selected_model = st.session_state.get("selected_model", AI_MODELS[0])
    diag_results = st.session_state.setdefault("key_diag_results", {})

    # Quản lý Kho Gemini API Key: giữ nguyên key Secrets làm gốc, thêm key Web bổ sung khi cần
    with st.expander(
        f"🔑 Quản lý & Chẩn đoán Gemini API Key ({len(gemini_keys)} key đang bật)",
        expanded=not bool(gemini_keys),
    ):
        st.caption(
            "Giữ nguyên key đã cài trong **Streamlit Secrets** làm gốc; chỉ cần thêm key mới "
            "trên Web khi bạn muốn xoay vòng thêm hạn mức. Mọi key luôn được che kín trên màn hình."
        )

        # Nút kiểm tra nhanh toàn bộ key (Secrets + Web đang bật) trong 1 lần bấm
        if secrets_gemini_keys or db_gemini_keys:
            if st.button(
                "🧪 Kiểm tra nhanh tất cả Key (Secrets + Web)",
                key="btn_diag_all_keys",
                use_container_width=True,
                type="primary",
            ):
                ok_count = 0
                total_checked = 0
                first_working_model: Optional[str] = None
                with st.spinner("Đang kiểm tra lần lượt từng key (ưu tiên Vertex AI Express Mode cho AQ.)..."):
                    for s_idx, s_key in enumerate(secrets_gemini_keys, start=1):
                        total_checked += 1
                        diag = diagnose_api_key(s_key)
                        diag_results[f"sec_{s_idx}"] = diag
                        if diag.get("ok"):
                            ok_count += 1
                            if not first_working_model and diag.get("working_model"):
                                first_working_model = diag["working_model"]
                    for krow in db_gemini_keys:
                        if not krow.get("is_active", True):
                            continue
                        total_checked += 1
                        diag = diagnose_api_key(krow.get("api_key") or "")
                        diag_results[krow["id"]] = diag
                        if diag.get("ok"):
                            ok_count += 1
                            if not first_working_model and diag.get("working_model"):
                                first_working_model = diag["working_model"]
                if first_working_model:
                    opts = st.session_state.get("available_ai_models") or list(AI_MODELS)
                    if first_working_model not in opts:
                        st.session_state["available_ai_models"] = [first_working_model] + opts
                    st.session_state["selected_model"] = first_working_model
                st.toast(f"Hoàn tất kiểm tra: {ok_count}/{total_checked} key hoạt động tốt!", icon="🧪")
                st.rerun()

        # 1. Khu vực Key đang có sẵn trong Streamlit Secrets + nút Chẩn đoán chi tiết
        if secrets_gemini_keys:
            st.markdown(f"**🔒 Key đang có sẵn trong Streamlit Secrets ({len(secrets_gemini_keys)} key):**")
            use_sec = st.toggle(
                "Giữ bật nhóm key từ Streamlit Secrets",
                value=st.session_state.get("use_secrets_gemini_keys", True),
                key="toggle_use_secrets_keys",
                help="Giữ nguyên mặc định BẬT. Chỉ tắt tạm khi muốn ép dùng riêng key bổ sung trên Web.",
            )
            if use_sec != st.session_state.get("use_secrets_gemini_keys", True):
                st.session_state["use_secrets_gemini_keys"] = use_sec
                st.rerun()

            for s_idx, s_key in enumerate(secrets_gemini_keys, start=1):
                s_slot = f"sec_{s_idx}"
                with st.container(border=True):
                    st.markdown(
                        f"**Secrets Key #{s_idx}** · `{esc(mask_api_key(s_key))}`"
                    )
                    if st.button(
                        "🔬 Chẩn đoán chi tiết Key này",
                        key=f"diag_{s_slot}",
                        use_container_width=True,
                    ):
                        with st.spinner("Đang kiểm tra cả 2 chế độ endpoint & nhiều model nhẹ..."):
                            diag = diagnose_api_key(s_key)
                            diag_results[s_slot] = diag
                            if diag.get("ok") and diag.get("working_model"):
                                wm = diag["working_model"]
                                opts = st.session_state.get("available_ai_models") or list(AI_MODELS)
                                if wm not in opts:
                                    st.session_state["available_ai_models"] = [wm] + opts
                                st.session_state["selected_model"] = wm
                            st.rerun()
                    if s_slot in diag_results:
                        render_key_diagnostic_box(diag_results[s_slot])
            st.divider()

        # 2. Thêm key bổ sung trên Web (tùy chọn, lưu bảng gemini_keys có RLS)
        st.markdown("**➕ Thêm key bổ sung trên Web (nếu cần xoay vòng thêm):**")
        with st.form("add_single_gemini_key_form", clear_on_submit=True):
            kc1, kc2 = st.columns([1.2, 1.8])
            k_label = kc1.text_input(
                "Tên gợi nhớ",
                placeholder="VD: Nick 02 - bongtombi008",
            )
            k_value = kc2.text_input(
                "Gemini API Key *",
                type="password",
                placeholder="Dán key dạng AQ.... hoặc AIza...",
            )
            k_note = st.text_input(
                "Ghi chú (tùy chọn)",
                placeholder="VD: Key free AI Studio, reset 14h VN",
            )
            if st.form_submit_button("💾 Thêm key bổ sung", type="primary", use_container_width=True):
                try:
                    db.create_gemini_key(api_key=k_value, label=k_label, notes=k_note)
                    st.toast("Đã lưu Gemini API Key bổ sung lên Supabase!", icon="🔑")
                    st.rerun()
                except DatabaseError as exc:
                    st.error(str(exc))

        with st.form("add_bulk_gemini_keys_form", clear_on_submit=True):
            bulk_prefix = st.text_input(
                "Tiền tố tên khi dán nhiều key",
                value="Key Web",
            )
            bulk_text = st.text_area(
                "Hoặc dán nhiều key cùng lúc (mỗi dòng 1 key hoặc cách nhau dấu phẩy)",
                placeholder="AQ.key_1\nAQ.key_2\nAIza_key_3",
                height=85,
            )
            if st.form_submit_button("📥 Thêm hàng loạt (tự lọc trùng)", use_container_width=True):
                parsed = parse_api_keys(bulk_text)
                if not parsed:
                    st.warning("Chưa phát hiện key nào hợp lệ trong ô nhập.")
                else:
                    try:
                        inserted = db.create_gemini_keys_bulk(parsed, label_prefix=bulk_prefix)
                        st.success(f"Đã thêm mới **{len(inserted)}** key (bỏ qua key trùng nếu có).")
                        st.rerun()
                    except DatabaseError as exc:
                        st.error(str(exc))

        if db_gemini_keys:
            st.divider()
            st.markdown(f"**📋 Danh sách {len(db_gemini_keys)} key bổ sung đã lưu trên Web:**")
            test_results = st.session_state.get("key_test_results") or {}
            for krow in db_gemini_keys:
                kid = krow["id"]
                klabel = krow.get("label") or "Key Web"
                kmask = mask_api_key(krow.get("api_key") or "")
                kactive = bool(krow.get("is_active", True))
                knote = str(krow.get("notes") or "").strip()
                k_pill = (
                    '<span class="ag-pill ag-pill-ready">🟢 Đang bật</span>'
                    if kactive
                    else '<span class="ag-pill ag-ws-paused">⏸️ Đang tắt</span>'
                )
                note_html = f'<div class="ag-muted">📝 {esc(knote)}</div>' if knote else ""
                with st.container(border=True):
                    st.markdown(
                        f"""
                        <div class="ag-card-header">
                            <div>
                                <div class="ag-card-title">{esc(klabel)}</div>
                                <div class="ag-muted"><code>{esc(kmask)}</code></div>
                                {note_html}
                            </div>
                            <div>{k_pill}</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                    kb1, kb2, kb3 = st.columns(3)
                    with kb1:
                        if st.button("🔬 Chẩn đoán", key=f"k_test_{kid}", use_container_width=True):
                            with st.spinner(f"Đang chẩn đoán chi tiết {klabel}..."):
                                diag = diagnose_api_key(krow.get("api_key") or "")
                                diag_results[kid] = diag
                                if diag.get("ok") and diag.get("working_model"):
                                    wm = diag["working_model"]
                                    opts = st.session_state.get("available_ai_models") or list(AI_MODELS)
                                    if wm not in opts:
                                        st.session_state["available_ai_models"] = [wm] + opts
                                    st.session_state["selected_model"] = wm
                                st.rerun()
                    with kb2:
                        btn_txt = "⏸️ Tạm tắt" if kactive else "▶️ Bật lại"
                        if st.button(btn_txt, key=f"k_toggle_{kid}", use_container_width=True):
                            try:
                                db.set_gemini_key_active(kid, not kactive)
                                st.rerun()
                            except DatabaseError as exc:
                                st.error(str(exc))
                    with kb3:
                        if st.button("🗑️ Xóa", key=f"k_del_{kid}", use_container_width=True):
                            try:
                                db.delete_gemini_key(kid)
                                diag_results.pop(kid, None)
                                st.toast(f"Đã xóa {klabel}.", icon="🗑️")
                                st.rerun()
                            except DatabaseError as exc:
                                st.error(str(exc))

                    if kid in diag_results:
                        render_key_diagnostic_box(diag_results[kid])
        else:
            st.caption("_Chưa có key bổ sung nào được thêm trên Web (vẫn giữ nguyên key từ Secrets)._")

    if not active_project:
        st.info("Hãy chọn hoặc tạo một dự án ở **Tab 1** trước khi trao đổi với Giám đốc AI.")
        return

    if not gemini_keys:
        st.warning(
            "Hiện chưa có Gemini API Key nào đang bật. Hãy thêm ít nhất 1 key ở khung "
            "**🔑 Quản lý Kho Gemini API Key** phía trên (hoặc bật lại key từ Streamlit Secrets)."
        )
        return

    pid = active_project["id"]
    repo = active_project["github_repo"]
    branch = active_project.get("branch") or "main"

    use_context = st.toggle(
        "Tự động đọc bối cảnh dự án từ GitHub (PLAN.md + cây thư mục)",
        value=st.session_state.get("ai_use_context", True),
    )
    st.session_state["ai_use_context"] = use_context

    ctrl1, ctrl2 = st.columns(2)
    with ctrl1:
        if use_context and st.button("🔄 Nạp lại bối cảnh GitHub", use_container_width=True):
            with st.spinner("Đang đọc PLAN.md và cây thư mục từ GitHub..."):
                ctx = gh.get_project_context(repo, branch, max_paths=150)
                st.session_state["ai_contexts"][pid] = ctx
                st.toast("Đã cập nhật bối cảnh GitHub mới nhất!", icon="🔄")
    with ctrl2:
        if st.button("🗑️ Xóa cuộc trò chuyện", use_container_width=True):
            st.session_state["ai_chats"][pid] = []
            st.rerun()

    project_ctx: Optional[dict[str, Any]] = None
    if use_context:
        if pid not in st.session_state["ai_contexts"]:
            with st.spinner("Đang nạp bối cảnh dự án từ GitHub..."):
                st.session_state["ai_contexts"][pid] = gh.get_project_context(
                    repo, branch, max_paths=150
                )
        project_ctx = st.session_state["ai_contexts"].get(pid)

    current_key_num = (st.session_state.get("gemini_key_index", 0) % len(gemini_keys)) + 1
    ctx_summary = "Tắt bối cảnh GitHub"
    if use_context and project_ctx:
        plan_state = "có PLAN.md" if project_ctx.get("plan_md") else "chưa có PLAN.md"
        tree_len = len(project_ctx.get("tree") or [])
        ctx_summary = (
            f"Đã nạp bối cảnh GitHub ({plan_state}, {tree_len} tệp nguồn, "
            f"lúc {project_ctx.get('loaded_at_vn', '—')})"
        )

    st.caption(
        f"Dự án: **{active_project['name']}** · Model: `{selected_model}` · "
        f"Đang dùng **Key #{current_key_num}/{len(gemini_keys)}** (tự xoay vòng) · "
        f"{ctx_summary}"
    )
    if use_context and project_ctx and project_ctx.get("errors"):
        with st.expander("⚠️ Một số phần bối cảnh GitHub chưa đọc được"):
            for err in project_ctx["errors"]:
                st.caption(f"- {err}")

    st.divider()

    history: list[dict[str, Any]] = st.session_state["ai_chats"].setdefault(pid, [])
    if not history:
        st.info(
            "👋 Xin chào! Hãy hỏi Giám đốc AI về kiến trúc, cách sửa lỗi, lộ trình tính năng "
            "hoặc yêu cầu lập danh sách đầu việc cho dự án đang chọn."
        )

    for idx, msg in enumerate(history):
        role = msg.get("role", "user")
        content = msg.get("content", "")
        with st.chat_message(role):
            st.markdown(content)
            if role == "assistant":
                meta_parts = []
                if msg.get("key_used"):
                    meta_parts.append(f"Key #{msg['key_used']}/{len(gemini_keys)}")
                if msg.get("model"):
                    meta_parts.append(msg["model"])
                if meta_parts:
                    st.caption(" · ".join(meta_parts))

                b1, b2 = st.columns(2)
                with b1:
                    if st.button(
                        "➕ Tách thành thẻ việc Kanban",
                        key=f"ai_kanban_{pid}_{idx}",
                        use_container_width=True,
                    ):
                        with st.spinner("Đang nhờ Gemini tách đầu việc dạng JSON và lưu lên Supabase..."):
                            try:
                                director = AIDirector(
                                    gemini_keys,
                                    start_index=st.session_state.get("gemini_key_index", 0),
                                )
                                extracted, used_k, new_idx = director.extract_kanban_tasks(
                                    content,
                                    model=selected_model,
                                )
                                st.session_state["gemini_key_index"] = new_idx
                                if not extracted:
                                    st.warning(
                                        "Không tìm thấy đầu việc rõ ràng nào để tách. "
                                        "Hãy yêu cầu AI liệt kê cụ thể từng việc."
                                    )
                                else:
                                    inserted = db.create_tasks_bulk(pid, extracted)
                                    st.success(
                                        f"Đã thêm **{len(inserted)}** thẻ việc vào cột "
                                        f"**Cần làm** (dùng Key #{used_k}). Mở **Tab 2** để xem!"
                                    )
                            except (AIDirectorError, DatabaseError) as exc:
                                st.error(str(exc))

                with b2:
                    if st.button(
                        "📝 Ghi nối vào PLAN.md trên GitHub",
                        key=f"ai_append_plan_{pid}_{idx}",
                        use_container_width=True,
                    ):
                        with st.spinner("Đang tải PLAN.md, ghi nối nội dung và commit lên GitHub..."):
                            try:
                                res = gh.append_to_plan(
                                    repo=repo,
                                    addition_markdown=content,
                                    branch=branch,
                                    header_label="Ghi chú từ Phòng Giám đốc AI",
                                )
                                refreshed_plan, _ = gh.get_file_content(repo, "PLAN.md", branch)
                                if refreshed_plan is not None:
                                    queue_plan_editor_value(pid, refreshed_plan)
                                    if pid in st.session_state["ai_contexts"]:
                                        st.session_state["ai_contexts"][pid]["plan_md"] = refreshed_plan
                                st.success(
                                    f"Đã ghi nối vào `PLAN.md` (commit `{res['commit_sha']}`). "
                                    f"[Xem trên GitHub]({res['html_url']})"
                                )
                            except GitHubError as exc:
                                st.error(str(exc))

    user_prompt = st.chat_input(
        "Nhập câu hỏi, yêu cầu thiết kế hoặc kế hoạch cần trao đổi với Giám đốc AI..."
    )
    if user_prompt:
        system_instruction = AIDirector.build_system_instruction(
            project=active_project,
            plan_md=project_ctx.get("plan_md") if project_ctx else None,
            repo_tree=project_ctx.get("tree") if project_ctx else None,
        )

        with st.chat_message("user"):
            st.markdown(user_prompt)

        with st.chat_message("assistant"):
            with st.spinner("Giám đốc AI đang suy nghĩ (tự xoay vòng key nếu cần)..."):
                try:
                    director = AIDirector(
                        gemini_keys,
                        start_index=st.session_state.get("gemini_key_index", 0),
                    )
                    reply, used_k, new_idx = director.chat(
                        history=history,
                        user_message=user_prompt,
                        model=selected_model,
                        system_instruction=system_instruction,
                    )
                    st.session_state["gemini_key_index"] = new_idx
                    history.append({"role": "user", "content": user_prompt})
                    history.append(
                        {
                            "role": "assistant",
                            "content": reply,
                            "key_used": used_k,
                            "model": director.last_model_used or selected_model,
                        }
                    )
                    st.rerun()
                except AIDirectorError as exc:
                    st.error(str(exc))


# ---------------------------------------------------------------------------
# Luồng chạy chính
# ---------------------------------------------------------------------------
def main() -> None:
    init_session_defaults()

    secrets_cfg, missing_keys = load_app_secrets()
    if secrets_cfg is None:
        render_missing_secrets_guide(missing_keys)
        st.stop()

    if not st.session_state.get("authenticated", False):
        render_login_gate(secrets_cfg["APP_PASSWORD"])
        st.stop()

    try:
        db = Database(secrets_cfg["SUPABASE_URL"], secrets_cfg["SUPABASE_KEY"])
    except DatabaseError as exc:
        st.error(str(exc))
        st.stop()

    try:
        gh = GitHubClient(secrets_cfg["GITHUB_TOKEN"])
    except GitHubError as exc:
        st.error(str(exc))
        st.stop()

    secrets_gemini_keys: list[str] = secrets_cfg["GEMINI_API_KEYS"]

    try:
        unlocked_count = db.release_expired_cooldowns()
        if unlocked_count > 0:
            st.toast(
                f"Đã tự động mở khóa {unlocked_count} tài khoản hết hồi token (reset 0%)!",
                icon="🟢",
            )
        projects = db.list_projects()
        accounts = db.list_accounts()
        all_tasks = db.list_all_tasks()
        db_gemini_keys = db.list_gemini_keys()
    except DatabaseError as exc:
        st.error(str(exc))
        st.info(
            "Gợi ý: Kiểm tra lại `SUPABASE_URL`, khóa `service_role` trong `SUPABASE_KEY` "
            "và đảm bảo đã chạy file `setup_supabase.sql` trên Supabase."
        )
        st.stop()

    gemini_keys, web_key_count, sec_key_count = build_effective_gemini_keys(
        db_gemini_keys,
        secrets_gemini_keys,
        bool(st.session_state.get("use_secrets_gemini_keys", True)),
    )

    active_project = render_sidebar(
        db,
        gh,
        gemini_keys,
        web_key_count,
        sec_key_count,
        projects,
        accounts,
    )

    tab1, tab2, tab3, tab4 = st.tabs(
        [
            "🚀 Điều hành & Dự án",
            "📋 Kanban & PLAN.md",
            "👥 Tài khoản & Token",
            "🧠 Giám đốc AI",
        ]
    )

    with tab1:
        render_tab_projects(db, gh, projects, accounts, all_tasks)
    with tab2:
        render_tab_kanban(db, gh, active_project)
    with tab3:
        render_tab_accounts(db, projects, accounts)
    with tab4:
        render_tab_ai_director(
            db,
            gh,
            gemini_keys,
            db_gemini_keys,
            secrets_gemini_keys,
            active_project,
        )


if __name__ == "__main__":
    main()
