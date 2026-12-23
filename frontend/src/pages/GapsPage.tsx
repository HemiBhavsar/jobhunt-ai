import { Download, FileSearch } from 'lucide-react';
import { useEffect, useState } from 'react';
import { api } from '../api';
import type { JobRow } from '../types';

export function GapsPage() {
  const [reports, setReports] = useState<JobRow[]>([]);
  const [selectedId, setSelectedId] = useState('');
  const [markdown, setMarkdown] = useState('');

  useEffect(() => {
    api.listGapReports().then((res) => {
      setReports(res.reports);
      if (res.reports.length > 0 && !selectedId) {
        setSelectedId(res.reports[0].job_id);
      }
    }).catch(() => {});
  }, []);

  useEffect(() => {
    if (!selectedId) return;
    api.getGapReport(selectedId).then((res) => setMarkdown(res.markdown)).catch(() => {});
  }, [selectedId]);

  const activeJob = reports.find((r) => r.job_id === selectedId);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
      <div className="card overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-200 bg-slate-50">
          <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
            <FileSearch className="h-4 w-4 text-indigo-600" />
            Stage 2 · Gap Reports ({reports.length})
          </h3>
        </div>
        <div className="divide-y divide-slate-100 max-h-[600px] overflow-y-auto">
          {reports.length === 0 ? (
            <div className="p-6 text-sm text-slate-500">
              No gap reports generated yet. Run the pipeline to let Agent 2 analyze discovered jobs.
            </div>
          ) : (
            reports.map((r) => (
              <button
                key={r.job_id}
                onClick={() => setSelectedId(r.job_id)}
                className={`w-full px-4 py-3 text-left hover:bg-slate-50 transition ${
                  r.job_id === selectedId ? 'bg-indigo-50 border-l-4 border-indigo-600' : ''
                }`}
              >
                <div className="text-xs font-semibold text-slate-900">{r.profile_name}</div>
                <div className="text-[11px] text-slate-500">{r.company_name}</div>
                <div className="mt-1 flex items-center gap-2 text-[10px]">
                  <span className="rounded bg-slate-200 px-1.5 py-0.5 font-semibold">
                    ATS Before: {r.ats_score_before}
                  </span>
                  <span className="text-slate-400">{r.job_type}</span>
                </div>
              </button>
            ))
          )}
        </div>
      </div>

      <div className="lg:col-span-2 card p-6 space-y-4">
        {!activeJob ? (
          <div className="text-sm text-slate-500">Select a job on the left to inspect Agent 2&apos;s gap analysis report.</div>
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
              <div>
                <h2 className="text-base font-semibold text-slate-900">{activeJob.profile_name}</h2>
                <p className="text-xs text-slate-500">
                  {activeJob.company_name} · Baseline ATS: {activeJob.ats_score_before}/100
                </p>
              </div>
              <a href={`/api/gap-reports/${activeJob.job_id}/download`} className="btn-secondary text-xs">
                <Download className="h-3.5 w-3.5" /> Download .docx
              </a>
            </div>
            {activeJob.missing_skills && (
              <div>
                <div className="text-[11px] font-semibold uppercase text-rose-700 mb-1.5">Missing / Weak Skills</div>
                <div className="flex flex-wrap gap-1.5">
                  {activeJob.missing_skills.split('|').map((s) => s.trim()).filter(Boolean).map((s) => (
                    <span key={s} className="rounded-full bg-rose-50 border border-rose-200 px-2.5 py-0.5 text-xs text-rose-800">
                      {s}
                    </span>
                  ))}
                </div>
              </div>
            )}
            <pre className="whitespace-pre-wrap font-sans text-xs leading-relaxed text-slate-800 bg-slate-50 border border-slate-200 rounded-lg p-4 max-h-[500px] overflow-y-auto">
              {markdown}
            </pre>
          </>
        )}
      </div>
    </div>
  );
}
