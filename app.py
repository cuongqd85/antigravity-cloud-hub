"""Antigravity Cloud Hub — Trung tâm Điều hành Đa Dự án & Đa Tài khoản Antigravity.

Ứng dụng web chạy 100% trên đám mây (Streamlit Community Cloud), đồng bộ dữ liệu
qua Supabase, GitHub REST API và Gemini (SDK google-genai).
"""

from __future__ import annotations

import hmac
from typing import Any, Optional

import streamlit as st

from ai_director import AIDirector, AIDirectorError, parse_api_keys
from db import (
    Database,
    DatabaseError,
    format_remaining_cooldown,
    now_utc,
    to_vn_str,
)
from github_sync import (
    GitHubClient,
    GitHubError,
    build_plan_markdown,
    normalize_repo,
)

# ---------------------------------------------------------------------------
# Hằng số giao diện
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
AI_MODELS = ["gemini-2.5-flash", "gemini-2.5-pro"]
REQUIRED_SECRET_KEYS = (
    "APP_PASSWORD",
    "SUPABASE_URL",
    "SUPABASE_KEY",
    "GITHUB_TOKEN",
    "GEMINI_API_KEYS",
)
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
# Cấu hình trang & CSS gọn gàng thân thiện di động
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
        padding-top: 1.4rem;
        padding-bottom: 2.5rem;
        max-width: 1280px;
    }
    .ag-dot {
        display: inline-block;
        width: 11px;
        height: 11px;
        border-radius: 50%;
        margin-right: 6px;
        vertical-align: middle;
        border: 1px solid rgba(0, 0, 0, 0.15);
    }
    .ag-pill {
        display: inline-block;
        padding: 3px 10px;
        border-radius: 999px;
        font-size: 0.82rem;
        font-weight: 600;
        line-height: 1.4;
        margin-right: 6px;
        margin-bottom: 4px;
    }
    .ag-pill-ready {
        background-color: rgba(34, 197, 94, 0.15);
        color: #15803d;
        border: 1px solid rgba(34, 197, 94, 0.35);
    }
    .ag-pill-busy {
        background-color: rgba(59, 130, 246, 0.15);
        color: #1d4ed8;
        border: 1px solid rgba(59, 130, 246, 0.35);
    }
    .ag-pill-cooldown {
        background-color: rgba(239, 68, 68, 0.15);
        color: #b91c1c;
        border: 1px solid rgba(239, 68, 68, 0.35);
    }
    .ag-pill-neutral {
        background-color: rgba(100, 116, 139, 0.12);
        color: inherit;
        border: 1px solid rgba(100, 116, 139, 0.25);
    }
    .ag-card-title {
        font-size: 1.12rem;
        font-weight: 700;
        margin-bottom: 2px;
    }
    .ag-muted {
        font-size: 0.86rem;
        opacity: 0.78;
    }
    .ag-conflict-banner {
        padding: 8px 12px;
        border-radius: 8px;
        background-color: rgba(59, 130, 246, 0.14);
        border-left: 4px solid #2563eb;
        font-weight: 600;
        margin: 8px 0 10px 0;
    }
    .stButton > button {
        white-space: normal;
        min-height: 2.35rem;
    }
    @media (max-width: 768px) {
        .block-container {
            padding-left: 0.75rem;
            padding-right: 0.75rem;
        }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# Hàm tiện ích an toàn cho Secrets, URL và hiển thị
# ---------------------------------------------------------------------------
def load_app_secrets() -> tuple[Optional[dict[str, Any]], list[str]]:
    """Đọc toàn bộ khóa từ st.secrets mà không làm sập ứng dụng khi thiếu."""
    missing: list[str] = []
    values: dict[str, Any] = {}

    try:
        secrets_obj = st.secrets
        for key in REQUIRED_SECRET_KEYS:
            if key not in secrets_obj:
                missing.append(key)
                continue
            raw_val = secrets_obj[key]
            if key == "GEMINI_API_KEYS":
                parsed_keys = parse_api_keys(raw_val)
                if not parsed_keys:
                    missing.append(key)
                else:
                    values[key] = parsed_keys
            else:
                text_val = str(raw_val or "").strip()
                if not text_val:
                    missing.append(key)
                else:
                    values[key] = text_val
    except Exception:
        return None, list(REQUIRED_SECRET_KEYS)

    if missing:
        return None, missing
    return values, []


def render_missing_secrets_guide(missing_keys: list[str]) -> None:
    """Hiển thị hướng dẫn cấu hình Secrets rõ ràng bằng tiếng Việt."""
    st.title("🚀 Antigravity Cloud Hub")
    st.warning(
        "Ứng dụng chưa được cấu hình đầy đủ khóa kết nối trong **Streamlit Secrets**."
    )
    if missing_keys:
        st.markdown(
            "**Các khóa còn thiếu hoặc đang để trống:** "
            + ", ".join(f"`{k}`" for k in missing_keys)
        )
    st.markdown(
        """
        ### Cách cài đặt nhanh (30 giây)
        1. Trên **Streamlit Community Cloud**, mở trang quản lý ứng dụng → chọn **Settings** → mục **Secrets**.
        2. Nếu chạy thử trên máy cá nhân, tạo file `.streamlit/secrets.toml` trong thư mục dự án.
        3. Dán mẫu bên dưới, thay bằng thông tin thật của bạn rồi nhấn **Save** và tải lại trang:
        """
    )
    st.code(SECRETS_EXAMPLE_TOML, language="toml")
    st.info(
        "💡 Lưu ý: `SUPABASE_KEY` nên dùng khóa **service_role** (trong Supabase → Settings → API) "
        "để ứng dụng đọc/ghi được các bảng đã bật Row Level Security (RLS)."
    )


def ensure_http_url(raw_url: str) -> str:
    """Đảm bảo URL có tiền tố https:// để dùng an toàn với st.link_button."""
    clean = (raw_url or "").strip()
    if not clean:
        return ""
    if clean.lower().startswith(("http://", "https://")):
        return clean
    return f"https://{clean}"


def account_badge_html(account: dict[str, Any], prefix: str = "") -> str:
    color = str(account.get("color") or "#22c55e")
    label = str(account.get("label") or "Không rõ")
    return (
        f'<span class="ag-dot" style="background-color:{color};"></span>'
        f"<strong>{prefix}{label}</strong>"
    )


def init_session_defaults() -> None:
    defaults: dict[str, Any] = {
        "authenticated": False,
        "active_project_id": None,
        "selected_model": AI_MODELS[0],
        "latest_commits": {},
        "handoff_prompts": {},
        "ai_chats": {},
        "ai_contexts": {},
        "ai_use_context": True,
        "gemini_key_index": 0,
        "health_results": None,
        "confirm_delete_project": None,
        "confirm_delete_account": None,
        "confirm_delete_task": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def render_login_gate(expected_password: str) -> None:
    """Màn hình khóa mật khẩu bằng tiếng Việt."""
    st.markdown("<div style='height: 6vh;'></div>", unsafe_allow_html=True)
    _, center, _ = st.columns([1, 1.4, 1])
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
    """Đưa nội dung mới vào hàng đợi trước khi render st.text_area ở lượt rerun kế."""
    st.session_state[f"plan_pending_{project_id}"] = text


def apply_pending_plan_editor_value(project_id: str) -> None:
    pending_key = f"plan_pending_{project_id}"
    editor_key = f"plan_editor_{project_id}"
    if pending_key in st.session_state:
        st.session_state[editor_key] = st.session_state.pop(pending_key)
    elif editor_key not in st.session_state:
        st.session_state[editor_key] = ""


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------
def render_sidebar(
    db: Database,
    gh: GitHubClient,
    gemini_keys: list[str],
    projects: list[dict[str, Any]],
    accounts: list[dict[str, Any]],
) -> Optional[dict[str, Any]]:
    with st.sidebar:
        st.markdown("## 🚀 Antigravity Cloud Hub")
        st.caption("Điều hành đa dự án, xoay vòng tài khoản & Giám đốc AI.")

        # Thống kê nhanh số nick theo trạng thái
        ready_count = sum(1 for a in accounts if a.get("status") == "ready")
        busy_count = sum(1 for a in accounts if a.get("status") == "busy")
        cool_count = sum(1 for a in accounts if a.get("status") == "cooldown")

        c1, c2, c3 = st.columns(3)
        c1.metric("🟢 Sẵn", ready_count)
        c2.metric("🔵 Chạy", busy_count)
        c3.metric("🔴 Hồi", cool_count)

        st.divider()

        # Bộ chọn Dự án đang làm việc (dùng chung cho Tab 2 & Tab 4)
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
            st.info("Chưa có dự án nào. Hãy thêm dự án ở **Tab 1**.")
            st.session_state["active_project_id"] = None

        # Nút làm mới dữ liệu
        if st.button("🔄 Làm mới dữ liệu", use_container_width=True):
            try:
                unlocked = db.release_expired_cooldowns()
                if unlocked > 0:
                    st.toast(f"Đã mở khóa {unlocked} tài khoản hết hồi token!", icon="🟢")
                else:
                    st.toast("Đã đồng bộ dữ liệu mới nhất từ Supabase.", icon="✅")
            except DatabaseError as exc:
                st.error(str(exc))
            st.rerun()

        # Chọn model mặc định cho Phòng Giám đốc AI
        current_model = st.session_state.get("selected_model", AI_MODELS[0])
        if current_model not in AI_MODELS:
            current_model = AI_MODELS[0]
        selected_model = st.selectbox(
            "🧠 Model Giám đốc AI",
            options=AI_MODELS,
            index=AI_MODELS.index(current_model),
            help="gemini-2.5-flash nhanh & tiết kiệm; gemini-2.5-pro suy luận sâu hơn.",
        )
        st.session_state["selected_model"] = selected_model

        # Kiểm tra kết nối
        with st.expander("🔌 Kiểm tra kết nối", expanded=False):
            st.caption(f"Đã nạp **{len(gemini_keys)}** Gemini API Key từ Secrets.")
            if st.button("Chạy kiểm tra ngay", use_container_width=True):
                with st.spinner("Đang kiểm tra Supabase, GitHub và Gemini..."):
                    sb_ok, sb_msg = db.test_connection()
                    gh_ok, gh_msg = gh.test_connection()
                    try:
                        director = AIDirector(
                            gemini_keys,
                            start_index=st.session_state.get("gemini_key_index", 0),
                        )
                        gm_ok, gm_msg, new_idx = director.test_keys(model=selected_model)
                        st.session_state["gemini_key_index"] = new_idx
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
# Tab 1: Điều hành Dự án & Bàn giao ca (Cloud Handoff)
# ---------------------------------------------------------------------------
def render_tab_projects(
    db: Database,
    gh: GitHubClient,
    projects: list[dict[str, Any]],
    accounts: list[dict[str, Any]],
) -> None:
    st.subheader("🚀 Điều hành Dự án & Bàn giao ca (Cloud Handoff)")
    st.caption(
        "Quản lý toàn bộ dự án, chống chạy trùng tài khoản và sinh câu lệnh bàn giao ca 1-click."
    )

    acc_map = {a["id"]: a for a in accounts}
    acc_options = [""] + [a["id"] for a in accounts]

    def _fmt_acc_option(aid: str) -> str:
        if not aid:
            return "— Chưa gán nick chính —"
        acc = acc_map.get(aid)
        if not acc:
            return "— Không xác định —"
        status_icon = {"ready": "🟢", "busy": "🔵", "cooldown": "🔴"}.get(
            acc.get("status", "ready"), "⚪"
        )
        return f"{status_icon} {acc['label']}"

    # Form thêm dự án mới
    with st.expander("➕ Thêm dự án mới", expanded=not bool(projects)):
        with st.form("create_project_form", clear_on_submit=True):
            c1, c2 = st.columns([1.2, 1])
            p_name = c1.text_input("Tên dự án *", placeholder="VD: Web Quản lý Kho v2")
            p_repo = c2.text_input(
                "Kho GitHub (owner/repo) *",
                placeholder="VD: username/my-project",
            )
            c3, c4, c5 = st.columns([0.8, 1.2, 1])
            p_branch = c3.text_input("Nhánh mặc định", value="main")
            p_live = c4.text_input(
                "Link web live (nếu có)",
                placeholder="https://my-app.streamlit.app",
            )
            p_primary = c5.selectbox(
                "Tài khoản phụ trách chính",
                options=acc_options,
                format_func=_fmt_acc_option,
            )
            p_notes = st.text_area(
                "Ghi chú / Mục tiêu dự án",
                placeholder="Ghi ngắn gọn công nghệ, lưu ý hoặc mục tiêu hiện tại...",
                height=75,
            )
            submitted = st.form_submit_button(
                "💾 Lưu dự án mới",
                type="primary",
                use_container_width=True,
            )
            if submitted:
                try:
                    norm_repo = normalize_repo(p_repo)
                    created = db.create_project(
                        name=p_name,
                        github_repo=norm_repo,
                        branch=p_branch,
                        live_url=p_live,
                        primary_account_id=p_primary or None,
                        notes=p_notes,
                    )
                    if created.get("id"):
                        st.session_state["active_project_id"] = created["id"]
                    st.success(f"Đã thêm dự án **{p_name.strip()}** (`{norm_repo}`).")
                    st.rerun()
                except (GitHubError, DatabaseError) as exc:
                    st.error(str(exc))

    if not projects:
        st.info("Chưa có dự án nào. Hãy điền thông tin ở khung **Thêm dự án mới** bên trên.")
        return

    # Hiển thị từng dự án dạng thẻ
    for project in projects:
        pid = project["id"]
        repo = project.get("github_repo", "")
        branch = project.get("branch") or "main"
        live_url = ensure_http_url(project.get("live_url") or "")
        primary_id = project.get("primary_account_id")
        primary_acc = acc_map.get(primary_id) if primary_id else None
        busy_accs = [
            a for a in accounts if a.get("status") == "busy" and a.get("current_project_id") == pid
        ]
        ready_accs = [
            a for a in accounts if a.get("status") == "ready"
        ]

        with st.container(border=True):
            # Tiêu đề thẻ & cảnh báo chống xung đột
            top_left, top_right = st.columns([2.2, 1])
            with top_left:
                st.markdown(
                    f'<div class="ag-card-title">{project["name"]}</div>',
                    unsafe_allow_html=True,
                )
                st.markdown(
                    f'<div class="ag-muted">GitHub: <code>{repo}</code> · Nhánh: <code>{branch}</code></div>',
                    unsafe_allow_html=True,
                )
            with top_right:
                if primary_acc:
                    st.markdown(
                        f'<div style="text-align:right;">Nick chính: '
                        f'{account_badge_html(primary_acc)}</div>',
                        unsafe_allow_html=True,
                    )
                else:
                    st.markdown(
                        '<div style="text-align:right;" class="ag-muted">Chưa gán nick chính</div>',
                        unsafe_allow_html=True,
                    )

            if busy_accs:
                busy_names = ", ".join(a["label"] for a in busy_accs)
                st.markdown(
                    f'<div class="ag-conflict-banner">🔵 Đang chạy bởi: {busy_names}</div>',
                    unsafe_allow_html=True,
                )

            if project.get("notes"):
                st.caption(f"📝 {project['notes']}")

            # Hàng liên kết nhanh & nút kiểm tra commit
            link_cols = st.columns(4)
            with link_cols[0]:
                st.link_button(
                    "🌐 Mở Antigravity Web",
                    ANTIGRAVITY_WEB_URL,
                    use_container_width=True,
                )
            with link_cols[1]:
                st.link_button(
                    "📂 Mở kho GitHub",
                    f"https://github.com/{repo}/tree/{branch}",
                    use_container_width=True,
                )
            with link_cols[2]:
                if live_url:
                    st.link_button(
                        "🌍 Mở web live",
                        live_url,
                        use_container_width=True,
                    )
                else:
                    st.button(
                        "🌍 Chưa có web live",
                        disabled=True,
                        key=f"nolive_{pid}",
                        use_container_width=True,
                    )
            with link_cols[3]:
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

            # Kết quả commit mới nhất (nếu đã bấm xem)
            commit = st.session_state["latest_commits"].get(pid)
            if commit:
                st.info(
                    f"**Commit mới nhất (`{commit['sha']}`)** — {commit['message']}\n\n"
                    f"👤 Tác giả: **{commit['author']}** · 🕒 Lúc: **{commit['date_vn']}** (giờ VN) · "
                    f"[Xem chi tiết]({commit['url']})"
                )

            # Bộ nút điều phối 1-click
            act1, act2, act3 = st.columns(3)
            with act1:
                if st.button(
                    "▶️ Bắt đầu ca (Nick chính)",
                    key=f"btn_start_{pid}",
                    use_container_width=True,
                    type="primary" if not busy_accs else "secondary",
                ):
                    if not primary_acc:
                        st.warning(
                            "Dự án chưa gán **Nick chính**. Hãy mở mục **Sửa / Xóa dự án** để chọn."
                        )
                    elif primary_acc.get("status") == "cooldown":
                        rem, ready_vn = format_remaining_cooldown(primary_acc.get("ready_at"))
                        st.warning(
                            f"Nick chính **{primary_acc['label']}** đang hồi token "
                            f"(còn {rem}, sẵn sàng lúc {ready_vn} giờ VN). "
                            "Hãy dùng **Gọi nick chi viện** hoặc mở khóa ở Tab 3."
                        )
                    else:
                        try:
                            db.set_account_busy(primary_acc["id"], pid)
                            st.session_state["handoff_prompts"][pid] = {
                                "title": f"Lệnh Bắt đầu ca cho nick {primary_acc['label']} (bấm nút Copy ở góc phải khung):",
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

            with act2:
                st.caption("Hoặc điều phối sang nick khác:")
                if ready_accs:
                    default_backup = ready_accs[0]
                    st.caption(f"Gợi ý chi viện: 🟢 **{default_backup['label']}**")
                else:
                    st.caption("⚠️ Hiện không còn nick nào Sẵn sàng.")

            with act3:
                if busy_accs:
                    st.caption(f"Đang chiếm ca: **{len(busy_accs)}** nick")
                else:
                    st.caption("Dự án hiện đang trống ca.")

            # Khung gọi nick chi viện (tùy chọn chuyển nick cũ sang cooldown/ready)
            col_backup_exp, col_release_exp = st.columns(2)
            with col_backup_exp:
                with st.expander("🆘 Gọi nick chi viện & Bàn giao ca"):
                    if not ready_accs:
                        st.warning(
                            "Không có tài khoản nào đang **Sẵn sàng** trong Kho Tài khoản (Tab 3)."
                        )
                    else:
                        backup_ids = [a["id"] for a in ready_accs]
                        chosen_backup_id = st.selectbox(
                            "Chọn nick chi viện (tự gợi ý nick rảnh đầu tiên)",
                            options=backup_ids,
                            format_func=lambda aid: f"🟢 {acc_map[aid]['label']}",
                            key=f"backup_select_{pid}",
                        )
                        old_action = "none"
                        cooldown_minutes = 60
                        if busy_accs:
                            old_action = st.radio(
                                "Xử lý nick đang chạy cũ",
                                options=["cooldown", "ready"],
                                format_func=lambda v: (
                                    "🔴 Chuyển sang Đang hồi token"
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
                            "🔄 Xác nhận Bàn giao ca",
                            key=f"confirm_handoff_{pid}",
                            type="primary",
                            use_container_width=True,
                        ):
                            try:
                                for old_acc in busy_accs:
                                    if old_acc["id"] == chosen_backup_id:
                                        continue
                                    if old_action == "cooldown":
                                        db.set_account_cooldown(old_acc["id"], cooldown_minutes)
                                    elif old_action == "ready":
                                        db.set_account_ready(old_acc["id"])
                                db.set_account_busy(chosen_backup_id, pid)
                                backup_label = acc_map[chosen_backup_id]["label"]
                                st.session_state["handoff_prompts"][pid] = {
                                    "title": f"Lệnh Bàn giao ca chuẩn cho nick chi viện {backup_label}:",
                                    "text": HANDOFF_PROMPT,
                                }
                                st.toast(
                                    f"Đã bàn giao ca sang nick {backup_label}!",
                                    icon="🔄",
                                )
                                st.rerun()
                            except DatabaseError as exc:
                                st.error(str(exc))

            # Khung chốt ca / giải phóng tài khoản đang chạy
            with col_release_exp:
                with st.expander("✅ Chốt ca / Giải phóng"):
                    if not busy_accs:
                        st.caption("Không có tài khoản nào đang chạy trên dự án này.")
                    else:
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
                                        db.set_account_ready(a["id"])
                                    st.toast("Đã chốt ca và trả nick về Sẵn sàng.", icon="🟢")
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
                                        f"Đã chuyển nick sang hồi token ({release_cool_min} phút).",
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
            with st.expander("⚙️ Sửa / Xóa dự án"):
                with st.form(f"edit_proj_form_{pid}"):
                    ec1, ec2 = st.columns([1.2, 1])
                    e_name = ec1.text_input("Tên dự án", value=project["name"])
                    e_repo = ec2.text_input("Kho GitHub", value=repo)
                    ec3, ec4, ec5 = st.columns([0.8, 1.2, 1])
                    e_branch = ec3.text_input("Nhánh", value=branch)
                    e_live = ec4.text_input("Link web live", value=project.get("live_url") or "")
                    cur_prim_idx = (
                        acc_options.index(primary_id) if primary_id in acc_options else 0
                    )
                    e_primary = ec5.selectbox(
                        "Nick chính",
                        options=acc_options,
                        index=cur_prim_idx,
                        format_func=_fmt_acc_option,
                    )
                    e_notes = st.text_area("Ghi chú", value=project.get("notes") or "", height=70)
                    save_clicked = st.form_submit_button("💾 Cập nhật dự án", use_container_width=True)
                    if save_clicked:
                        try:
                            norm_e_repo = normalize_repo(e_repo)
                            db.update_project(
                                pid,
                                name=e_name,
                                github_repo=norm_e_repo,
                                branch=e_branch,
                                live_url=e_live,
                                primary_account_id=e_primary or None,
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

    # Thêm thẻ việc mới
    with st.expander("➕ Thêm thẻ việc mới", expanded=False):
        with st.form(f"add_task_form_{pid}", clear_on_submit=True):
            tc1, tc2 = st.columns([2.2, 1])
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

    # 3 cột Kanban
    columns_meta = [
        ("todo", "📋 Cần làm", None, "doing"),
        ("doing", "⚡ Đang làm", "todo", "done"),
        ("done", "✅ Đã xong", "doing", None),
    ]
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

                    # Nút mũi tên chuyển cột nhanh
                    nav_left, nav_right = st.columns(2)
                    with nav_left:
                        if prev_status and st.button(
                            "⬅️ Lùi cột",
                            key=f"move_prev_{tid}",
                            use_container_width=True,
                        ):
                            try:
                                db.update_task(tid, status=prev_status)
                                st.rerun()
                            except DatabaseError as exc:
                                st.error(str(exc))
                    with nav_right:
                        if next_status and st.button(
                            "Sang cột ➡️",
                            key=f"move_next_{tid}",
                            use_container_width=True,
                        ):
                            try:
                                db.update_task(tid, status=next_status)
                                st.rerun()
                            except DatabaseError as exc:
                                st.error(str(exc))

                    # Sửa / xóa thẻ việc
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
                            dc1, dc2 = st.columns(2)
                            if dc1.button(
                                "Xóa hẳn",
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
                            if dc2.button("Hủy", key=f"del_t_no_{tid}", use_container_width=True):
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

    # Xem & Sửa trực tiếp PLAN.md trên GitHub
    st.markdown("### 📝 Xem & Sửa trực tiếp `PLAN.md` trên GitHub")
    apply_pending_plan_editor_value(pid)

    btn_load_col, btn_save_col = st.columns(2)
    with btn_load_col:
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
        height=300,
        placeholder="Nhấn 'Tải PLAN.md từ GitHub' hoặc 'Đẩy bảng Kanban thành PLAN.md' để bắt đầu...",
    )

    with btn_save_col:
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
# Tab 3: Kho Tài khoản (Account Pool) & Đồng hồ hồi Token
# ---------------------------------------------------------------------------
def render_tab_accounts(
    db: Database,
    projects: list[dict[str, Any]],
    accounts: list[dict[str, Any]],
) -> None:
    st.subheader("👥 Kho Tài khoản (Account Pool) & Đồng hồ hồi Token")
    st.caption(
        "Theo dõi trạng thái từng nick Google/Antigravity. "
        "Hệ thống tự động mở khóa khi hết thời gian hồi token (hiển thị giờ Việt Nam UTC+7)."
    )

    proj_map = {p["id"]: p for p in projects}

    # Form thêm tài khoản
    with st.expander("➕ Thêm tài khoản Google mới", expanded=not bool(accounts)):
        with st.form("create_account_form", clear_on_submit=True):
            ac1, ac2, ac3 = st.columns([1.4, 1.6, 0.6])
            a_label = ac1.text_input("Tên gợi nhớ *", placeholder="VD: Nick 01 (Pro)")
            a_email = ac2.text_input("Email ghi chú", placeholder="nick01@gmail.com")
            a_color = ac3.color_picker("Màu nhãn", value="#22c55e")
            if st.form_submit_button("💾 Thêm tài khoản", type="primary", use_container_width=True):
                try:
                    db.create_account(a_label, a_email, a_color)
                    st.success(f"Đã thêm tài khoản **{a_label.strip()}**.")
                    st.rerun()
                except DatabaseError as exc:
                    st.error(str(exc))

    if not accounts:
        st.info("Chưa có tài khoản nào trong kho. Hãy thêm tài khoản ở khung bên trên.")
        return

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Tổng tài khoản", len(accounts))
    m2.metric("🟢 Sẵn sàng", sum(1 for a in accounts if a.get("status") == "ready"))
    m3.metric("🔵 Đang chạy", sum(1 for a in accounts if a.get("status") == "busy"))
    m4.metric("🔴 Đang hồi", sum(1 for a in accounts if a.get("status") == "cooldown"))

    st.divider()

    for acc in accounts:
        aid = acc["id"]
        status = acc.get("status") or "ready"
        color = acc.get("color") or "#22c55e"
        email = acc.get("email") or ""
        cur_pid = acc.get("current_project_id")
        cur_proj_name = proj_map[cur_pid]["name"] if cur_pid in proj_map else "Dự án khác"

        with st.container(border=True):
            left, right = st.columns([2, 1.4])
            with left:
                st.markdown(
                    f'<span class="ag-dot" style="background-color:{color};"></span>'
                    f'<span style="font-size:1.06rem;font-weight:700;">{acc["label"]}</span>',
                    unsafe_allow_html=True,
                )
                if email:
                    st.caption(f"✉️ {email}")

            with right:
                if status == "ready":
                    st.markdown(
                        '<div style="text-align:right;">'
                        '<span class="ag-pill ag-pill-ready">🟢 Sẵn sàng</span></div>',
                        unsafe_allow_html=True,
                    )
                elif status == "busy":
                    st.markdown(
                        f'<div style="text-align:right;">'
                        f'<span class="ag-pill ag-pill-busy">🔵 Đang chạy {cur_proj_name}</span></div>',
                        unsafe_allow_html=True,
                    )
                else:
                    remaining, ready_hhmm = format_remaining_cooldown(acc.get("ready_at"))
                    st.markdown(
                        f'<div style="text-align:right;">'
                        f'<span class="ag-pill ag-pill-cooldown">'
                        f"🔴 Đang hồi token (còn {remaining} — sẵn sàng lúc {ready_hhmm} giờ VN)"
                        f"</span></div>",
                        unsafe_allow_html=True,
                    )

            # Báo hết token nhanh
            st.caption("⏱️ **Báo hết token:**")
            q1, q2, q3, q4, q5 = st.columns([1, 1, 1, 1, 1.5])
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
                            st.toast(f"{acc['label']}: hồi token {label_txt}.", icon="🔴")
                            st.rerun()
                        except DatabaseError as exc:
                            st.error(str(exc))

            with q5:
                qc_in, qc_btn = st.columns([1.1, 1])
                custom_min = qc_in.number_input(
                    "Phút",
                    min_value=1,
                    max_value=1440,
                    value=45,
                    label_visibility="collapsed",
                    key=f"custom_min_{aid}",
                )
                if qc_btn.button("Đặt", key=f"set_custom_{aid}", use_container_width=True):
                    try:
                        db.set_account_cooldown(aid, int(custom_min))
                        st.toast(f"{acc['label']}: hồi token {int(custom_min)} phút.", icon="🔴")
                        st.rerun()
                    except DatabaseError as exc:
                        st.error(str(exc))

            # Nút mở khóa sớm
            if status in ("cooldown", "busy"):
                if st.button(
                    "🟢 Mở khóa sớm (đưa về Sẵn sàng)",
                    key=f"unlock_{aid}",
                    use_container_width=True,
                ):
                    try:
                        db.set_account_ready(aid)
                        st.toast(f"Đã mở khóa sớm cho {acc['label']}!", icon="🟢")
                        st.rerun()
                    except DatabaseError as exc:
                        st.error(str(exc))

            # Sửa / Xóa tài khoản
            with st.expander("⚙️ Sửa / Xóa tài khoản"):
                with st.form(f"edit_acc_{aid}"):
                    ec1, ec2, ec3 = st.columns([1.4, 1.6, 0.6])
                    el = ec1.text_input("Tên gợi nhớ", value=acc["label"])
                    ee = ec2.text_input("Email ghi chú", value=email)
                    ecol = ec3.color_picker("Màu nhãn", value=color)
                    if st.form_submit_button("💾 Cập nhật tài khoản", use_container_width=True):
                        try:
                            db.update_account(aid, label=el, email=ee, color=ecol)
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
# Tab 4: Phòng Giám đốc AI (Tự xoay vòng Gemini API Key)
# ---------------------------------------------------------------------------
def render_tab_ai_director(
    db: Database,
    gh: GitHubClient,
    gemini_keys: list[str],
    active_project: Optional[dict[str, Any]],
) -> None:
    st.subheader("🧠 Phòng Giám đốc AI")
    if not active_project:
        st.info("Hãy chọn hoặc tạo một dự án ở **Tab 1** trước khi trao đổi với Giám đốc AI.")
        return

    pid = active_project["id"]
    repo = active_project["github_repo"]
    branch = active_project.get("branch") or "main"
    selected_model = st.session_state.get("selected_model", AI_MODELS[0])

    # Thanh điều khiển bối cảnh & hội thoại
    ctrl1, ctrl2, ctrl3 = st.columns([2, 1.1, 1])
    with ctrl1:
        use_context = st.toggle(
            "Tự động đọc bối cảnh dự án từ GitHub",
            value=st.session_state.get("ai_use_context", True),
            help="Đọc PLAN.md và cây thư mục kho (tối đa 150 tệp nguồn) để Giám đốc AI hiểu sát dự án.",
        )
        st.session_state["ai_use_context"] = use_context

    with ctrl2:
        if use_context and st.button("🔄 Nạp lại GitHub", use_container_width=True):
            with st.spinner("Đang đọc PLAN.md và cây thư mục từ GitHub..."):
                ctx = gh.get_project_context(repo, branch, max_paths=150)
                st.session_state["ai_contexts"][pid] = ctx
                st.toast("Đã cập nhật bối cảnh GitHub mới nhất!", icon="🔄")

    with ctrl3:
        if st.button("🗑️ Xóa cuộc trò chuyện", use_container_width=True):
            st.session_state["ai_chats"][pid] = []
            st.rerun()

    # Tự tải bối cảnh nếu đang bật mà chưa cache cho dự án này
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
        f"Đang dùng **Key #{current_key_num}/{len(gemini_keys)}** (tự xoay vòng khi lỗi hạn mức) · "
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

    # Hiển thị lịch sử chat kèm 2 nút hành động dưới mỗi câu trả lời của AI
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
                                # Đồng bộ lại trình soạn thảo ở Tab 2 & cache bối cảnh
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

    # Ô nhập câu hỏi mới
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
                            "model": selected_model,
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

    # Khởi tạo các lớp kết nối đám mây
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

    gemini_keys: list[str] = secrets_cfg["GEMINI_API_KEYS"]

    # Tự động quét và mở khóa tài khoản hết thời gian hồi token mỗi lần tải trang
    try:
        unlocked_count = db.release_expired_cooldowns()
        if unlocked_count > 0:
            st.toast(
                f"Đã tự động mở khóa {unlocked_count} tài khoản đã hết thời gian hồi token!",
                icon="🟢",
            )
        projects = db.list_projects()
        accounts = db.list_accounts()
    except DatabaseError as exc:
        st.error(str(exc))
        st.info(
            "Gợi ý: Kiểm tra lại `SUPABASE_URL`, khóa `service_role` trong `SUPABASE_KEY` "
            "và đảm bảo đã chạy file `setup_supabase.sql` trên Supabase."
        )
        st.stop()

    active_project = render_sidebar(db, gh, gemini_keys, projects, accounts)

    tab1, tab2, tab3, tab4 = st.tabs(
        [
            "🚀 Điều hành & Bàn giao ca",
            "📋 Kanban & PLAN.md",
            "👥 Kho Tài khoản",
            "🧠 Phòng Giám đốc AI",
        ]
    )

    with tab1:
        render_tab_projects(db, gh, projects, accounts)
    with tab2:
        render_tab_kanban(db, gh, active_project)
    with tab3:
        render_tab_accounts(db, projects, accounts)
    with tab4:
        render_tab_ai_director(db, gh, gemini_keys, active_project)


if __name__ == "__main__":
    main()
