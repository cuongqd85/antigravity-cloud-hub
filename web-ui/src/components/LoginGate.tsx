import React, { useState } from "react";
import { AlertTriangle, KeyRound, Lock, ShieldCheck } from "lucide-react";

interface LoginGateProps {
  configured: boolean;
  missingKeys: string[];
  onLogin: (password: string) => Promise<void>;
  onRefreshStatus: () => Promise<void>;
}

const SECRETS_SAMPLE = `APP_PASSWORD = "doi-mat-khau-cua-ban-tai-day"
SUPABASE_URL = "https://your-project-id.supabase.co"
SUPABASE_KEY = "your-supabase-service-role-key"
GITHUB_TOKEN = "<your-github-token>"
GEMINI_API_KEYS = """
AQ.your_gemini_api_key_1
"""`;

export const LoginGate: React.FC<LoginGateProps> = ({
  configured,
  missingKeys,
  onLogin,
  onRefreshStatus,
}) => {
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!password.trim()) return;
    setLoading(true);
    setError("");
    try {
      await onLogin(password);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Đăng nhập thất bại.");
    } finally {
      setLoading(false);
    }
  };

  if (!configured) {
    return (
      <div className="flex min-h-screen items-center justify-center p-4">
        <div className="cmd-surface w-full max-w-xl rounded-2xl p-6 space-y-4">
          <div className="flex items-center gap-2.5">
            <AlertTriangle className="h-5 w-5" style={{ color: "var(--warn)" }} />
            <h1 className="text-lg font-semibold">Boss Anti · Thiếu cấu hình Secrets</h1>
          </div>
          <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
            Backend cục bộ chưa tìm thấy đủ khóa kết nối trong <code>.streamlit/secrets.toml</code> hoặc biến môi trường.
          </p>
          {missingKeys.length > 0 && (
            <div className="cmd-elevated rounded-lg p-3 text-xs">
              <span style={{ color: "var(--text-secondary)" }}>Khóa còn thiếu: </span>
              <span className="font-mono font-semibold">{missingKeys.join(", ")}</span>
            </div>
          )}
          <pre className="cmd-elevated overflow-x-auto rounded-lg p-3 text-xs font-mono leading-relaxed">
            {SECRETS_SAMPLE}
          </pre>
          <div className="flex items-center justify-between pt-1">
            <span className="text-xs" style={{ color: "var(--text-muted)" }}>
              Điền đủ thông tin rồi kiểm tra lại trạng thái.
            </span>
            <button type="button" onClick={onRefreshStatus} className="cmd-btn cmd-btn-primary">
              Kiểm tra lại
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <div className="cmd-surface w-full max-w-md rounded-2xl p-6 space-y-5">
        <div className="space-y-1.5">
          <div className="flex items-center gap-2 text-sm font-semibold" style={{ color: "var(--accent)" }}>
            <ShieldCheck className="h-4 w-4" />
            <span>COMMAND CENTER · LOCALHUB</span>
          </div>
          <h1 className="text-xl font-bold tracking-tight">Boss Anti Cloud Hub</h1>
          <p className="text-xs leading-relaxed" style={{ color: "var(--text-secondary)" }}>
            Trung tâm điều hành đa dự án, theo dõi % token và Giám đốc AI. Nhập mật khẩu quản trị để tiếp tục.
          </p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3.5">
          <div className="space-y-1.5">
            <label htmlFor="hub-password" className="flex items-center gap-1.5 text-xs font-medium">
              <Lock className="h-3.5 w-3.5" style={{ color: "var(--text-muted)" }} />
              <span>Mật khẩu truy cập</span>
            </label>
            <input
              id="hub-password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Nhập APP_PASSWORD..."
              className="cmd-input"
              autoFocus
            />
          </div>

          {error && (
            <div
              className="rounded-lg px-3 py-2 text-xs font-medium"
              style={{
                backgroundColor: "var(--cooldown-soft)",
                color: "var(--cooldown)",
                border: "1px solid rgba(239, 68, 68, 0.3)",
              }}
            >
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading || !password.trim()}
            className="cmd-btn cmd-btn-primary w-full py-2.5"
          >
            <KeyRound className="h-4 w-4" />
            <span>{loading ? "Đang xác thực..." : "Đăng nhập Command Center"}</span>
          </button>
        </form>
      </div>
    </div>
  );
};
