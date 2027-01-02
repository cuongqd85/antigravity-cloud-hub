import React, { useMemo, useState } from "react";
import {
  ChevronDown,
  ChevronUp,
  Clock,
  Plus,
  Search,
  Trash2,
  Unlock,
} from "lucide-react";
import type { Account, Project } from "../types";
import { apiRequest, tokenColorVar, tokenPctOf } from "../lib/api";
import { KpiCard, StatusPill, TokenMeterBar } from "./UiPrimitives";

interface AccountsTabProps {
  accounts: Account[];
  projects: Project[];
  onRefresh: () => Promise<void>;
  onToast: (tone: "success" | "error" | "info", text: string) => void;
  onUnauthorized: () => void;
}

export const AccountsTab: React.FC<AccountsTabProps> = ({
  accounts,
  projects,
  onRefresh,
  onToast,
  onUnauthorized,
}) => {
  const [addOpen, setAddOpen] = useState(accounts.length === 0);
  const [newLabel, setNewLabel] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [newColor, setNewColor] = useState("#22c55e");
  const [newPct, setNewPct] = useState(0);
  const [newNote, setNewNote] = useState("");
  const [creating, setCreating] = useState(false);

  const [statusFilter, setStatusFilter] = useState("all");
  const [searchQ, setSearchQ] = useState("");
  const [assignProjMap, setAssignProjMap] = useState<Record<string, string>>({});
  const [expandedAid, setExpandedAid] = useState<string | null>(null);
  const [customMinutesMap, setCustomMinutesMap] = useState<Record<string, number>>({});
  const [confirmDeleteAid, setConfirmDeleteAid] = useState<string | null>(null);

  const [editForms, setEditForms] = useState<
    Record<string, { label: string; email: string; color: string; pct: number; note: string }>
  >({});

  const projMap = useMemo(() => {
    const m: Record<string, Project> = {};
    projects.forEach((p) => {
      m[p.id] = p;
    });
    return m;
  }, [projects]);

  const readyN = accounts.filter((a) => (a.status || "ready") === "ready").length;
  const busyN = accounts.filter((a) => a.status === "busy").length;
  const coolN = accounts.filter((a) => a.status === "cooldown").length;
  const avgPct = accounts.length
    ? Math.round(accounts.reduce((acc, a) => acc + tokenPctOf(a), 0) / accounts.length)
    : 0;

  const filteredAccounts = useMemo(() => {
    const q = searchQ.trim().toLowerCase();
    return accounts.filter((a) => {
      const st = a.status || "ready";
      if (statusFilter !== "all" && st !== statusFilter) return false;
      if (!q) return true;
      return (
        a.label.toLowerCase().includes(q) ||
        (a.email || "").toLowerCase().includes(q)
      );
    });
  }, [accounts, statusFilter, searchQ]);

  const handleCreateAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    try {
      await apiRequest(
        "/api/accounts",
        {
          method: "POST",
          body: JSON.stringify({
            label: newLabel,
            email: newEmail,
            color: newColor,
            token_used_pct: newPct,
            token_note: newNote,
          }),
        },
        onUnauthorized
      );
      setNewLabel("");
      setNewEmail("");
      setNewPct(0);
      setNewNote("");
      setAddOpen(false);
      await onRefresh();
      onToast("success", "Đã thêm tài khoản mới.");
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi thêm tài khoản.");
    } finally {
      setCreating(false);
    }
  };

  const runAccountAction = async (path: string, body: unknown, msg?: string) => {
    try {
      await apiRequest(
        path,
        { method: "POST", body: JSON.stringify(body) },
        onUnauthorized
      );
      await onRefresh();
      if (msg) onToast("success", msg);
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Thao tác thất bại.");
    }
  };

  const toggleExpand = (acc: Account) => {
    if (expandedAid === acc.id) {
      setExpandedAid(null);
      return;
    }
    setExpandedAid(acc.id);
    setEditForms((prev) => ({
      ...prev,
      [acc.id]: {
        label: acc.label,
        email: acc.email || "",
        color: acc.color || "#22c55e",
        pct: tokenPctOf(acc),
        note: acc.token_note || "",
      },
    }));
  };

  const handleUpdateAccount = async (aid: string) => {
    const f = editForms[aid];
    if (!f) return;
    try {
      await apiRequest(
        `/api/accounts/${aid}`,
        {
          method: "PATCH",
          body: JSON.stringify({
            label: f.label,
            email: f.email,
            color: f.color,
            token_used_pct: f.pct,
            token_note: f.note,
          }),
        },
        onUnauthorized
      );
      await onRefresh();
      onToast("success", "Đã cập nhật tài khoản.");
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi cập nhật tài khoản.");
    }
  };

  const handleDeleteAccount = async (aid: string) => {
    try {
      await apiRequest(`/api/accounts/${aid}`, { method: "DELETE" }, onUnauthorized);
      setConfirmDeleteAid(null);
      setExpandedAid(null);
      await onRefresh();
      onToast("info", "Đã xóa tài khoản.");
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi xóa tài khoản.");
    }
  };

  return (
    <div className="space-y-4">
      {accounts.length > 0 && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          <KpiCard label="Tổng tài khoản" value={accounts.length} />
          <KpiCard label="Sẵn sàng" value={readyN} accentColor="var(--ready)" />
          <KpiCard label="Đang chạy" value={busyN} accentColor="var(--busy)" />
          <KpiCard label="Đang hồi token" value={coolN} accentColor="var(--cooldown)" />
          <KpiCard label="TB token đã dùng" value={`${avgPct}%`} accentColor={tokenColorVar(avgPct)} />
        </div>
      )}

      {/* Add account */}
      <div className="cmd-surface rounded-xl">
        <button
          type="button"
          onClick={() => setAddOpen((v) => !v)}
          className="flex w-full items-center justify-between px-4 py-3 text-sm font-medium"
        >
          <span className="flex items-center gap-2">
            <Plus className="h-4 w-4" style={{ color: "var(--accent)" }} />
            Thêm tài khoản Google mới
          </span>
          {addOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
        </button>
        {addOpen && (
          <form
            onSubmit={handleCreateAccount}
            className="space-y-3 border-t px-4 py-3"
            style={{ borderColor: "var(--border-subtle)" }}
          >
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <input
                required
                value={newLabel}
                onChange={(e) => setNewLabel(e.target.value)}
                placeholder="Tên gợi nhớ * (VD: Nick 01 Pro)"
                className="cmd-input"
              />
              <input
                value={newEmail}
                onChange={(e) => setNewEmail(e.target.value)}
                placeholder="Email ghi chú"
                className="cmd-input"
              />
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <label className="flex items-center gap-2 text-xs">
                <span>Màu nhãn:</span>
                <input
                  type="color"
                  value={newColor}
                  onChange={(e) => setNewColor(e.target.value)}
                  className="h-7 w-10 cursor-pointer rounded border-0 bg-transparent"
                />
              </label>
              <div className="flex flex-1 items-center gap-2 text-xs">
                <span className="whitespace-nowrap">Token ban đầu: <strong className="tabular-nums">{newPct}%</strong></span>
                <input
                  type="range"
                  min={0}
                  max={100}
                  step={5}
                  value={newPct}
                  onChange={(e) => setNewPct(Number(e.target.value))}
                  className="flex-1"
                />
              </div>
            </div>
            <input
              value={newNote}
              onChange={(e) => setNewNote(e.target.value)}
              placeholder="Ghi chú chu kỳ reset (VD: Reset sau 5h)"
              className="cmd-input"
            />
            <button type="submit" disabled={creating} className="cmd-btn cmd-btn-primary w-full">
              {creating ? "Đang thêm..." : "Thêm tài khoản"}
            </button>
          </form>
        )}
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-2.5">
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="cmd-input w-auto min-w-[165px]"
          aria-label="Lọc trạng thái tài khoản"
        >
          <option value="all">Tất cả tài khoản</option>
          <option value="ready">Sẵn sàng</option>
          <option value="busy">Đang chạy</option>
          <option value="cooldown">Đang hồi token</option>
        </select>

        <div className="relative min-w-[200px] flex-1">
          <Search
            className="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2"
            style={{ color: "var(--text-muted)" }}
          />
          <input
            value={searchQ}
            onChange={(e) => setSearchQ(e.target.value)}
            placeholder="Tìm tên nick hoặc email..."
            className="cmd-input pl-8"
          />
        </div>
      </div>

      <div className="text-xs" style={{ color: "var(--text-muted)" }}>
        Hiển thị <strong style={{ color: "var(--text-primary)" }}>{filteredAccounts.length}/{accounts.length}</strong> tài khoản
      </div>

      {/* Account cards */}
      <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
        {filteredAccounts.map((acc) => {
          const aid = acc.id;
          const st = acc.status || "ready";
          const pct = tokenPctOf(acc);
          const curProjName =
            acc.current_project_id && projMap[acc.current_project_id]
              ? projMap[acc.current_project_id].name
              : "Dự án khác";
          const isExpanded = expandedAid === aid;
          const chosenPid = assignProjMap[aid] || projects[0]?.id || "";
          const editForm = editForms[aid];

          return (
            <div key={aid} className="cmd-surface rounded-xl p-4 space-y-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2">
                    <span
                      className="inline-block h-2.5 w-2.5 rounded-full"
                      style={{ backgroundColor: acc.color || "#22c55e" }}
                    />
                    <span className="text-[15px] font-semibold">{acc.label}</span>
                  </div>
                  {acc.email && (
                    <div className="mt-0.5 text-xs" style={{ color: "var(--text-secondary)" }}>
                      {acc.email}
                    </div>
                  )}
                </div>

                {st === "ready" ? (
                  <StatusPill tone="ready">Sẵn sàng</StatusPill>
                ) : st === "busy" ? (
                  <StatusPill tone="busy">Đang chạy {curProjName}</StatusPill>
                ) : (
                  <StatusPill tone="cooldown">
                    Hồi token ({acc.cooldown_remaining || "—"} · xong {acc.ready_vn || "—"} VN)
                  </StatusPill>
                )}
              </div>

              <TokenMeterBar pct={pct} note={acc.token_note} />

              {/* Context action */}
              {st === "ready" && projects.length > 0 && (
                <div className="flex gap-2">
                  <select
                    value={chosenPid}
                    onChange={(e) => setAssignProjMap((prev) => ({ ...prev, [aid]: e.target.value }))}
                    className="cmd-input flex-1 text-xs"
                  >
                    {projects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    onClick={() =>
                      runAccountAction(
                        `/api/accounts/${aid}/busy`,
                        { project_id: chosenPid },
                        `Đã gán ${acc.label} chạy ${projMap[chosenPid]?.name || "dự án"}.`
                      )
                    }
                    className="cmd-btn cmd-btn-primary text-xs"
                  >
                    Gán chạy
                  </button>
                </div>
              )}

              {st === "busy" && (
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() =>
                      runAccountAction(
                        `/api/accounts/${aid}/ready`,
                        { reset_token: false },
                        `${acc.label} đã về Sẵn sàng.`
                      )
                    }
                    className="cmd-btn text-xs"
                  >
                    Xong ca (Sẵn sàng)
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      runAccountAction(
                        `/api/accounts/${aid}/cooldown`,
                        { minutes: 60 },
                        `${acc.label}: hồi token 60 phút.`
                      )
                    }
                    className="cmd-btn cmd-btn-danger text-xs"
                  >
                    Hết token (60p)
                  </button>
                </div>
              )}

              {st === "cooldown" && (
                <button
                  type="button"
                  onClick={() =>
                    runAccountAction(
                      `/api/accounts/${aid}/ready`,
                      { reset_token: true },
                      `Đã mở khóa & reset 0% token cho ${acc.label}.`
                    )
                  }
                  className="cmd-btn w-full text-xs"
                >
                  <Unlock className="h-3.5 w-3.5" />
                  <span>Mở khóa sớm (Sẵn sàng & reset 0%)</span>
                </button>
              )}

              <button
                type="button"
                onClick={() => toggleExpand(acc)}
                className="cmd-btn w-full justify-between text-xs"
              >
                <span>Chỉnh % Token · Hẹn giờ hồi · Sửa / Xóa</span>
                {isExpanded ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
              </button>

              {isExpanded && (
                <div className="cmd-elevated space-y-3 rounded-xl p-3">
                  <div className="space-y-1.5">
                    <div className="text-[11px] font-medium" style={{ color: "var(--text-secondary)" }}>
                      Chọn nhanh % token đã dùng
                    </div>
                    <div className="grid grid-cols-5 gap-1.5">
                      {[0, 25, 50, 75, 100].map((val) => (
                        <button
                          key={val}
                          type="button"
                          onClick={() => runAccountAction(`/api/accounts/${aid}/token`, { pct: val })}
                          className={`cmd-btn text-xs tabular-nums ${pct === val ? "cmd-btn-primary" : ""}`}
                        >
                          {val}%
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <div className="text-[11px] font-medium" style={{ color: "var(--text-secondary)" }}>
                      Báo hết token (100% & hẹn giờ tự mở khóa)
                    </div>
                    <div className="grid grid-cols-4 gap-1.5">
                      {[
                        { label: "30p", mins: 30 },
                        { label: "60p", mins: 60 },
                        { label: "90p", mins: 90 },
                        { label: "3h", mins: 180 },
                      ].map((p) => (
                        <button
                          key={p.mins}
                          type="button"
                          onClick={() =>
                            runAccountAction(
                              `/api/accounts/${aid}/cooldown`,
                              { minutes: p.mins },
                              `${acc.label}: hồi token ${p.label}.`
                            )
                          }
                          className="cmd-btn text-xs"
                        >
                          {p.label}
                        </button>
                      ))}
                    </div>
                    <div className="flex gap-2 pt-1">
                      <input
                        type="number"
                        min={1}
                        max={1440}
                        value={customMinutesMap[aid] ?? 45}
                        onChange={(e) =>
                          setCustomMinutesMap((prev) => ({
                            ...prev,
                            [aid]: Number(e.target.value) || 45,
                          }))
                        }
                        className="cmd-input w-24 text-xs tabular-nums"
                      />
                      <button
                        type="button"
                        onClick={() =>
                          runAccountAction(
                            `/api/accounts/${aid}/cooldown`,
                            { minutes: customMinutesMap[aid] ?? 45 },
                            `${acc.label}: đặt hồi ${customMinutesMap[aid] ?? 45} phút.`
                          )
                        }
                        className="cmd-btn flex-1 text-xs"
                      >
                        <Clock className="h-3.5 w-3.5" />
                        <span>Đặt phút hồi</span>
                      </button>
                    </div>
                  </div>

                  {editForm && (
                    <div className="space-y-2 border-t pt-2.5" style={{ borderColor: "var(--border-subtle)" }}>
                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                        <input
                          value={editForm.label}
                          onChange={(e) =>
                            setEditForms((prev) => ({
                              ...prev,
                              [aid]: { ...prev[aid], label: e.target.value },
                            }))
                          }
                          placeholder="Tên gợi nhớ"
                          className="cmd-input text-xs"
                        />
                        <input
                          value={editForm.email}
                          onChange={(e) =>
                            setEditForms((prev) => ({
                              ...prev,
                              [aid]: { ...prev[aid], email: e.target.value },
                            }))
                          }
                          placeholder="Email"
                          className="cmd-input text-xs"
                        />
                      </div>
                      <div className="flex items-center gap-3">
                        <input
                          type="color"
                          value={editForm.color}
                          onChange={(e) =>
                            setEditForms((prev) => ({
                              ...prev,
                              [aid]: { ...prev[aid], color: e.target.value },
                            }))
                          }
                          className="h-7 w-10 cursor-pointer rounded border-0 bg-transparent"
                        />
                        <input
                          type="range"
                          min={0}
                          max={100}
                          value={editForm.pct}
                          onChange={(e) =>
                            setEditForms((prev) => ({
                              ...prev,
                              [aid]: { ...prev[aid], pct: Number(e.target.value) },
                            }))
                          }
                          className="flex-1"
                        />
                        <span className="w-10 text-right text-xs tabular-nums">{editForm.pct}%</span>
                      </div>
                      <input
                        value={editForm.note}
                        onChange={(e) =>
                          setEditForms((prev) => ({
                            ...prev,
                            [aid]: { ...prev[aid], note: e.target.value },
                          }))
                        }
                        placeholder="Ghi chú chu kỳ reset"
                        className="cmd-input text-xs"
                      />
                      <button
                        type="button"
                        onClick={() => handleUpdateAccount(aid)}
                        className="cmd-btn cmd-btn-primary w-full text-xs"
                      >
                        Cập nhật tài khoản
                      </button>
                    </div>
                  )}

                  {confirmDeleteAid === aid ? (
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={() => handleDeleteAccount(aid)}
                        className="cmd-btn cmd-btn-danger flex-1 text-xs"
                      >
                        Xác nhận xóa hẳn
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmDeleteAid(null)}
                        className="cmd-btn flex-1 text-xs"
                      >
                        Hủy
                      </button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setConfirmDeleteAid(aid)}
                      className="cmd-btn cmd-btn-danger w-full text-xs"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      <span>Xóa tài khoản này</span>
                    </button>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};
