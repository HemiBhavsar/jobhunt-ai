import { CheckCircle2, ExternalLink, RefreshCw, Send } from 'lucide-react';
import { useEffect, useState } from 'react';
import { api } from '../api';
import type { JobRow } from '../types';

interface Props {
  onStateChanged: () => void;
}

export function AppliedPage({ onStateChanged }: Props) {
  const [jobs, setJobs] = useState<JobRow[]>([]);
  const [audit, setAudit] = useState<Array<{ id: number; job_id: string; action: string; notes: string; created_at: string }>>([]);

  const load = async () => {
    const [jRes, aRes] = await Promise.all([api.listJobs(), api.auditLog()]);
    const filtered = jRes.jobs.filter((j) =>
      ['applied', 'needs_manual_action', 'approved', 'failed', 'skipped'].includes(j.status)
    );
    setJobs(filtered);
    setAudit(aRes.audit);
  };

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const handleConfirm = async (jobId: string) => {
    await api.confirmApplied(jobId);
    await load();
    onStateChanged();
  };

  const handleRetry = async (jobId: string) => {
    await api.retryApply(jobId);
    await load();
    onStateChanged();
  };

  return (
    <div className="space-y-6">
      <div className="card overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
            <Send className="h-4 w-4 text-emerald-600" />
            Stage 5 · Application Tracker & CSV Finalizer
          </h2>
          <button onClick={load} className="btn-secondary text-xs py-1">
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </button>
        </div>

        <div className="divide-y divide-slate-100">
          {jobs.length === 0 ? (
            <div className="p-8 text-center text-sm text-slate-500">
              No approved or applied jobs yet. Approve a prefilled application in Stage 4 to dispatch Agent 5.
            </div>
          ) : (
            jobs.map((j) => (
              <div key={j.job_id} className="p-4 flex flex-wrap items-center justify-between gap-4">
                <div className="space-y-0.5">
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-semibold text-slate-900">{j.profile_name}</span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                        j.status === 'applied'
                          ? 'bg-emerald-100 text-emerald-800'
                          : j.status === 'needs_manual_action'
                            ? 'bg-orange-100 text-orange-800'
                            : 'bg-slate-200 text-slate-700'
                      }`}
                    >
                      {j.status}
                    </span>
                  </div>
                  <div className="text-xs text-slate-500">
                    {j.company_name} · {j.job_type} · Mode: {j.application_mode || '—'}
                    {j.confirmation_ref && ` · Ref: ${j.confirmation_ref}`}
                  </div>
                  {j.error_or_notes && <div className="text-[11px] text-slate-600">{j.error_or_notes}</div>}
                </div>
                <div className="flex items-center gap-2">
                  {j.apply_url && (
                    <a href={j.apply_url} target="_blank" rel="noreferrer" className="btn-secondary text-xs py-1.5">
                      <ExternalLink className="h-3.5 w-3.5" /> Portal
                    </a>
                  )}
                  {j.status === 'needs_manual_action' && (
                    <button onClick={() => handleConfirm(j.job_id)} className="btn-approve text-xs py-1.5">
                      <CheckCircle2 className="h-3.5 w-3.5" /> Confirm Applied
                    </button>
                  )}
                  {j.status === 'failed' && (
                    <button onClick={() => handleRetry(j.job_id)} className="btn-primary text-xs py-1.5">
                      Retry Agent 5
                    </button>
                  )}
                </div>
              </div>
            ))
          )}
        </div>
      </div>

      <div className="card p-5 space-y-3">
        <h3 className="text-sm font-semibold text-slate-900">Approval & Submission Audit Trail</h3>
        {audit.length === 0 ? (
          <p className="text-xs text-slate-500">No audit records yet.</p>
        ) : (
          <div className="space-y-2 text-xs">
            {audit.map((a) => (
              <div key={a.id} className="flex items-center justify-between border-b border-slate-100 pb-2">
                <div>
                  <span className="font-semibold uppercase text-slate-700">{a.action}</span>{' '}
                  <code className="text-slate-500">{a.job_id}</code> — <span className="text-slate-600">{a.notes}</span>
                </div>
                <span className="text-[10px] text-slate-400 shrink-0">{new Date(a.created_at).toLocaleString()}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
