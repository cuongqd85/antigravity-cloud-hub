"""Lớp đồng bộ trực tiếp với GitHub REST API (commit, cây thư mục, PLAN.md UTF-8)."""

from __future__ import annotations

import base64
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import quote

import requests

VN_TZ = timezone(timedelta(hours=7))

_IGNORED_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    "dist",
    "build",
    ".next",
    ".nuxt",
    ".svelte-kit",
    "vendor",
    "target",
    "coverage",
    ".cache",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".idea",
    ".vscode",
    "out",
}

_IGNORED_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".svg",
    ".ico",
    ".bmp",
    ".tiff",
    ".mp3",
    ".mp4",
    ".wav",
    ".ogg",
    ".webm",
    ".avi",
    ".mov",
    ".pdf",
    ".zip",
    ".tar",
    ".gz",
    ".7z",
    ".rar",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".bin",
    ".woff",
    ".woff2",
    ".ttf",
    ".otf",
    ".eot",
    ".pyc",
    ".pyo",
    ".pyd",
    ".class",
    ".jar",
    ".db",
    ".sqlite",
    ".sqlite3",
    ".lock",
    ".psd",
    ".ai",
    ".sketch",
    ".fig",
    ".xls",
    ".xlsx",
    ".doc",
    ".docx",
    ".ppt",
    ".pptx",
}

_IGNORED_FILENAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "cargo.lock",
    "composer.lock",
}

_REPO_PATTERN = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")


class GitHubError(Exception):
    """Lỗi tương tác GitHub REST API với thông báo tiếng Việt rõ ràng."""


def _now_vn_str() -> str:
    return datetime.now(timezone.utc).astimezone(VN_TZ).strftime("%H:%M %d/%m/%Y")


def _iso_to_vn_str(iso_str: str) -> str:
    if not iso_str:
        return "—"
    raw = iso_str.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(VN_TZ).strftime("%H:%M %d/%m/%Y")
    except ValueError:
        return iso_str


def normalize_repo(repo: str) -> str:
    """Chuẩn hóa chuỗi repo về dạng 'owner/repo' và kiểm tra hợp lệ."""
    raw = (repo or "").strip()
    if not raw:
        raise GitHubError("Tên kho GitHub không được để trống (định dạng: owner/repo).")

    # Loại bỏ tiền tố URL GitHub nếu người dùng dán nguyên link
    for prefix in (
        "https://github.com/",
        "http://github.com/",
        "https://www.github.com/",
        "http://www.github.com/",
        "git@github.com:",
        "github.com/",
    ):
        if raw.lower().startswith(prefix):
            raw = raw[len(prefix) :]
            break

    raw = raw.strip().strip("/")
    if raw.endswith(".git"):
        raw = raw[:-4]

    # Nếu dán kèm đường dẫn con (ví dụ /tree/main), chỉ lấy 2 phần đầu
    parts = [p for p in raw.split("/") if p]
    if len(parts) >= 2:
        raw = f"{parts[0]}/{parts[1]}"

    if not _REPO_PATTERN.match(raw):
        raise GitHubError(
            f"Kho GitHub '{repo}' không đúng định dạng. Vui lòng nhập dạng: username/ten-repo"
        )
    return raw


def _should_include_path(path: str) -> bool:
    parts = path.split("/")
    for part in parts[:-1]:
        if part.lower() in _IGNORED_DIRS:
            return False

    filename = parts[-1].lower()
    if filename in _IGNORED_FILENAMES:
        return False
    if filename.endswith(".min.js") or filename.endswith(".min.css") or filename.endswith(".map"):
        return False
    for ext in _IGNORED_EXTENSIONS:
        if filename.endswith(ext):
            return False
    return True


def build_plan_markdown(
    project: dict[str, Any],
    tasks: list[dict[str, Any]],
    updated_vn_str: Optional[str] = None,
) -> str:
    """Tổng hợp thông tin dự án và bảng Kanban thành file PLAN.md chuẩn Markdown."""
    name = str(project.get("name") or "Dự án Antigravity").strip()
    repo = str(project.get("github_repo") or "").strip()
    branch = str(project.get("branch") or "main").strip() or "main"
    live_url = str(project.get("live_url") or "").strip()
    notes = str(project.get("notes") or "").strip()
    timestamp = updated_vn_str or _now_vn_str()

    doing = [t for t in tasks if t.get("status") == "doing"]
    todo = [t for t in tasks if t.get("status") == "todo"]
    done = [t for t in tasks if t.get("status") == "done"]

    lines: list[str] = [
        f"# KẾ HOẠCH DỰ ÁN: {name}",
        "",
        f"- **Kho GitHub:** `{repo}` (nhánh `{branch}`)",
    ]
    if live_url:
        lines.append(f"- **Link web live:** {live_url}")
    lines.extend(
        [
            f"- **Cập nhật lần cuối:** {timestamp} (giờ Việt Nam, UTC+7)",
            "",
        ]
    )

    if notes:
        lines.extend(
            [
                "## 📌 Ghi chú & Định hướng chung",
                notes,
                "",
            ]
        )

    def _append_section(heading: str, items: list[dict[str, Any]], marker: str) -> None:
        lines.append(heading)
        if not items:
            lines.append("_Chưa có đầu việc nào._")
            lines.append("")
            return
        for item in items:
            title = str(item.get("title") or "").strip()
            desc = str(item.get("description") or "").strip()
            lines.append(f"- [{marker}] **{title}**")
            if desc:
                for desc_line in desc.splitlines():
                    cleaned = desc_line.strip()
                    if cleaned:
                        lines.append(f"  - {cleaned}")
        lines.append("")

    _append_section("## ⚡ Đang làm (Ưu tiên)", doing, " ")
    _append_section("## 📋 Cần làm", todo, " ")
    _append_section("## ✅ Đã xong", done, "x")

    lines.extend(
        [
            "---",
            "_File được đồng bộ tự động từ **Antigravity Cloud Hub**._",
            "",
        ]
    )
    return "\n".join(lines)


class GitHubClient:
    """Tương tác trực tiếp với GitHub REST API v3 bằng requests."""

    BASE_URL = "https://api.github.com"

    def __init__(self, token: str, timeout: int = 20) -> None:
        clean_token = (token or "").strip()
        if not clean_token:
            raise GitHubError("Thiếu GITHUB_TOKEN trong Secrets.")
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {clean_token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "Antigravity-Cloud-Hub",
            }
        )

    def _raise_for_status(self, response: requests.Response, action: str) -> None:
        if 200 <= response.status_code < 300:
            return

        detail = ""
        try:
            payload = response.json()
            detail = str(payload.get("message") or "")
        except ValueError:
            detail = response.text[:200]

        code = response.status_code
        if code == 401:
            raise GitHubError("GitHub Token không hợp lệ hoặc đã hết hạn (401).")
        if code == 403:
            raise GitHubError(
                f"GitHub từ chối truy cập (403) khi {action}. "
                f"Kiểm tra quyền 'Contents: Read & Write' hoặc hạn mức API. ({detail})"
            )
        if code == 404:
            raise GitHubError(
                f"Không tìm thấy kho/nhánh/file khi {action} (404). "
                f"Kiểm tra lại tên owner/repo, nhánh và quyền của Token. ({detail})"
            )
        if code == 409:
            raise GitHubError(
                f"Xung đột phiên bản trên GitHub (409) khi {action}. ({detail})"
            )
        if code == 422:
            raise GitHubError(
                f"Dữ liệu gửi lên GitHub không hợp lệ (422) khi {action}. ({detail})"
            )
        raise GitHubError(f"Lỗi GitHub API ({code}) khi {action}: {detail}")

    def _request(self, method: str, path: str, action: str, **kwargs: Any) -> requests.Response:
        url = f"{self.BASE_URL}{path}"
        try:
            response = self.session.request(
                method,
                url,
                timeout=self.timeout,
                **kwargs,
            )
        except requests.Timeout as exc:
            raise GitHubError(f"Hết thời gian chờ GitHub khi {action}.") from exc
        except requests.RequestException as exc:
            raise GitHubError(f"Không kết nối được GitHub khi {action}: {exc}") from exc

        return response

    def test_connection(self) -> tuple[bool, str]:
        """Kiểm tra nhanh GitHub Token qua endpoint /user."""
        try:
            resp = self._request("GET", "/user", "kiểm tra Token")
            self._raise_for_status(resp, "kiểm tra Token")
            data = resp.json()
            login = data.get("login", "không rõ")
            return True, f"Kết nối GitHub OK (tài khoản: {login})."
        except GitHubError as exc:
            return False, str(exc)

    def list_user_repos(
        self,
        include_archived: bool = False,
        max_repos: int = 100,
    ) -> list[dict[str, Any]]:
        """Quét toàn bộ kho GitHub (owner & collaborator) của tài khoản đang gắn Token."""
        results: list[dict[str, Any]] = []
        page = 1
        target_max = max(1, min(int(max_repos), 300))

        while len(results) < target_max:
            resp = self._request(
                "GET",
                "/user/repos",
                "quét danh sách kho GitHub",
                params={
                    "sort": "pushed",
                    "direction": "desc",
                    "per_page": 100,
                    "page": page,
                    "affiliation": "owner,collaborator",
                },
            )
            self._raise_for_status(resp, "quét danh sách kho GitHub")
            batch = resp.json() or []
            if not batch:
                break

            for item in batch:
                is_archived = bool(item.get("archived"))
                if is_archived and not include_archived:
                    continue
                full_name = str(item.get("full_name") or "").strip()
                if not full_name:
                    continue
                results.append(
                    {
                        "full_name": full_name,
                        "name": str(item.get("name") or full_name.split("/")[-1]).strip(),
                        "default_branch": str(item.get("default_branch") or "main").strip() or "main",
                        "private": bool(item.get("private")),
                        "homepage": str(item.get("homepage") or "").strip(),
                        "description": str(item.get("description") or "").strip(),
                        "html_url": str(item.get("html_url") or f"https://github.com/{full_name}"),
                        "pushed_at_vn": _iso_to_vn_str(str(item.get("pushed_at") or "")),
                        "archived": is_archived,
                    }
                )
                if len(results) >= target_max:
                    break

            if len(batch) < 100:
                break
            page += 1

        return results

    def get_latest_commit(self, repo: str, branch: str = "main") -> dict[str, Any]:
        """Lấy thông tin commit mới nhất trên nhánh chỉ định."""
        norm_repo = normalize_repo(repo)
        clean_branch = (branch or "main").strip() or "main"
        encoded_branch = quote(clean_branch, safe="")

        resp = self._request(
            "GET",
            f"/repos/{norm_repo}/commits/{encoded_branch}",
            f"lấy commit mới nhất của {norm_repo} ({clean_branch})",
        )
        self._raise_for_status(resp, f"lấy commit mới nhất của {norm_repo}")
        data = resp.json()

        commit_obj = data.get("commit") or {}
        author_obj = commit_obj.get("author") or {}
        date_utc = str(author_obj.get("date") or "")
        full_sha = str(data.get("sha") or "")

        return {
            "sha": full_sha[:7],
            "full_sha": full_sha,
            "message": str(commit_obj.get("message") or "").strip(),
            "author": str(author_obj.get("name") or "Không rõ"),
            "date_utc": date_utc,
            "date_vn": _iso_to_vn_str(date_utc),
            "url": str(data.get("html_url") or f"https://github.com/{norm_repo}"),
        }

    def get_repo_tree(
        self,
        repo: str,
        branch: str = "main",
        max_paths: int = 150,
    ) -> list[str]:
        """Đọc cây thư mục repo (lọc bỏ file rác/nhị phân, giới hạn tối đa max_paths)."""
        norm_repo = normalize_repo(repo)
        clean_branch = (branch or "main").strip() or "main"
        encoded_branch = quote(clean_branch, safe="")

        resp = self._request(
            "GET",
            f"/repos/{norm_repo}/git/trees/{encoded_branch}",
            f"đọc cây thư mục {norm_repo}",
            params={"recursive": "1"},
        )
        self._raise_for_status(resp, f"đọc cây thư mục {norm_repo}")
        data = resp.json()

        paths: list[str] = []
        for entry in data.get("tree") or []:
            if entry.get("type") != "blob":
                continue
            path = str(entry.get("path") or "").strip()
            if path and _should_include_path(path):
                paths.append(path)

        paths.sort()
        return paths[: max(1, max_paths)]

    def get_file_content(
        self,
        repo: str,
        path: str = "PLAN.md",
        branch: str = "main",
    ) -> tuple[Optional[str], Optional[str]]:
        """Đọc nội dung UTF-8 và sha hiện tại của file trên GitHub.

        Trả về (None, None) nếu file chưa tồn tại (404).
        """
        norm_repo = normalize_repo(repo)
        clean_branch = (branch or "main").strip() or "main"
        clean_path = path.strip().lstrip("/")
        encoded_path = "/".join(quote(part, safe="") for part in clean_path.split("/"))

        resp = self._request(
            "GET",
            f"/repos/{norm_repo}/contents/{encoded_path}",
            f"đọc file {clean_path}",
            params={"ref": clean_branch},
        )
        if resp.status_code == 404:
            return None, None
        self._raise_for_status(resp, f"đọc file {clean_path}")

        data = resp.json()
        sha = str(data.get("sha") or "") or None
        raw_content = data.get("content") or ""

        # File lớn >1MB không trả content trực tiếp -> đọc qua git blob API
        if not raw_content and sha:
            blob_resp = self._request(
                "GET",
                f"/repos/{norm_repo}/git/blobs/{sha}",
                f"đọc nội dung blob {clean_path}",
            )
            self._raise_for_status(blob_resp, f"đọc nội dung blob {clean_path}")
            blob_data = blob_resp.json()
            raw_content = blob_data.get("content") or ""

        if not raw_content:
            return "", sha

        try:
            decoded = base64.b64decode(raw_content).decode("utf-8", errors="replace")
        except Exception as exc:
            raise GitHubError(f"Lỗi giải mã Base64 file {clean_path}: {exc}") from exc

        return decoded, sha

    def upsert_file(
        self,
        repo: str,
        content: str,
        path: str = "PLAN.md",
        branch: str = "main",
        commit_message: Optional[str] = None,
    ) -> dict[str, Any]:
        """Tạo mới hoặc cập nhật file trên GitHub (chuẩn Base64 UTF-8, tự lấy sha cũ)."""
        norm_repo = normalize_repo(repo)
        clean_branch = (branch or "main").strip() or "main"
        clean_path = path.strip().lstrip("/")
        encoded_path = "/".join(quote(part, safe="") for part in clean_path.split("/"))
        message = (
            commit_message
            or f"docs: cập nhật {clean_path} từ Antigravity Cloud Hub ({_now_vn_str()})"
        )
        b64_content = base64.b64encode((content or "").encode("utf-8")).decode("ascii")

        for attempt in range(2):
            _, current_sha = self.get_file_content(norm_repo, clean_path, clean_branch)
            body: dict[str, Any] = {
                "message": message,
                "content": b64_content,
                "branch": clean_branch,
            }
            if current_sha:
                body["sha"] = current_sha

            resp = self._request(
                "PUT",
                f"/repos/{norm_repo}/contents/{encoded_path}",
                f"cập nhật file {clean_path}",
                json=body,
            )
            # Xung đột sha (409) -> tải lại sha mới nhất và thử lại 1 lần
            if resp.status_code == 409 and attempt == 0:
                continue

            self._raise_for_status(resp, f"cập nhật file {clean_path}")
            data = resp.json()
            commit_info = data.get("commit") or {}
            content_info = data.get("content") or {}
            return {
                "sha": str(content_info.get("sha") or ""),
                "commit_sha": str(commit_info.get("sha") or "")[:7],
                "html_url": str(
                    content_info.get("html_url")
                    or f"https://github.com/{norm_repo}/blob/{clean_branch}/{clean_path}"
                ),
                "message": message,
            }

        raise GitHubError(f"Không thể cập nhật {clean_path} do xung đột phiên bản trên GitHub.")

    def append_to_plan(
        self,
        repo: str,
        addition_markdown: str,
        branch: str = "main",
        header_label: str = "Ghi chú từ Phòng Giám đốc AI",
    ) -> dict[str, Any]:
        """Tải PLAN.md hiện tại, nối thêm phần nội dung kèm ngày giờ VN và commit thẳng."""
        norm_repo = normalize_repo(repo)
        clean_branch = (branch or "main").strip() or "main"
        existing, _ = self.get_file_content(norm_repo, "PLAN.md", clean_branch)
        timestamp = _now_vn_str()

        section = (
            f"### 📝 {header_label} ({timestamp} giờ VN)\n\n"
            f"{addition_markdown.strip()}\n"
        )
        if existing and existing.strip():
            merged = f"{existing.rstrip()}\n\n---\n\n{section}"
        else:
            merged = f"# KẾ HOẠCH DỰ ÁN\n\n{section}"

        return self.upsert_file(
            repo=norm_repo,
            content=merged,
            path="PLAN.md",
            branch=clean_branch,
            commit_message=f"docs: ghi nối PLAN.md từ Giám đốc AI ({timestamp})",
        )

    def get_project_context(
        self,
        repo: str,
        branch: str = "main",
        max_paths: int = 150,
    ) -> dict[str, Any]:
        """Lấy bối cảnh dự án an toàn cho Giám đốc AI (không ném lỗi làm gián đoạn chat)."""
        plan_md: Optional[str] = None
        tree: list[str] = []
        errors: list[str] = []

        try:
            plan_md, _ = self.get_file_content(repo, "PLAN.md", branch)
        except GitHubError as exc:
            errors.append(f"PLAN.md: {exc}")

        try:
            tree = self.get_repo_tree(repo, branch, max_paths=max_paths)
        except GitHubError as exc:
            errors.append(f"Cây thư mục: {exc}")

        return {
            "plan_md": plan_md,
            "tree": tree,
            "errors": errors,
            "loaded_at_vn": _now_vn_str(),
        }
