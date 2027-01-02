import React, { useState } from "react";
import {
  Bot,
  ChevronDown,
  ChevronUp,
  FilePlus2,
  FlaskConical,
  Key,
  ListPlus,
  RefreshCw,
  Send,
  Sparkles,
  Trash2,
} from "lucide-react";
import type {
  ChatMessage,
  KeyDiagnostic,
  MaskedSecretsKey,
  MaskedWebKey,
  Project,
  ProjectContextData,
} from "../types";
import { apiRequest } from "../lib/api";
import { StatusPill } from "./UiPrimitives";

interface AiDirectorTabProps {
  activeProject: Project | null;
  selectedModel: string;
  onSelectModel: (model: string) => void;
  secretsKeys: MaskedSecretsKey[];
  webKeys: MaskedWebKey[];
  effectiveKeyCount: number;
  useSecretsKeys: boolean;
  onToggleUseSecretsKeys: (val: boolean) => void;
  keyIndex: number;
  onSetKeyIndex: (idx: number) => void;
  starterPrompts: Array<{ label: string; prompt: string }>;
  onRefresh: () => Promise<void>;
  onToast: (tone: "success" | "error" | "info", text: string) => void;
  onUnauthorized: () => void;
}

export const AiDirectorTab: React.FC<AiDirectorTabProps> = ({
  activeProject,
  selectedModel,
  onSelectModel,
  secretsKeys,
  webKeys,
  effectiveKeyCount,
  useSecretsKeys,
  onToggleUseSecretsKeys,
  keyIndex,
  onSetKeyIndex,
  starterPrompts,
  onRefresh,
  onToast,
  onUnauthorized,
}) => {
  const [vaultOpen, setVaultOpen] = useState(effectiveKeyCount === 0);
  const [diagMap, setDiagMap] = useState<Record<string, KeyDiagnostic>>({});
  const [diagRunning, setDiagRunning] = useState<string | null>(null);

  const [newKeyLabel, setNewKeyLabel] = useState("");
  const [newKeyValue, setNewKeyValue] = useState("");
  const [newKeyNotes, setNewKeyNotes] = useState("");
  const [bulkKeysRaw, setBulkKeysRaw] = useState("");
  const [savingKey, setSavingKey] = useState(false);

  const [useContext, setUseContext] = useState(true);
  const [contextMap, setContextMap] = useState<Record<string, ProjectContextData>>({});
  const [loadingCtx, setLoadingCtx] = useState(false);
  const [chatsMap, setChatsMap] = useState<Record<string, ChatMessage[]>>({});
  const [inputPrompt, setInputPrompt] = useState("");
  const [sending, setSending] = useState(false);

  const runDiagnose = async (slot?: string) => {
    setDiagRunning(slot || "all");
    try {
      const res = await apiRequest<{
        diagnostics: Record<string, KeyDiagnostic>;
        working_model?: string | null;
      }>(
        "/api/gemini-keys/diagnose",
        {
          method: "POST",
          body: JSON.stringify({ slot: slot || "all", use_secrets_keys: useSecretsKeys }),
        },
        onUnauthorized
      );
      setDiagMap((prev) => ({ ...prev, ...res.diagnostics }));
      if (res.working_model) onSelectModel(res.working_model);
      const okN = Object.values(res.diagnostics).filter((d) => d.ok).length;
      const tot = Object.keys(res.diagnostics).length;
      onToast(okN > 0 ? "success" : "info", `Kết quả chẩn đoán: ${okN}/${tot} key hoạt động.`);
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi chẩn đoán key.");
    } finally {
      setDiagRunning(null);
    }
  };

  const handleAddSingleKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newKeyValue.trim()) return;
    setSavingKey(true);
    try {
      await apiRequest(
        "/api/gemini-keys",
        {
          method: "POST",
          body: JSON.stringify({
            api_key: newKeyValue.trim(),
            label: newKeyLabel.trim(),
            notes: newKeyNotes.trim(),
          }),
        },
        onUnauthorized
      );
      setNewKeyLabel("");
      setNewKeyValue("");
      setNewKeyNotes("");
      await onRefresh();
      onToast("success", "Đã lưu Gemini key mới (đã che kín).");
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi thêm key.");
    } finally {
      setSavingKey(false);
    }
  };

  const handleAddBulkKeys = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!bulkKeysRaw.trim()) return;
    setSavingKey(true);
    try {
      const res = await apiRequest<{ inserted: number }>(
        "/api/gemini-keys/bulk",
        {
          method: "POST",
          body: JSON.stringify({ raw_keys: bulkKeysRaw, label_prefix: "Key Web" }),
        },
        onUnauthorized
      );
      setBulkKeysRaw("");
      await onRefresh();
      onToast("success", `Đã thêm mới ${res.inserted} key.`);
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi thêm hàng loạt key.");
    } finally {
      setSavingKey(false);
    }
  };

  const handleToggleKeyActive = async (kid: string, active: boolean) => {
    try {
      await apiRequest(
        `/api/gemini-keys/${kid}/active`,
        { method: "PATCH", body: JSON.stringify({ is_active: active }) },
        onUnauthorized
      );
      await onRefresh();
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi đổi trạng thái key.");
    }
  };

  const handleDeleteWebKey = async (kid: string) => {
    try {
      await apiRequest(`/api/gemini-keys/${kid}`, { method: "DELETE" }, onUnauthorized);
      await onRefresh();
      onToast("info", "Đã xóa key.");
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi xóa key.");
    }
  };

  const handleLoadContext = async () => {
    if (!activeProject) return;
    setLoadingCtx(true);
    try {
      const res = await apiRequest<{ context: ProjectContextData }>(
        `/api/ai/context/${activeProject.id}`,
        { method: "POST" },
        onUnauthorized
      );
      setContextMap((prev) => ({ ...prev, [activeProject.id]: res.context }));
      onToast("success", "Đã làm mới bối cảnh GitHub.");
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi đọc bối cảnh GitHub.");
    } finally {
      setLoadingCtx(false);
    }
  };

  const sendMessage = async (textToSend: string) => {
    if (!activeProject || !textToSend.trim() || sending) return;
    const pid = activeProject.id;
    const prevHistory = chatsMap[pid] || [];
    const prompt = textToSend.trim();
    setInputPrompt("");
    setChatsMap((prev) => ({
      ...prev,
      [pid]: [...prevHistory, { role: "user", content: prompt }],
    }));
    setSending(true);
    try {
      const res = await apiRequest<{
        reply: string;
        key_used: number;
        next_key_index: number;
        model: string;
        context?: ProjectContextData | null;
      }>(
        "/api/ai/chat",
        {
          method: "POST",
          body: JSON.stringify({
            project_id: pid,
            user_message: prompt,
            history: prevHistory,
            model: selectedModel,
            key_index: keyIndex,
            use_secrets_keys: useSecretsKeys,
            use_context: useContext,
            project_context: contextMap[pid] ?? null,
          }),
        },
        onUnauthorized
      );
      onSetKeyIndex(res.next_key_index);
      if (res.context) {
        setContextMap((prev) => ({ ...prev, [pid]: res.context! }));
      }
      setChatsMap((prev) => ({
        ...prev,
        [pid]: [
          ...prevHistory,
          { role: "user", content: prompt },
          {
            role: "assistant",
            content: res.reply,
            key_used: res.key_used,
            model: res.model,
          },
        ],
      }));
    } catch (err) {
      setChatsMap((prev) => ({ ...prev, [pid]: prevHistory }));
      onToast("error", err instanceof Error ? err.message : "Giám đốc AI gặp lỗi.");
    } finally {
      setSending(false);
    }
  };

  const handleExtractKanban = async (content: string) => {
    if (!activeProject) return;
    try {
      const res = await apiRequest<{ inserted_count: number; next_key_index: number }>(
        "/api/ai/extract-kanban",
        {
          method: "POST",
          body: JSON.stringify({
            project_id: activeProject.id,
            source_text: content,
            model: selectedModel,
            key_index: keyIndex,
            use_secrets_keys: useSecretsKeys,
          }),
        },
        onUnauthorized
      );
      onSetKeyIndex(res.next_key_index);
      await onRefresh();
      onToast(
        res.inserted_count > 0 ? "success" : "info",
        res.inserted_count > 0
          ? `Đã thêm ${res.inserted_count} thẻ việc vào cột Cần làm.`
          : "Chưa tách được đầu việc rõ ràng."
      );
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi tách Kanban.");
    }
  };

  const handleAppendPlan = async (content: string) => {
    if (!activeProject) return;
    try {
      const res = await apiRequest<{ result: { commit_sha: string }; plan_md: string }>(
        "/api/ai/append-plan",
        {
          method: "POST",
          body: JSON.stringify({
            project_id: activeProject.id,
            addition_markdown: content,
          }),
        },
        onUnauthorized
      );
      setContextMap((prev) => ({
        ...prev,
        [activeProject.id]: {
          ...(prev[activeProject.id] || {}),
          plan_md: res.plan_md,
        },
      }));
      onToast("success", `Đã ghi nối PLAN.md (commit ${res.result.commit_sha}).`);
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Lỗi ghi nối PLAN.md.");
    }
  };

  const pid = activeProject?.id || "";
  const history = pid ? chatsMap[pid] || [] : [];
  const ctx = pid ? contextMap[pid] : undefined;

  return (
    <div className="space-y-4">
      {/* Gemini Key Vault & Diagnostics */}
      <div className="cmd-surface rounded-xl">
        <button
          type="button"
          onClick={() => setVaultOpen((v) => !v)}
          className="flex w-full items-center justify-between px-4 py-3 text-sm font-medium"
        >
          <span className="flex items-center gap-2">
            <Key className="h-4 w-4" style={{ color: "var(--accent)" }} />
            <span>Quản lý & Chẩn đoán Gemini Key ({effectiveKeyCount} key đang bật)</span>
          </span>
          {vaultOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
        </button>

        {vaultOpen && (
          <div className="space-y-4 border-t p-4" style={{ borderColor: "var(--border-subtle)" }}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs" style={{ color: "var(--text-secondary)" }}>
                Mọi key luôn được che kín ở phía máy chủ và không bao giờ trả bản gốc qua API.
              </p>
              {(secretsKeys.length > 0 || webKeys.length > 0) && (
                <button
                  type="button"
                  onClick={() => runDiagnose("all")}
                  disabled={diagRunning !== null}
                  className="cmd-btn cmd-btn-primary text-xs"
                >
                  <FlaskConical className="h-3.5 w-3.5" />
                  <span>{diagRunning === "all" ? "Đang kiểm tra..." : "Kiểm tra tất cả Key"}</span>
                </button>
              )}
            </div>

            {secretsKeys.length > 0 && (
              <div className="space-y-2">
                <label className="flex items-center gap-2 text-xs font-medium">
                  <input
                    type="checkbox"
                    checked={useSecretsKeys}
                    onChange={(e) => onToggleUseSecretsKeys(e.target.checked)}
                  />
                  Giữ bật nhóm Key từ Secrets ({secretsKeys.length})
                </label>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {secretsKeys.map((sk) => {
                    const diag = diagMap[sk.slot];
                    return (
                      <div key={sk.slot} className="cmd-elevated rounded-lg p-3 space-y-2">
                        <div className="flex items-center justify-between gap-2">
                          <div className="text-xs">
                            <span className="font-semibold">{sk.label}</span>{" "}
                            <code className="font-mono" style={{ color: "var(--text-secondary)" }}>
                              {sk.api_key_masked}
                            </code>
                          </div>
                          <button
                            type="button"
                            onClick={() => runDiagnose(sk.slot)}
                            disabled={diagRunning !== null}
                            className="cmd-btn text-[11px]"
                          >
                            {diagRunning === sk.slot ? "..." : "Chẩn đoán"}
                          </button>
                        </div>
                        {diag && (
                          <div className="text-[11px]" style={{ color: diag.ok ? "var(--ready)" : "var(--cooldown)" }}>
                            {diag.verdict}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Add single & bulk */}
            <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
              <form onSubmit={handleAddSingleKey} className="cmd-elevated rounded-xl p-3 space-y-2">
                <div className="text-xs font-semibold">Thêm 1 key bổ sung</div>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <input
                    value={newKeyLabel}
                    onChange={(e) => setNewKeyLabel(e.target.value)}
                    placeholder="Tên gợi nhớ"
                    className="cmd-input text-xs"
                  />
                  <input
                    required
                    type="password"
                    value={newKeyValue}
                    onChange={(e) => setNewKeyValue(e.target.value)}
                    placeholder="AQ.... hoặc AIza..."
                    className="cmd-input font-mono text-xs"
                  />
                </div>
                <input
                  value={newKeyNotes}
                  onChange={(e) => setNewKeyNotes(e.target.value)}
                  placeholder="Ghi chú (tùy chọn)"
                  className="cmd-input text-xs"
                />
                <button type="submit" disabled={savingKey} className="cmd-btn cmd-btn-primary w-full text-xs">
                  Lưu key bổ sung
                </button>
              </form>

              <form onSubmit={handleAddBulkKeys} className="cmd-elevated rounded-xl p-3 space-y-2">
                <div className="text-xs font-semibold">Thêm hàng loạt (mỗi dòng 1 key)</div>
                <textarea
                  rows={3}
                  value={bulkKeysRaw}
                  onChange={(e) => setBulkKeysRaw(e.target.value)}
                  placeholder={"AQ.key_1\nAQ.key_2"}
                  className="cmd-input font-mono text-xs"
                />
                <button type="submit" disabled={savingKey} className="cmd-btn w-full text-xs">
                  Thêm hàng loạt (tự lọc trùng)
                </button>
              </form>
            </div>

            {webKeys.length > 0 && (
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {webKeys.map((wk) => {
                  const active = wk.is_active !== false;
                  const diag = diagMap[wk.id];
                  return (
                    <div key={wk.id} className="cmd-elevated rounded-lg p-3 space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <div className="text-xs">
                          <span className="font-semibold">{wk.label || "Key Web"}</span>{" "}
                          <code className="font-mono" style={{ color: "var(--text-secondary)" }}>
                            {wk.api_key_masked}
                          </code>
                        </div>
                        <StatusPill tone={active ? "ready" : "warn"}>
                          {active ? "Đang bật" : "Đang tắt"}
                        </StatusPill>
                      </div>
                      <div className="flex gap-1.5">
                        <button
                          type="button"
                          onClick={() => runDiagnose(wk.id)}
                          disabled={diagRunning !== null}
                          className="cmd-btn flex-1 text-[11px]"
                        >
                          Chẩn đoán
                        </button>
                        <button
                          type="button"
                          onClick={() => handleToggleKeyActive(wk.id, !active)}
                          className="cmd-btn flex-1 text-[11px]"
                        >
                          {active ? "Tạm tắt" : "Bật lại"}
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDeleteWebKey(wk.id)}
                          className="cmd-btn cmd-btn-danger text-[11px]"
                          aria-label="Xóa key"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </div>
                      {diag && (
                        <div className="text-[11px]" style={{ color: diag.ok ? "var(--ready)" : "var(--cooldown)" }}>
                          {diag.verdict}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Chat workspace */}
      {!activeProject ? (
        <div className="cmd-surface rounded-xl p-6 text-sm" style={{ color: "var(--text-secondary)" }}>
          Hãy chọn một dự án ở tab <strong>Dự án</strong> hoặc Sidebar trước khi trao đổi với Giám đốc AI.
        </div>
      ) : effectiveKeyCount === 0 ? (
        <div className="cmd-surface rounded-xl p-6 text-sm" style={{ color: "var(--warn)" }}>
          Chưa có Gemini API Key đang bật. Hãy mở khung Quản lý Key ở trên để thêm key.
        </div>
      ) : (
        <div className="cmd-surface rounded-xl p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b pb-3" style={{ borderColor: "var(--border-subtle)" }}>
            <label className="flex items-center gap-2 text-xs">
              <input
                type="checkbox"
                checked={useContext}
                onChange={(e) => setUseContext(e.target.checked)}
              />
              <span>Tự đọc bối cảnh GitHub (PLAN.md + cây thư mục ≤ 150 tệp)</span>
            </label>
            <div className="flex gap-2">
              {useContext && (
                <button
                  type="button"
                  onClick={handleLoadContext}
                  disabled={loadingCtx}
                  className="cmd-btn text-xs"
                >
                  <RefreshCw className={`h-3 w-3 ${loadingCtx ? "animate-spin" : ""}`} />
                  <span>Nạp lại bối cảnh</span>
                </button>
              )}
              <button
                type="button"
                onClick={() => setChatsMap((prev) => ({ ...prev, [pid]: [] }))}
                className="cmd-btn text-xs"
              >
                Xóa hội thoại
              </button>
            </div>
          </div>

          <div className="text-[11px] font-mono" style={{ color: "var(--text-muted)" }}>
            Key #{(keyIndex % effectiveKeyCount) + 1}/{effectiveKeyCount} · Model: {selectedModel}
            {ctx
              ? ` · ${ctx.plan_md ? "có PLAN.md" : "chưa có PLAN.md"} · ${ctx.tree?.length || 0} tệp`
              : ""}
          </div>

          {history.length === 0 && (
            <div className="space-y-2">
              <div className="flex items-center gap-1.5 text-xs font-medium" style={{ color: "var(--text-secondary)" }}>
                <Sparkles className="h-3.5 w-3.5" style={{ color: "var(--accent)" }} />
                <span>Gợi ý câu hỏi nhanh</span>
              </div>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                {starterPrompts.map((sp) => (
                  <button
                    key={sp.label}
                    type="button"
                    onClick={() => sendMessage(sp.prompt)}
                    className="cmd-btn justify-start text-left text-xs"
                  >
                    {sp.label}
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Messages */}
          <div className="max-h-[520px] space-y-3 overflow-y-auto pr-1">
            {history.map((msg, idx) => (
              <div
                key={idx}
                className={`rounded-xl p-3.5 text-sm ${
                  msg.role === "user" ? "cmd-elevated ml-8" : "cmd-surface mr-4"
                }`}
              >
                <div className="mb-1 flex items-center justify-between text-[11px]" style={{ color: "var(--text-muted)" }}>
                  <span className="flex items-center gap-1.5 font-semibold">
                    {msg.role === "assistant" && <Bot className="h-3.5 w-3.5" style={{ color: "var(--accent)" }} />}
                    {msg.role === "user" ? "Bạn" : "Giám đốc AI"}
                  </span>
                  {msg.role === "assistant" && (
                    <span className="font-mono">
                      {msg.key_used ? `Key #${msg.key_used}` : ""} {msg.model ? `· ${msg.model}` : ""}
                    </span>
                  )}
                </div>
                <div className="whitespace-pre-wrap leading-relaxed">{msg.content}</div>
                {msg.role === "assistant" && (
                  <div className="mt-3 flex flex-wrap gap-2 border-t pt-2.5" style={{ borderColor: "var(--border-subtle)" }}>
                    <button
                      type="button"
                      onClick={() => handleExtractKanban(msg.content)}
                      className="cmd-btn text-xs"
                    >
                      <ListPlus className="h-3.5 w-3.5" />
                      <span>Tách thành thẻ Kanban</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => handleAppendPlan(msg.content)}
                      className="cmd-btn text-xs"
                    >
                      <FilePlus2 className="h-3.5 w-3.5" />
                      <span>Ghi nối vào PLAN.md</span>
                    </button>
                  </div>
                )}
              </div>
            ))}
            {sending && (
              <div className="cmd-elevated rounded-xl p-3 text-xs" style={{ color: "var(--text-secondary)" }}>
                Giám đốc AI đang phân tích...
              </div>
            )}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              sendMessage(inputPrompt);
            }}
            className="flex gap-2"
          >
            <input
              value={inputPrompt}
              onChange={(e) => setInputPrompt(e.target.value)}
              placeholder="Hỏi Giám đốc AI về kế hoạch, kiến trúc, sửa lỗi hoặc tối ưu..."
              className="cmd-input flex-1"
            />
            <button
              type="submit"
              disabled={sending || !inputPrompt.trim()}
              className="cmd-btn cmd-btn-primary"
            >
              <Send className="h-4 w-4" />
              <span>Gửi</span>
            </button>
          </form>
        </div>
      )}
    </div>
  );
};
