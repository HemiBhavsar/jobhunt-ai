import { Activity, Clock, Database, Play, Sparkles, TrendingUp } from 'lucide-react';
import type { OverviewData, PageId } from '../types';

interface Props {
  overview: OverviewData | null;
  logs: Array<{ id: number; stage: string; level: string; message: string; created_at: string }>;
  onRunPipeline: () => void;
  onNavigate: (page: PageId) => void;
}

export function OverviewPage({ overview, logs, onRunPipeline, onNavigate }: Props) {
  const sp = overview?.stage_progress;
  const kpis = [
    { label: 'Discovered (CSV)', value: sp?.stage1_discovered ?? 0, sub: 'Agent 1 · All types', color: 'text-sky-700' },
    { label: 'Gap Analyzed', value: sp?.stage2_analyzed ?? 0, sub: 'Agent 2 · Reports', color: 'text-indigo-700' },
    { label: 'Resumes Tailored', value: sp?.stage3_resumes_ready ?? 0, sub: 'Agent 3 · ATS PDF', color: 'text-violet-700' },
    {
      label: 'Awaiting Approval',
      value: sp?.stage4_awaiting_approval ?? 0,
      sub: 'Agent 4 · Human gate',
      color: 'text-amber-600',
      cta: () => onNavigate('approval'),
    },
    { label: 'Applied Jobs', value: sp?.stage5_applied ?? 0, sub: 'Agent 5 · Finalized', color: 'text-emerald-700' },
    { label: 'Avg ATS Lift', value: `+${overview?.avg_ats_lift ?? 0}`, sub: 'Before → After score', color: 'text-teal-700' },
  ];

  const jobTypes = Object.entries(overview?.job_type_breakdown ?? {});
  const totalJobs = Math.max(sp?.stage1_discovered ?? 1, 1);

  return (
    <div className="space-y-6">
      {!overview?.profile_loaded && (
        <div className="rounded-xl border border-amber-300 bg-amber-50 p-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-semibold text-amber-900">Start by uploading your resume in Stage 0</h3>
            <p className="text-xs text-amber-800">
              JobHunt AI works with any PDF or DOCX resume — upload yours to extract skills, index RAG chunks, and unlock Agents 1–5.
            </p>
          </div>
          <button onClick={() => onNavigate('profile')} className="btn-primary">
            Go to Stage 0
          </button>
        </div>
      )}

      <div className="grid grid-cols-2 lg:grid-cols-6 gap-4">
        {kpis.map((k) => (
          <button
            key={k.label}
            onClick={k.cta}
            className={`card p-4 text-left ${k.cta ? 'hover:border-amber-400 cursor-pointer' : 'cursor-default'}`}
          >
            <div className="text-xs font-medium text-slate-500">{k.label}</div>
            <div className={`mt-1 text-2xl font-bold ${k.color}`}>{k.value}</div>
            <div className="mt-1 text-[11px] text-slate-400">{k.sub}</div>
          </button>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Job Type Breakdown */}
        <div className="card p-5">
          <div className="flex items-center justify-between mb-4">
            <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
              <TrendingUp className="h-4 w-4 text-sky-600" />
              Job Types in jobs.csv
            </h3>
            <span className="text-xs text-slate-400">All types enabled</span>
          </div>
          {jobTypes.length === 0 ? (
            <p className="text-sm text-slate-500">No jobs discovered yet. Click Run Pipeline to start Agent 1.</p>
          ) : (
            <div className="space-y-3">
              {jobTypes.map(([type, count]) => (
                <div key={type}>
                  <div className="flex justify-between text-xs mb-1">
                    <span className="font-medium text-slate-700">{type}</span>
                    <span className="text-slate-500">{count}</span>
                  </div>
                  <div className="h-2 rounded-full bg-slate-100 overflow-hidden">
                    <div
                      className="h-full rounded-full bg-sky-500"
                      style={{ width: `${Math.max(6, (count / totalJobs) * 100)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Recurring Skill Gaps (RAG gap_history) */}
        <div className="card p-5">
          <div className="flex items-center justify-between mb-4">
            <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-indigo-600" />
              Top Recurring Gaps (RAG)
            </h3>
            <span className="text-[10px] font-medium px-2 py-0.5 rounded bg-indigo-50 text-indigo-700">
              gap_history
            </span>
          </div>
          {(overview?.recurring_gaps?.length ?? 0) === 0 ? (
            <p className="text-sm text-slate-500">
              Once Agent 2 analyzes jobs, recurring missing skills across UK roles will appear here.
            </p>
          ) : (
            <div className="flex flex-wrap gap-2">
              {overview!.recurring_gaps.map((g) => (
                <span
                  key={g.skill}
                  className="inline-flex items-center gap-1.5 rounded-full border border-rose-200 bg-rose-50 px-3 py-1 text-xs font-medium text-rose-800"
                >
                  {g.skill}
                  <span className="rounded-full bg-rose-200 px-1.5 text-[10px] font-bold">{g.count}</span>
                </span>
              ))}
            </div>
          )}
        </div>

        {/* Scheduler & RAG Health */}
        <div className="card p-5 space-y-4">
          <div>
            <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
              <Clock className="h-4 w-4 text-emerald-600" />
              2-Hour Schedule
            </h3>
            <p className="mt-1 text-xs text-slate-600">{overview?.scheduler?.window_label}</p>
            <p className="mt-1 text-xs text-slate-500">
              Status:{' '}
              <span className={overview?.scheduler?.enabled ? 'text-emerald-600 font-semibold' : 'text-slate-500'}>
                {overview?.scheduler?.enabled ? 'Active' : 'Paused'}
              </span>
            </p>
            {overview?.scheduler?.next_run_time && (
              <p className="mt-0.5 text-[11px] text-slate-500">
                Next run: {new Date(overview.scheduler.next_run_time).toLocaleString()}
              </p>
            )}
          </div>

          <div className="border-t border-slate-100 pt-3">
            <h4 className="text-xs font-semibold text-slate-700 flex items-center gap-1.5">
              <Database className="h-3.5 w-3.5 text-sky-600" />
              Hybrid RAG Store ({overview?.rag_stats?.backend || 'loading'})
            </h4>
            <p className="text-[11px] text-slate-500 mt-0.5">
              Embeddings: <code className="text-slate-700">{overview?.rag_stats?.embedding_model}</code> ·{' '}
              {overview?.rag_stats?.total_chunks ?? 0} total chunks
            </p>
          </div>

          <button
            onClick={onRunPipeline}
            disabled={overview?.is_running || !overview?.profile_loaded}
            className="btn-primary w-full"
          >
            <Play className="h-4 w-4" />
            {overview?.is_running ? `Running ${overview.current_stage}...` : 'Run 4-Agent Prep Pipeline Now'}
          </button>
        </div>
      </div>

      {/* Live Console */}
      <div className="card overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3 bg-slate-50">
          <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
            <Activity className="h-4 w-4 text-sky-600" />
            Live Agent Activity Log
          </h3>
          <span className="text-xs text-slate-500">{logs.length} events</span>
        </div>
        <div className="bg-slate-950 text-slate-200 font-mono text-xs p-4 max-h-64 overflow-y-auto space-y-1">
          {logs.length === 0 ? (
            <div className="text-slate-500">Waiting for pipeline activity...</div>
          ) : (
            logs.slice(-40).map((l, idx) => (
              <div key={`${l.id}-${idx}`} className="flex gap-3">
                <span className="text-slate-500 shrink-0">
                  {new Date(l.created_at).toLocaleTimeString()}
                </span>
                <span className="text-sky-400 font-semibold shrink-0 w-16 uppercase">{l.stage}</span>
                <span className={l.level === 'ERROR' ? 'text-rose-400' : 'text-slate-200'}>{l.message}</span>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
