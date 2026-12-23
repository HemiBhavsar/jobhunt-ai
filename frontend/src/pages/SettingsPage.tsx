import { Bell, CheckCircle2, Clock, ShieldCheck, XCircle } from 'lucide-react';
import { useEffect, useState } from 'react';
import { api } from '../api';
import type { OverviewData } from '../types';

interface Props {
  overview: OverviewData | null;
  onRefresh: () => void;
}

export function SettingsPage({ overview, onRefresh }: Props) {
  const [health, setHealth] = useState<Record<string, unknown>>({});
  const [toastMsg, setToastMsg] = useState('');

  useEffect(() => {
    api.health().then(setHealth).catch(() => {});
  }, []);

  const badge = (ok: unknown) =>
    ok ? (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 text-emerald-800 px-2.5 py-0.5 text-xs font-semibold">
        <CheckCircle2 className="h-3.5 w-3.5" /> Enabled
      </span>
    ) : (
      <span className="inline-flex items-center gap-1 rounded-full bg-slate-200 text-slate-600 px-2.5 py-0.5 text-xs font-semibold">
        <XCircle className="h-3.5 w-3.5" /> Not Set
      </span>
    );

  const toggleSched = async () => {
    await api.toggleScheduler(!(overview?.scheduler?.enabled ?? true));
    onRefresh();
  };

  return (
    <div className="space-y-6">
      <div className="card p-6 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-base font-semibold text-slate-900 flex items-center gap-2">
            <Clock className="h-4 w-4 text-sky-600" />
            Automated 2-Hour Schedule (08:00 – 18:00 UK Time)
          </h2>
          <p className="text-xs text-slate-500 mt-1">
            Timezone: <strong>{overview?.scheduler?.timezone}</strong> · Hours:{' '}
            <strong>{(overview?.scheduler?.hours ?? []).map((h) => `${String(h).padStart(2, '0')}:00`).join(', ')}</strong>
          </p>
        </div>
        <button
          onClick={toggleSched}
          className={overview?.scheduler?.enabled ? 'btn-primary' : 'btn-secondary'}
        >
          {overview?.scheduler?.enabled ? 'Scheduler Active (Pause)' : 'Scheduler Paused (Resume)'}
        </button>
      </div>

      <div className="card p-6 space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
            <Bell className="h-4 w-4 text-amber-600" />
            Laptop & In-UI Notifications
          </h3>
          <button
            onClick={async () => {
              await api.testNotification();
              setToastMsg('Sent test Windows desktop toast + in-UI notification!');
              onRefresh();
            }}
            className="btn-secondary text-xs"
          >
            Send Test Windows Notification
          </button>
        </div>
        {toastMsg && <p className="text-xs text-emerald-700">{toastMsg}</p>}
        <p className="text-xs text-slate-500">
          Windows desktop toasts and the in-UI Notification Bell work locally with zero setup. Email and Telegram are optional backups in <code>.env</code>.
        </p>
      </div>

      <div className="card p-6 space-y-3">
        <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-indigo-600" />
          Environment & API Integration Readiness
        </h3>
        <div className="divide-y divide-slate-100 text-xs">
          {[
            ['Google Gemini API Key (LLM + Embeddings)', health.gemini_configured],
            ['PII Masking Before LLM Calls', health.pii_masking_enabled],
            ['Adzuna UK Job API', health.adzuna_configured],
            ['Reed.co.uk Job API', health.reed_configured],
            ['Windows Desktop Toast Notifications', health.desktop_notifications],
            ['Optional SMTP Email (Apply / Alerts)', health.smtp_configured],
            ['Optional Telegram Alerts', health.telegram_configured],
          ].map(([label, ok]) => (
            <div key={String(label)} className="py-2.5 flex items-center justify-between">
              <span className="text-slate-700 font-medium">{String(label)}</span>
              {badge(ok)}
            </div>
          ))}
        </div>
        <p className="text-[11px] text-slate-500 pt-2">
          Gemini models configured: <code>{String(health.gemini_flash_model || '')}</code> ·{' '}
          <code>{String(health.gemini_pro_model || '')}</code> ·{' '}
          <code>{String(health.gemini_embedding_model || '')}</code>. Edit secrets inside <code>.env</code> and restart the backend.
        </p>
      </div>
    </div>
  );
}
