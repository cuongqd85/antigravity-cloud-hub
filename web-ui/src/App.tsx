import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bot,
  Clock,
  FolderKanban,
  KanbanSquare,
  KeyRound,
  Menu,
  Monitor,
  Moon,
  Sun,
  Users,
  X,
} from "lucide-react";
import type {
  AuthStatus,
  ConnectionCheckItem,
  HubSnapshot,
  ThemePreference,
  ToastItem,
} from "./types";
import { apiRequest, getStoredToken, setStoredToken } from "./lib/api";
import { applyTheme, cycleTheme, getSavedTheme } from "./lib/theme";
import { LoginGate } from "./components/LoginGate";
import { Sidebar } from "./components/Sidebar";
import { ProjectsTab } from "./components/ProjectsTab";
import { KanbanTab } from "./components/KanbanTab";
import { AccountsTab } from "./components/AccountsTab";
import { AiDirectorTab } from "./components/AiDirectorTab";
import { StatusPill, ToastStack } from "./components/UiPrimitives";

type ActiveTab = "projects" | "kanban" | "accounts" | "ai";

export const App: React.FC = () => {
  const [authStatus, setAuthStatus] = useState<AuthStatus | null>(null);
  const [snapshot, setSnapshot] = useState<HubSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const [activeTab, setActiveTab] = useState<ActiveTab>("projects");
  const [activeProjectId, setActiveProjectId] = useState<string>("");
  const [modelOptions, setModelOptions] = useState<string[]>(["gemini-3.5-flash-lite"]);
  const [selectedModel, setSelectedModel] = useState<string>("gemini-3.5-flash-lite");
  const [loadingModels, setLoadingModels] = useState(false);
  const [useSecretsKeys, setUseSecretsKeys] = useState(true);
  const [keyIndex, setKeyIndex] = useState(0);

  const [theme, setTheme] = useState<ThemePreference>(() => getSavedTheme());
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  useEffect(() => {
    applyTheme(theme);
  }, [theme]);

  const addToast = useCallback((tone: ToastItem["tone"], text: string) => {
    const id = `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
    setToasts((prev) => [...prev.slice(-3), { id, tone, text }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4200);
  }, []);

  const handleUnauthorized = useCallback(() => {
    setAuthStatus((prev) => (prev ? { ...prev, authenticated: false } : prev));
    setSnapshot(null);
  }, []);

  const checkAuthStatus = useCallback(async () => {
    const status = await apiRequest<AuthStatus>("/api/auth/status");
    setAuthStatus(status);
    return status;
  }, []);

  const loadSnapshot = useCallback(
    async (withSecretsKeys: boolean) => {
      setRefreshing(true);
      try {
        const data = await apiRequest<HubSnapshot>(
          `/api/hub/snapshot?use_secrets_keys=${withSecretsKeys ? "true" : "false"}`,
          {},
          handleUnauthorized
        );
        setSnapshot(data);
        if (data.default_models.length > 0) {
          setModelOptions((prev) =>
            Array.from(new Set([...data.default_models, ...prev]))
          );
          setSelectedModel((cur) =>
            data.default_models.includes(cur) ? cur : data.default_models[0]
          );
        }
        setActiveProjectId((cur) => {
          if (cur && data.projects.some((p) => p.id === cur)) return cur;
          return data.projects[0]?.id || "";
        });
        if (data.unlocked_count > 0) {
          addToast(
            "success",
            `Đã tự động mở khóa ${data.unlocked_count} tài khoản hết hồi token!`
          );
        }
      } catch (err) {
        addToast("error", err instanceof Error ? err.message : "Không thể tải dữ liệu Hub.");
      } finally {
        setRefreshing(false);
      }
    },
    [addToast, handleUnauthorized]
  );

  useEffect(() => {
    (async () => {
      try {
        const st = await checkAuthStatus();
        if (st.configured && st.authenticated && getStoredToken()) {
          await loadSnapshot(useSecretsKeys);
        }
      } catch (err) {
        addToast("error", err instanceof Error ? err.message : "Không kết nối được backend 127.0.0.1:8767.");
      } finally {
        setLoading(false);
      }
    })();
  }, [checkAuthStatus, loadSnapshot, addToast, useSecretsKeys]);

  const handleLogin = async (password: string) => {
    const res = await apiRequest<{ token: string }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ password }),
    });
    setStoredToken(res.token);
    setAuthStatus({ configured: true, missing_keys: [], authenticated: true });
    await loadSnapshot(useSecretsKeys);
  };

  const handleLogout = async () => {
    try {
      await apiRequest("/api/auth/logout", { method: "POST" });
    } catch {
      // ignore
    }
    setStoredToken("");
    setSnapshot(null);
    setAuthStatus((prev) => (prev ? { ...prev, authenticated: false } : prev));
  };

  const handleLoadModels = async () => {
    setLoadingModels(true);
    try {
      const res = await apiRequest<{ models: string[]; live_count: number }>(
        "/api/ai/models",
        {
          method: "POST",
          body: JSON.stringify({ key_index: keyIndex, use_secrets_keys: useSecretsKeys }),
        },
        handleUnauthorized
      );
      setModelOptions(res.models);
      if (res.models.length > 0) setSelectedModel(res.models[0]);
      addToast("success", `Đã tải ${res.live_count} model khả dụng.`);
    } catch (err) {
      addToast("error", err instanceof Error ? err.message : "Không đọc được danh sách model.");
    } finally {
      setLoadingModels(false);
    }
  };

  const handleCheckHealth = async (): Promise<ConnectionCheckItem[]> => {
    const res = await apiRequest<{
      results: ConnectionCheckItem[];
      next_key_index: number;
      last_model_used?: string | null;
    }>(
      "/api/health/check",
      {
        method: "POST",
        body: JSON.stringify({
          model: selectedModel,
          key_index: keyIndex,
          use_secrets_keys: useSecretsKeys,
        }),
      },
      handleUnauthorized
    );
    setKeyIndex(res.next_key_index);
    if (res.last_model_used) setSelectedModel(res.last_model_used);
    return res.results;
  };

  const activeProject = useMemo(
    () => snapshot?.projects.find((p) => p.id === activeProjectId) || null,
    [snapshot, activeProjectId]
  );

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm" style={{ color: "var(--text-secondary)" }}>
        Đang khởi tạo Boss Anti Command Center...
      </div>
    );
  }

  if (!authStatus?.configured || !authStatus.authenticated) {
    return (
      <>
        <LoginGate
          configured={Boolean(authStatus?.configured)}
          missingKeys={authStatus?.missing_keys || []}
          onLogin={handleLogin}
          onRefreshStatus={async () => {
            await checkAuthStatus();
          }}
        />
        <ToastStack toasts={toasts} onDismiss={(id) => setToasts((p) => p.filter((x) => x.id !== id))} />
      </>
    );
  }

  const tabs: Array<{ id: ActiveTab; label: string; icon: React.ReactNode }> = [
    { id: "projects", label: "Dự án", icon: <FolderKanban className="h-4 w-4" /> },
    { id: "kanban", label: "Kanban & PLAN.md", icon: <KanbanSquare className="h-4 w-4" /> },
    { id: "accounts", label: "Tài khoản & Token", icon: <Users className="h-4 w-4" /> },
    { id: "ai", label: "Giám đốc AI", icon: <Bot className="h-4 w-4" /> },
  ];

  const themeIcon =
    theme === "dark" ? <Moon className="h-3.5 w-3.5" /> : theme === "light" ? <Sun className="h-3.5 w-3.5" /> : <Monitor className="h-3.5 w-3.5" />;
  const themeLabel = theme === "dark" ? "Tối" : theme === "light" ? "Sáng" : "Hệ thống";

  return (
    <div className="min-h-screen p-3 sm:p-4 lg:p-5">
      <div className="mx-auto flex max-w-[1440px] flex-col gap-4 lg:flex-row">
        {/* Mobile sidebar overlay */}
        {mobileMenuOpen && (
          <div className="fixed inset-0 z-40 flex bg-black/50 p-3 lg:hidden">
            <div className="relative h-full w-full max-w-xs overflow-y-auto">
              <button
                type="button"
                onClick={() => setMobileMenuOpen(false)}
                className="cmd-btn absolute top-3 right-3 z-10"
                aria-label="Đóng menu"
              >
                <X className="h-4 w-4" />
              </button>
              <Sidebar
                projects={snapshot?.projects || []}
                accounts={snapshot?.accounts || []}
                activeProjectId={activeProjectId}
                onSelectProject={(id) => {
                  setActiveProjectId(id);
                  setMobileMenuOpen(false);
                }}
                modelOptions={modelOptions}
                selectedModel={selectedModel}
                onSelectModel={setSelectedModel}
                onLoadModels={handleLoadModels}
                loadingModels={loadingModels}
                effectiveKeyCount={snapshot?.effective_key_count || 0}
                secretsKeyCount={snapshot?.secrets_keys.length || 0}
                webKeyCount={snapshot?.web_keys.filter((k) => k.is_active !== false).length || 0}
                onRefreshData={() => loadSnapshot(useSecretsKeys)}
                refreshing={refreshing}
                onCheckHealth={handleCheckHealth}
                onLogout={handleLogout}
              />
            </div>
          </div>
        )}

        {/* Desktop sidebar */}
        <div className="hidden lg:block lg:sticky lg:top-5 lg:h-[calc(100vh-2.5rem)]">
          <Sidebar
            projects={snapshot?.projects || []}
            accounts={snapshot?.accounts || []}
            activeProjectId={activeProjectId}
            onSelectProject={setActiveProjectId}
            modelOptions={modelOptions}
            selectedModel={selectedModel}
            onSelectModel={setSelectedModel}
            onLoadModels={handleLoadModels}
            loadingModels={loadingModels}
            effectiveKeyCount={snapshot?.effective_key_count || 0}
            secretsKeyCount={snapshot?.secrets_keys.length || 0}
            webKeyCount={snapshot?.web_keys.filter((k) => k.is_active !== false).length || 0}
            onRefreshData={() => loadSnapshot(useSecretsKeys)}
            refreshing={refreshing}
            onCheckHealth={handleCheckHealth}
            onLogout={handleLogout}
          />
        </div>

        {/* Main Workspace */}
        <main className="min-w-0 flex-1 space-y-4">
          {/* Top Command Bar */}
          <header className="cmd-surface flex flex-wrap items-center justify-between gap-3 rounded-2xl px-4 py-3">
            <div className="flex items-center gap-2.5">
              <button
                type="button"
                onClick={() => setMobileMenuOpen(true)}
                className="cmd-btn lg:hidden"
                aria-label="Mở menu"
              >
                <Menu className="h-4 w-4" />
              </button>
              <div>
                <h1 className="text-sm font-bold tracking-tight sm:text-base">
                  Antigravity Cloud Hub
                </h1>
                <div className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                  127.0.0.1:8767 · FastAPI + React Command Center
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <StatusPill tone="neutral">
                {activeProject ? activeProject.name : "Chưa chọn dự án"}
              </StatusPill>
              <StatusPill tone={(snapshot?.effective_key_count || 0) > 0 ? "ready" : "cooldown"}>
                <KeyRound className="h-3 w-3" />
                {snapshot?.effective_key_count || 0} Key · {selectedModel}
              </StatusPill>
              {snapshot?.server_time_vn && (
                <StatusPill tone="neutral">
                  <Clock className="h-3 w-3" />
                  {snapshot.server_time_vn} VN
                </StatusPill>
              )}
              <button
                type="button"
                onClick={() => setTheme((cur) => cycleTheme(cur))}
                className="cmd-btn text-xs"
                title="Chuyển giao diện Sáng / Tối / Hệ thống"
              >
                {themeIcon}
                <span>{themeLabel}</span>
              </button>
            </div>
          </header>

          {/* Navigation Tabs */}
          <nav className="cmd-surface flex flex-wrap gap-1.5 rounded-xl p-1.5" aria-label="Điều hướng chính">
            {tabs.map((tab) => {
              const active = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setActiveTab(tab.id)}
                  className={`cmd-btn flex-1 border-0 py-2 text-xs sm:text-sm ${
                    active ? "cmd-btn-primary" : ""
                  }`}
                >
                  {tab.icon}
                  <span>{tab.label}</span>
                </button>
              );
            })}
          </nav>

          {/* Active View */}
          {snapshot && activeTab === "projects" && (
            <ProjectsTab
              projects={snapshot.projects}
              accounts={snapshot.accounts}
              tasks={snapshot.tasks}
              activeProjectId={activeProjectId}
              onSelectProject={setActiveProjectId}
              onRefresh={() => loadSnapshot(useSecretsKeys)}
              onToast={addToast}
              onUnauthorized={handleUnauthorized}
            />
          )}

          {snapshot && activeTab === "kanban" && (
            <KanbanTab
              activeProject={activeProject}
              tasks={snapshot.tasks}
              afterPlanPrompt={snapshot.prompts.after_plan_update}
              onRefresh={() => loadSnapshot(useSecretsKeys)}
              onToast={addToast}
              onUnauthorized={handleUnauthorized}
            />
          )}

          {snapshot && activeTab === "accounts" && (
            <AccountsTab
              accounts={snapshot.accounts}
              projects={snapshot.projects}
              onRefresh={() => loadSnapshot(useSecretsKeys)}
              onToast={addToast}
              onUnauthorized={handleUnauthorized}
            />
          )}

          {snapshot && activeTab === "ai" && (
            <AiDirectorTab
              activeProject={activeProject}
              selectedModel={selectedModel}
              onSelectModel={setSelectedModel}
              secretsKeys={snapshot.secrets_keys}
              webKeys={snapshot.web_keys}
              effectiveKeyCount={snapshot.effective_key_count}
              useSecretsKeys={useSecretsKeys}
              onToggleUseSecretsKeys={(val) => {
                setUseSecretsKeys(val);
                loadSnapshot(val);
              }}
              keyIndex={keyIndex}
              onSetKeyIndex={setKeyIndex}
              starterPrompts={snapshot.starter_prompts}
              onRefresh={() => loadSnapshot(useSecretsKeys)}
              onToast={addToast}
              onUnauthorized={handleUnauthorized}
            />
          )}
        </main>
      </div>

      <ToastStack toasts={toasts} onDismiss={(id) => setToasts((p) => p.filter((x) => x.id !== id))} />
    </div>
  );
};

export default App;
