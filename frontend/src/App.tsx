import {
  Briefcase,
  ClipboardCheck,
  FileSearch,
  FileText,
  LayoutDashboard,
  Play,
  Send,
  Settings,
  Upload,
} from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { api } from './api';
import { NotificationCenter } from './components/NotificationCenter';
import { PipelineStepper } from './components/PipelineStepper';
import { ProfileSwitcher } from './components/ProfileSwitcher';
import { AppliedPage } from './pages/AppliedPage';
import { ApprovalPage } from './pages/ApprovalPage';
import { GapsPage } from './pages/GapsPage';
import { JobsPage } from './pages/JobsPage';
import { OverviewPage } from './pages/OverviewPage';
import { ProfileRagPage } from './pages/ProfileRagPage';
import { ResumesPage } from './pages/ResumesPage';
import { SettingsPage } from './pages/SettingsPage';
import type { NotificationItem, OverviewData, PageId } from './types';

export function App() {
  const [page, setPage] = useState<PageId>('overview');
  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [logs, setLogs] = useState<Array<{ id: number; stage: string; level: string; message: string; created_at: string }>>([]);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [toastBanner, setToastBanner] = useState<NotificationItem | null>(null);

  const refreshAll = useCallback(async () => {
    try {
      const [ov, lg, nf] = await Promise.all([
        api.overview(),
        api.logs(80),
        api.listNotifications(),
      ]);
      setOverview(ov);
      setLogs(lg.logs);
      setNotifications(nf.notifications);
      setUnreadCount(nf.unread_count);
    } catch {
      // Backend may still be booting
    }
  }, []);

  useEffect(() => {
    refreshAll();
    const es = new EventSource('/api/events/stream');
    es.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === 'log' && msg.data) {
          setLogs((prev) => [...prev.slice(-120), msg.data]);
        } else if (msg.type === 'notification' && msg.data) {
          const item = msg.data as NotificationItem;
          setNotifications((prev) => [item, ...prev.slice(0, 49)]);
          setUnreadCount((c) => c + 1);
          setToastBanner(item);
          setTimeout(() => setToastBanner((cur) => (cur?.id === item.id ? null : cur)), 7000);
        } else if (msg.type === 'profile_switched') {
          refreshAll();
        } else if (msg.type === 'pipeline_state' || msg.type === 'counts_updated') {
          refreshAll();
        }
      } catch {
        // ignore malformed heartbeat
      }
    };
    return () => es.close();
  }, [refreshAll]);

  const handleRunPipeline = async (stopAfterStage?: string) => {
    try {
      await api.runPipeline({ stop_after_stage: stopAfterStage });
      refreshAll();
    } catch (err) {
      alert(err instanceof Error ? err.message : 'Unable to start pipeline.');
    }
  };

  const pendingApproval = overview?.stage_progress?.stage4_awaiting_approval ?? 0;

  const navItems: Array<{ id: PageId; label: string; icon: typeof LayoutDashboard; badge?: number; badgeColor?: string }> = [
    { id: 'overview', label: 'Overview & Progress', icon: LayoutDashboard },
    { id: 'profile', label: 'Stage 0 · Resume & RAG', icon: Upload },
    { id: 'jobs', label: 'Stage 1 · Jobs (CSV)', icon: Briefcase, badge: overview?.stage_progress?.stage1_discovered },
    { id: 'gaps', label: 'Stage 2 · Gap Reports', icon: FileSearch, badge: overview?.stage_progress?.stage2_analyzed },
    { id: 'resumes', label: 'Stage 3 · Tailored Resumes', icon: FileText, badge: overview?.stage_progress?.stage3_resumes_ready },
    {
      id: 'approval',
      label: 'Stage 4 · Prefill & Approve',
      icon: ClipboardCheck,
      badge: pendingApproval,
      badgeColor: pendingApproval > 0 ? 'bg-amber-500 text-white' : undefined,
    },
    { id: 'applied', label: 'Stage 5 · Applied Jobs', icon: Send, badge: overview?.stage_progress?.stage5_applied },
    { id: 'settings', label: 'Schedule & Settings', icon: Settings },
  ];

  return (
    <div className="min-h-screen flex bg-slate-50">
      {/* Sidebar */}
      <aside className="w-64 shrink-0 bg-slate-900 text-slate-200 flex flex-col">
        <div className="px-5 py-5 border-b border-slate-800 space-y-3">
          <div>
            <div className="text-lg font-bold tracking-tight text-white">JobHunt AI</div>
            <div className="text-[11px] text-slate-400 mt-0.5">Multi-Profile · 5-Agent · Hybrid RAG</div>
          </div>
          <ProfileSwitcher
            profiles={overview?.profiles ?? []}
            activeProfileId={overview?.active_profile_id ?? ''}
            onSelect={async (pid) => {
              await api.activateProfile(pid);
              await refreshAll();
            }}
            onCreate={async (name) => {
              await api.createProfile(name);
              setPage('profile');
              await refreshAll();
            }}
            onDelete={async (pid) => {
              await api.deleteProfile(pid);
              await refreshAll();
            }}
          />
        </div>
        <nav className="flex-1 p-3 space-y-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = page === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setPage(item.id)}
                className={`w-full flex items-center justify-between rounded-lg px-3 py-2.5 text-xs font-medium transition ${
                  active ? 'bg-sky-600 text-white shadow' : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <Icon className="h-4 w-4 shrink-0" />
                  <span>{item.label}</span>
                </span>
                {item.badge !== undefined && item.badge > 0 && (
                  <span
                    className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold ${
                      item.badgeColor || (active ? 'bg-sky-800 text-white' : 'bg-slate-700 text-slate-200')
                    }`}
                  >
                    {item.badge}
                  </span>
                )}
              </button>
            );
          })}
        </nav>
        <div className="p-4 border-t border-slate-800 text-[11px] text-slate-400">
          <div>Schedule: Every 2h (08:00–18:00 UK)</div>
          <div className="mt-0.5 text-slate-500">Human approval required before apply</div>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="bg-white border-b border-slate-200 px-6 py-3 flex items-center justify-between gap-4">
          <div>
            <h1 className="text-base font-bold text-slate-900">
              {navItems.find((n) => n.id === page)?.label}
            </h1>
            <p className="text-[11px] text-slate-500">
              {overview?.profile_loaded
                ? `Active profile: ${overview.profile_name}`
                : 'No resume uploaded yet — go to Stage 0 to begin'}
            </p>
          </div>

          <div className="flex items-center gap-3">
            <button
              onClick={() => handleRunPipeline()}
              disabled={overview?.is_running || !overview?.profile_loaded}
              className="btn-primary text-xs py-2"
            >
              <Play className="h-3.5 w-3.5" />
              {overview?.is_running ? `Running ${overview.current_stage}...` : 'Run Pipeline'}
            </button>
            <NotificationCenter
              notifications={notifications}
              unreadCount={unreadCount}
              onMarkRead={async (id) => {
                const res = await api.markRead(id);
                setUnreadCount(res.unread_count);
                setNotifications((prev) => prev.map((n) => (n.id === id ? { ...n, is_read: true } : n)));
              }}
              onMarkAllRead={async () => {
                await api.markAllRead();
                setUnreadCount(0);
                setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
              }}
              onClear={async () => {
                await api.clearNotifications();
                setUnreadCount(0);
                setNotifications([]);
              }}
              onTestDesktop={async () => {
                await api.testNotification();
                refreshAll();
              }}
              onNavigate={setPage}
            />
          </div>
        </header>

        <PipelineStepper overview={overview} onNavigate={setPage} />

        <main className="flex-1 p-6 max-w-7xl w-full mx-auto" key={overview?.active_profile_id || 'default'}>
          {page === 'overview' && (
            <OverviewPage
              overview={overview}
              logs={logs}
              onRunPipeline={() => handleRunPipeline()}
              onNavigate={setPage}
            />
          )}
          {page === 'profile' && <ProfileRagPage onUpdated={refreshAll} />}
          {page === 'jobs' && <JobsPage onRunAgent1={() => handleRunPipeline('agent1')} />}
          {page === 'gaps' && <GapsPage />}
          {page === 'resumes' && <ResumesPage />}
          {page === 'approval' && <ApprovalPage onStateChanged={refreshAll} />}
          {page === 'applied' && <AppliedPage onStateChanged={refreshAll} />}
          {page === 'settings' && <SettingsPage overview={overview} onRefresh={refreshAll} />}
        </main>
      </div>

      {/* Live In-App Toast Banner */}
      {toastBanner && (
        <div className="fixed bottom-5 right-5 z-50 w-96 max-w-[90vw] rounded-xl border border-amber-300 bg-white shadow-2xl p-4">
          <div className="flex items-start justify-between gap-2">
            <div>
              <div className="text-xs font-bold text-slate-900">{toastBanner.title}</div>
              <p className="text-xs text-slate-600 mt-0.5">{toastBanner.message}</p>
            </div>
            <button onClick={() => setToastBanner(null)} className="text-slate-400 hover:text-slate-700 text-xs">
              ✕
            </button>
          </div>
          <button
            onClick={() => {
              setPage(toastBanner.link_path.includes('approval') ? 'approval' : 'overview');
              setToastBanner(null);
            }}
            className="mt-2.5 text-xs font-semibold text-sky-600 hover:underline"
          >
            Open now →
          </button>
        </div>
      )}
    </div>
  );
}
export default App;
