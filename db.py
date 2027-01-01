"""Lớp kết nối Supabase và xử lý thời gian (UTC <-> giờ Việt Nam UTC+7) cho Antigravity Cloud Hub."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from supabase import Client, create_client

VN_TZ = timezone(timedelta(hours=7))

VALID_ACCOUNT_STATUSES = ("ready", "busy", "cooldown")
VALID_TASK_STATUSES = ("todo", "doing", "done")

_PROJECT_ALLOWED_FIELDS = {
    "name",
    "github_repo",
    "branch",
    "live_url",
    "primary_account_id",
    "notes",
}

_ACCOUNT_ALLOWED_FIELDS = {
    "label",
    "email",
    "color",
    "status",
    "current_project_id",
    "ready_at",
}


class DatabaseError(Exception):
    """Lỗi thao tác cơ sở dữ liệu Supabase với thông báo tiếng Việt thân thiện."""


def now_utc() -> datetime:
    """Trả về thời điểm hiện tại theo múi giờ UTC (timezone-aware)."""
    return datetime.now(timezone.utc)


def parse_iso_utc(value: Any) -> Optional[datetime]:
    """Chuyển chuỗi ISO 8601 hoặc đối tượng datetime về UTC timezone-aware."""
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    if not isinstance(value, str):
        return None

    raw = value.strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"

    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None

    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def to_vn_str(value: Any, fmt: str = "%H:%M %d/%m/%Y") -> str:
    """Quy đổi thời gian sang giờ Việt Nam (UTC+7) và định dạng chuỗi."""
    dt_utc = parse_iso_utc(value)
    if dt_utc is None:
        return "—"
    return dt_utc.astimezone(VN_TZ).strftime(fmt)


def format_remaining_cooldown(ready_at: Any) -> tuple[str, str]:
    """Tính thời gian hồi token còn lại và mốc giờ sẵn sàng (giờ VN HH:MM).

    Trả về tuple: (chuỗi_còn_lại, chuỗi_giờ_VN_HH:MM).
    """
    ready_dt = parse_iso_utc(ready_at)
    if ready_dt is None:
        return ("0 giờ 0 phút", "—")

    ready_vn_hhmm = ready_dt.astimezone(VN_TZ).strftime("%H:%M")
    delta_seconds = int((ready_dt - now_utc()).total_seconds())
    if delta_seconds <= 0:
        return ("0 giờ 0 phút", ready_vn_hhmm)

    total_minutes = (delta_seconds + 59) // 60  # làm tròn lên phút để tránh báo 0 khi còn vài giây
    hours, minutes = divmod(total_minutes, 60)
    return (f"{hours} giờ {minutes} phút", ready_vn_hhmm)


def _clean_uuid_or_none(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


class Database:
    """Quản lý kết nối và CRUD cho 3 bảng projects, accounts, tasks trên Supabase."""

    def __init__(self, url: str, key: str) -> None:
        clean_url = (url or "").strip()
        clean_key = (key or "").strip()
        if not clean_url or not clean_key:
            raise DatabaseError("Thiếu SUPABASE_URL hoặc SUPABASE_KEY trong Secrets.")
        try:
            self.client: Client = create_client(clean_url, clean_key)
        except Exception as exc:
            raise DatabaseError(f"Không thể khởi tạo kết nối Supabase: {exc}") from exc

    def _run_error_message(self, action: str, exc: Exception) -> DatabaseError:
        return DatabaseError(f"Lỗi Supabase khi {action}: {exc}")

    def test_connection(self) -> tuple[bool, str]:
        """Kiểm tra nhanh quyền truy cập cả 3 bảng trên Supabase."""
        tables = ("projects", "accounts", "tasks")
        try:
            counts: list[str] = []
            for table in tables:
                res = self.client.table(table).select("id").limit(1000).execute()
                rows = res.data or []
                counts.append(f"{table}: {len(rows)}")
            return True, f"Kết nối Supabase ổn định ({', '.join(counts)})."
        except Exception as exc:
            return (
                False,
                f"Không kết nối được Supabase (kiểm tra SUPABASE_URL, khóa service_role "
                f"và đã chạy setup_supabase.sql chưa): {exc}",
            )

    # ------------------------------------------------------------------
    # Tự động mở khóa tài khoản hết thời gian hồi token
    # ------------------------------------------------------------------
    def release_expired_cooldowns(self) -> int:
        """Quét tài khoản đang cooldown và mở khóa nếu ready_at <= hiện tại (UTC)."""
        try:
            res = (
                self.client.table("accounts")
                .select("id, status, ready_at")
                .eq("status", "cooldown")
                .execute()
            )
            rows = res.data or []
            current_utc = now_utc()
            now_iso = current_utc.isoformat()
            unlocked = 0

            for row in rows:
                ready_dt = parse_iso_utc(row.get("ready_at"))
                if ready_dt is None or ready_dt <= current_utc:
                    (
                        self.client.table("accounts")
                        .update(
                            {
                                "status": "ready",
                                "ready_at": None,
                                "current_project_id": None,
                                "updated_at": now_iso,
                            }
                        )
                        .eq("id", row["id"])
                        .execute()
                    )
                    unlocked += 1
            return unlocked
        except Exception as exc:
            raise self._run_error_message("tự động mở khóa tài khoản", exc) from exc

    # ------------------------------------------------------------------
    # CRUD Bảng: projects
    # ------------------------------------------------------------------
    def list_projects(self) -> list[dict[str, Any]]:
        try:
            res = (
                self.client.table("projects")
                .select(
                    "id, name, github_repo, branch, live_url, "
                    "primary_account_id, notes, created_at"
                )
                .order("created_at", desc=True)
                .execute()
            )
            return list(res.data or [])
        except Exception as exc:
            raise self._run_error_message("tải danh sách dự án", exc) from exc

    def create_project(
        self,
        name: str,
        github_repo: str,
        branch: str = "main",
        live_url: str = "",
        primary_account_id: Optional[str] = None,
        notes: str = "",
    ) -> dict[str, Any]:
        clean_name = name.strip()
        clean_repo = github_repo.strip()
        if not clean_name:
            raise DatabaseError("Tên dự án không được để trống.")
        if not clean_repo:
            raise DatabaseError("Kho GitHub (owner/repo) không được để trống.")

        payload = {
            "name": clean_name,
            "github_repo": clean_repo,
            "branch": (branch or "main").strip() or "main",
            "live_url": (live_url or "").strip(),
            "primary_account_id": _clean_uuid_or_none(primary_account_id),
            "notes": (notes or "").strip(),
        }
        try:
            res = self.client.table("projects").insert(payload).execute()
            data = res.data or []
            return data[0] if data else payload
        except Exception as exc:
            raise self._run_error_message("tạo dự án mới", exc) from exc

    def update_project(self, project_id: str, **fields: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        for key, value in fields.items():
            if key not in _PROJECT_ALLOWED_FIELDS:
                continue
            if key == "primary_account_id":
                payload[key] = _clean_uuid_or_none(value)
            elif key == "branch":
                payload[key] = (str(value or "").strip()) or "main"
            else:
                payload[key] = str(value or "").strip()

        if "name" in payload and not payload["name"]:
            raise DatabaseError("Tên dự án không được để trống.")
        if "github_repo" in payload and not payload["github_repo"]:
            raise DatabaseError("Kho GitHub không được để trống.")
        if not payload:
            return {}

        try:
            res = (
                self.client.table("projects")
                .update(payload)
                .eq("id", project_id)
                .execute()
            )
            data = res.data or []
            return data[0] if data else payload
        except Exception as exc:
            raise self._run_error_message("cập nhật dự án", exc) from exc

    def delete_project(self, project_id: str) -> None:
        now_iso = now_utc().isoformat()
        try:
            # Giải phóng mọi tài khoản đang busy trên dự án này để không bị kẹt trạng thái
            (
                self.client.table("accounts")
                .update(
                    {
                        "status": "ready",
                        "current_project_id": None,
                        "ready_at": None,
                        "updated_at": now_iso,
                    }
                )
                .eq("current_project_id", project_id)
                .eq("status", "busy")
                .execute()
            )
            # Nếu có tài khoản cooldown còn gắn current_project_id cũ thì gỡ liên kết
            (
                self.client.table("accounts")
                .update(
                    {
                        "current_project_id": None,
                        "updated_at": now_iso,
                    }
                )
                .eq("current_project_id", project_id)
                .execute()
            )
            self.client.table("projects").delete().eq("id", project_id).execute()
        except Exception as exc:
            raise self._run_error_message("xóa dự án", exc) from exc

    # ------------------------------------------------------------------
    # CRUD Bảng: accounts
    # ------------------------------------------------------------------
    def list_accounts(self) -> list[dict[str, Any]]:
        try:
            res = (
                self.client.table("accounts")
                .select(
                    "id, label, email, color, status, "
                    "current_project_id, ready_at, updated_at"
                )
                .order("label", desc=False)
                .execute()
            )
            return list(res.data or [])
        except Exception as exc:
            raise self._run_error_message("tải danh sách tài khoản", exc) from exc

    def create_account(
        self,
        label: str,
        email: str = "",
        color: str = "#22c55e",
    ) -> dict[str, Any]:
        clean_label = label.strip()
        if not clean_label:
            raise DatabaseError("Tên gợi nhớ tài khoản không được để trống.")

        payload = {
            "label": clean_label,
            "email": (email or "").strip(),
            "color": (color or "#22c55e").strip() or "#22c55e",
            "status": "ready",
            "current_project_id": None,
            "ready_at": None,
            "updated_at": now_utc().isoformat(),
        }
        try:
            res = self.client.table("accounts").insert(payload).execute()
            data = res.data or []
            return data[0] if data else payload
        except Exception as exc:
            raise self._run_error_message("thêm tài khoản mới", exc) from exc

    def update_account(self, account_id: str, **fields: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        for key, value in fields.items():
            if key not in _ACCOUNT_ALLOWED_FIELDS:
                continue
            if key == "current_project_id":
                payload[key] = _clean_uuid_or_none(value)
            elif key == "ready_at":
                if value is None or str(value).strip() == "":
                    payload[key] = None
                else:
                    dt = parse_iso_utc(value)
                    payload[key] = dt.isoformat() if dt else str(value).strip()
            elif key == "status":
                status_val = str(value).strip()
                if status_val not in VALID_ACCOUNT_STATUSES:
                    raise DatabaseError(f"Trạng thái tài khoản không hợp lệ: {status_val}")
                payload[key] = status_val
            else:
                payload[key] = str(value or "").strip()

        if "label" in payload and not payload["label"]:
            raise DatabaseError("Tên gợi nhớ tài khoản không được để trống.")
        if not payload:
            return {}

        payload["updated_at"] = now_utc().isoformat()
        try:
            res = (
                self.client.table("accounts")
                .update(payload)
                .eq("id", account_id)
                .execute()
            )
            data = res.data or []
            return data[0] if data else payload
        except Exception as exc:
            raise self._run_error_message("cập nhật tài khoản", exc) from exc

    def delete_account(self, account_id: str) -> None:
        try:
            self.client.table("accounts").delete().eq("id", account_id).execute()
        except Exception as exc:
            raise self._run_error_message("xóa tài khoản", exc) from exc

    def set_account_busy(self, account_id: str, project_id: str) -> dict[str, Any]:
        """Đánh dấu tài khoản đang chạy trên dự án cụ thể."""
        clean_pid = _clean_uuid_or_none(project_id)
        if not clean_pid:
            raise DatabaseError("Thiếu mã dự án khi đánh dấu tài khoản đang chạy.")
        return self.update_account(
            account_id,
            status="busy",
            current_project_id=clean_pid,
            ready_at=None,
        )

    def set_account_ready(self, account_id: str) -> dict[str, Any]:
        """Giải phóng tài khoản về trạng thái Sẵn sàng."""
        return self.update_account(
            account_id,
            status="ready",
            current_project_id=None,
            ready_at=None,
        )

    def set_account_cooldown(self, account_id: str, minutes: int) -> dict[str, Any]:
        """Đặt tài khoản vào trạng thái hồi token trong số phút chỉ định (UTC)."""
        safe_minutes = max(1, int(minutes))
        ready_dt = now_utc() + timedelta(minutes=safe_minutes)
        return self.update_account(
            account_id,
            status="cooldown",
            current_project_id=None,
            ready_at=ready_dt.isoformat(),
        )

    # ------------------------------------------------------------------
    # CRUD Bảng: tasks
    # ------------------------------------------------------------------
    def list_tasks(self, project_id: str) -> list[dict[str, Any]]:
        try:
            res = (
                self.client.table("tasks")
                .select("id, project_id, title, description, status, created_at")
                .eq("project_id", project_id)
                .order("created_at", desc=False)
                .execute()
            )
            return list(res.data or [])
        except Exception as exc:
            raise self._run_error_message("tải bảng việc Kanban", exc) from exc

    def create_task(
        self,
        project_id: str,
        title: str,
        description: str = "",
        status: str = "todo",
    ) -> dict[str, Any]:
        clean_title = title.strip()
        if not clean_title:
            raise DatabaseError("Tiêu đề công việc không được để trống.")
        clean_status = status.strip() if status else "todo"
        if clean_status not in VALID_TASK_STATUSES:
            clean_status = "todo"

        payload = {
            "project_id": project_id,
            "title": clean_title,
            "description": (description or "").strip(),
            "status": clean_status,
        }
        try:
            res = self.client.table("tasks").insert(payload).execute()
            data = res.data or []
            return data[0] if data else payload
        except Exception as exc:
            raise self._run_error_message("thêm thẻ việc mới", exc) from exc

    def create_tasks_bulk(
        self,
        project_id: str,
        items: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Thêm hàng loạt thẻ việc từ AI vào cột todo của dự án."""
        payloads: list[dict[str, Any]] = []
        for item in items:
            title = str(item.get("title", "")).strip()
            if not title:
                continue
            status = str(item.get("status", "todo")).strip()
            if status not in VALID_TASK_STATUSES:
                status = "todo"
            payloads.append(
                {
                    "project_id": project_id,
                    "title": title,
                    "description": str(item.get("description", "")).strip(),
                    "status": status,
                }
            )
        if not payloads:
            return []

        try:
            res = self.client.table("tasks").insert(payloads).execute()
            return list(res.data or payloads)
        except Exception as exc:
            raise self._run_error_message("thêm hàng loạt thẻ việc từ AI", exc) from exc

    def update_task(
        self,
        task_id: str,
        title: Optional[str] = None,
        description: Optional[str] = None,
        status: Optional[str] = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        if title is not None:
            clean_title = title.strip()
            if not clean_title:
                raise DatabaseError("Tiêu đề công việc không được để trống.")
            payload["title"] = clean_title
        if description is not None:
            payload["description"] = description.strip()
        if status is not None:
            clean_status = status.strip()
            if clean_status not in VALID_TASK_STATUSES:
                raise DatabaseError(f"Trạng thái công việc không hợp lệ: {clean_status}")
            payload["status"] = clean_status

        if not payload:
            return {}

        try:
            res = (
                self.client.table("tasks")
                .update(payload)
                .eq("id", task_id)
                .execute()
            )
            data = res.data or []
            return data[0] if data else payload
        except Exception as exc:
            raise self._run_error_message("cập nhật thẻ việc", exc) from exc

    def delete_task(self, task_id: str) -> None:
        try:
            self.client.table("tasks").delete().eq("id", task_id).execute()
        except Exception as exc:
            raise self._run_error_message("xóa thẻ việc", exc) from exc
