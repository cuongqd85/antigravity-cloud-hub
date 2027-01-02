import React, { useMemo, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  ChevronDown,
  ChevronUp,
  Download,
  ExternalLink,
  FileText,
  Plus,
  Rocket,
  Save,
  Trash2,
} from "lucide-react";
import type { KanbanTask, Project, TaskStatus } from "../types";
import { apiRequest } from "../lib/api";
import { CopyButton } from "./UiPrimitives";

interface KanbanTabProps {
  activeProject: Project | null;
  tasks: KanbanTask[];
  afterPlanPrompt: string;
  onRefresh: () => Promise<void>;
  onToast: (tone: "success" | "error" | "info", text: string) => void;
  onUnauthorized: () => void;
}

const COLUMNS: Array<{
  key: TaskStatus;
  title: string;
  prev: TaskStatus | null;
  next: TaskStatus | null;
}> = [
  { key: "todo", title: "Cần làm", prev: null, next: "doing" },
  { key: "doing", title: "Đang làm", prev: "todo", next: "done" },
  { key: "done", title: "Đã xong", prev: "doing", next: null },
];

const SHORT_LABEL: Record<TaskStatus, string> = {
  todo: "Cần làm",
  doing: "Đang làm",
  done: "Đã xong",
};

export const KanbanTab: React.FC<KanbanTabProps> = ({
  activeProject,
  tasks,
  afterPlanPrompt,
  onRefresh,
  onToast,
  onUnauthorized,
}) => {
  const [title, setTitle] = useState("");
  const [desc, setDesc] = useState("");
  const [initStatus, setInitStatus] = useState<TaskStatus>("todo");
  const [adding, setAdding] = useState(false);

  const [editingTaskId, setEditingTaskId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editDesc, setEditDesc] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const [pushingPlan, setPushingPlan] = useState(false);
  const [planOpen, setPlanOpen] = useState(false);
  const [loadingPlan, setLoadingPlan] = useState(false);
  const [savingPlan, setSavingPlan] = useState(false);
  const [planByProject, setPlanByProject] = useState<Record<string, string>>({});

  const projectTasks = useMemo(
    () => (activeProject ? tasks.filter((t) => t.project_id === activeProject.id) : []),
    [activeProject, tasks]
  );

  if (!activeProject) {
    return (
      <div className="cmd-surface rounded-xl p-6 text-sm" style={{ color: "var(--text-secondary)" }}>
        Hãy chọn hoặc tạo một dự án ở tab <strong>Dự án</strong> trước khi dùng bảng Kanban.
      </div>
    );
  }

  const pid = activeProject.id;
  const branch = activeProject.branch || "main";
  const doneN = projectTasks.filter((t) => t.status === "done").length;
  const pct = projectTasks.length ? Math.round((doneN / projectTasks.length) * 100) : 0;
  const planContent = planByProject[pid] ?? "";

  const handleAddTask = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    setAdding(true);
    try {
      await apiRequest(
        "/api/tasks",
        {
          method: "POST",
          body: JSON.stringify({
            project_id: pid,
            title: title.trim(),
            description: desc.trim(),
            status: initStatus,
          }),
        },
        onUnauthorized
      );
      setTitle("");
      setDesc("");
      await onRefresh();
      onToast("success", "Đã thêm thẻ việc mới.");
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi thêm thẻ việc.");
    } finally {
      setAdding(false);
    }
  };

  const handleMoveTask = async (tid: string, status: TaskStatus) => {
    try {
      await apiRequest(
        `/api/tasks/${tid}`,
        { method: "PATCH", body: JSON.stringify({ status }) },
        onUnauthorized
      );
      await onRefresh();
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi di chuyển thẻ.");
    }
  };

  const handleSaveTaskEdit = async (tid: string) => {
    try {
      await apiRequest(
        `/api/tasks/${tid}`,
        {
          method: "PATCH",
          body: JSON.stringify({ title: editTitle, description: editDesc }),
        },
        onUnauthorized
      );
      setEditingTaskId(null);
      await onRefresh();
      onToast("success", "Đã lưu thẻ việc.");
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi lưu thẻ việc.");
    }
  };

  const handleDeleteTask = async (tid: string) => {
    try {
      await apiRequest(`/api/tasks/${tid}`, { method: "DELETE" }, onUnauthorized);
      setConfirmDeleteId(null);
      await onRefresh();
      onToast("info", "Đã xóa thẻ việc.");
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi xóa thẻ việc.");
    }
  };

  const handlePushPlan = async () => {
    setPushingPlan(true);
    try {
      const res = await apiRequest<{
        result: { commit_sha: string; html_url: string };
        content: string;
      }>(`/api/projects/${pid}/plan/push`, { method: "POST" }, onUnauthorized);
      setPlanByProject((prev) => ({ ...prev, [pid]: res.content }));
      onToast("success", `Đã đẩy PLAN.md (commit ${res.result.commit_sha}).`);
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi đẩy PLAN.md.");
    } finally {
      setPushingPlan(false);
    }
  };

  const handleFetchPlan = async () => {
    setLoadingPlan(true);
    try {
      const res = await apiRequest<{ exists: boolean; content: string; sha?: string }>(
        `/api/projects/${pid}/plan`,
        {},
        onUnauthorized
      );
      if (!res.exists) {
        onToast("info", "Kho chưa có file PLAN.md. Hãy bấm Đẩy bảng Kanban thành PLAN.md.");
      } else {
        setPlanByProject((prev) => ({ ...prev, [pid]: res.content }));
        onToast("success", `Đã tải PLAN.md (${res.sha ? res.sha.slice(0, 7) : "—"}).`);
      }
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi tải PLAN.md.");
    } finally {
      setLoadingPlan(false);
    }
  };

  const handleSavePlan = async () => {
    if (!planContent.trim()) {
      onToast("info", "Nội dung PLAN.md đang trống.");
      return;
    }
    setSavingPlan(true);
    try {
      const res = await apiRequest<{ result: { commit_sha: string } }>(
        `/api/projects/${pid}/plan`,
        { method: "PUT", body: JSON.stringify({ content: planContent }) },
        onUnauthorized
      );
      onToast("success", `Đã lưu PLAN.md (commit ${res.result.commit_sha}).`);
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi lưu PLAN.md.");
    } finally {
      setSavingPlan(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="cmd-surface flex flex-wrap items-center justify-between gap-3 rounded-xl px-4 py-3">
        <div>
          <h2 className="text-base font-semibold">Kanban — {activeProject.name}</h2>
          <div className="text-xs font-mono" style={{ color: "var(--text-secondary)" }}>
            {activeProject.github_repo}@{branch}
          </div>
        </div>
        <a
          href={`https://github.com/${activeProject.github_repo}/blob/${branch}/PLAN.md`}
          target="_blank"
          rel="noreferrer"
          className="cmd-btn"
        >
          <FileText className="h-3.5 w-3.5" />
          <span>Mở PLAN.md trên GitHub</span>
          <ExternalLink className="h-3 w-3" />
        </a>
      </div>

      {projectTasks.length > 0 && (
        <div className="cmd-surface rounded-xl px-4 py-3 space-y-1.5">
          <div className="flex items-center justify-between text-xs tabular-nums">
            <span style={{ color: "var(--text-secondary)" }}>Tiến độ hoàn thành</span>
            <strong>
              {doneN}/{projectTasks.length} ({pct}%)
            </strong>
          </div>
          <div className="h-1.5 w-full overflow-hidden rounded-full" style={{ backgroundColor: "var(--bg-elevated)" }}>
            <div className="h-full rounded-full" style={{ width: `${pct}%`, backgroundColor: "var(--ready)" }} />
          </div>
        </div>
      )}

      {/* Add Task Form */}
      <form onSubmit={handleAddTask} className="cmd-surface rounded-xl p-4 space-y-2.5">
        <div className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--text-secondary)" }}>
          Thêm thẻ việc mới
        </div>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
          <input
            required
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Tiêu đề công việc *"
            className="cmd-input sm:col-span-2"
          />
          <select
            value={initStatus}
            onChange={(e) => setInitStatus(e.target.value as TaskStatus)}
            className="cmd-input"
          >
            <option value="todo">Cần làm</option>
            <option value="doing">Đang làm</option>
            <option value="done">Đã xong</option>
          </select>
        </div>
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            value={desc}
            onChange={(e) => setDesc(e.target.value)}
            placeholder="Mô tả chi tiết (tùy chọn)"
            className="cmd-input flex-1"
          />
          <button type="submit" disabled={adding || !title.trim()} className="cmd-btn cmd-btn-primary">
            <Plus className="h-3.5 w-3.5" />
            <span>{adding ? "Đang thêm..." : "Thêm vào Kanban"}</span>
          </button>
        </div>
      </form>

      {/* 3-Column Board */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
        {COLUMNS.map((col) => {
          const colTasks = projectTasks.filter((t) => t.status === col.key);
          return (
            <div key={col.key} className="cmd-surface rounded-xl p-3 space-y-2.5">
              <div className="flex items-center justify-between border-b pb-2" style={{ borderColor: "var(--border-subtle)" }}>
                <span className="text-sm font-semibold">{col.title}</span>
                <span className="cmd-elevated rounded-full px-2 py-0.5 text-xs font-semibold tabular-nums">
                  {colTasks.length}
                </span>
              </div>

              {colTasks.length === 0 ? (
                <div className="py-6 text-center text-xs" style={{ color: "var(--text-muted)" }}>
                  Trống
                </div>
              ) : (
                <div className="space-y-2">
                  {colTasks.map((task) => {
                    const isEditing = editingTaskId === task.id;
                    return (
                      <div key={task.id} className="cmd-elevated rounded-xl p-3 space-y-2">
                        {isEditing ? (
                          <div className="space-y-2">
                            <input
                              value={editTitle}
                              onChange={(e) => setEditTitle(e.target.value)}
                              className="cmd-input text-xs"
                            />
                            <textarea
                              rows={2}
                              value={editDesc}
                              onChange={(e) => setEditDesc(e.target.value)}
                              className="cmd-input text-xs"
                            />
                            <div className="flex gap-1.5">
                              <button
                                type="button"
                                onClick={() => handleSaveTaskEdit(task.id)}
                                className="cmd-btn cmd-btn-primary flex-1 text-xs"
                              >
                                Lưu
                              </button>
                              <button
                                type="button"
                                onClick={() => setEditingTaskId(null)}
                                className="cmd-btn flex-1 text-xs"
                              >
                                Hủy
                              </button>
                            </div>
                          </div>
                        ) : (
                          <>
                            <div className="text-sm font-medium leading-snug">{task.title}</div>
                            {task.description && (
                              <p className="text-xs leading-relaxed" style={{ color: "var(--text-secondary)" }}>
                                {task.description}
                              </p>
                            )}
                            <div className="flex flex-wrap gap-1.5 pt-1">
                              {col.prev && (
                                <button
                                  type="button"
                                  onClick={() => handleMoveTask(task.id, col.prev!)}
                                  className="cmd-btn flex-1 text-[11px]"
                                >
                                  <ArrowLeft className="h-3 w-3" />
                                  <span>{SHORT_LABEL[col.prev]}</span>
                                </button>
                              )}
                              {col.next && (
                                <button
                                  type="button"
                                  onClick={() => handleMoveTask(task.id, col.next!)}
                                  className="cmd-btn flex-1 text-[11px]"
                                >
                                  <span>{SHORT_LABEL[col.next]}</span>
                                  <ArrowRight className="h-3 w-3" />
                                </button>
                              )}
                            </div>

                            <div className="flex items-center justify-between border-t pt-2 text-[11px]" style={{ borderColor: "var(--border-subtle)" }}>
                              <button
                                type="button"
                                onClick={() => {
                                  setEditingTaskId(task.id);
                                  setEditTitle(task.title);
                                  setEditDesc(task.description || "");
                                }}
                                className="underline"
                                style={{ color: "var(--text-secondary)" }}
                              >
                                Sửa
                              </button>
                              {confirmDeleteId === task.id ? (
                                <div className="flex items-center gap-2">
                                  <button
                                    type="button"
                                    onClick={() => handleDeleteTask(task.id)}
                                    className="font-semibold"
                                    style={{ color: "var(--cooldown)" }}
                                  >
                                    Xác nhận xóa
                                  </button>
                                  <button type="button" onClick={() => setConfirmDeleteId(null)}>
                                    Hủy
                                  </button>
                                </div>
                              ) : (
                                <button
                                  type="button"
                                  onClick={() => setConfirmDeleteId(task.id)}
                                  className="inline-flex items-center gap-1"
                                  style={{ color: "var(--cooldown)" }}
                                >
                                  <Trash2 className="h-3 w-3" />
                                  Xóa
                                </button>
                              )}
                            </div>
                          </>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* PLAN.md Sync */}
      <div className="cmd-surface rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold">Đồng bộ PLAN.md lên GitHub</h3>
          <button
            type="button"
            onClick={handlePushPlan}
            disabled={pushingPlan}
            className="cmd-btn cmd-btn-primary"
          >
            <Rocket className="h-3.5 w-3.5" />
            <span>{pushingPlan ? "Đang commit..." : "Đẩy bảng Kanban thành PLAN.md"}</span>
          </button>
        </div>

        <div className="cmd-elevated rounded-lg p-3 space-y-2">
          <div className="flex items-center justify-between text-xs font-medium">
            <span>Lệnh nhanh dán cho Antigravity sau khi cập nhật PLAN.md</span>
            <CopyButton text={afterPlanPrompt} />
          </div>
          <pre className="whitespace-pre-wrap text-xs font-mono" style={{ color: "var(--text-secondary)" }}>
            {afterPlanPrompt}
          </pre>
        </div>

        <div>
          <button
            type="button"
            onClick={() => setPlanOpen((v) => !v)}
            className="cmd-btn w-full justify-between"
          >
            <span>Xem & Sửa trực tiếp PLAN.md trên GitHub</span>
            {planOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
          </button>
          {planOpen && (
            <div className="mt-3 space-y-2.5">
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={handleFetchPlan}
                  disabled={loadingPlan}
                  className="cmd-btn"
                >
                  <Download className="h-3.5 w-3.5" />
                  <span>{loadingPlan ? "Đang tải..." : "Tải PLAN.md từ GitHub"}</span>
                </button>
                <button
                  type="button"
                  onClick={handleSavePlan}
                  disabled={savingPlan || !planContent.trim()}
                  className="cmd-btn cmd-btn-primary"
                >
                  <Save className="h-3.5 w-3.5" />
                  <span>{savingPlan ? "Đang lưu..." : "Lưu & Đẩy PLAN.md"}</span>
                </button>
              </div>
              <textarea
                rows={12}
                value={planContent}
                onChange={(e) =>
                  setPlanByProject((prev) => ({ ...prev, [pid]: e.target.value }))
                }
                placeholder="Nhấn 'Tải PLAN.md từ GitHub' hoặc 'Đẩy bảng Kanban thành PLAN.md'..."
                className="cmd-input font-mono text-xs leading-relaxed"
              />
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
