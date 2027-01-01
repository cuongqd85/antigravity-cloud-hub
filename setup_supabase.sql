-- ============================================================================
-- Antigravity Cloud Hub — Script khởi tạo Cơ sở dữ liệu Supabase (Idempotent)
-- Hướng dẫn: Copy toàn bộ nội dung file này, dán vào Supabase -> SQL Editor -> Run
-- ============================================================================

-- 1. Bảng accounts (Kho tài khoản Google / Antigravity)
create table if not exists public.accounts (
    id uuid primary key default gen_random_uuid(),
    label text not null,
    email text not null default '',
    color text not null default '#22c55e',
    status text not null default 'ready'
        check (status in ('ready', 'busy', 'cooldown')),
    current_project_id uuid null,
    ready_at timestamptz null,
    token_used_pct integer not null default 0
        check (token_used_pct >= 0 and token_used_pct <= 100),
    token_note text not null default '',
    updated_at timestamptz not null default now()
);

-- 2. Bảng projects (Danh sách dự án Antigravity)
create table if not exists public.projects (
    id uuid primary key default gen_random_uuid(),
    name text not null,
    github_repo text not null,
    branch text not null default 'main',
    live_url text not null default '',
    primary_account_id uuid null references public.accounts(id) on delete set null,
    work_status text not null default 'active'
        check (work_status in ('planning', 'active', 'paused', 'completed')),
    notes text not null default '',
    created_at timestamptz not null default now()
);

-- 3. Ràng buộc khóa ngoại vòng: accounts.current_project_id -> projects.id
do $$
begin
    if not exists (
        select 1
        from pg_constraint
        where conname = 'accounts_current_project_id_fkey'
          and conrelid = 'public.accounts'::regclass
    ) then
        alter table public.accounts
            add constraint accounts_current_project_id_fkey
            foreign key (current_project_id)
            references public.projects(id)
            on delete set null;
    end if;
end $$;

-- 4. Bảng tasks (Bảng việc Kanban theo từng dự án)
create table if not exists public.tasks (
    id uuid primary key default gen_random_uuid(),
    project_id uuid not null references public.projects(id) on delete cascade,
    title text not null,
    description text not null default '',
    status text not null default 'todo'
        check (status in ('todo', 'doing', 'done')),
    created_at timestamptz not null default now()
);

-- 5. Bảng gemini_keys (Kho Gemini API Key thêm trực tiếp trên giao diện web)
create table if not exists public.gemini_keys (
    id uuid primary key default gen_random_uuid(),
    label text not null default '',
    api_key text not null,
    is_active boolean not null default true,
    notes text not null default '',
    created_at timestamptz not null default now()
);

-- 6. Chỉ mục tăng tốc truy vấn và kiểm tra khóa ngoại
create index if not exists idx_projects_primary_account_id
    on public.projects(primary_account_id);

create index if not exists idx_accounts_current_project_id
    on public.accounts(current_project_id);

create index if not exists idx_accounts_status_ready_at
    on public.accounts(status, ready_at);

create index if not exists idx_tasks_project_id_status
    on public.tasks(project_id, status);

create index if not exists idx_gemini_keys_active_created
    on public.gemini_keys(is_active, created_at);

-- 7. Bật Row Level Security (RLS) cho cả 4 bảng
-- Lưu ý: Không tạo policy mở cho role anon/public để tránh lộ dữ liệu.
-- Ứng dụng Antigravity Cloud Hub kết nối từ server Streamlit bằng khóa service_role
-- (trong Streamlit Secrets) nên được phép đọc/ghi an toàn toàn bộ 4 bảng.
alter table public.projects enable row level security;
alter table public.accounts enable row level security;
alter table public.tasks enable row level security;
alter table public.gemini_keys enable row level security;
