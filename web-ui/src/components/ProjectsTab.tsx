import React, { useMemo, useState } from "react";
import {
  ChevronDown,
  ChevronUp,
  ExternalLink,
  FolderGit2,
  GitCommit,
  LayoutGrid,
  Pin,
  Play,
  Plus,
  RefreshCw,
  Search,
  Table2,
  Trash2,
} from "lucide-react";
import type {
  Account,
  CommitInfo,
  KanbanTask,
  Project,
  ScannedRepo,
  WorkStatus,
} from "../types";
import { apiRequest, ensureHttpUrl, tokenPctOf } from "../lib/api";
import { CopyButton, KpiCard, StatusPill } from "./UiPrimitives";

interface ProjectsTabProps {
  projects: Project[];
  accounts: Account[];
  tasks: KanbanTask[];
  activeProjectId: string;
  onSelectProject: (id: string) => void;
  onRefresh: () => Promise<void>;
  onToast: (tone: "success" | "error" | "info", text: string) => void;
  onUnauthorized: () => void;
}

const WORK_STATUS_INFO: Record<WorkStatus, { label: string; tone: "busy" | "planning" | "warn" | "ready" }> = {
  active: { label: "Đang triển khai", tone: "busy" },
  planning: { label: "Lên kế hoạch", tone: "planning" },
  paused: { label: "Tạm dừng", tone: "warn" },
  completed: { label: "Hoàn thành", tone: "ready" },
};

export const ProjectsTab: React.FC<ProjectsTabProps> = ({
  projects,
  accounts,
  tasks,
  activeProjectId,
  onSelectProject,
  onRefresh,
  onToast,
  onUnauthorized,
}) => {
  const [scanOpen, setScanOpen] = useState(projects.length === 0);
  const [createOpen, setCreateOpen] = useState(false);
  const [includeArchived, setIncludeArchived] = useState(false);
  const [scanningRepos, setScanningRepos] = useState(false);
  const [scannedRepos, setScannedRepos] = useState<ScannedRepo[] | null>(null);
  const [selectedRepoNames, setSelectedRepoNames] = useState<string[]>([]);
  const [syncingRepos, setSyncingRepos] = useState(false);
  const [scanningCommits, setScanningCommits] = useState(false);
  const [commitsMap, setCommitsMap] = useState<Record<string, CommitInfo>>({});
  const [promptsMap, setPromptsMap] = useState<Record<string, { title: string; text: string }>>({});

  const [filterWs, setFilterWs] = useState<string>("all");
  const [searchQ, setSearchQ] = useState("");
  const [viewMode, setViewMode] = useState<"cards" | "table">("cards");
  const [expandedPid, setExpandedPid] = useState<string | null>(null);
  const [panelTab, setPanelTab] = useState<Record<string, "ops" | "edit">>({});
  const [confirmDeletePid, setConfirmDeletePid] = useState<string | null>(null);

  // Create form
  const [newName, setNewName] = useState("");
  const [newRepo, setNewRepo] = useState("");
  const [newBranch, setNewBranch] = useState("main");
  const [newWs, setNewWs] = useState<WorkStatus>("active");
  const [newLive, setNewLive] = useState("");
  const [newPrimary, setNewPrimary] = useState("");
  const [newNotes, setNewNotes] = useState("");
  const [savingNew, setSavingNew] = useState(false);

  // Per-card quick controls state
  const [draftWs, setDraftWs] = useState<Record<string, string>>({});
  const [draftPrimary, setDraftPrimary] = useState<Record<string, string>>({});
  const [draftBackup, setDraftBackup] = useState<Record<string, string>>({});
  const [draftOldAction, setDraftOldAction] = useState<Record<string, "cooldown" | "ready">>({});
  const [draftCoolMin, setDraftCoolMin] = useState<Record<string, number>>({});
  const [draftReleasePct, setDraftReleasePct] = useState<Record<string, number>>({});
  const [editForms, setEditForms] = useState<
    Record<string, { name: string; repo: string; branch: string; live: string; notes: string }>
  >({});

  const accMap = useMemo(() => {
    const m: Record<string, Account> = {};
    accounts.forEach((a) => {
      m[a.id] = a;
    });
    return m;
  }, [accounts]);

  const tasksByProject = useMemo(() => {
    const m: Record<string, KanbanTask[]> = {};
    tasks.forEach((t) => {
      if (!m[t.project_id]) m[t.project_id] = [];
      m[t.project_id].push(t);
    });
    return m;
  }, [tasks]);

  const readyAccounts = useMemo(
    () =>
      accounts
        .filter((a) => (a.status || "ready") === "ready")
        .sort((a, b) => tokenPctOf(a) - tokenPctOf(b) || a.label.localeCompare(b.label)),
    [accounts]
  );

  const activeProjectsCount = projects.filter((p) => (p.work_status || "active") === "active").length;
  const busyProjectIds = new Set(
    accounts.filter((a) => a.status === "busy" && a.current_project_id).map((a) => a.current_project_id)
  );
  const doneTasks = tasks.filter((t) => t.status === "done").length;

  const filteredProjects = useMemo(() => {
    const q = searchQ.trim().toLowerCase();
    return projects.filter((p) => {
      const ws = p.work_status || "active";
      if (filterWs !== "all" && ws !== filterWs) return false;
      if (!q) return true;
      return (
        p.name.toLowerCase().includes(q) ||
        p.github_repo.toLowerCase().includes(q)
      );
    });
  }, [projects, filterWs, searchQ]);

  const handleScanRepos = async () => {
    setScanningRepos(true);
    try {
      const res = await apiRequest<{ repos: ScannedRepo[] }>(
        "/api/github/scan",
        {
          method: "POST",
          body: JSON.stringify({ include_archived: includeArchived, max_repos: 100 }),
        },
        onUnauthorized
      );
      setScannedRepos(res.repos);
      const existingSet = new Set(projects.map((p) => p.github_repo.trim().toLowerCase()));
      const newOnes = res.repos.filter((r) => !existingSet.has(r.full_name.toLowerCase()));
      setSelectedRepoNames(
        newOnes.length > 0 ? newOnes.map((r) => r.full_name) : res.repos.map((r) => r.full_name)
      );
      onToast("success", `Đã tìm thấy ${res.repos.length} kho trên GitHub.`);
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi quét GitHub.");
    } finally {
      setScanningRepos(false);
    }
  };

  const handleSyncRepos = async () => {
    if (!scannedRepos || selectedRepoNames.length === 0) return;
    setSyncingRepos(true);
    try {
      const picked = scannedRepos.filter((r) => selectedRepoNames.includes(r.full_name));
      const res = await apiRequest<{ created: number; updated: number }>(
        "/api/github/sync",
        {
          method: "POST",
          body: JSON.stringify({ repos: picked }),
        },
        onUnauthorized
      );
      await onRefresh();
      onToast("success", `Đồng bộ xong: thêm mới ${res.created}, cập nhật ${res.updated}.`);
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi đồng bộ kho.");
    } finally {
      setSyncingRepos(false);
    }
  };

  const handleBatchCommits = async () => {
    setScanningCommits(true);
    try {
      const res = await apiRequest<{ commits: Record<string, CommitInfo>; errors: string[]; scanned: number }>(
        "/api/projects/commits/batch",
        { method: "POST", body: JSON.stringify({}) },
        onUnauthorized
      );
      setCommitsMap((prev) => ({ ...prev, ...res.commits }));
      onToast(
        res.errors.length ? "info" : "success",
        `Đã quét commit ${Object.keys(res.commits).length}/${res.scanned} dự án đang triển khai.`
      );
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi quét commit.");
    } finally {
      setScanningCommits(false);
    }
  };

  const handleSingleCommit = async (pid: string) => {
    try {
      const res = await apiRequest<{ commit: CommitInfo }>(
        `/api/projects/${pid}/commit`,
        { method: "POST" },
        onUnauthorized
      );
      setCommitsMap((prev) => ({ ...prev, [pid]: res.commit }));
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Không đọc được commit.");
    }
  };

  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingNew(true);
    try {
      const res = await apiRequest<{ project: Project }>(
        "/api/projects",
        {
          method: "POST",
          body: JSON.stringify({
            name: newName,
            github_repo: newRepo,
            branch: newBranch || "main",
            live_url: newLive,
            primary_account_id: newPrimary || null,
            notes: newNotes,
            work_status: newWs,
          }),
        },
        onUnauthorized
      );
      if (res.project?.id) onSelectProject(res.project.id);
      setNewName("");
      setNewRepo("");
      setNewLive("");
      setNewNotes("");
      setCreateOpen(false);
      await onRefresh();
      onToast("success", `Đã thêm dự án ${res.project.name}.`);
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Không thể tạo dự án.");
    } finally {
      setSavingNew(false);
    }
  };

  const openProjectPanel = (proj: Project) => {
    const pid = proj.id;
    if (expandedPid === pid) {
      setExpandedPid(null);
      return;
    }
    setExpandedPid(pid);
    setDraftWs((prev) => ({ ...prev, [pid]: (proj.work_status as string) || "active" }));
    setDraftPrimary((prev) => ({ ...prev, [pid]: proj.primary_account_id || "" }));
    setEditForms((prev) => ({
      ...prev,
      [pid]: {
        name: proj.name,
        repo: proj.github_repo,
        branch: proj.branch || "main",
        live: proj.live_url || "",
        notes: proj.notes || "",
      },
    }));
  };

  const handleUpdateProjectField = async (pid: string, patch: Record<string, unknown>, msg: string) => {
    try {
      await apiRequest(
        `/api/projects/${pid}`,
        { method: "PATCH", body: JSON.stringify(patch) },
        onUnauthorized
      );
      await onRefresh();
      onToast("success", msg);
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi cập nhật dự án.");
    }
  };

  const handleStartShift = async (pid: string) => {
    try {
      const res = await apiRequest<{ account_label: string; prompt: { title: string; text: string } }>(
        `/api/projects/${pid}/shift/start`,
        { method: "POST" },
        onUnauthorized
      );
      setPromptsMap((prev) => ({ ...prev, [pid]: res.prompt }));
      await onRefresh();
      onToast("success", `${res.account_label} đã vào ca!`);
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Không thể bắt đầu ca.");
    }
  };

  const handleHandoff = async (pid: string, hasBusy: boolean) => {
    const backupId = draftBackup[pid] || readyAccounts[0]?.id;
    if (!backupId) {
      onToast("error", "Không có nick sẵn sàng để bàn giao.");
      return;
    }
    const oldAction = hasBusy ? draftOldAction[pid] || "cooldown" : "none";
    const coolMin = draftCoolMin[pid] || 60;
    try {
      const res = await apiRequest<{ account_label: string; prompt: { title: string; text: string } }>(
        `/api/projects/${pid}/shift/handoff`,
        {
          method: "POST",
          body: JSON.stringify({
            backup_account_id: backupId,
            old_action: oldAction,
            cooldown_minutes: coolMin,
          }),
        },
        onUnauthorized
      );
      setPromptsMap((prev) => ({ ...prev, [pid]: res.prompt }));
      await onRefresh();
      onToast("success", `Đã bàn giao ca sang ${res.account_label}.`);
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi bàn giao ca.");
    }
  };

  const handleReleaseShift = async (pid: string, pct: number, toCooldown: boolean) => {
    try {
      await apiRequest(
        `/api/projects/${pid}/shift/release`,
        {
          method: "POST",
          body: JSON.stringify({
            token_used_pct: pct,
            to_cooldown: toCooldown,
            cooldown_minutes: 60,
          }),
        },
        onUnauthorized
      );
      await onRefresh();
      onToast("success", toCooldown ? "Đã chuyển nick sang hồi token 60 phút." : "Đã chốt ca.");
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi chốt ca.");
    }
  };

  const handleDeleteProject = async (pid: string) => {
    try {
      await apiRequest(`/api/projects/${pid}`, { method: "DELETE" }, onUnauthorized);
      setConfirmDeletePid(null);
      setExpandedPid(null);
      await onRefresh();
      onToast("info", "Đã xóa dự án.");
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi xóa dự án.");
    }
  };

  return (
    <div className="space-y-4">
      {/* KPI row */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <KpiCard label="Tổng dự án" value={projects.length} />
        <KpiCard label="Đang triển khai" value={activeProjectsCount} accentColor="var(--busy)" />
        <KpiCard label="Đang có nick chạy" value={busyProjectIds.size} accentColor="var(--accent)" />
        <KpiCard
          label="Tiến độ thẻ việc"
          value={`${doneTasks}/${tasks.length}`}
          accentColor="var(--ready)"
        />
      </div>

      {/* Action toolbars */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        {/* Scan GitHub */}
        <div className="cmd-surface rounded-xl">
          <button
            type="button"
            onClick={() => setScanOpen((v) => !v)}
            className="flex w-full items-center justify-between px-4 py-3 text-sm font-medium"
          >
            <span className="flex items-center gap-2">
              <FolderGit2 className="h-4 w-4" style={{ color: "var(--accent)" }} />
              Quét & Đồng bộ từ GitHub
            </span>
            {scanOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
          </button>
          {scanOpen && (
            <div className="space-y-3 border-t px-4 py-3" style={{ borderColor: "var(--border-subtle)" }}>
              <label className="flex items-center gap-2 text-xs" style={{ color: "var(--text-secondary)" }}>
                <input
                  type="checkbox"
                  checked={includeArchived}
                  onChange={(e) => setIncludeArchived(e.target.checked)}
                />
                Bao gồm cả kho lưu trữ (archived)
              </label>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={handleScanRepos}
                  disabled={scanningRepos}
                  className="cmd-btn cmd-btn-primary flex-1"
                >
                  <Search className="h-3.5 w-3.5" />
                  <span>{scanningRepos ? "Đang quét..." : "Quét toàn bộ kho GitHub"}</span>
                </button>
                <button
                  type="button"
                  onClick={handleBatchCommits}
                  disabled={scanningCommits || activeProjectsCount === 0}
                  className="cmd-btn flex-1"
                >
                  <GitCommit className="h-3.5 w-3.5" />
                  <span>{scanningCommits ? "Đang đọc..." : `Quét commit (${activeProjectsCount})`}</span>
                </button>
              </div>

              {scannedRepos && (
                <div className="cmd-elevated space-y-2.5 rounded-lg p-3">
                  <div className="flex items-center justify-between text-xs">
                    <span>
                      Tìm thấy <strong>{scannedRepos.length}</strong> kho · Đã chọn{" "}
                      <strong>{selectedRepoNames.length}</strong>
                    </span>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        className="text-xs underline"
                        onClick={() => setSelectedRepoNames(scannedRepos.map((r) => r.full_name))}
                      >
                        Chọn hết
                      </button>
                      <button
                        type="button"
                        className="text-xs underline"
                        onClick={() => setSelectedRepoNames([])}
                      >
                        Bỏ chọn
                      </button>
                    </div>
                  </div>
                  <div className="max-h-44 space-y-1 overflow-y-auto pr-1">
                    {scannedRepos.map((r) => {
                      const checked = selectedRepoNames.includes(r.full_name);
                      return (
                        <label
                          key={r.full_name}
                          className="flex cursor-pointer items-center justify-between rounded px-2 py-1 text-xs hover:bg-black/5 dark:hover:bg-white/5"
                        >
                          <span className="flex items-center gap-2 font-mono">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={(e) => {
                                if (e.target.checked) {
                                  setSelectedRepoNames((prev) => [...prev, r.full_name]);
                                } else {
                                  setSelectedRepoNames((prev) => prev.filter((x) => x !== r.full_name));
                                }
                              }}
                            />
                            {r.full_name}
                          </span>
                          <span style={{ color: "var(--text-muted)" }}>
                            {r.private ? "private" : "public"} · {r.default_branch}
                          </span>
                        </label>
                      );
                    })}
                  </div>
                  <button
                    type="button"
                    onClick={handleSyncRepos}
                    disabled={syncingRepos || selectedRepoNames.length === 0}
                    className="cmd-btn cmd-btn-primary w-full"
                  >
                    <RefreshCw className={`h-3.5 w-3.5 ${syncingRepos ? "animate-spin" : ""}`} />
                    <span>Đồng bộ {selectedRepoNames.length} kho vào Hub</span>
                  </button>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Manual create project */}
        <div className="cmd-surface rounded-xl">
          <button
            type="button"
            onClick={() => setCreateOpen((v) => !v)}
            className="flex w-full items-center justify-between px-4 py-3 text-sm font-medium"
          >
            <span className="flex items-center gap-2">
              <Plus className="h-4 w-4" style={{ color: "var(--accent)" }} />
              Thêm dự án thủ công
            </span>
            {createOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
          </button>
          {createOpen && (
            <form
              onSubmit={handleCreateProject}
              className="space-y-2.5 border-t px-4 py-3"
              style={{ borderColor: "var(--border-subtle)" }}
            >
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <input
                  required
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  placeholder="Tên dự án *"
                  className="cmd-input"
                />
                <input
                  required
                  value={newRepo}
                  onChange={(e) => setNewRepo(e.target.value)}
                  placeholder="owner/repo *"
                  className="cmd-input font-mono"
                />
                <input
                  value={newBranch}
                  onChange={(e) => setNewBranch(e.target.value)}
                  placeholder="Nhánh (main)"
                  className="cmd-input font-mono"
                />
                <select
                  value={newWs}
                  onChange={(e) => setNewWs(e.target.value as WorkStatus)}
                  className="cmd-input"
                >
                  {Object.entries(WORK_STATUS_INFO).map(([k, info]) => (
                    <option key={k} value={k}>
                      {info.label}
                    </option>
                  ))}
                </select>
                <input
                  value={newLive}
                  onChange={(e) => setNewLive(e.target.value)}
                  placeholder="Link web live (nếu có)"
                  className="cmd-input"
                />
                <select
                  value={newPrimary}
                  onChange={(e) => setNewPrimary(e.target.value)}
                  className="cmd-input"
                >
                  <option value="">— Chưa gán nick chính —</option>
                  {accounts.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.label} ({tokenPctOf(a)}%)
                    </option>
                  ))}
                </select>
              </div>
              <textarea
                rows={2}
                value={newNotes}
                onChange={(e) => setNewNotes(e.target.value)}
                placeholder="Ghi chú / Mục tiêu..."
                className="cmd-input"
              />
              <button type="submit" disabled={savingNew} className="cmd-btn cmd-btn-primary w-full">
                {savingNew ? "Đang lưu..." : "Lưu dự án mới"}
              </button>
            </form>
          )}
        </div>
      </div>

      {/* Filter & View switcher */}
      <div className="flex flex-wrap items-center gap-2.5">
        <select
          value={filterWs}
          onChange={(e) => setFilterWs(e.target.value)}
          className="cmd-input w-auto min-w-[160px]"
          aria-label="Lọc trạng thái dự án"
        >
          <option value="all">Tất cả trạng thái</option>
          {Object.entries(WORK_STATUS_INFO).map(([k, info]) => (
            <option key={k} value={k}>
              {info.label}
            </option>
          ))}
        </select>

        <div className="relative min-w-[200px] flex-1">
          <Search
            className="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2"
            style={{ color: "var(--text-muted)" }}
          />
          <input
            value={searchQ}
            onChange={(e) => setSearchQ(e.target.value)}
            placeholder="Tìm dự án hoặc repo..."
            className="cmd-input pl-8"
          />
        </div>

        <div className="cmd-surface inline-flex rounded-lg p-0.5">
          <button
            type="button"
            onClick={() => setViewMode("cards")}
            className={`cmd-btn border-0 ${viewMode === "cards" ? "cmd-btn-primary" : ""}`}
          >
            <LayoutGrid className="h-3.5 w-3.5" />
            <span>Thẻ</span>
          </button>
          <button
            type="button"
            onClick={() => setViewMode("table")}
            className={`cmd-btn border-0 ${viewMode === "table" ? "cmd-btn-primary" : ""}`}
          >
            <Table2 className="h-3.5 w-3.5" />
            <span>Bảng</span>
          </button>
        </div>
      </div>

      <div className="text-xs" style={{ color: "var(--text-muted)" }}>
        Hiển thị <strong style={{ color: "var(--text-primary)" }}>{filteredProjects.length}/{projects.length}</strong> dự án
      </div>

      {/* Table View */}
      {viewMode === "table" ? (
        <div className="cmd-surface overflow-x-auto rounded-xl">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b" style={{ borderColor: "var(--border-subtle)", color: "var(--text-secondary)" }}>
                <th className="px-4 py-3 font-semibold">Dự án</th>
                <th className="px-4 py-3 font-semibold">Trạng thái</th>
                <th className="px-4 py-3 font-semibold">Nick đang chạy</th>
                <th className="px-4 py-3 font-semibold">Nick chính</th>
                <th className="px-4 py-3 font-semibold">Việc</th>
                <th className="px-4 py-3 font-semibold">Commit</th>
                <th className="px-4 py-3 font-semibold">Repo</th>
              </tr>
            </thead>
            <tbody>
              {filteredProjects.map((p) => {
                const ws = (p.work_status || "active") as WorkStatus;
                const wsMeta = WORK_STATUS_INFO[ws] || WORK_STATUS_INFO.active;
                const pTasks = tasksByProject[p.id] || [];
                const doneN = pTasks.filter((t) => t.status === "done").length;
                const busyAccs = accounts.filter((a) => a.status === "busy" && a.current_project_id === p.id);
                const primaryAcc = p.primary_account_id ? accMap[p.primary_account_id] : null;
                const commit = commitsMap[p.id];
                return (
                  <tr
                    key={p.id}
                    onClick={() => onSelectProject(p.id)}
                    className="cursor-pointer border-b last:border-b-0 hover:bg-black/[0.02] dark:hover:bg-white/[0.02]"
                    style={{ borderColor: "var(--border-subtle)" }}
                  >
                    <td className="px-4 py-2.5 font-medium">
                      {p.id === activeProjectId ? "📌 " : ""}
                      {p.name}
                    </td>
                    <td className="px-4 py-2.5">
                      <StatusPill tone={wsMeta.tone}>{wsMeta.label}</StatusPill>
                    </td>
                    <td className="px-4 py-2.5">
                      {busyAccs.length ? busyAccs.map((a) => a.label).join(", ") : "—"}
                    </td>
                    <td className="px-4 py-2.5">{primaryAcc ? primaryAcc.label : "—"}</td>
                    <td className="px-4 py-2.5 tabular-nums">
                      {pTasks.length ? `${doneN}/${pTasks.length}` : "—"}
                    </td>
                    <td className="px-4 py-2.5 font-mono">
                      {commit ? `${commit.sha} (${commit.date_vn})` : "—"}
                    </td>
                    <td className="px-4 py-2.5 font-mono" style={{ color: "var(--text-secondary)" }}>
                      {p.github_repo}@{p.branch || "main"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
          {filteredProjects.map((proj) => {
            const pid = proj.id;
            const branch = proj.branch || "main";
            const liveUrl = ensureHttpUrl(proj.live_url);
            const ws = (proj.work_status || "active") as WorkStatus;
            const wsMeta = WORK_STATUS_INFO[ws] || WORK_STATUS_INFO.active;
            const isSelected = pid === activeProjectId;
            const primaryAcc = proj.primary_account_id ? accMap[proj.primary_account_id] : null;
            const busyAccs = accounts.filter((a) => a.status === "busy" && a.current_project_id === pid);
            const pTasks = tasksByProject[pid] || [];
            const tDone = pTasks.filter((t) => t.status === "done");
            const tDoing = pTasks.filter((t) => t.status === "doing");
            const pctDone = pTasks.length ? Math.round((tDone.length / pTasks.length) * 100) : 0;
            const commit = commitsMap[pid];
            const promptInfo = promptsMap[pid];
            const isExpanded = expandedPid === pid;
            const mode = panelTab[pid] || "ops";
            const releaseSliderVal =
              draftReleasePct[pid] ??
              (busyAccs.length ? Math.max(...busyAccs.map((a) => tokenPctOf(a))) : 0);

            return (
              <div
                key={pid}
                className="cmd-surface flex flex-col justify-between rounded-xl p-4 space-y-3"
                style={isSelected ? { borderColor: "var(--accent)" } : undefined}
              >
                <div className="space-y-2.5">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-[15px] font-semibold">{proj.name}</h3>
                        <StatusPill tone={wsMeta.tone}>{wsMeta.label}</StatusPill>
                        {isSelected && <StatusPill tone="neutral">Đang chọn</StatusPill>}
                      </div>
                      <div className="flex flex-wrap items-center gap-2 text-xs" style={{ color: "var(--text-secondary)" }}>
                        <code className="font-mono">
                          {proj.github_repo}@{branch}
                        </code>
                        {liveUrl && (
                          <a
                            href={liveUrl}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 underline"
                            style={{ color: "var(--accent)" }}
                          >
                            Web live <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                      </div>
                    </div>

                    <div className="text-right text-xs">
                      {primaryAcc ? (
                        <span className="inline-flex items-center gap-1.5 font-medium">
                          <span
                            className="inline-block h-2.5 w-2.5 rounded-full"
                            style={{ backgroundColor: primaryAcc.color || "#22c55e" }}
                          />
                          {primaryAcc.label} ({tokenPctOf(primaryAcc)}%)
                        </span>
                      ) : (
                        <span style={{ color: "var(--text-muted)" }}>Chưa gán nick chính</span>
                      )}
                    </div>
                  </div>

                  {busyAccs.length > 0 && (
                    <div
                      className="rounded-lg px-3 py-1.5 text-xs font-medium"
                      style={{
                        backgroundColor: "var(--busy-soft)",
                        color: "var(--busy)",
                        borderLeft: "3px solid var(--busy)",
                      }}
                    >
                      Đang chạy bởi:{" "}
                      {busyAccs.map((a) => `${a.label} (${tokenPctOf(a)}% token)`).join(", ")}
                    </div>
                  )}

                  {pTasks.length > 0 && (
                    <div className="space-y-1">
                      <div className="flex items-center justify-between text-xs tabular-nums" style={{ color: "var(--text-secondary)" }}>
                        <span>
                          Tiến độ: <strong>{tDone.length}/{pTasks.length}</strong> ({pctDone}%)
                        </span>
                        <span>Đang làm: {tDoing.length}</span>
                      </div>
                      <div className="h-1.5 w-full overflow-hidden rounded-full" style={{ backgroundColor: "var(--bg-elevated)" }}>
                        <div
                          className="h-full rounded-full"
                          style={{ width: `${pctDone}%`, backgroundColor: "var(--ready)" }}
                        />
                      </div>
                    </div>
                  )}

                  {commit && (
                    <div className="cmd-elevated rounded-lg p-2.5 text-xs space-y-1">
                      <div className="flex items-center justify-between">
                        <span className="font-mono font-semibold">{commit.sha}</span>
                        <span style={{ color: "var(--text-muted)" }}>{commit.date_vn} VN</span>
                      </div>
                      <div style={{ color: "var(--text-secondary)" }}>{commit.message}</div>
                      <a
                        href={commit.url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-block underline"
                        style={{ color: "var(--accent)" }}
                      >
                        {commit.author} · Xem chi tiết
                      </a>
                    </div>
                  )}

                  {promptInfo && (
                    <div className="cmd-elevated space-y-2 rounded-lg p-2.5">
                      <div className="flex items-center justify-between text-xs font-semibold">
                        <span>{promptInfo.title}</span>
                        <CopyButton text={promptInfo.text} />
                      </div>
                      <pre className="whitespace-pre-wrap text-[11px] font-mono" style={{ color: "var(--text-secondary)" }}>
                        {promptInfo.text}
                      </pre>
                    </div>
                  )}
                </div>

                {/* Action bar */}
                <div className="space-y-2 pt-1">
                  <div className="grid grid-cols-4 gap-1.5">
                    <a
                      href="https://antigravity.google.com"
                      target="_blank"
                      rel="noreferrer"
                      className="cmd-btn text-xs"
                    >
                      Antigravity
                    </a>
                    <a
                      href={`https://github.com/${proj.github_repo}/tree/${branch}`}
                      target="_blank"
                      rel="noreferrer"
                      className="cmd-btn text-xs"
                    >
                      GitHub
                    </a>
                    <button
                      type="button"
                      onClick={() => handleSingleCommit(pid)}
                      className="cmd-btn text-xs"
                    >
                      Commit
                    </button>
                    <button
                      type="button"
                      onClick={() => onSelectProject(pid)}
                      disabled={isSelected}
                      className={`cmd-btn text-xs ${isSelected ? "cmd-btn-primary" : ""}`}
                    >
                      <Pin className="h-3 w-3" />
                      <span>{isSelected ? "Đã chọn" : "Chọn"}</span>
                    </button>
                  </div>

                  <button
                    type="button"
                    onClick={() => openProjectPanel(proj)}
                    className="cmd-btn w-full justify-between text-xs"
                  >
                    <span>Điều phối ca · Gán nick · Sửa dự án</span>
                    {isExpanded ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                  </button>

                  {isExpanded && (
                    <div className="cmd-elevated space-y-3 rounded-xl p-3">
                      <div className="flex gap-1.5">
                        <button
                          type="button"
                          onClick={() => setPanelTab((prev) => ({ ...prev, [pid]: "ops" }))}
                          className={`cmd-btn flex-1 text-xs ${mode === "ops" ? "cmd-btn-primary" : ""}`}
                        >
                          Điều phối ca & Trạng thái
                        </button>
                        <button
                          type="button"
                          onClick={() => setPanelTab((prev) => ({ ...prev, [pid]: "edit" }))}
                          className={`cmd-btn flex-1 text-xs ${mode === "edit" ? "cmd-btn-primary" : ""}`}
                        >
                          Sửa / Xóa dự án
                        </button>
                      </div>

                      {mode === "ops" ? (
                        <div className="space-y-3">
                          <div className="flex gap-2">
                            <select
                              value={draftWs[pid] ?? ws}
                              onChange={(e) => setDraftWs((prev) => ({ ...prev, [pid]: e.target.value }))}
                              className="cmd-input flex-1 text-xs"
                            >
                              {Object.entries(WORK_STATUS_INFO).map(([k, info]) => (
                                <option key={k} value={k}>
                                  {info.label}
                                </option>
                              ))}
                            </select>
                            <button
                              type="button"
                              onClick={() =>
                                handleUpdateProjectField(
                                  pid,
                                  { work_status: draftWs[pid] ?? ws },
                                  "Đã cập nhật trạng thái."
                                )
                              }
                              className="cmd-btn text-xs"
                            >
                              Lưu
                            </button>
                          </div>

                          <div className="flex gap-2">
                            <select
                              value={draftPrimary[pid] ?? (proj.primary_account_id || "")}
                              onChange={(e) =>
                                setDraftPrimary((prev) => ({ ...prev, [pid]: e.target.value }))
                              }
                              className="cmd-input flex-1 text-xs"
                            >
                              <option value="">— Chưa gán nick chính —</option>
                              {accounts.map((a) => (
                                <option key={a.id} value={a.id}>
                                  {a.label} ({tokenPctOf(a)}%)
                                </option>
                              ))}
                            </select>
                            <button
                              type="button"
                              onClick={() =>
                                handleUpdateProjectField(
                                  pid,
                                  { primary_account_id: draftPrimary[pid] || null },
                                  "Đã cập nhật nick chính."
                                )
                              }
                              className="cmd-btn text-xs"
                            >
                              Gán nick
                            </button>
                          </div>

                          <button
                            type="button"
                            onClick={() => handleStartShift(pid)}
                            className={`cmd-btn w-full text-xs ${busyAccs.length === 0 ? "cmd-btn-primary" : ""}`}
                          >
                            <Play className="h-3.5 w-3.5" />
                            <span>Bắt đầu ca (Nick chính)</span>
                          </button>

                          {readyAccounts.length > 0 && (
                            <div className="space-y-2 border-t pt-2.5" style={{ borderColor: "var(--border-subtle)" }}>
                              <div className="text-[11px] font-medium" style={{ color: "var(--text-secondary)" }}>
                                Gọi nick chi viện (ưu tiên % token thấp nhất)
                              </div>
                              <select
                                value={draftBackup[pid] || readyAccounts[0].id}
                                onChange={(e) =>
                                  setDraftBackup((prev) => ({ ...prev, [pid]: e.target.value }))
                                }
                                className="cmd-input text-xs"
                              >
                                {readyAccounts.map((a) => (
                                  <option key={a.id} value={a.id}>
                                    {a.label} (đã dùng {tokenPctOf(a)}%)
                                  </option>
                                ))}
                              </select>
                              {busyAccs.length > 0 && (
                                <div className="flex flex-wrap items-center gap-2 text-xs">
                                  <select
                                    value={draftOldAction[pid] || "cooldown"}
                                    onChange={(e) =>
                                      setDraftOldAction((prev) => ({
                                        ...prev,
                                        [pid]: e.target.value as "cooldown" | "ready",
                                      }))
                                    }
                                    className="cmd-input flex-1 text-xs"
                                  >
                                    <option value="cooldown">Nick cũ: Hồi token (100%)</option>
                                    <option value="ready">Nick cũ: Về Sẵn sàng</option>
                                  </select>
                                  {(draftOldAction[pid] || "cooldown") === "cooldown" && (
                                    <input
                                      type="number"
                                      min={1}
                                      max={1440}
                                      value={draftCoolMin[pid] ?? 60}
                                      onChange={(e) =>
                                        setDraftCoolMin((prev) => ({
                                          ...prev,
                                          [pid]: Number(e.target.value) || 60,
                                        }))
                                      }
                                      className="cmd-input w-20 text-xs tabular-nums"
                                      aria-label="Phút hồi"
                                    />
                                  )}
                                </div>
                              )}
                              <button
                                type="button"
                                onClick={() => handleHandoff(pid, busyAccs.length > 0)}
                                className="cmd-btn w-full text-xs"
                              >
                                Xác nhận Bàn giao ca
                              </button>
                            </div>
                          )}

                          {busyAccs.length > 0 && (
                            <div className="space-y-2 border-t pt-2.5" style={{ borderColor: "var(--border-subtle)" }}>
                              <div className="flex items-center justify-between text-xs">
                                <span>Chốt ca — % token đã dùng</span>
                                <strong className="tabular-nums">{releaseSliderVal}%</strong>
                              </div>
                              <input
                                type="range"
                                min={0}
                                max={100}
                                step={5}
                                value={releaseSliderVal}
                                onChange={(e) =>
                                  setDraftReleasePct((prev) => ({
                                    ...prev,
                                    [pid]: Number(e.target.value),
                                  }))
                                }
                                className="w-full"
                              />
                              <div className="grid grid-cols-2 gap-2">
                                <button
                                  type="button"
                                  onClick={() => handleReleaseShift(pid, releaseSliderVal, false)}
                                  className="cmd-btn text-xs"
                                >
                                  Chốt ca (Sẵn sàng)
                                </button>
                                <button
                                  type="button"
                                  onClick={() => handleReleaseShift(pid, 100, true)}
                                  className="cmd-btn cmd-btn-danger text-xs"
                                >
                                  Hết token (60p)
                                </button>
                              </div>
                            </div>
                          )}
                        </div>
                      ) : (
                        <div className="space-y-2.5">
                          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                            <input
                              value={editForms[pid]?.name ?? proj.name}
                              onChange={(e) =>
                                setEditForms((prev) => ({
                                  ...prev,
                                  [pid]: { ...prev[pid], name: e.target.value },
                                }))
                              }
                              placeholder="Tên dự án"
                              className="cmd-input text-xs"
                            />
                            <input
                              value={editForms[pid]?.repo ?? proj.github_repo}
                              onChange={(e) =>
                                setEditForms((prev) => ({
                                  ...prev,
                                  [pid]: { ...prev[pid], repo: e.target.value },
                                }))
                              }
                              placeholder="GitHub repo"
                              className="cmd-input font-mono text-xs"
                            />
                            <input
                              value={editForms[pid]?.branch ?? branch}
                              onChange={(e) =>
                                setEditForms((prev) => ({
                                  ...prev,
                                  [pid]: { ...prev[pid], branch: e.target.value },
                                }))
                              }
                              placeholder="Nhánh"
                              className="cmd-input font-mono text-xs"
                            />
                            <input
                              value={editForms[pid]?.live ?? (proj.live_url || "")}
                              onChange={(e) =>
                                setEditForms((prev) => ({
                                  ...prev,
                                  [pid]: { ...prev[pid], live: e.target.value },
                                }))
                              }
                              placeholder="Link web live"
                              className="cmd-input text-xs"
                            />
                          </div>
                          <textarea
                            rows={2}
                            value={editForms[pid]?.notes ?? (proj.notes || "")}
                            onChange={(e) =>
                              setEditForms((prev) => ({
                                ...prev,
                                [pid]: { ...prev[pid], notes: e.target.value },
                              }))
                            }
                            placeholder="Ghi chú"
                            className="cmd-input text-xs"
                          />
                          <button
                            type="button"
                            onClick={() =>
                              handleUpdateProjectField(
                                pid,
                                {
                                  name: editForms[pid]?.name,
                                  github_repo: editForms[pid]?.repo,
                                  branch: editForms[pid]?.branch,
                                  live_url: editForms[pid]?.live,
                                  notes: editForms[pid]?.notes,
                                },
                                "Đã cập nhật dự án."
                              )
                            }
                            className="cmd-btn cmd-btn-primary w-full text-xs"
                          >
                            Cập nhật dự án
                          </button>

                          {confirmDeletePid === pid ? (
                            <div className="flex gap-2">
                              <button
                                type="button"
                                onClick={() => handleDeleteProject(pid)}
                                className="cmd-btn cmd-btn-danger flex-1 text-xs"
                              >
                                Xác nhận xóa hẳn
                              </button>
                              <button
                                type="button"
                                onClick={() => setConfirmDeletePid(null)}
                                className="cmd-btn flex-1 text-xs"
                              >
                                Hủy
                              </button>
                            </div>
                          ) : (
                            <button
                              type="button"
                              onClick={() => setConfirmDeletePid(pid)}
                              className="cmd-btn cmd-btn-danger w-full text-xs"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                              <span>Xóa dự án này</span>
                            </button>
                          )}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
