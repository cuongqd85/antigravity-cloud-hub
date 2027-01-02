import React, { useState } from "react";
import {
  Activity,
  CheckCircle2,
  Cpu,
  LogOut,
  RefreshCw,
  Rocket,
  XCircle,
} from "lucide-react";
import type { Account, ConnectionCheckItem, Project } from "../types";

interface SidebarProps {
  projects: Project[];
  accounts: Account[];
  activeProjectId: string;
  onSelectProject: (id: string) => void;
  modelOptions: string[];
  selectedModel: string;
  onSelectModel: (model: string) => void;
  onLoadModels: () => Promise<void>;
  loadingModels: boolean;
  effectiveKeyCount: number;
  secretsKeyCount: number;
  webKeyCount: number;
  onRefreshData: () => Promise<void>;
  refreshing: boolean;
  onCheckHealth: () => Promise<ConnectionCheckItem[]>;
  onLogout: () => Promise<void>;
}

export const Sidebar: React.FC<SidebarProps> = ({
  projects,
  accounts,
  activeProjectId,
  onSelectProject,
  modelOptions,
  selectedModel,
  onSelectModel,
  onLoadModels,
  loadingModels,
  effectiveKeyCount,
  secretsKeyCount,
  webKeyCount,
  onRefreshData,
  refreshing,
  onCheckHealth,
  onLogout,
}) => {
  const [healthOpen, setHealthOpen] = useState(false);
  const [checkingHealth, setCheckingHealth] = useState(false);
  const [healthResults, setHealthResults] = useState<ConnectionCheckItem[] | null>(null);

  const readyCount = accounts.filter((a) => (a.status || "ready") === "ready").length;
  const busyCount = accounts.filter((a) => a.status === "busy").length;
  const coolCount = accounts.filter((a) => a.status === "cooldown").length;

  const runHealthCheck = async () => {
    setCheckingHealth(true);
    try {
      const res = await onCheckHealth();
      setHealthResults(res);
    } finally {
      setCheckingHealth(false);
    }
  };

  return (
    <aside className="cmd-surface flex h-full w-full flex-col justify-between rounded-2xl p-4 lg:w-[272px] lg:shrink-0">
      <div className="space-y-4">
        {/* Brand */}
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div
              className="flex h-8 w-8 items-center justify-center rounded-lg"
              style={{ backgroundColor: "var(--accent-soft)", color: "var(--accent)" }}
            >
              <Rocket className="h-4 w-4" />
            </div>
            <div>
              <div className="text-sm font-bold tracking-tight">Boss Anti Hub</div>
              <div className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                Command Center v2
              </div>
            </div>
          </div>
        </div>

        {/* Account live counters */}
        <div className="grid grid-cols-3 gap-1.5">
          <div className="cmd-elevated rounded-lg px-2 py-2 text-center">
            <div className="text-base font-bold tabular-nums" style={{ color: "var(--ready)" }}>
              {readyCount}
            </div>
            <div className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
              Sẵn sàng
            </div>
          </div>
          <div className="cmd-elevated rounded-lg px-2 py-2 text-center">
            <div className="text-base font-bold tabular-nums" style={{ color: "var(--busy)" }}>
              {busyCount}
            </div>
            <div className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
              Đang chạy
            </div>
          </div>
          <div className="cmd-elevated rounded-lg px-2 py-2 text-center">
            <div className="text-base font-bold tabular-nums" style={{ color: "var(--cooldown)" }}>
              {coolCount}
            </div>
            <div className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
              Hồi token
            </div>
          </div>
        </div>

        {/* Active Project Selector */}
        <div className="space-y-1.5">
          <label htmlFor="side-project-select" className="text-xs font-medium" style={{ color: "var(--text-secondary)" }}>
            Dự án đang làm việc
          </label>
          {projects.length > 0 ? (
            <select
              id="side-project-select"
              value={activeProjectId}
              onChange={(e) => onSelectProject(e.target.value)}
              className="cmd-input"
            >
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          ) : (
            <div className="cmd-elevated rounded-lg px-3 py-2 text-xs" style={{ color: "var(--text-muted)" }}>
              Chưa có dự án. Hãy quét GitHub ở Tab Dự án.
            </div>
          )}
        </div>

        <button
          type="button"
          onClick={onRefreshData}
          disabled={refreshing}
          className="cmd-btn w-full"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
          <span>{refreshing ? "Đang đồng bộ..." : "Làm mới dữ liệu"}</span>
        </button>

        {/* AI Model Selector */}
        <div className="space-y-1.5 border-t pt-3" style={{ borderColor: "var(--border-subtle)" }}>
          <label htmlFor="side-model-select" className="flex items-center gap-1.5 text-xs font-medium" style={{ color: "var(--text-secondary)" }}>
            <Cpu className="h-3.5 w-3.5" />
            <span>Model Giám đốc AI</span>
          </label>
          <select
            id="side-model-select"
            value={selectedModel}
            onChange={(e) => onSelectModel(e.target.value)}
            className="cmd-input font-mono text-xs"
          >
            {modelOptions.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={onLoadModels}
            disabled={loadingModels || effectiveKeyCount === 0}
            className="cmd-btn w-full text-xs"
          >
            <RefreshCw className={`h-3 w-3 ${loadingModels ? "animate-spin" : ""}`} />
            <span>{loadingModels ? "Đang đọc Key..." : "Tải model từ Key"}</span>
          </button>
        </div>

        {/* Health Check Panel */}
        <div className="border-t pt-3" style={{ borderColor: "var(--border-subtle)" }}>
          <button
            type="button"
            onClick={() => setHealthOpen((v) => !v)}
            className="flex w-full items-center justify-between text-xs font-medium"
            style={{ color: "var(--text-secondary)" }}
          >
            <span className="flex items-center gap-1.5">
              <Activity className="h-3.5 w-3.5" />
              Kiểm tra kết nối
            </span>
            <span>{healthOpen ? "−" : "+"}</span>
          </button>
          {healthOpen && (
            <div className="mt-2.5 space-y-2">
              <div className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                Gemini: <strong>{effectiveKeyCount}</strong> key ({secretsKeyCount} Secrets · {webKeyCount} Web)
              </div>
              <button
                type="button"
                onClick={runHealthCheck}
                disabled={checkingHealth}
                className="cmd-btn cmd-btn-primary w-full text-xs"
              >
                {checkingHealth ? "Đang kiểm tra..." : "Chạy kiểm tra ngay"}
              </button>
              {healthResults && (
                <div className="space-y-1.5">
                  {healthResults.map((item) => (
                    <div
                      key={item.name}
                      className="cmd-elevated flex items-start gap-2 rounded-lg p-2 text-[11px]"
                    >
                      {item.ok ? (
                        <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" style={{ color: "var(--ready)" }} />
                      ) : (
                        <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" style={{ color: "var(--cooldown)" }} />
                      )}
                      <div>
                        <div className="font-semibold">{item.name}</div>
                        <div style={{ color: "var(--text-secondary)" }}>{item.message}</div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Sign out */}
      <div className="mt-4 border-t pt-3" style={{ borderColor: "var(--border-subtle)" }}>
        <button type="button" onClick={onLogout} className="cmd-btn w-full">
          <LogOut className="h-3.5 w-3.5" />
          <span>Đăng xuất</span>
        </button>
      </div>
    </aside>
  );
};
