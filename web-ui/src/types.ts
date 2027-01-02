export type WorkStatus = "active" | "planning" | "paused" | "completed";
export type TaskStatus = "todo" | "doing" | "done";
export type AccountStatus = "ready" | "busy" | "cooldown";
export type ThemePreference = "system" | "light" | "dark";

export interface Project {
  id: string;
  name: string;
  github_repo: string;
  branch?: string | null;
  live_url?: string | null;
  primary_account_id?: string | null;
  notes?: string | null;
  work_status?: WorkStatus | string | null;
}

export interface Account {
  id: string;
  label: string;
  email?: string | null;
  color?: string | null;
  status?: AccountStatus | string | null;
  current_project_id?: string | null;
  token_used_pct?: number | null;
  token_note?: string | null;
  ready_at?: string | null;
  cooldown_remaining?: string;
  ready_vn?: string;
}

export interface KanbanTask {
  id: string;
  project_id: string;
  title: string;
  description?: string | null;
  status: TaskStatus;
}

export interface MaskedSecretsKey {
  slot: string;
  label: string;
  api_key_masked: string;
  source: "secrets";
}

export interface MaskedWebKey {
  id: string;
  label?: string | null;
  notes?: string | null;
  is_active?: boolean;
  api_key_masked: string;
}

export interface HubSnapshot {
  projects: Project[];
  accounts: Account[];
  tasks: KanbanTask[];
  unlocked_count: number;
  secrets_keys: MaskedSecretsKey[];
  web_keys: MaskedWebKey[];
  effective_key_count: number;
  default_models: string[];
  work_status_meta: Record<string, { label: string; tone: string }>;
  starter_prompts: Array<{ label: string; prompt: string }>;
  prompts: {
    handoff: string;
    after_plan_update: string;
  };
  server_time_vn: string;
}

export interface AuthStatus {
  configured: boolean;
  missing_keys: string[];
  authenticated: boolean;
}

export interface ConnectionCheckItem {
  name: string;
  ok: boolean;
  message: string;
}

export interface CommitInfo {
  sha: string;
  message: string;
  author: string;
  date_vn: string;
  url: string;
}

export interface ScannedRepo {
  full_name: string;
  name: string;
  private: boolean;
  default_branch: string;
  html_url?: string;
  description?: string | null;
}

export interface KeyDiagnostic {
  ok: boolean;
  verdict?: string;
  format?: string;
  key_masked?: string;
  working_model?: string | null;
  discovered_models?: string[];
  modes?: Array<{ mode: string; ok: boolean; detail: string }>;
  probes?: Array<{ model: string; mode: string; ok: boolean; detail: string }>;
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  key_used?: number;
  model?: string;
}

export interface ProjectContextData {
  plan_md?: string | null;
  tree?: string[];
  loaded_at_vn?: string;
}

export interface ToastItem {
  id: string;
  tone: "success" | "error" | "info";
  text: string;
}
