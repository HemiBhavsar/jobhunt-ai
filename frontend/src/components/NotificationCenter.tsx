import { Bell, CheckCheck, Trash2, Volume2 } from 'lucide-react';
import { useState } from 'react';
import type { NotificationItem, PageId } from '../types';

interface Props {
  notifications: NotificationItem[];
  unreadCount: number;
  onMarkRead: (id: number) => void;
  onMarkAllRead: () => void;
  onClear: () => void;
  onTestDesktop: () => void;
  onNavigate: (page: PageId) => void;
}

function pathToPage(path: string): PageId {
  if (path.includes('approval')) return 'approval';
  if (path.includes('applied')) return 'applied';
  if (path.includes('profile')) return 'profile';
  if (path.includes('jobs')) return 'jobs';
  if (path.includes('gap')) return 'gaps';
  if (path.includes('resume')) return 'resumes';
  return 'overview';
}

export function NotificationCenter({
  notifications,
  unreadCount,
  onMarkRead,
  onMarkAllRead,
  onClear,
  onTestDesktop,
  onNavigate,
}: Props) {
  const [open, setOpen] = useState(false);

  return (
    <div className="relative">
      <button
        onClick={() => setOpen((o) => !o)}
        className="relative inline-flex items-center justify-center rounded-lg border border-slate-200 bg-white p-2 text-slate-700 hover:bg-slate-50 transition"
        title="Notifications"
      >
        <Bell className="h-4 w-4" />
        {unreadCount > 0 && (
          <span className="absolute -top-1.5 -right-1.5 inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-amber-500 px-1 text-[10px] font-bold text-white shadow">
            {unreadCount > 99 ? '99+' : unreadCount}
          </span>
        )}
      </button>

      {open && (
        <>
          <div className="fixed inset-0 z-30" onClick={() => setOpen(false)} />
          <div className="absolute right-0 mt-2 w-96 max-w-[92vw] z-40 rounded-xl border border-slate-200 bg-white shadow-xl overflow-hidden">
            <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3 bg-slate-50">
              <div>
                <h3 className="text-sm font-semibold text-slate-900">Notifications</h3>
                <p className="text-[11px] text-slate-500">Laptop toast + In-UI approval alerts</p>
              </div>
              <div className="flex items-center gap-1">
                <button
                  onClick={onTestDesktop}
                  className="p-1.5 rounded hover:bg-slate-200 text-slate-600"
                  title="Send test Windows notification"
                >
                  <Volume2 className="h-3.5 w-3.5" />
                </button>
                <button
                  onClick={onMarkAllRead}
                  className="p-1.5 rounded hover:bg-slate-200 text-slate-600"
                  title="Mark all read"
                >
                  <CheckCheck className="h-3.5 w-3.5" />
                </button>
                <button
                  onClick={onClear}
                  className="p-1.5 rounded hover:bg-rose-100 text-slate-600 hover:text-rose-600"
                  title="Clear all"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>

            <div className="max-h-96 overflow-y-auto divide-y divide-slate-100">
              {notifications.length === 0 ? (
                <div className="px-4 py-10 text-center text-sm text-slate-500">
                  No alerts yet. Approval prompts from Agent 4 will appear here and as Windows desktop toasts.
                </div>
              ) : (
                notifications.map((n) => (
                  <button
                    key={n.id}
                    onClick={() => {
                      if (!n.is_read) onMarkRead(n.id);
                      onNavigate(pathToPage(n.link_path));
                      setOpen(false);
                    }}
                    className={`w-full px-4 py-3 text-left hover:bg-slate-50 transition ${
                      !n.is_read ? 'bg-amber-50/60' : ''
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-900">{n.title}</span>
                      <span
                        className={`h-2 w-2 rounded-full shrink-0 ${
                          n.severity === 'warning'
                            ? 'bg-amber-500'
                            : n.severity === 'success'
                              ? 'bg-emerald-500'
                              : n.severity === 'error'
                                ? 'bg-rose-500'
                                : 'bg-sky-500'
                        }`}
                      />
                    </div>
                    <p className="mt-0.5 text-xs text-slate-600 line-clamp-2">{n.message}</p>
                    <p className="mt-1 text-[10px] text-slate-400">
                      {new Date(n.created_at).toLocaleString()}
                    </p>
                  </button>
                ))
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
