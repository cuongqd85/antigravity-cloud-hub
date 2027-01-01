"""Antigravity Cloud Hub — Trung tâm Điều hành Đa Dự án & Đa Tài khoản Antigravity.

Bản Pro tối ưu giao diện, hiệu năng (cache kết nối & dữ liệu Supabase) và thao tác
thực tế cho nhiều dự án / nhiều tài khoản trên cả máy tính lẫn điện thoại.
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
    or _ai_mod.DEFAULT_AI_MODELS[0] != "gemini-3.5-flash-lite"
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
AI_STARTER_PROMPTS = [
    (
        "📋 Lập kế hoạch & tách việc",
        "Dựa trên bối cảnh dự án hiện tại, hãy đề xuất 5 đầu việc ưu tiên nhất cần làm tiếp theo "
        "theo thứ tự từ dễ đến khó để tôi tách vào bảng Kanban.",
    ),
    (
        "🔍 Rà soát kiến trúc repo",
        "Hãy rà soát nhanh cấu trúc thư mục và PLAN.md của dự án này, chỉ ra các rủi ro kỹ thuật "
        "hoặc điểm có thể tối ưu trước khi triển khai tính năng mới.",
    ),
    (
        "🚀 Ý tưởng nâng cấp UX",
        "Hãy đề xuất 3 cải tiến giao diện & trải nghiệm người dùng thực tế, gọn nhẹ và dễ làm nhất "
        "cho dự án này.",
    ),
]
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
# Cấu hình trang & CSS tinh gọn, thích ứng sáng/tối & màn hình hẹp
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
        padding-top: 4.1rem;
        padding-bottom: 2.5rem;
        max-width: 1320px;
    }
    div[data-testid="stTabs"] {
        margin-top: 0.35rem;
    }
    /* Thanh tiêu đề gọn gàng phía trên 4 Tab */
    .ag-topbar {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
        padding: 10px 14px;
        border: 1px solid rgba(128, 128, 128, 0.24);
        border-radius: 12px;
        background: rgba(128, 128, 128, 0.06);
        margin-bottom: 8px;
    }
    .ag-topbar-title {
        font-size: 1.14rem;
        font-weight: 700;
        letter-spacing: -0.01em;
    }
    .ag-topbar-meta {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 6px;
        font-size: 0.8rem;
    }
    /* Lưới thống kê nhỏ gọn trong Sidebar */
    .ag-side-stats {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 6px;
        margin: 6px 0 8px 0;
    }
    .ag-side-stat {
        border: 1px solid rgba(128, 128, 128, 0.24);
        border-radius: 10px;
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
    /* Lưới KPI tự động co giãn */
    .ag-kpi-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
        gap: 10px;
        margin: 6px 0 12px 0;
    }
    .ag-kpi-card {
        border: 1px solid rgba(128, 128, 128, 0.24);
        border-radius: 12px;
        padding: 10px 13px;
        background: rgba(128, 128, 128, 0.06);
    }
    .ag-kpi-val {
        font-size: 1.38rem;
        font-weight: 700;
        line-height: 1.18;
    }
    .ag-kpi-lbl {
        font-size: 0.79rem;
        opacity: 0.78;
        margin-top: 3px;
    }
    /* Header thẻ flexbox mượt trên cả PC lẫn điện thoại */
    .ag-card-header {
        display: flex;
        flex-wrap: wrap;
        align-items: flex-start;
        justify-content: space-between;
        gap: 8px;
        margin-bottom: 6px;
    }
    .ag-card-title {
        font-size: 1.06rem;
        font-weight: 700;
        line-height: 1.3;
        word-break: break-word;
    }
    .ag-muted {
        font-size: 0.82rem;
        opacity: 0.78;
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
        font-size: 0.77rem;
        font-weight: 600;
        line-height: 1.45;
        white-space: nowrap;
    }
    .ag-pill-neutral {
        background-color: rgba(128, 128, 128, 0.14);
        border: 1px solid rgba(128, 128, 128, 0.28);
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
        padding: 6px 11px;
        border-radius: 8px;
        background-color: rgba(59, 130, 246, 0.14);
        border-left: 4px solid #2563eb;
        font-size: 0.87rem;
        font-weight: 600;
        margin: 4px 0 8px 0;
        word-break: break-word;
    }
    /* Thanh phần trăm token tinh gọn */
    .ag-token-wrap {
        margin: 4px 0 8px 0;
    }
    .ag-token-head {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 8px;
        font-size: 0.82rem;
        margin-bottom: 4px;
        flex-wrap: wrap;
    }
    .ag-token-track {
        width: 100%;
        height: 7px;
        border-radius: 999px;
        background-color: rgba(128, 128, 128, 0.22);
        overflow: hidden;
    }
    .ag-token-fill {
        height: 100%;
        border-radius: 999px;
        transition: width 0.25s ease;
    }
    .ag-task-strip {
        font-size: 0.83rem;
        margin: 4px 0 4px 0;
        opacity: 0.92;
    }
    .ag-doing-list {
        font-size: 0.81rem;
        opacity: 0.85;
        margin: 2px 0 6px 0;
        padding-left: 16px;
    }
    .stButton > button, .stLinkButton > a {
        white-space: normal;
        line-height: 1.25;
        min-height: 2.3rem;
        border-radius: 9px;
    }
    div[data-testid="stVerticalBlockBorderWrapper"] {
        border-radius: 12px;
    }
    @media (max-width: 768px) {
        .block-container {
            padding-top: 3.7rem;
            padding-left: 0.65rem;
            padding-right: 0.65rem;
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
# Cache kết nối & dữ liệu Supabase để tăng tốc thao tác
# ---------------------------------------------------------------------------
@st.cache_resource(show_spinner=False)
def get_db_client(url: str, key: str) -> Database:
    return Database(url, key)


@st.cache_resource(show_spinner=False)
def get_gh_client(token: str) -> GitHubClient:
    return GitHubClient(token)


@st.cache_data(ttl=45, show_spinner=False)
def fetch_hub_snapshot(
    url: str,
    key: str,
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    int,
]:
    db = get_db_client(url, key)
    unlocked = db.release_expired_cooldowns()
    projects = db.list_projects()
    accounts = db.list_accounts()
    all_tasks = db.list_all_tasks()
    db_gemini_keys = db.list_gemini_keys()
    return projects, accounts, all_tasks, db_gemini_keys, unlocked


def refresh_hub_data() -> None:
    """Xóa cache snapshot ngay sau mọi thao tác ghi để UI cập nhật tức thì."""
    fetch_hub_snapshot.clear()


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
        f'<span>🔋 Đã dùng <strong style="color:{color};">{safe_pct}%</strong>'
        f' · Còn lại {remain}%{note_html}</span>'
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
        "💡 Lưu ý: `SUPABASE_KEY` dùng khóa **`service_role`** (trong Supabase → Settings → API Keys → Legacy)."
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
        "pending_ai_prompt": None,
        "gemini_key_index": 0,
        "use_secrets_gemini_keys": True,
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
    st.markdown("<div style='height: 6vh;'></div>", unsafe_allow_html=True)
    _, center, _ = st.columns([1, 1.45, 1])
    with center:
        with st.container(border=True):
            st.markdown("## 🔐 Antigravity Cloud Hub")
            st.caption(
                "Trung tâm Điều hành Đa Dự án & Đa Tài khoản Antigravity — "
                "Nhập mật khẩu quản trị để vào bảng điều khiển."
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


def render_top_bar(active_project: Optional[dict[str, Any]], selected_model: str, key_count: int) -> None:
    proj_pill = (
        f'<span class="ag-pill ag-pill-neutral">📂 {esc(active_project["name"])}</span>'
        if active_project
        else '<span class="ag-pill ag-pill-neutral">📂 Chưa chọn dự án</span>'
    )
    key_cls = "ag-pill-ready" if key_count > 0 else "ag-pill-cooldown"
    vn_now = to_vn_str(now_utc(), fmt="%H:%M · %d/%m")
    st.markdown(
        f"""
        <div class="ag-topbar">
            <div class="ag-topbar-title">🚀 Antigravity Cloud Hub</div>
            <div class="ag-topbar-meta">
                {proj_pill}
                <span class="ag-pill {key_cls}">🔑 {key_count} Key · {esc(selected_model)}</span>
                <span class="ag-pill ag-pill-neutral">🕒 {esc(vn_now)} VN</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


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
        st.markdown("## 🚀 Cloud Hub")
        st.caption("Điều hành đa dự án, % token & Giám đốc AI.")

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
                help="Áp dụng chung cho Tab 2 (Kanban & PLAN.md) và Tab 4 (Giám đốc AI).",
            )
            st.session_state["active_project_id"] = selected_pid
            active_project = proj_map[selected_pid]
        else:
            st.info("Chưa có dự án nào. Hãy quét GitHub ở **Tab 1**.")
            st.session_state["active_project_id"] = None

        if st.button("🔄 Làm mới dữ liệu", use_container_width=True):
            refresh_hub_data()
            st.toast("Đã làm mới dữ liệu từ Supabase.", icon="✅")
            st.rerun()

        model_options: list[str] = st.session_state.get("available_ai_models") or list(AI_MODELS)
        # Tự động cập nhật danh sách nếu phiên cũ vẫn giữ gemini-2.5-* đã ngừng hỗ trợ
        if model_options and model_options[0].startswith("gemini-2.5-"):
            model_options = list(AI_MODELS)
            st.session_state["available_ai_models"] = model_options
        current_model = st.session_state.get("selected_model", model_options[0])
        if str(current_model).startswith("gemini-2.5-") or current_model not in model_options:
            current_model = model_options[0]
            st.session_state["selected_model"] = current_model
        selected_model = st.selectbox(
            "🧠 Model Giám đốc AI",
            options=model_options,
            index=model_options.index(current_model),
            help="Ưu tiên gemini-3.5-flash-lite / gemini-3.8-flash (Google AI Studio Auth Key AQ.).",
        )
        st.session_state["selected_model"] = selected_model

        if st.button(
            "🔄 Tải model từ Key",
            use_container_width=True,
            disabled=not bool(gemini_keys),
        ):
            with st.spinner("Đang đọc danh sách model từ Gemini Key..."):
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
                f"Gemini: **{len(gemini_keys)}** key bật ({sec_key_count} Secrets · {web_key_count} Web)."
            )
            if st.button("Chạy kiểm tra ngay", use_container_width=True):
                with st.spinner("Đang kiểm tra Supabase, GitHub và Gemini..."):
                    sb_ok, sb_msg = db.test_connection()
                    gh_ok, gh_msg = gh.test_connection()
                    if not gemini_keys:
                        gm_ok, gm_msg = (
                            False,
                            "Chưa có Gemini Key đang bật. Hãy thêm ở Tab 4 → Quản lý & Chẩn đoán Key.",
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
# Tab 1: Điều hành Dự án (Gọn gàng: chế độ Bảng tổng quan & Thẻ gọn)
# ---------------------------------------------------------------------------
def render_tab_projects(
    db: Database,
    gh: GitHubClient,
    projects: list[dict[str, Any]],
    accounts: list[dict[str, Any]],
    all_tasks: list[dict[str, Any]],
) -> None:
    acc_map = {a["id"]: a for a in accounts}
    acc_options = [""] + [a["id"] for a in accounts]

    tasks_by_proj: dict[str, list[dict[str, Any]]] = {}
    for task in all_tasks:
        tasks_by_proj.setdefault(task.get("project_id", ""), []).append(task)

    active_projects_count = sum(
        1 for p in projects if (p.get("work_status") or "active") == "active"
    )
    total_doing = sum(1 for t in all_tasks if t.get("status") == "doing")
    total_done = sum(1 for t in all_tasks if t.get("status") == "done")
    busy_projects_count = len(
        {a.get("current_project_id") for a in accounts if a.get("status") == "busy" and a.get("current_project_id")}
    )

    st.markdown(
        f"""
        <div class="ag-kpi-grid">
            <div class="ag-kpi-card">
                <div class="ag-kpi-val">{len(projects)}</div>
                <div class="ag-kpi-lbl">📂 Tổng dự án</div>
            </div>
            <div class="ag-kpi-card">
                <div class="ag-kpi-val" style="color:#0284c7;">{active_projects_count}</div>
                <div class="ag-kpi-lbl">🚀 Đang triển khai</div>
            </div>
            <div class="ag-kpi-card">
                <div class="ag-kpi-val" style="color:#2563eb;">{busy_projects_count}</div>
                <div class="ag-kpi-lbl">🔵 Đang có nick chạy</div>
            </div>
            <div class="ag-kpi-card">
                <div class="ag-kpi-val" style="color:#16a34a;">{total_done}/{total_done + total_doing + sum(1 for t in all_tasks if t.get('status') == 'todo')}</div>
                <div class="ag-kpi-lbl">✅ Tiến độ thẻ việc</div>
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
        return f"{status_icon} {acc['label']} ({token_pct_of(acc)}%)"

    # Thanh công cụ gọn: Quét GitHub & Thêm thủ công
    tool_left, tool_right = st.columns(2)
    with tool_left:
        with st.expander("🔄 Quét & Đồng bộ từ GitHub", expanded=not bool(projects)):
            inc_arch = st.checkbox(
                "Bao gồm cả kho lưu trữ (archived)",
                value=False,
                key="scan_include_archived",
            )
            if st.button("🔍 Quét toàn bộ kho GitHub", use_container_width=True, type="primary"):
                with st.spinner("Đang quét danh sách kho GitHub..."):
                    try:
                        found = gh.list_user_repos(include_archived=inc_arch, max_repos=100)
                        st.session_state["scanned_repos"] = found
                        st.toast(f"Đã tìm thấy {len(found)} kho trên GitHub!", icon="🔍")
                    except GitHubError as exc:
                        st.error(str(exc))

            active_list = [p for p in projects if (p.get("work_status") or "active") == "active"]
            if st.button(
                f"📡 Quét commit {len(active_list)} dự án đang triển khai",
                use_container_width=True,
                disabled=not bool(active_list),
            ):
                ok_n = 0
                fail_list: list[str] = []
                with st.spinner("Đang cập nhật commit mới nhất..."):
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
                st.success(f"Đã cập nhật commit của **{ok_n}/{len(active_list)}** dự án.")
                if fail_list:
                    st.caption(f"⚠️ {len(fail_list)} kho chưa đọc được commit.")

            scanned = st.session_state.get("scanned_repos")
            if scanned is not None:
                existing_set = {
                    str(p.get("github_repo") or "").strip().lower() for p in projects
                }
                new_repos = [r for r in scanned if r["full_name"].lower() not in existing_set]
                st.caption(
                    f"Tìm thấy **{len(scanned)}** kho · **{len(new_repos)}** kho mới."
                )
                if scanned:
                    repo_by_name = {r["full_name"]: r for r in scanned}
                    default_picks = [r["full_name"] for r in new_repos] or list(repo_by_name.keys())
                    selected_names = st.multiselect(
                        "Chọn kho muốn đồng bộ",
                        options=list(repo_by_name.keys()),
                        default=default_picks,
                        format_func=lambda fn: (
                            f"{'🆕' if fn.lower() not in existing_set else '✅'} {fn} "
                            f"({'🔒' if repo_by_name[fn]['private'] else '🌐'} · {repo_by_name[fn]['default_branch']})"
                        ),
                    )
                    if st.button(
                        f"⚡ Đồng bộ {len(selected_names)} kho vào Hub",
                        type="primary",
                        use_container_width=True,
                        disabled=not bool(selected_names),
                    ):
                        with st.spinner("Đang đồng bộ vào Supabase..."):
                            try:
                                to_sync = [repo_by_name[n] for n in selected_names]
                                created_n, updated_n = db.sync_github_repos(to_sync, projects)
                                refresh_hub_data()
                                st.success(
                                    f"Xong: thêm mới **{created_n}**, cập nhật **{updated_n}** dự án."
                                )
                                st.rerun()
                            except DatabaseError as exc:
                                st.error(str(exc))

    with tool_right:
        with st.expander("➕ Thêm dự án thủ công", expanded=False):
            with st.form("create_project_form", clear_on_submit=True):
                p_name = st.text_input("Tên dự án *", placeholder="VD: Web Quản lý Kho v2")
                p_repo = st.text_input("Kho GitHub (owner/repo) *", placeholder="VD: username/my-project")
                p_branch = st.text_input("Nhánh mặc định", value="main")
                p_ws = st.selectbox(
                    "Trạng thái công việc",
                    options=list(WORK_STATUS_META.keys()),
                    format_func=lambda s: WORK_STATUS_META[s][0],
                )
                p_live = st.text_input("Link web live (nếu có)", placeholder="https://my-app.streamlit.app")
                p_primary = st.selectbox(
                    "Tài khoản phụ trách chính",
                    options=acc_options,
                    format_func=_fmt_acc_option,
                )
                p_notes = st.text_area("Ghi chú / Mục tiêu", height=65)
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
                        refresh_hub_data()
                        st.success(f"Đã thêm dự án **{p_name.strip()}**.")
                        st.rerun()
                    except (GitHubError, DatabaseError) as exc:
                        st.error(str(exc))

    if not projects:
        st.info("Chưa có dự án nào. Hãy bấm **Quét & Đồng bộ từ GitHub** ở trên.")
        return

    # Bộ lọc + Chuyển chế độ xem (Thẻ gọn / Bảng tổng quan)
    fc1, fc2, fc3 = st.columns([1.1, 1.3, 1.0])
    with fc1:
        filter_ws = st.selectbox(
            "Trạng thái",
            options=["all"] + list(WORK_STATUS_META.keys()),
            format_func=lambda s: "📂 Tất cả" if s == "all" else WORK_STATUS_META[s][0],
            key="proj_filter_ws",
        )
    with fc2:
        search_q = st.text_input(
            "Tìm dự án / repo",
            placeholder="Gõ tên để lọc nhanh...",
            key="proj_search_q",
        ).strip().lower()
    with fc3:
        view_mode = st.selectbox(
            "Chế độ xem",
            options=["cards", "table"],
            format_func=lambda v: "🃏 Thẻ gọn" if v == "cards" else "📊 Bảng tổng quan",
            key="proj_view_mode",
        )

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
        st.info("Không tìm thấy dự án nào khớp bộ lọc.")
        return

    st.caption(f"Hiển thị **{len(filtered_projects)}/{len(projects)}** dự án.")

    # Chế độ Bảng tổng quan (cực gọn khi có 18+ dự án)
    if view_mode == "table":
        table_rows: list[dict[str, Any]] = []
        for p in filtered_projects:
            pid = p["id"]
            ws = p.get("work_status") or "active"
            p_acc = acc_map.get(p.get("primary_account_id"))
            busy_accs = [
                a for a in accounts if a.get("status") == "busy" and a.get("current_project_id") == pid
            ]
            p_tasks = tasks_by_proj.get(pid, [])
            done_n = sum(1 for t in p_tasks if t.get("status") == "done")
            commit = st.session_state["latest_commits"].get(pid)
            table_rows.append(
                {
                    "Dự án": p["name"],
                    "Trạng thái": WORK_STATUS_META.get(ws, WORK_STATUS_META["active"])[0],
                    "Nick đang chạy": ", ".join(a["label"] for a in busy_accs) if busy_accs else "—",
                    "Nick chính": p_acc["label"] if p_acc else "—",
                    "Tiến độ việc": f"{done_n}/{len(p_tasks)}" if p_tasks else "—",
                    "Commit mới nhất": f"{commit['sha']} ({commit['date_vn']})" if commit else "—",
                    "GitHub Repo": f"{p.get('github_repo', '')}@{p.get('branch') or 'main'}",
                }
            )
        st.dataframe(table_rows, use_container_width=True, hide_index=True)
        return

    # Chế độ Thẻ gọn (progressive disclosure: 1 expander hợp nhất mỗi thẻ)
    active_pid = st.session_state.get("active_project_id")
    ws_keys = list(WORK_STATUS_META.keys())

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
            is_selected = pid == active_pid
            active_tag = ' <span class="ag-pill ag-pill-neutral">📌 Đang chọn</span>' if is_selected else ""
            live_link_html = (
                f' · <a href="{esc(live_url)}" target="_blank">🌍 Web live</a>' if live_url else ""
            )
            right_html = (
                f"Nick chính: {account_badge_html(primary_acc, include_pct=True)}"
                if primary_acc
                else '<span class="ag-muted">Chưa gán nick chính</span>'
            )
            st.markdown(
                f"""
                <div class="ag-card-header">
                    <div>
                        <div class="ag-card-title">{esc(project['name'])} {work_status_pill_html(work_status)}{active_tag}</div>
                        <div class="ag-muted"><code>{esc(repo)}@{esc(branch)}</code>{live_link_html}</div>
                    </div>
                    <div style="text-align:right;">{right_html}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            if busy_accs:
                busy_desc = ", ".join(
                    f"{esc(a['label'])} ({token_pct_of(a)}% token)" for a in busy_accs
                )
                st.markdown(
                    f'<div class="ag-conflict-banner">🔵 Đang chạy bởi: {busy_desc}</div>',
                    unsafe_allow_html=True,
                )

            if t_total > 0:
                pct_done = int(round((len(t_done) / t_total) * 100))
                st.markdown(
                    f'<div class="ag-task-strip">📊 <strong>{len(t_done)}/{t_total}</strong> ({pct_done}%) · '
                    f'Cần làm {len(t_todo)} · Đang làm {len(t_doing)} · Xong {len(t_done)}</div>',
                    unsafe_allow_html=True,
                )
                st.progress(len(t_done) / t_total)
                if t_doing:
                    bullets = "".join(f"<li>⚡ {esc(item['title'])}</li>" for item in t_doing[:2])
                    st.markdown(f'<ul class="ag-doing-list">{bullets}</ul>', unsafe_allow_html=True)

            # Hàng nút thao tác phẳng 4 cột (không lồng)
            a1, a2, a3, a4 = st.columns(4)
            with a1:
                st.link_button("🌐 Antigravity", ANTIGRAVITY_WEB_URL, use_container_width=True)
            with a2:
                st.link_button("📂 GitHub", f"https://github.com/{repo}/tree/{branch}", use_container_width=True)
            with a3:
                if st.button("🔍 Commit", key=f"btn_commit_{pid}", use_container_width=True):
                    with st.spinner("Đang đọc commit..."):
                        try:
                            st.session_state["latest_commits"][pid] = gh.get_latest_commit(repo, branch)
                        except GitHubError as exc:
                            st.error(str(exc))
            with a4:
                if st.button(
                    "📌 Đang chọn" if is_selected else "📌 Chọn làm",
                    key=f"btn_pick_{pid}",
                    disabled=is_selected,
                    use_container_width=True,
                ):
                    st.session_state["active_project_id"] = pid
                    st.toast(f"Đã chọn dự án {project['name']} cho Tab 2 & Tab 4.", icon="📌")
                    st.rerun()

            commit = st.session_state["latest_commits"].get(pid)
            if commit:
                st.info(
                    f"**Commit `{commit['sha']}`** — {commit['message']}\n\n"
                    f"👤 {commit['author']} · 🕒 **{commit['date_vn']}** VN · "
                    f"[Xem chi tiết]({commit['url']})"
                )

            prompt_info = st.session_state["handoff_prompts"].get(pid)
            if prompt_info:
                st.markdown(f"**📋 {prompt_info['title']}**")
                st.code(prompt_info["text"], language="markdown")

            # 1 Expander duy nhất hợp nhất Điều phối & Sửa/Xóa cho thẻ gọn sạch
            with st.expander("🎛️ Điều phối ca · Gán nick · Sửa dự án", expanded=False):
                panel_mode = st.radio(
                    "Chọn thao tác",
                    options=["ops", "edit"],
                    format_func=lambda v: "⚡ Điều phối ca & Trạng thái" if v == "ops" else "⚙️ Sửa / Xóa dự án",
                    horizontal=True,
                    label_visibility="collapsed",
                    key=f"proj_panel_{pid}",
                )

                if panel_mode == "ops":
                    w_sel_col, w_btn_col = st.columns([2, 1], vertical_alignment="bottom")
                    new_ws = w_sel_col.selectbox(
                        "Trạng thái công việc",
                        options=ws_keys,
                        index=ws_keys.index(work_status) if work_status in ws_keys else 0,
                        format_func=lambda s: WORK_STATUS_META[s][0],
                        key=f"qws_{pid}",
                    )
                    if w_btn_col.button("💾 Lưu", key=f"qws_btn_{pid}", use_container_width=True):
                        try:
                            db.update_project(pid, work_status=new_ws)
                            refresh_hub_data()
                            st.toast("Đã cập nhật trạng thái.", icon="✅")
                            st.rerun()
                        except DatabaseError as exc:
                            st.error(str(exc))

                    cur_p_idx = acc_options.index(primary_id) if primary_id in acc_options else 0
                    pa_sel_col, pa_btn_col = st.columns([2, 1], vertical_alignment="bottom")
                    new_primary = pa_sel_col.selectbox(
                        "Nick phụ trách chính",
                        options=acc_options,
                        index=cur_p_idx,
                        format_func=_fmt_acc_option,
                        key=f"qprim_{pid}",
                    )
                    if pa_btn_col.button("💾 Gán nick", key=f"qprim_btn_{pid}", use_container_width=True):
                        try:
                            db.update_project(pid, primary_account_id=new_primary or None)
                            refresh_hub_data()
                            st.toast("Đã cập nhật nick chính.", icon="👤")
                            st.rerun()
                        except DatabaseError as exc:
                            st.error(str(exc))

                    if st.button(
                        "▶️ Bắt đầu ca (Nick chính)",
                        key=f"btn_start_{pid}",
                        use_container_width=True,
                        type="primary" if not busy_accs else "secondary",
                    ):
                        if not primary_acc:
                            st.warning("Chưa gán Nick chính ở ô trên.")
                        elif primary_acc.get("status") == "cooldown":
                            rem, ready_vn = format_remaining_cooldown(primary_acc.get("ready_at"))
                            st.warning(f"Nick chính đang hồi token (còn {rem}, xong {ready_vn} VN).")
                        else:
                            try:
                                db.set_account_busy(primary_acc["id"], pid)
                                refresh_hub_data()
                                st.session_state["handoff_prompts"][pid] = {
                                    "title": f"Lệnh Bắt đầu ca ({primary_acc['label']}):",
                                    "text": START_SHIFT_PROMPT_TEMPLATE.format(
                                        project_name=project["name"],
                                        repo=repo,
                                        branch=branch,
                                    ),
                                }
                                st.toast(f"{primary_acc['label']} đã vào ca!", icon="🔵")
                                st.rerun()
                            except DatabaseError as exc:
                                st.error(str(exc))

                    if ready_accs:
                        backup_ids = [a["id"] for a in ready_accs]
                        chosen_backup_id = st.selectbox(
                            "🆘 Gọi nick chi viện (ưu tiên % token thấp nhất)",
                            options=backup_ids,
                            format_func=lambda aid: (
                                f"🟢 {acc_map[aid]['label']} (đã dùng {token_pct_of(acc_map[aid])}%)"
                            ),
                            key=f"backup_select_{pid}",
                        )
                        old_action = "none"
                        cooldown_minutes = 60
                        if busy_accs:
                            old_action = st.radio(
                                "Xử lý nick cũ",
                                options=["cooldown", "ready"],
                                format_func=lambda v: (
                                    "🔴 Hồi token (100%)" if v == "cooldown" else "🟢 Về Sẵn sàng"
                                ),
                                key=f"old_action_{pid}",
                                horizontal=True,
                            )
                            if old_action == "cooldown":
                                cooldown_minutes = int(
                                    st.number_input(
                                        "Số phút hồi cho nick cũ",
                                        min_value=1,
                                        max_value=1440,
                                        value=60,
                                        step=15,
                                        key=f"old_cool_min_{pid}",
                                    )
                                )
                        if st.button(
                            "🔄 Xác nhận Bàn giao ca",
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
                                refresh_hub_data()
                                b_lbl = acc_map[chosen_backup_id]["label"]
                                st.session_state["handoff_prompts"][pid] = {
                                    "title": f"Lệnh Bàn giao ca chuẩn ({b_lbl}):",
                                    "text": HANDOFF_PROMPT,
                                }
                                st.toast(f"Đã bàn giao sang {b_lbl}!", icon="🔄")
                                st.rerun()
                            except DatabaseError as exc:
                                st.error(str(exc))

                    if busy_accs:
                        st.divider()
                        default_end_pct = max(token_pct_of(a) for a in busy_accs)
                        end_pct = st.slider(
                            "Chốt ca — cập nhật % token đã dùng",
                            min_value=0,
                            max_value=100,
                            value=default_end_pct,
                            step=5,
                            key=f"rel_pct_{pid}",
                        )
                        rc1, rc2 = st.columns(2)
                        with rc1:
                            if st.button(
                                "🟢 Chốt ca (Sẵn sàng)",
                                key=f"btn_rel_ready_{pid}",
                                use_container_width=True,
                            ):
                                try:
                                    for a in busy_accs:
                                        db.set_account_token_usage(a["id"], end_pct)
                                        db.set_account_ready(a["id"], reset_token=False)
                                    refresh_hub_data()
                                    st.toast("Đã chốt ca.", icon="🟢")
                                    st.rerun()
                                except DatabaseError as exc:
                                    st.error(str(exc))
                        with rc2:
                            if st.button(
                                "🔴 Hết token (60p · 100%)",
                                key=f"btn_rel_cool_{pid}",
                                use_container_width=True,
                            ):
                                try:
                                    for a in busy_accs:
                                        db.set_account_cooldown(a["id"], 60)
                                    refresh_hub_data()
                                    st.toast("Đã chuyển nick sang hồi token 60 phút.", icon="🔴")
                                    st.rerun()
                                except DatabaseError as exc:
                                    st.error(str(exc))

                else:
                    with st.form(f"edit_proj_form_{pid}"):
                        ec1, ec2 = st.columns(2)
                        e_name = ec1.text_input("Tên dự án", value=project["name"])
                        e_repo = ec2.text_input("Kho GitHub", value=repo)
                        ec3, ec4 = st.columns(2)
                        e_branch = ec3.text_input("Nhánh", value=branch)
                        e_live = ec4.text_input("Link web live", value=project.get("live_url") or "")
                        e_notes = st.text_area("Ghi chú", value=project.get("notes") or "", height=70)
                        if st.form_submit_button("💾 Cập nhật dự án", use_container_width=True):
                            try:
                                db.update_project(
                                    pid,
                                    name=e_name,
                                    github_repo=normalize_repo(e_repo),
                                    branch=e_branch,
                                    live_url=e_live,
                                    notes=e_notes,
                                )
                                refresh_hub_data()
                                st.success("Đã cập nhật dự án.")
                                st.rerun()
                            except (GitHubError, DatabaseError) as exc:
                                st.error(str(exc))

                    if st.session_state.get("confirm_delete_project") == pid:
                        st.warning(f"Xóa dự án **{project['name']}** và toàn bộ thẻ việc Kanban?")
                        dc1, dc2 = st.columns(2)
                        if dc1.button(
                            "🗑️ Xác nhận xóa hẳn",
                            key=f"del_proj_yes_{pid}",
                            type="primary",
                            use_container_width=True,
                        ):
                            try:
                                db.delete_project(pid)
                                refresh_hub_data()
                                st.session_state["confirm_delete_project"] = None
                                if st.session_state.get("active_project_id") == pid:
                                    st.session_state["active_project_id"] = None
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
    all_tasks: list[dict[str, Any]],
) -> None:
    if not active_project:
        st.info("Hãy chọn hoặc tạo một dự án ở **Tab 1** trước khi dùng bảng Kanban.")
        return

    pid = active_project["id"]
    repo = active_project["github_repo"]
    branch = active_project.get("branch") or "main"
    tasks = [t for t in all_tasks if t.get("project_id") == pid]

    h_left, h_right = st.columns([2.2, 1], vertical_alignment="center")
    with h_left:
        st.markdown(f"### 📋 Kanban — {active_project['name']}")
        st.caption(f"Kho `{repo}` · nhánh `{branch}`")
    with h_right:
        st.link_button(
            "📄 Mở PLAN.md trên GitHub",
            f"https://github.com/{repo}/blob/{branch}/PLAN.md",
            use_container_width=True,
        )

    if tasks:
        done_n = sum(1 for t in tasks if t.get("status") == "done")
        pct = int(round((done_n / len(tasks)) * 100))
        st.caption(f"Tiến độ: **{done_n}/{len(tasks)}** việc hoàn thành (**{pct}%**)")
        st.progress(done_n / len(tasks))

    with st.expander("➕ Thêm thẻ việc mới", expanded=not bool(tasks)):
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
            t_desc = st.text_area("Mô tả chi tiết", height=70)
            if st.form_submit_button("➕ Thêm vào bảng Kanban", type="primary", use_container_width=True):
                try:
                    db.create_task(pid, t_title, t_desc, t_status)
                    refresh_hub_data()
                    st.toast("Đã thêm thẻ việc mới!", icon="✅")
                    st.rerun()
                except DatabaseError as exc:
                    st.error(str(exc))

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
                st.caption("_Trống._")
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
                            refresh_hub_data()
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
                            refresh_hub_data()
                            st.rerun()
                        except DatabaseError as exc:
                            st.error(str(exc))

                    with st.expander("Sửa / Xóa"):
                        with st.form(f"edit_task_{tid}"):
                            nt = st.text_input("Tiêu đề", value=task["title"])
                            nd = st.text_area("Mô tả", value=task.get("description") or "", height=65)
                            if st.form_submit_button("💾 Lưu", use_container_width=True):
                                try:
                                    db.update_task(tid, title=nt, description=nd)
                                    refresh_hub_data()
                                    st.toast("Đã lưu thẻ việc.", icon="💾")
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
                                    refresh_hub_data()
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
    st.markdown("### 🔄 Đồng bộ `PLAN.md` lên GitHub")

    if st.button(
        "🚀 Đẩy bảng Kanban thành PLAN.md lên GitHub",
        type="primary",
        use_container_width=True,
    ):
        with st.spinner("Đang commit PLAN.md lên GitHub..."):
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
                    f"[Xem trên GitHub]({result['html_url']})"
                )
                st.rerun()
            except GitHubError as exc:
                st.error(str(exc))

    st.markdown("**📋 Lệnh nhanh dán cho Antigravity sau khi cập nhật `PLAN.md`:**")
    st.code(AFTER_PLAN_UPDATE_PROMPT, language="markdown")

    with st.expander("📝 Xem & Sửa trực tiếp `PLAN.md` trên GitHub", expanded=False):
        apply_pending_plan_editor_value(pid)
        if st.button("📥 Tải PLAN.md từ GitHub", use_container_width=True):
            with st.spinner("Đang đọc PLAN.md từ GitHub..."):
                try:
                    content, sha = gh.get_file_content(repo, "PLAN.md", branch)
                    if content is None:
                        st.warning("Kho chưa có file `PLAN.md`. Hãy bấm nút Đẩy bảng Kanban ở trên.")
                    else:
                        queue_plan_editor_value(pid, content)
                        st.toast(f"Đã tải PLAN.md (sha: {sha[:7] if sha else '—'}).", icon="📥")
                        st.rerun()
                except GitHubError as exc:
                    st.error(str(exc))

        editor_content = st.text_area(
            "Nội dung PLAN.md (Markdown UTF-8)",
            key=f"plan_editor_{pid}",
            height=260,
            placeholder="Nhấn 'Tải PLAN.md từ GitHub' hoặc 'Đẩy bảng Kanban thành PLAN.md'...",
        )

        if st.button("💾 Lưu & Đẩy PLAN.md lên GitHub", use_container_width=True):
            if not (editor_content or "").strip():
                st.warning("Nội dung PLAN.md đang trống.")
            else:
                with st.spinner("Đang commit bản sửa PLAN.md..."):
                    try:
                        res = gh.upsert_file(
                            repo=repo,
                            content=editor_content,
                            path="PLAN.md",
                            branch=branch,
                            commit_message=f"docs: chỉnh sửa trực tiếp PLAN.md ({to_vn_str(now_utc())})",
                        )
                        st.success(
                            f"Đã lưu `PLAN.md` (commit `{res['commit_sha']}`). "
                            f"[Xem trên GitHub]({res['html_url']})"
                        )
                    except GitHubError as exc:
                        st.error(str(exc))


# ---------------------------------------------------------------------------
# Tab 3: Kho Tài khoản, % Token & Gán/Đổi Dự án (gọn hơn 50%)
# ---------------------------------------------------------------------------
def render_tab_accounts(
    db: Database,
    projects: list[dict[str, Any]],
    accounts: list[dict[str, Any]],
) -> None:
    proj_map = {p["id"]: p for p in projects}
    proj_ids = [p["id"] for p in projects]

    if accounts:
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

    with st.expander("➕ Thêm tài khoản Google mới", expanded=not bool(accounts)):
        with st.form("create_account_form", clear_on_submit=True):
            ac1, ac2 = st.columns(2)
            a_label = ac1.text_input("Tên gợi nhớ *", placeholder="VD: Nick 01 (Pro)")
            a_email = ac2.text_input("Email ghi chú", placeholder="nick01@gmail.com")
            ac3, ac4 = st.columns([0.8, 1.8])
            a_color = ac3.color_picker("Màu nhãn", value="#22c55e")
            a_pct = ac4.slider("% token đang sử dụng ban đầu", min_value=0, max_value=100, value=0, step=5)
            a_note = st.text_input("Ghi chú chu kỳ reset (tùy chọn)", placeholder="VD: Reset sau 5h")
            if st.form_submit_button("💾 Thêm tài khoản", type="primary", use_container_width=True):
                try:
                    db.create_account(
                        a_label,
                        a_email,
                        a_color,
                        token_used_pct=a_pct,
                        token_note=a_note,
                    )
                    refresh_hub_data()
                    st.success(f"Đã thêm tài khoản **{a_label.strip()}**.")
                    st.rerun()
                except DatabaseError as exc:
                    st.error(str(exc))

    if not accounts:
        st.info("Chưa có tài khoản nào trong kho.")
        return

    # Bộ lọc trạng thái & tìm nhanh cho kho 10+ nick
    af1, af2 = st.columns([1.1, 1.4])
    with af1:
        acc_filter = st.selectbox(
            "Lọc trạng thái",
            options=["all", "ready", "busy", "cooldown"],
            format_func=lambda s: {
                "all": "👥 Tất cả",
                "ready": "🟢 Sẵn sàng",
                "busy": "🔵 Đang chạy",
                "cooldown": "🔴 Đang hồi token",
            }[s],
            key="acc_filter_status",
        )
    with af2:
        acc_q = st.text_input(
            "Tìm tên nick / email",
            placeholder="Gõ để lọc nhanh...",
            key="acc_search_q",
        ).strip().lower()

    filtered_accounts = [
        a
        for a in accounts
        if (acc_filter == "all" or (a.get("status") or "ready") == acc_filter)
        and (
            not acc_q
            or acc_q in str(a.get("label") or "").lower()
            or acc_q in str(a.get("email") or "").lower()
        )
    ]
    st.caption(f"Hiển thị **{len(filtered_accounts)}/{len(accounts)}** tài khoản.")

    for acc in filtered_accounts:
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
                    f'🔴 Hồi token (còn {esc(remaining)} · xong {esc(ready_hhmm)} VN)</span>'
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

            st.markdown(render_token_bar_html(pct, token_note), unsafe_allow_html=True)

            # 1 hàng hành động chính theo ngữ cảnh (nhanh, gọn, không rối)
            if status == "ready" and projects:
                asg_col, asg_btn = st.columns([2, 1], vertical_alignment="bottom")
                chosen_pid = asg_col.selectbox(
                    "Gán chạy dự án",
                    options=proj_ids,
                    format_func=lambda p_id: proj_map[p_id]["name"],
                    label_visibility="collapsed",
                    key=f"acc_assign_proj_{aid}",
                )
                if asg_btn.button("🔵 Gán chạy dự án", key=f"acc_assign_btn_{aid}", use_container_width=True):
                    try:
                        db.set_account_busy(aid, chosen_pid)
                        refresh_hub_data()
                        st.toast(
                            f"Đã gán {acc['label']} chạy {proj_map[chosen_pid]['name']}.",
                            icon="🔵",
                        )
                        st.rerun()
                    except DatabaseError as exc:
                        st.error(str(exc))
            elif status == "busy":
                bc1, bc2 = st.columns(2)
                with bc1:
                    if st.button("🟢 Xong ca (Sẵn sàng)", key=f"free_{aid}", use_container_width=True):
                        try:
                            db.set_account_ready(aid, reset_token=False)
                            refresh_hub_data()
                            st.toast(f"{acc['label']} đã về Sẵn sàng.", icon="🟢")
                            st.rerun()
                        except DatabaseError as exc:
                            st.error(str(exc))
                with bc2:
                    if st.button("🔴 Hết token (60p · 100%)", key=f"busy_cool_{aid}", use_container_width=True):
                        try:
                            db.set_account_cooldown(aid, 60)
                            refresh_hub_data()
                            st.toast(f"{acc['label']}: hồi token 60 phút.", icon="🔴")
                            st.rerun()
                        except DatabaseError as exc:
                            st.error(str(exc))
            elif status == "cooldown":
                if st.button(
                    "🟢 Mở khóa sớm (về Sẵn sàng & reset 0% token)",
                    key=f"unlock_{aid}",
                    use_container_width=True,
                ):
                    try:
                        db.set_account_ready(aid, reset_token=True)
                        refresh_hub_data()
                        st.toast(f"Đã mở khóa & reset 0% token cho {acc['label']}!", icon="🟢")
                        st.rerun()
                    except DatabaseError as exc:
                        st.error(str(exc))

            # Gom toàn bộ chỉnh chi tiết vào 1 expander gọn gàng
            with st.expander("⚙️ Chỉnh % Token · Hẹn giờ hồi · Sửa / Xóa", expanded=False):
                st.caption("🔋 **Chọn nhanh % token đã dùng:**")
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
                                refresh_hub_data()
                                st.rerun()
                            except DatabaseError as exc:
                                st.error(str(exc))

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
                                refresh_hub_data()
                                st.rerun()
                            except DatabaseError as exc:
                                st.error(str(exc))

                cm_col, cm_btn = st.columns([1.4, 1], vertical_alignment="bottom")
                custom_min = cm_col.number_input(
                    "Số phút tùy chỉnh",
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
                        refresh_hub_data()
                        st.rerun()
                    except DatabaseError as exc:
                        st.error(str(exc))

                st.divider()
                with st.form(f"edit_acc_{aid}"):
                    ec1, ec2 = st.columns(2)
                    el = ec1.text_input("Tên gợi nhớ", value=acc["label"])
                    ee = ec2.text_input("Email ghi chú", value=email)
                    ec3, ec4 = st.columns([0.8, 1.8])
                    ecol = ec3.color_picker("Màu nhãn", value=color)
                    epct = ec4.slider("% token đã dùng", min_value=0, max_value=100, value=pct, step=1)
                    enote = st.text_input("Ghi chú chu kỳ reset", value=token_note)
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
                            refresh_hub_data()
                            st.success("Đã cập nhật.")
                            st.rerun()
                        except DatabaseError as exc:
                            st.error(str(exc))

                if st.session_state.get("confirm_delete_account") == aid:
                    st.warning(f"Xóa hẳn tài khoản **{acc['label']}** khỏi kho?")
                    dc1, dc2 = st.columns(2)
                    if dc1.button(
                        "🗑️ Xác nhận xóa",
                        key=f"del_acc_yes_{aid}",
                        type="primary",
                        use_container_width=True,
                    ):
                        try:
                            db.delete_account(aid)
                            refresh_hub_data()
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
# Tab 4: Phòng Giám đốc AI (Gọn gàng, gợi ý 1-click & Quản lý Key)
# ---------------------------------------------------------------------------
def render_key_diagnostic_box(diag: dict[str, Any]) -> None:
    if diag.get("ok"):
        st.success(diag.get("verdict", "Key hoạt động tốt."))
    else:
        st.error(diag.get("verdict", "Chưa gọi được Gemini qua key này."))

    st.caption(f"Định dạng: **{diag.get('format', '—')}** · Key: `{diag.get('key_masked', '***')}`")
    modes = diag.get("modes") or []
    if modes:
        for m in modes:
            icon = "✅" if m.get("ok") else "❌"
            st.caption(f"{icon} **{m.get('mode')}**: {m.get('detail')}")

    discovered = diag.get("discovered_models") or []
    if discovered:
        st.caption(
            f"**Model tìm thấy ({len(discovered)}):** "
            + ", ".join(f"`{m}`" for m in discovered[:8])
        )

    probes = diag.get("probes") or []
    if probes:
        st.markdown("**Chi tiết thử gọi từng model:**")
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
    selected_model = st.session_state.get("selected_model", AI_MODELS[0])
    diag_results = st.session_state.setdefault("key_diag_results", {})

    with st.expander(
        f"🔑 Quản lý & Chẩn đoán Gemini API Key ({len(gemini_keys)} key đang bật)",
        expanded=not bool(gemini_keys),
    ):
        st.caption(
            "Giữ nguyên key trong **Streamlit Secrets** làm gốc; chỉ thêm key bổ sung "
            "trên Web khi cần xoay vòng thêm hạn mức. Mọi key đều được che kín."
        )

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
                with st.spinner("Đang kiểm tra từng key (ưu tiên Google AI Studio cho AQ.)..."):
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
                st.toast(f"Kết quả: {ok_count}/{total_checked} key hoạt động tốt!", icon="🧪")
                st.rerun()

        if secrets_gemini_keys:
            st.markdown(f"**🔒 Key từ Streamlit Secrets ({len(secrets_gemini_keys)}):**")
            use_sec = st.toggle(
                "Giữ bật nhóm key từ Streamlit Secrets",
                value=st.session_state.get("use_secrets_gemini_keys", True),
                key="toggle_use_secrets_keys",
            )
            if use_sec != st.session_state.get("use_secrets_gemini_keys", True):
                st.session_state["use_secrets_gemini_keys"] = use_sec
                st.rerun()

            for s_idx, s_key in enumerate(secrets_gemini_keys, start=1):
                s_slot = f"sec_{s_idx}"
                with st.container(border=True):
                    sc_l, sc_r = st.columns([1.8, 1], vertical_alignment="center")
                    sc_l.markdown(f"**Secrets Key #{s_idx}** · `{esc(mask_api_key(s_key))}`")
                    if sc_r.button("🔬 Chẩn đoán", key=f"diag_{s_slot}", use_container_width=True):
                        with st.spinner("Đang kiểm tra endpoint & model..."):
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

        st.markdown("**➕ Thêm key bổ sung trên Web (nếu cần):**")
        with st.form("add_single_gemini_key_form", clear_on_submit=True):
            kc1, kc2 = st.columns([1.2, 1.8])
            k_label = kc1.text_input("Tên gợi nhớ", placeholder="VD: Nick 02")
            k_value = kc2.text_input(
                "Gemini API Key *",
                type="password",
                placeholder="Dán key dạng AQ.... hoặc AIza...",
            )
            k_note = st.text_input("Ghi chú (tùy chọn)")
            if st.form_submit_button("💾 Thêm key bổ sung", type="primary", use_container_width=True):
                try:
                    db.create_gemini_key(api_key=k_value, label=k_label, notes=k_note)
                    refresh_hub_data()
                    st.toast("Đã lưu key mới lên Supabase!", icon="🔑")
                    st.rerun()
                except DatabaseError as exc:
                    st.error(str(exc))

        with st.form("add_bulk_gemini_keys_form", clear_on_submit=True):
            bulk_text = st.text_area(
                "Hoặc dán nhiều key cùng lúc (mỗi dòng 1 key)",
                placeholder="AQ.key_1\nAQ.key_2",
                height=72,
            )
            if st.form_submit_button("📥 Thêm hàng loạt (tự lọc trùng)", use_container_width=True):
                parsed = parse_api_keys(bulk_text)
                if not parsed:
                    st.warning("Chưa phát hiện key nào hợp lệ.")
                else:
                    try:
                        inserted = db.create_gemini_keys_bulk(parsed, label_prefix="Key Web")
                        refresh_hub_data()
                        st.success(f"Đã thêm mới **{len(inserted)}** key.")
                        st.rerun()
                    except DatabaseError as exc:
                        st.error(str(exc))

        if db_gemini_keys:
            st.divider()
            st.markdown(f"**📋 Key bổ sung trên Web ({len(db_gemini_keys)}):**")
            for krow in db_gemini_keys:
                kid = krow["id"]
                klabel = krow.get("label") or "Key Web"
                kmask = mask_api_key(krow.get("api_key") or "")
                kactive = bool(krow.get("is_active", True))
                k_pill = (
                    '<span class="ag-pill ag-pill-ready">🟢 Đang bật</span>'
                    if kactive
                    else '<span class="ag-pill ag-ws-paused">⏸️ Đang tắt</span>'
                )
                with st.container(border=True):
                    st.markdown(
                        f'<div class="ag-card-header"><div><strong>{esc(klabel)}</strong> · '
                        f'<code>{esc(kmask)}</code></div><div>{k_pill}</div></div>',
                        unsafe_allow_html=True,
                    )
                    kb1, kb2, kb3 = st.columns(3)
                    with kb1:
                        if st.button("🔬 Chẩn đoán", key=f"k_test_{kid}", use_container_width=True):
                            with st.spinner(f"Đang chẩn đoán {klabel}..."):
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
                        if st.button(
                            "⏸️ Tạm tắt" if kactive else "▶️ Bật lại",
                            key=f"k_toggle_{kid}",
                            use_container_width=True,
                        ):
                            try:
                                db.set_gemini_key_active(kid, not kactive)
                                refresh_hub_data()
                                st.rerun()
                            except DatabaseError as exc:
                                st.error(str(exc))
                    with kb3:
                        if st.button("🗑️ Xóa", key=f"k_del_{kid}", use_container_width=True):
                            try:
                                db.delete_gemini_key(kid)
                                refresh_hub_data()
                                diag_results.pop(kid, None)
                                st.rerun()
                            except DatabaseError as exc:
                                st.error(str(exc))
                    if kid in diag_results:
                        render_key_diagnostic_box(diag_results[kid])

    if not active_project:
        st.info("Hãy chọn một dự án ở **Tab 1** trước khi trao đổi với Giám đốc AI.")
        return

    if not gemini_keys:
        st.warning("Chưa có Gemini API Key đang bật. Mở khung **🔑 Quản lý & Chẩn đoán** phía trên để thêm key.")
        return

    pid = active_project["id"]
    repo = active_project["github_repo"]
    branch = active_project.get("branch") or "main"

    use_context = st.toggle(
        "Tự đọc bối cảnh GitHub (`PLAN.md` + cây thư mục ≤ 150 tệp)",
        value=st.session_state.get("ai_use_context", True),
    )
    st.session_state["ai_use_context"] = use_context

    ctrl1, ctrl2 = st.columns(2)
    with ctrl1:
        if use_context and st.button("🔄 Nạp lại bối cảnh GitHub", use_container_width=True):
            with st.spinner("Đang đọc PLAN.md và cây thư mục..."):
                st.session_state["ai_contexts"][pid] = gh.get_project_context(repo, branch, max_paths=150)
                st.toast("Đã làm mới bối cảnh GitHub!", icon="🔄")
    with ctrl2:
        if st.button("🗑️ Xóa cuộc trò chuyện", use_container_width=True):
            st.session_state["ai_chats"][pid] = []
            st.rerun()

    project_ctx: Optional[dict[str, Any]] = None
    if use_context:
        if pid not in st.session_state["ai_contexts"]:
            with st.spinner("Đang nạp bối cảnh dự án từ GitHub..."):
                st.session_state["ai_contexts"][pid] = gh.get_project_context(repo, branch, max_paths=150)
        project_ctx = st.session_state["ai_contexts"].get(pid)

    current_key_num = (st.session_state.get("gemini_key_index", 0) % len(gemini_keys)) + 1
    ctx_summary = "Tắt bối cảnh GitHub"
    if use_context and project_ctx:
        plan_state = "có PLAN.md" if project_ctx.get("plan_md") else "chưa có PLAN.md"
        tree_len = len(project_ctx.get("tree") or [])
        ctx_summary = f"{plan_state} · {tree_len} tệp · lúc {project_ctx.get('loaded_at_vn', '—')}"

    st.caption(
        f"Key active: **#{current_key_num}/{len(gemini_keys)}** · Model: `{selected_model}` · {ctx_summary}"
    )

    st.divider()

    history: list[dict[str, Any]] = st.session_state["ai_chats"].setdefault(pid, [])
    if not history:
        st.caption("⚡ **Gợi ý câu hỏi nhanh (bấm 1 lần để gửi):**")
        sc1, sc2, sc3 = st.columns(3)
        for col_s, (btn_label, prompt_text) in zip((sc1, sc2, sc3), AI_STARTER_PROMPTS):
            with col_s:
                if st.button(btn_label, key=f"starter_{pid}_{btn_label}", use_container_width=True):
                    st.session_state["pending_ai_prompt"] = prompt_text
                    st.rerun()

    for idx, msg in enumerate(history):
        role = msg.get("role", "user")
        content = msg.get("content", "")
        with st.chat_message(role):
            st.markdown(content)
            if role == "assistant":
                meta = [
                    p
                    for p in (
                        f"Key #{msg['key_used']}/{len(gemini_keys)}" if msg.get("key_used") else "",
                        msg.get("model") or "",
                    )
                    if p
                ]
                if meta:
                    st.caption(" · ".join(meta))

                b1, b2 = st.columns(2)
                with b1:
                    if st.button(
                        "➕ Tách thành thẻ việc Kanban",
                        key=f"ai_kanban_{pid}_{idx}",
                        use_container_width=True,
                    ):
                        with st.spinner("Đang tách đầu việc dạng JSON và lưu lên Supabase..."):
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
                                    st.warning("Chưa tách được đầu việc rõ ràng từ nội dung này.")
                                else:
                                    inserted = db.create_tasks_bulk(pid, extracted)
                                    refresh_hub_data()
                                    st.success(
                                        f"Đã thêm **{len(inserted)}** thẻ việc vào cột **Cần làm** (Key #{used_k})."
                                    )
                            except (AIDirectorError, DatabaseError) as exc:
                                st.error(str(exc))

                with b2:
                    if st.button(
                        "📝 Ghi nối vào PLAN.md trên GitHub",
                        key=f"ai_append_plan_{pid}_{idx}",
                        use_container_width=True,
                    ):
                        with st.spinner("Đang ghi nối và commit lên GitHub..."):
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

    typed_prompt = st.chat_input("Hỏi Giám đốc AI về kế hoạch, kiến trúc, sửa lỗi hoặc tối ưu dự án...")
    user_prompt = typed_prompt or st.session_state.pop("pending_ai_prompt", None)

    if user_prompt:
        system_instruction = AIDirector.build_system_instruction(
            project=active_project,
            plan_md=project_ctx.get("plan_md") if project_ctx else None,
            repo_tree=project_ctx.get("tree") if project_ctx else None,
        )

        with st.chat_message("user"):
            st.markdown(user_prompt)

        with st.chat_message("assistant"):
            with st.spinner("Giám đốc AI đang trả lời..."):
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
        db = get_db_client(secrets_cfg["SUPABASE_URL"], secrets_cfg["SUPABASE_KEY"])
    except DatabaseError as exc:
        st.error(str(exc))
        st.stop()

    try:
        gh = get_gh_client(secrets_cfg["GITHUB_TOKEN"])
    except GitHubError as exc:
        st.error(str(exc))
        st.stop()

    secrets_gemini_keys: list[str] = secrets_cfg["GEMINI_API_KEYS"]

    try:
        projects, accounts, all_tasks, db_gemini_keys, unlocked_count = fetch_hub_snapshot(
            secrets_cfg["SUPABASE_URL"],
            secrets_cfg["SUPABASE_KEY"],
        )
        if unlocked_count > 0:
            st.toast(
                f"Đã tự động mở khóa {unlocked_count} tài khoản hết hồi token (reset 0%)!",
                icon="🟢",
            )
    except DatabaseError as exc:
        st.error(str(exc))
        st.info(
            "Gợi ý: Kiểm tra lại `SUPABASE_URL`, khóa `service_role` trong `SUPABASE_KEY` "
            "và đảm bảo đã chạy `setup_supabase.sql` trên Supabase."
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

    render_top_bar(
        active_project,
        st.session_state.get("selected_model", AI_MODELS[0]),
        len(gemini_keys),
    )

    tab1, tab2, tab3, tab4 = st.tabs(
        [
            "🚀 Dự án",
            "📋 Kanban & PLAN.md",
            "👥 Tài khoản & Token",
            "🧠 Giám đốc AI",
        ]
    )

    with tab1:
        render_tab_projects(db, gh, projects, accounts, all_tasks)
    with tab2:
        render_tab_kanban(db, gh, active_project, all_tasks)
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
