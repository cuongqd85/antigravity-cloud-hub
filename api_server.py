"""FastAPI local backend for Boss Anti (Antigravity Cloud Hub).

Serves a strict localhost-only REST API (127.0.0.1:8767) wrapping the core
modules (`db.py`, `github_sync.py`, `ai_director.py`) plus static assets from
`web-ui/dist` when built. Never exposes raw API keys, tokens, or passwords.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets as py_secrets
import time
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import ai_director as _ai_mod
import github_sync as _gh_mod

try:
    import db as _db_mod
    _DB_IMPORT_ERROR: Optional[str] = None
except ImportError as exc:
    _db_mod = None  # type: ignore[assignment]
    _DB_IMPORT_ERROR = str(exc)

AIDirector = _ai_mod.AIDirector
AIDirectorError = _ai_mod.AIDirectorError
DEFAULT_AI_MODELS = list(_ai_mod.DEFAULT_AI_MODELS)
diagnose_api_key = _ai_mod.diagnose_api_key
mask_api_key = _ai_mod.mask_api_key
parse_api_keys = _ai_mod.parse_api_keys

GitHubClient = _gh_mod.GitHubClient
GitHubError = _gh_mod.GitHubError
build_plan_markdown = _gh_mod.build_plan_markdown
normalize_repo = _gh_mod.normalize_repo

BASE_DIR = Path(__file__).resolve().parent
SECRETS_TOML_PATH = BASE_DIR / ".streamlit" / "secrets.toml"
WEB_DIST_DIR = BASE_DIR / "web-ui" / "dist"

REQUIRED_SECRET_KEYS = (
    "APP_PASSWORD",
    "SUPABASE_URL",
    "SUPABASE_KEY",
    "GITHUB_TOKEN",
)

WORK_STATUS_META: dict[str, dict[str, str]] = {
    "active": {"label": "Đang triển khai", "tone": "busy"},
    "planning": {"label": "Lên kế hoạch", "tone": "planning"},
    "paused": {"label": "Tạm dừng", "tone": "warn"},
    "completed": {"label": "Hoàn thành", "tone": "ready"},
}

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

AI_STARTER_PROMPTS = [
    {
        "label": "Lập kế hoạch & tách việc",
        "prompt": (
            "Dựa trên bối cảnh dự án hiện tại, hãy đề xuất 5 đầu việc ưu tiên nhất cần làm tiếp theo "
            "theo thứ tự từ dễ đến khó để tôi tách vào bảng Kanban."
        ),
    },
    {
        "label": "Rà soát kiến trúc repo",
        "prompt": (
            "Hãy rà soát nhanh cấu trúc thư mục và PLAN.md của dự án này, chỉ ra các rủi ro kỹ thuật "
            "hoặc điểm có thể tối ưu trước khi triển khai tính năng mới."
        ),
    },
    {
        "label": "Ý tưởng nâng cấp UX",
        "prompt": (
            "Hãy đề xuất 3 cải tiến giao diện & trải nghiệm người dùng thực tế, gọn nhẹ và dễ làm nhất "
            "cho dự án này."
        ),
    },
]

_SESSION_SECRET = py_secrets.token_bytes(32)
_REVOKED_TOKENS: set[str] = set()
_SESSION_TTL_SECONDS = 86400
_VN_TZ = timezone(timedelta(hours=7))


def _now_vn_str(fmt: str = "%H:%M · %d/%m/%Y") -> str:
    if _db_mod is not None:
        return _db_mod.to_vn_str(_db_mod.now_utc(), fmt=fmt)
    return datetime.now(_VN_TZ).strftime(fmt)


def _format_cooldown(ready_at: Optional[str]) -> tuple[str, str]:
    if _db_mod is not None:
        return _db_mod.format_remaining_cooldown(ready_at)
    return "0p", "--:--"


def _load_secrets_config() -> tuple[Optional[dict[str, Any]], list[str]]:
    """Load runtime credentials from env or `.streamlit/secrets.toml` without logging values."""
    raw_map: dict[str, Any] = {}
    if SECRETS_TOML_PATH.exists():
        try:
            with SECRETS_TOML_PATH.open("rb") as fh:
                parsed = tomllib.load(fh)
            if isinstance(parsed, dict):
                raw_map.update(parsed)
        except Exception:
            pass

    values: dict[str, Any] = {}
    missing: list[str] = []
    for key in REQUIRED_SECRET_KEYS:
        env_val = os.environ.get(key)
        candidate = env_val if env_val is not None else raw_map.get(key)
        text_val = str(candidate or "").strip()
        if not text_val:
            missing.append(key)
        else:
            values[key] = text_val

    raw_gemini = os.environ.get("GEMINI_API_KEYS")
    if raw_gemini is None:
        raw_gemini = raw_map.get("GEMINI_API_KEYS", "")
    values["GEMINI_API_KEYS"] = parse_api_keys(raw_gemini)

    if missing:
        return None, missing
    return values, []


def _issue_session_token(password: str) -> str:
    """Create a short-lived HMAC-signed session token bound to this server process."""
    exp = int(time.time()) + _SESSION_TTL_SECONDS
    nonce = py_secrets.token_hex(8)
    pw_tag = hashlib.sha256(password.encode("utf-8")).hexdigest()[:12]
    payload = f"{exp}.{nonce}.{pw_tag}"
    sig = hmac.new(_SESSION_SECRET, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def _verify_session_token(token: Optional[str], expected_password: str) -> bool:
    if not token or token in _REVOKED_TOKENS:
        return False
    parts = token.split(".")
    if len(parts) != 4:
        return False
    exp_s, nonce, pw_tag, sig = parts
    payload = f"{exp_s}.{nonce}.{pw_tag}"
    expected_sig = hmac.new(_SESSION_SECRET, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        return False
    expected_pw_tag = hashlib.sha256(expected_password.encode("utf-8")).hexdigest()[:12]
    if not hmac.compare_digest(pw_tag, expected_pw_tag):
        return False
    try:
        return int(exp_s) >= int(time.time())
    except ValueError:
        return False


def _extract_bearer_token(
    x_hub_token: Optional[str] = Header(default=None, alias="X-Hub-Token"),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
) -> Optional[str]:
    if x_hub_token and x_hub_token.strip():
        return x_hub_token.strip()
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def require_auth(
    token: Optional[str] = Depends(_extract_bearer_token),
) -> dict[str, Any]:
    """Ensure config exists and caller holds a valid session token."""
    cfg, missing = _load_secrets_config()
    if cfg is None:
        raise HTTPException(
            status_code=503,
            detail={"code": "missing_secrets", "missing_keys": missing},
        )
    if not _verify_session_token(token, cfg["APP_PASSWORD"]):
        raise HTTPException(status_code=401, detail="Phiên đăng nhập không hợp lệ hoặc đã hết hạn.")
    return cfg


def _get_db(cfg: dict[str, Any]) -> Any:
    if _db_mod is None:
        raise HTTPException(
            status_code=503,
            detail=f"Thiếu thư viện 'supabase' ({_DB_IMPORT_ERROR}). Chạy: pip install -r requirements.txt",
        )
    try:
        return _db_mod.Database(cfg["SUPABASE_URL"], cfg["SUPABASE_KEY"])
    except _db_mod.DatabaseError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


def _get_gh(cfg: dict[str, Any]) -> GitHubClient:
    try:
        return GitHubClient(cfg["GITHUB_TOKEN"])
    except GitHubError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


def _handle_domain_error(exc: Exception) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


def _sanitize_gemini_row(row: dict[str, Any]) -> dict[str, Any]:
    """Strip raw `api_key` and expose only masked preview."""
    raw = str(row.get("api_key") or "")
    safe = {k: v for k, v in row.items() if k != "api_key"}
    safe["api_key_masked"] = mask_api_key(raw)
    return safe


def _sanitize_diagnostic(diag: dict[str, Any], raw_key: str) -> dict[str, Any]:
    """Ensure diagnostic payloads never leak raw key material."""
    clean = dict(diag)
    clean["key_masked"] = mask_api_key(raw_key)
    return clean


def _build_effective_keys(
    db: Any,
    cfg: dict[str, Any],
    use_secrets_keys: bool = True,
) -> tuple[list[str], list[dict[str, Any]], list[dict[str, Any]]]:
    db_rows = db.list_gemini_keys()
    sec_raw: list[str] = cfg.get("GEMINI_API_KEYS") or []

    combined: list[str] = []
    seen: set[str] = set()
    if use_secrets_keys:
        for k in sec_raw:
            clean = str(k or "").strip()
            if clean and clean not in seen:
                seen.add(clean)
                combined.append(clean)

    for row in db_rows:
        if not row.get("is_active", True):
            continue
        clean = str(row.get("api_key") or "").strip()
        if clean and clean not in seen:
            seen.add(clean)
            combined.append(clean)

    secrets_meta = [
        {
            "slot": f"sec_{idx}",
            "label": f"Secrets Key #{idx}",
            "api_key_masked": mask_api_key(k),
            "source": "secrets",
        }
        for idx, k in enumerate(sec_raw, start=1)
    ]
    web_meta = [_sanitize_gemini_row(r) for r in db_rows]
    return combined, secrets_meta, web_meta


def _enrich_accounts(accounts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    enriched: list[dict[str, Any]] = []
    for acc in accounts:
        item = dict(acc)
        if item.get("status") == "cooldown":
            rem, ready_vn = _format_cooldown(item.get("ready_at"))
            item["cooldown_remaining"] = rem
            item["ready_vn"] = ready_vn
        enriched.append(item)
    return enriched


# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------
class LoginRequest(BaseModel):
    password: str = Field(min_length=1)


class ProjectCreateRequest(BaseModel):
    name: str = Field(min_length=1)
    github_repo: str = Field(min_length=1)
    branch: str = "main"
    live_url: str = ""
    primary_account_id: Optional[str] = None
    notes: str = ""
    work_status: str = "active"


class ProjectUpdateRequest(BaseModel):
    name: Optional[str] = None
    github_repo: Optional[str] = None
    branch: Optional[str] = None
    live_url: Optional[str] = None
    primary_account_id: Optional[str] = None
    notes: Optional[str] = None
    work_status: Optional[str] = None


class GitHubScanRequest(BaseModel):
    include_archived: bool = False
    max_repos: int = Field(default=100, ge=1, le=200)


class GitHubSyncRequest(BaseModel):
    repos: list[dict[str, Any]]


class BatchCommitsRequest(BaseModel):
    project_ids: Optional[list[str]] = None


class ShiftHandoffRequest(BaseModel):
    backup_account_id: str
    old_action: str = Field(default="cooldown", pattern="^(cooldown|ready|none)$")
    cooldown_minutes: int = Field(default=60, ge=1, le=1440)


class ShiftReleaseRequest(BaseModel):
    token_used_pct: int = Field(ge=0, le=100)
    to_cooldown: bool = False
    cooldown_minutes: int = Field(default=60, ge=1, le=1440)


class TaskCreateRequest(BaseModel):
    project_id: str
    title: str = Field(min_length=1)
    description: str = ""
    status: str = Field(default="todo", pattern="^(todo|doing|done)$")


class TaskUpdateRequest(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    status: Optional[str] = Field(default=None, pattern="^(todo|doing|done)$")


class PlanUpdateRequest(BaseModel):
    content: str = Field(min_length=1)
    commit_message: Optional[str] = None


class AccountCreateRequest(BaseModel):
    label: str = Field(min_length=1)
    email: str = ""
    color: str = "#22c55e"
    token_used_pct: int = Field(default=0, ge=0, le=100)
    token_note: str = ""


class AccountUpdateRequest(BaseModel):
    label: Optional[str] = None
    email: Optional[str] = None
    color: Optional[str] = None
    token_used_pct: Optional[int] = Field(default=None, ge=0, le=100)
    token_note: Optional[str] = None


class AccountBusyRequest(BaseModel):
    project_id: str


class AccountReadyRequest(BaseModel):
    reset_token: bool = False


class AccountCooldownRequest(BaseModel):
    minutes: int = Field(default=60, ge=1, le=1440)


class AccountTokenRequest(BaseModel):
    pct: int = Field(ge=0, le=100)
    note: Optional[str] = None


class GeminiKeyCreateRequest(BaseModel):
    api_key: str = Field(min_length=1)
    label: str = ""
    notes: str = ""


class GeminiKeyBulkRequest(BaseModel):
    raw_keys: str = Field(min_length=1)
    label_prefix: str = "Key Web"


class GeminiKeyActiveRequest(BaseModel):
    is_active: bool


class GeminiDiagnoseRequest(BaseModel):
    slot: Optional[str] = None  # e.g. "sec_1", DB uuid, or None/"all"
    use_secrets_keys: bool = True


class HealthCheckRequest(BaseModel):
    model: str = DEFAULT_AI_MODELS[0]
    key_index: int = 0
    use_secrets_keys: bool = True


class AIModelsRequest(BaseModel):
    key_index: int = 0
    use_secrets_keys: bool = True


class AIChatRequest(BaseModel):
    project_id: str
    user_message: str = Field(min_length=1)
    history: list[dict[str, Any]] = Field(default_factory=list)
    model: str = DEFAULT_AI_MODELS[0]
    key_index: int = 0
    use_secrets_keys: bool = True
    use_context: bool = True
    project_context: Optional[dict[str, Any]] = None


class AIExtractKanbanRequest(BaseModel):
    project_id: str
    source_text: str = Field(min_length=1)
    model: str = DEFAULT_AI_MODELS[0]
    key_index: int = 0
    use_secrets_keys: bool = True


class AIAppendPlanRequest(BaseModel):
    project_id: str
    addition_markdown: str = Field(min_length=1)
    header_label: str = "Ghi chú từ Phòng Giám đốc AI"


# ---------------------------------------------------------------------------
# App Setup & Strict Localhost CORS
# ---------------------------------------------------------------------------
app = FastAPI(
    title="Boss Anti — Antigravity Cloud Hub API",
    version="2.0.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, Any]:
    """Public local readiness probe (exposes zero secrets)."""
    cfg, missing = _load_secrets_config()
    return {
        "status": "ok",
        "service": "boss-anti-api",
        "configured": cfg is not None,
        "missing_keys": missing,
        "db_driver_ready": _db_mod is not None,
        "dist_available": (WEB_DIST_DIR / "index.html").is_file(),
        "time_vn": _now_vn_str(),
    }


@app.get("/api/auth/status")
def auth_status(token: Optional[str] = Depends(_extract_bearer_token)) -> dict[str, Any]:
    cfg, missing = _load_secrets_config()
    if cfg is None:
        return {
            "configured": False,
            "missing_keys": missing,
            "authenticated": False,
        }
    return {
        "configured": True,
        "missing_keys": [],
        "authenticated": _verify_session_token(token, cfg["APP_PASSWORD"]),
    }


@app.post("/api/auth/login")
def login(payload: LoginRequest) -> dict[str, Any]:
    cfg, missing = _load_secrets_config()
    if cfg is None:
        raise HTTPException(
            status_code=503,
            detail={"code": "missing_secrets", "missing_keys": missing},
        )
    ok = hmac.compare_digest(
        payload.password.encode("utf-8"),
        cfg["APP_PASSWORD"].encode("utf-8"),
    )
    if not ok:
        raise HTTPException(status_code=401, detail="Mật khẩu không chính xác.")
    return {
        "token": _issue_session_token(cfg["APP_PASSWORD"]),
        "expires_in": _SESSION_TTL_SECONDS,
    }


@app.post("/api/auth/logout")
def logout(token: Optional[str] = Depends(_extract_bearer_token)) -> dict[str, bool]:
    if token:
        _REVOKED_TOKENS.add(token)
    return {"ok": True}


# ---------------------------------------------------------------------------
# Snapshot & Connection Health
# ---------------------------------------------------------------------------
@app.get("/api/hub/snapshot")
def get_hub_snapshot(
    use_secrets_keys: bool = True,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    try:
        unlocked = db.release_expired_cooldowns()
        projects = db.list_projects()
        accounts = _enrich_accounts(db.list_accounts())
        tasks = db.list_all_tasks()
        combined_keys, secrets_meta, web_meta = _build_effective_keys(
            db, cfg, use_secrets_keys=use_secrets_keys
        )
    except Exception as exc:
        raise _handle_domain_error(exc) from exc

    return {
        "projects": projects,
        "accounts": accounts,
        "tasks": tasks,
        "unlocked_count": unlocked,
        "secrets_keys": secrets_meta,
        "web_keys": web_meta,
        "effective_key_count": len(combined_keys),
        "default_models": DEFAULT_AI_MODELS,
        "work_status_meta": WORK_STATUS_META,
        "starter_prompts": AI_STARTER_PROMPTS,
        "prompts": {
            "handoff": HANDOFF_PROMPT,
            "after_plan_update": AFTER_PLAN_UPDATE_PROMPT,
        },
        "server_time_vn": _now_vn_str("%H:%M · %d/%m"),
    }


@app.post("/api/health/check")
def check_connections(
    payload: HealthCheckRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    gh = _get_gh(cfg)
    sb_ok, sb_msg = db.test_connection()
    gh_ok, gh_msg = gh.test_connection()

    effective_keys, _, _ = _build_effective_keys(
        db, cfg, use_secrets_keys=payload.use_secrets_keys
    )
    next_idx = payload.key_index
    last_model_used: Optional[str] = None
    if not effective_keys:
        gm_ok = False
        gm_msg = "Chưa có Gemini Key đang bật. Hãy thêm ở Tab Giám đốc AI."
    else:
        try:
            director = AIDirector(effective_keys, start_index=payload.key_index)
            gm_ok, gm_msg, next_idx = director.test_keys(model=payload.model)
            last_model_used = director.last_model_used
        except AIDirectorError as exc:
            gm_ok, gm_msg = False, str(exc)

    return {
        "results": [
            {"name": "Supabase", "ok": sb_ok, "message": sb_msg},
            {"name": "GitHub", "ok": gh_ok, "message": gh_msg},
            {"name": "Gemini AI", "ok": gm_ok, "message": gm_msg},
        ],
        "next_key_index": next_idx,
        "last_model_used": last_model_used,
    }


# ---------------------------------------------------------------------------
# Projects & GitHub Sync
# ---------------------------------------------------------------------------
@app.post("/api/projects")
def create_project(
    payload: ProjectCreateRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    try:
        repo = normalize_repo(payload.github_repo)
        created = db.create_project(
            name=payload.name,
            github_repo=repo,
            branch=payload.branch,
            live_url=payload.live_url,
            primary_account_id=payload.primary_account_id or None,
            notes=payload.notes,
            work_status=payload.work_status,
        )
        return {"project": created}
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@app.patch("/api/projects/{project_id}")
def update_project(
    project_id: str,
    payload: ProjectUpdateRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    fields = payload.model_dump(exclude_unset=True)
    if "github_repo" in fields and fields["github_repo"] is not None:
        try:
            fields["github_repo"] = normalize_repo(fields["github_repo"])
        except GitHubError as exc:
            raise _handle_domain_error(exc) from exc
    if "primary_account_id" in fields and not fields["primary_account_id"]:
        fields["primary_account_id"] = None
    try:
        updated = db.update_project(project_id, **fields)
        return {"project": updated}
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@app.delete("/api/projects/{project_id}")
def delete_project(
    project_id: str,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, bool]:
    db = _get_db(cfg)
    try:
        db.delete_project(project_id)
        return {"ok": True}
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@app.post("/api/github/scan")
def scan_github_repos(
    payload: GitHubScanRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    gh = _get_gh(cfg)
    try:
        repos = gh.list_user_repos(
            include_archived=payload.include_archived,
            max_repos=payload.max_repos,
        )
        return {"repos": repos}
    except GitHubError as exc:
        raise _handle_domain_error(exc) from exc


@app.post("/api/github/sync")
def sync_github_repos(
    payload: GitHubSyncRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    try:
        existing = db.list_projects()
        created_n, updated_n = db.sync_github_repos(payload.repos, existing)
        return {"created": created_n, "updated": updated_n}
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@app.post("/api/projects/{project_id}/commit")
def fetch_project_commit(
    project_id: str,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    gh = _get_gh(cfg)
    proj = next((p for p in db.list_projects() if p["id"] == project_id), None)
    if not proj:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án.")
    try:
        commit = gh.get_latest_commit(proj["github_repo"], proj.get("branch") or "main")
        return {"commit": commit}
    except GitHubError as exc:
        raise _handle_domain_error(exc) from exc


@app.post("/api/projects/commits/batch")
def fetch_batch_commits(
    payload: BatchCommitsRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    gh = _get_gh(cfg)
    projects = db.list_projects()
    if payload.project_ids:
        target_set = set(payload.project_ids)
        targets = [p for p in projects if p["id"] in target_set]
    else:
        targets = [p for p in projects if (p.get("work_status") or "active") == "active"]

    commits: dict[str, Any] = {}
    errors: list[str] = []
    for proj in targets:
        try:
            commits[proj["id"]] = gh.get_latest_commit(
                proj["github_repo"],
                proj.get("branch") or "main",
            )
        except GitHubError as exc:
            errors.append(f"{proj['name']}: {exc}")
    return {"commits": commits, "errors": errors, "scanned": len(targets)}


# ---------------------------------------------------------------------------
# Shift & Account Handoff Operations
# ---------------------------------------------------------------------------
@app.post("/api/projects/{project_id}/shift/start")
def start_project_shift(
    project_id: str,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    projects = db.list_projects()
    proj = next((p for p in projects if p["id"] == project_id), None)
    if not proj:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án.")
    primary_id = proj.get("primary_account_id")
    if not primary_id:
        raise HTTPException(status_code=400, detail="Dự án chưa gán Nick chính.")

    accounts = db.list_accounts()
    primary_acc = next((a for a in accounts if a["id"] == primary_id), None)
    if not primary_acc:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản chính.")
    if primary_acc.get("status") == "cooldown":
        rem, ready_vn = _format_cooldown(primary_acc.get("ready_at"))
        raise HTTPException(
            status_code=409,
            detail=f"Nick chính đang hồi token (còn {rem}, xong {ready_vn} VN).",
        )

    try:
        db.set_account_busy(primary_acc["id"], project_id)
    except Exception as exc:
        raise _handle_domain_error(exc) from exc

    branch = proj.get("branch") or "main"
    prompt_text = START_SHIFT_PROMPT_TEMPLATE.format(
        project_name=proj["name"],
        repo=proj["github_repo"],
        branch=branch,
    )
    return {
        "account_label": primary_acc["label"],
        "prompt": {
            "title": f"Lệnh Bắt đầu ca ({primary_acc['label']})",
            "text": prompt_text,
        },
    }


@app.post("/api/projects/{project_id}/shift/handoff")
def handoff_project_shift(
    project_id: str,
    payload: ShiftHandoffRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    accounts = db.list_accounts()
    backup_acc = next((a for a in accounts if a["id"] == payload.backup_account_id), None)
    if not backup_acc:
        raise HTTPException(status_code=404, detail="Không tìm thấy nick chi viện.")

    busy_accs = [
        a for a in accounts if a.get("status") == "busy" and a.get("current_project_id") == project_id
    ]
    try:
        for old_acc in busy_accs:
            if old_acc["id"] == payload.backup_account_id:
                continue
            if payload.old_action == "cooldown":
                db.set_account_cooldown(old_acc["id"], payload.cooldown_minutes)
            elif payload.old_action == "ready":
                db.set_account_ready(old_acc["id"], reset_token=False)
        db.set_account_busy(payload.backup_account_id, project_id)
    except Exception as exc:
        raise _handle_domain_error(exc) from exc

    return {
        "account_label": backup_acc["label"],
        "prompt": {
            "title": f"Lệnh Bàn giao ca chuẩn ({backup_acc['label']})",
            "text": HANDOFF_PROMPT,
        },
    }


@app.post("/api/projects/{project_id}/shift/release")
def release_project_shift(
    project_id: str,
    payload: ShiftReleaseRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, bool]:
    db = _get_db(cfg)
    accounts = db.list_accounts()
    busy_accs = [
        a for a in accounts if a.get("status") == "busy" and a.get("current_project_id") == project_id
    ]
    if not busy_accs:
        raise HTTPException(status_code=400, detail="Không có nick nào đang chạy dự án này.")
    try:
        for acc in busy_accs:
            if payload.to_cooldown:
                db.set_account_cooldown(acc["id"], payload.cooldown_minutes)
            else:
                db.set_account_token_usage(acc["id"], payload.token_used_pct)
                db.set_account_ready(acc["id"], reset_token=False)
        return {"ok": True}
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


# ---------------------------------------------------------------------------
# Kanban Tasks & PLAN.md
# ---------------------------------------------------------------------------
@app.post("/api/tasks")
def create_task(
    payload: TaskCreateRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    try:
        task = db.create_task(
            payload.project_id,
            payload.title,
            payload.description,
            payload.status,
        )
        return {"task": task}
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@app.patch("/api/tasks/{task_id}")
def update_task(
    task_id: str,
    payload: TaskUpdateRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    fields = payload.model_dump(exclude_unset=True)
    try:
        task = db.update_task(task_id, **fields)
        return {"task": task}
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@app.delete("/api/tasks/{task_id}")
def delete_task(
    task_id: str,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, bool]:
    db = _get_db(cfg)
    try:
        db.delete_task(task_id)
        return {"ok": True}
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@app.get("/api/projects/{project_id}/plan")
def get_project_plan(
    project_id: str,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    gh = _get_gh(cfg)
    proj = next((p for p in db.list_projects() if p["id"] == project_id), None)
    if not proj:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án.")
    try:
        content, sha = gh.get_file_content(
            proj["github_repo"],
            "PLAN.md",
            proj.get("branch") or "main",
        )
        return {"exists": content is not None, "content": content or "", "sha": sha}
    except GitHubError as exc:
        raise _handle_domain_error(exc) from exc


@app.post("/api/projects/{project_id}/plan/push")
def push_kanban_to_plan(
    project_id: str,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    gh = _get_gh(cfg)
    proj = next((p for p in db.list_projects() if p["id"] == project_id), None)
    if not proj:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án.")
    try:
        tasks = db.list_tasks(project_id)
        plan_text = build_plan_markdown(proj, tasks, updated_vn_str=_now_vn_str())
        res = gh.upsert_file(
            repo=proj["github_repo"],
            content=plan_text,
            path="PLAN.md",
            branch=proj.get("branch") or "main",
        )
        return {
            "result": res,
            "content": plan_text,
            "after_plan_update_prompt": AFTER_PLAN_UPDATE_PROMPT,
        }
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@app.put("/api/projects/{project_id}/plan")
def save_project_plan(
    project_id: str,
    payload: PlanUpdateRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    gh = _get_gh(cfg)
    proj = next((p for p in db.list_projects() if p["id"] == project_id), None)
    if not proj:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án.")
    try:
        res = gh.upsert_file(
            repo=proj["github_repo"],
            content=payload.content,
            path="PLAN.md",
            branch=proj.get("branch") or "main",
            commit_message=payload.commit_message
            or f"docs: chỉnh sửa trực tiếp PLAN.md ({_now_vn_str()})",
        )
        return {"result": res}
    except GitHubError as exc:
        raise _handle_domain_error(exc) from exc


# ---------------------------------------------------------------------------
# Accounts & Token Management
# ---------------------------------------------------------------------------
@app.post("/api/accounts")
def create_account(
    payload: AccountCreateRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    try:
        acc = db.create_account(
            payload.label,
            payload.email,
            payload.color,
            token_used_pct=payload.token_used_pct,
            token_note=payload.token_note,
        )
        return {"account": acc}
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@app.patch("/api/accounts/{account_id}")
def update_account(
    account_id: str,
    payload: AccountUpdateRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    fields = payload.model_dump(exclude_unset=True)
    try:
        acc = db.update_account(account_id, **fields)
        return {"account": acc}
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@app.delete("/api/accounts/{account_id}")
def delete_account(
    account_id: str,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, bool]:
    db = _get_db(cfg)
    try:
        db.delete_account(account_id)
        return {"ok": True}
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@app.post("/api/accounts/{account_id}/busy")
def set_account_busy(
    account_id: str,
    payload: AccountBusyRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    try:
        return {"account": db.set_account_busy(account_id, payload.project_id)}
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@app.post("/api/accounts/{account_id}/ready")
def set_account_ready(
    account_id: str,
    payload: AccountReadyRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    try:
        return {"account": db.set_account_ready(account_id, reset_token=payload.reset_token)}
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@app.post("/api/accounts/{account_id}/cooldown")
def set_account_cooldown(
    account_id: str,
    payload: AccountCooldownRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    try:
        return {"account": db.set_account_cooldown(account_id, payload.minutes)}
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@app.post("/api/accounts/{account_id}/token")
def set_account_token(
    account_id: str,
    payload: AccountTokenRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    try:
        return {
            "account": db.set_account_token_usage(account_id, payload.pct, note=payload.note)
        }
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


# ---------------------------------------------------------------------------
# Gemini Keys (Masked Only) & AI Director
# ---------------------------------------------------------------------------
@app.post("/api/gemini-keys")
def create_gemini_key(
    payload: GeminiKeyCreateRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    try:
        created = db.create_gemini_key(
            api_key=payload.api_key,
            label=payload.label,
            notes=payload.notes,
        )
        return {"key": _sanitize_gemini_row(created)}
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@app.post("/api/gemini-keys/bulk")
def create_gemini_keys_bulk(
    payload: GeminiKeyBulkRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    parsed = parse_api_keys(payload.raw_keys)
    if not parsed:
        raise HTTPException(status_code=400, detail="Chưa phát hiện key nào hợp lệ.")
    try:
        inserted = db.create_gemini_keys_bulk(parsed, label_prefix=payload.label_prefix)
        return {"inserted": len(inserted)}
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@app.patch("/api/gemini-keys/{key_id}/active")
def toggle_gemini_key_active(
    key_id: str,
    payload: GeminiKeyActiveRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    try:
        updated = db.set_gemini_key_active(key_id, payload.is_active)
        return {"key": _sanitize_gemini_row(updated)}
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@app.delete("/api/gemini-keys/{key_id}")
def delete_gemini_key(
    key_id: str,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, bool]:
    db = _get_db(cfg)
    try:
        db.delete_gemini_key(key_id)
        return {"ok": True}
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@app.post("/api/gemini-keys/diagnose")
def diagnose_gemini_keys(
    payload: GeminiDiagnoseRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    sec_raw: list[str] = cfg.get("GEMINI_API_KEYS") or []
    db_rows = db.list_gemini_keys()

    slot_map: dict[str, str] = {}
    for idx, k in enumerate(sec_raw, start=1):
        slot_map[f"sec_{idx}"] = str(k or "").strip()
    for row in db_rows:
        slot_map[str(row["id"])] = str(row.get("api_key") or "").strip()

    results: dict[str, dict[str, Any]] = {}
    first_working_model: Optional[str] = None

    if payload.slot and payload.slot != "all":
        raw_key = slot_map.get(payload.slot)
        if not raw_key:
            raise HTTPException(status_code=404, detail="Không tìm thấy key cần chẩn đoán.")
        diag = _sanitize_diagnostic(diagnose_api_key(raw_key), raw_key)
        results[payload.slot] = diag
        if diag.get("ok") and diag.get("working_model"):
            first_working_model = diag["working_model"]
    else:
        if payload.use_secrets_keys:
            for idx, k in enumerate(sec_raw, start=1):
                slot_id = f"sec_{idx}"
                diag = _sanitize_diagnostic(diagnose_api_key(k), k)
                results[slot_id] = diag
                if diag.get("ok") and not first_working_model and diag.get("working_model"):
                    first_working_model = diag["working_model"]
        for row in db_rows:
            if not row.get("is_active", True):
                continue
            slot_id = str(row["id"])
            raw_k = str(row.get("api_key") or "")
            diag = _sanitize_diagnostic(diagnose_api_key(raw_k), raw_k)
            results[slot_id] = diag
            if diag.get("ok") and not first_working_model and diag.get("working_model"):
                first_working_model = diag["working_model"]

    return {
        "diagnostics": results,
        "working_model": first_working_model,
    }


@app.post("/api/ai/models")
def list_ai_models(
    payload: AIModelsRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    effective_keys, _, _ = _build_effective_keys(
        db, cfg, use_secrets_keys=payload.use_secrets_keys
    )
    if not effective_keys:
        raise HTTPException(status_code=400, detail="Chưa có Gemini Key đang bật.")
    try:
        director = AIDirector(effective_keys, start_index=payload.key_index)
        live_models = director.list_available_models()
        merged = list(dict.fromkeys(list(DEFAULT_AI_MODELS) + live_models))
        return {"models": merged, "live_count": len(live_models)}
    except AIDirectorError as exc:
        raise _handle_domain_error(exc) from exc


@app.post("/api/ai/context/{project_id}")
def load_ai_context(
    project_id: str,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    gh = _get_gh(cfg)
    proj = next((p for p in db.list_projects() if p["id"] == project_id), None)
    if not proj:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án.")
    try:
        ctx = gh.get_project_context(
            proj["github_repo"],
            proj.get("branch") or "main",
            max_paths=150,
        )
        return {"context": ctx}
    except GitHubError as exc:
        raise _handle_domain_error(exc) from exc


@app.post("/api/ai/chat")
def ai_chat(
    payload: AIChatRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    proj = next((p for p in db.list_projects() if p["id"] == payload.project_id), None)
    if not proj:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án.")

    effective_keys, _, _ = _build_effective_keys(
        db, cfg, use_secrets_keys=payload.use_secrets_keys
    )
    if not effective_keys:
        raise HTTPException(status_code=400, detail="Chưa có Gemini Key đang bật.")

    ctx = payload.project_context
    if payload.use_context and ctx is None:
        gh = _get_gh(cfg)
        ctx = gh.get_project_context(
            proj["github_repo"],
            proj.get("branch") or "main",
            max_paths=150,
        )

    system_instruction = AIDirector.build_system_instruction(
        project=proj,
        plan_md=ctx.get("plan_md") if ctx else None,
        repo_tree=ctx.get("tree") if ctx else None,
    )

    try:
        director = AIDirector(effective_keys, start_index=payload.key_index)
        reply, used_k, new_idx = director.chat(
            history=payload.history,
            user_message=payload.user_message,
            model=payload.model,
            system_instruction=system_instruction,
        )
        return {
            "reply": reply,
            "key_used": used_k,
            "key_total": len(effective_keys),
            "next_key_index": new_idx,
            "model": director.last_model_used or payload.model,
            "context": ctx,
        }
    except AIDirectorError as exc:
        raise _handle_domain_error(exc) from exc


@app.post("/api/ai/extract-kanban")
def ai_extract_kanban(
    payload: AIExtractKanbanRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    effective_keys, _, _ = _build_effective_keys(
        db, cfg, use_secrets_keys=payload.use_secrets_keys
    )
    if not effective_keys:
        raise HTTPException(status_code=400, detail="Chưa có Gemini Key đang bật.")
    try:
        director = AIDirector(effective_keys, start_index=payload.key_index)
        extracted, used_k, new_idx = director.extract_kanban_tasks(
            payload.source_text,
            model=payload.model,
        )
        inserted = db.create_tasks_bulk(payload.project_id, extracted) if extracted else []
        return {
            "inserted_count": len(inserted),
            "tasks": inserted,
            "key_used": used_k,
            "next_key_index": new_idx,
        }
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@app.post("/api/ai/append-plan")
def ai_append_plan(
    payload: AIAppendPlanRequest,
    cfg: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db = _get_db(cfg)
    gh = _get_gh(cfg)
    proj = next((p for p in db.list_projects() if p["id"] == payload.project_id), None)
    if not proj:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án.")
    repo = proj["github_repo"]
    branch = proj.get("branch") or "main"
    try:
        res = gh.append_to_plan(
            repo=repo,
            addition_markdown=payload.addition_markdown,
            branch=branch,
            header_label=payload.header_label,
        )
        refreshed, _ = gh.get_file_content(repo, "PLAN.md", branch)
        return {"result": res, "plan_md": refreshed or ""}
    except GitHubError as exc:
        raise _handle_domain_error(exc) from exc


# ---------------------------------------------------------------------------
# Static Frontend Serving (when `web-ui/dist` is built)
# ---------------------------------------------------------------------------
_ASSETS_DIR = WEB_DIST_DIR / "assets"
if _ASSETS_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=str(_ASSETS_DIR)), name="web-assets")


@app.get("/{full_path:path}", include_in_schema=False)
def serve_spa_or_notice(full_path: str, request: Request) -> Any:
    """Serve built React SPA files or a concise build-pending status."""
    if full_path.startswith("api/") or full_path == "health":
        raise HTTPException(status_code=404, detail="Not found")

    index_file = WEB_DIST_DIR / "index.html"
    if not index_file.is_file():
        return JSONResponse(
            status_code=200,
            content={
                "service": "boss-anti-api",
                "message": "Frontend chưa được build vào web-ui/dist. Hãy chạy start_web_ui.ps1.",
            },
        )

    candidate = (WEB_DIST_DIR / full_path).resolve()
    try:
        is_safe_child = candidate.is_relative_to(WEB_DIST_DIR.resolve())
    except ValueError:
        is_safe_child = False

    if full_path and is_safe_child and candidate.is_file():
        return FileResponse(str(candidate))
    return FileResponse(str(index_file))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("api_server:app", host="127.0.0.1", port=8767, reload=False)
