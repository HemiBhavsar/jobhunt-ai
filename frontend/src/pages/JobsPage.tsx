import { Download, ExternalLink, RefreshCw, Search } from 'lucide-react';
import { useEffect, useState } from 'react';
import { api } from '../api';
import type { JobRow } from '../types';

const STATUS_COLORS: Record<string, string> = {
  discovered: 'bg-sky-100 text-sky-800',
  analyzed: 'bg-indigo-100 text-indigo-800',
  resume_ready: 'bg-violet-100 text-violet-800',
  awaiting_approval: 'bg-amber-100 text-amber-800',
  approved: 'bg-blue-100 text-blue-800',
  applied: 'bg-emerald-100 text-emerald-800',
  needs_manual_action: 'bg-orange-100 text-orange-800',
  skipped: 'bg-slate-200 text-slate-600',
  failed: 'bg-rose-100 text-rose-800',
};

export function JobsPage({ onRunAgent1 }: { onRunAgent1: () => void }) {
  const [jobs, setJobs] = useState<JobRow[]>([]);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [typeFilter, setTypeFilter] = useState('');
  const [selected, setSelected] = useState<JobRow | null>(null);

  const load = async () => {
    const res = await api.listJobs({
      search: search || undefined,
      status: statusFilter || undefined,
      job_type: typeFilter || undefined,
    });
    setJobs(res.jobs);
  };

  useEffect(() => {
    load().catch(() => {});
  }, [statusFilter, typeFilter]);

  return (
    <div className="space-y-4">
      <div className="card p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2 flex-1">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="h-3.5 w-3.5 text-slate-400 absolute left-3 top-2.5" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && load()}
              placeholder="Search role, company, location..."
              className="w-full rounded-lg border border-slate-300 pl-8 pr-3 py-1.5 text-xs"
            />
          </div>
          <select
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
          >
            <option value="">All Job Types</option>
            <option value="Permanent">Permanent</option>
            <option value="Full-Time">Full-Time</option>
            <option value="Part-Time">Part-Time</option>
            <option value="Contract">Contract</option>
            <option value="Fixed-Term">Fixed-Term</option>
            <option value="Temporary">Temporary</option>
            <option value="Internship/Graduate">Internship/Graduate</option>
          </select>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
          >
            <option value="">All Statuses</option>
            {Object.keys(STATUS_COLORS).map((st) => (
              <option key={st} value={st}>
                {st}
              </option>
            ))}
          </select>
          <button onClick={load} className="btn-secondary text-xs py-1.5">
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </button>
        </div>
        <div className="flex gap-2">
          <a href="/api/jobs/export-csv" className="btn-secondary text-xs py-1.5">
            <Download className="h-3.5 w-3.5" /> Download jobs.csv
          </a>
          <button onClick={onRunAgent1} className="btn-primary text-xs py-1.5">
            Run Agent 1
          </button>
        </div>
      </div>

      <div className="card overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-50 border-b border-slate-200 text-slate-500 uppercase text-[10px]">
            <tr>
              <th className="px-4 py-3">Role & Company</th>
              <th className="px-3 py-3">Job Type</th>
              <th className="px-3 py-3">Location</th>
              <th className="px-3 py-3">Salary</th>
              <th className="px-3 py-3">Match</th>
              <th className="px-3 py-3">ATS</th>
              <th className="px-3 py-3">Portal</th>
              <th className="px-3 py-3">Status</th>
              <th className="px-3 py-3">Applied</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {jobs.length === 0 ? (
              <tr>
                <td colSpan={9} className="px-4 py-10 text-center text-slate-500">
                  No jobs in jobs.csv yet. Run the pipeline to discover UK opportunities across all job types.
                </td>
              </tr>
            ) : (
              jobs.map((j) => (
                <tr
                  key={j.job_id}
                  onClick={() => setSelected(j)}
                  className="hover:bg-slate-50 cursor-pointer transition"
                >
                  <td className="px-4 py-3">
                    <div className="font-semibold text-slate-900">{j.profile_name}</div>
                    <div className="text-[11px] text-slate-500">{j.company_name}</div>
                  </td>
                  <td className="px-3 py-3">
                    <span className="inline-block rounded bg-slate-100 px-2 py-0.5 font-medium text-slate-700">
                      {j.job_type}
                    </span>
                    {j.contract_duration && (
                      <div className="text-[10px] text-slate-400 mt-0.5">{j.contract_duration}</div>
                    )}
                  </td>
                  <td className="px-3 py-3">
                    <div className="text-slate-700">{j.location}</div>
                    <div className="text-[10px] text-slate-400">{j.work_mode}</div>
                  </td>
                  <td className="px-3 py-3 text-slate-700 whitespace-nowrap">
                    {j.salary_min || j.salary_max ? `${j.currency} ${j.salary_min}–${j.salary_max}` : '—'}
                  </td>
                  <td className="px-3 py-3 font-semibold text-sky-700">{j.match_score}%</td>
                  <td className="px-3 py-3 text-slate-700 whitespace-nowrap">
                    {j.ats_score_before ? `${j.ats_score_before}` : '—'}
                    {j.ats_score_after ? ` → ${j.ats_score_after}` : ''}
                  </td>
                  <td className="px-3 py-3 text-slate-600">{j.apply_portal}</td>
                  <td className="px-3 py-3">
                    <span className={`rounded-full px-2.5 py-0.5 text-[10px] font-semibold ${STATUS_COLORS[j.status] || 'bg-slate-100'}`}>
                      {j.status}
                    </span>
                  </td>
                  <td className="px-3 py-3 font-bold">
                    {j.applied_flag === 'YES' ? (
                      <span className="text-emerald-600">YES</span>
                    ) : (
                      <span className="text-slate-400">NO</span>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {selected && (
        <div className="card p-5 space-y-3">
          <div className="flex items-start justify-between gap-4">
            <div>
              <h3 className="text-base font-semibold text-slate-900">
                {selected.profile_name} — {selected.company_name}
              </h3>
              <p className="text-xs text-slate-500 mt-0.5">{selected.company_details}</p>
            </div>
            <div className="flex gap-2">
              {selected.apply_url && (
                <a href={selected.apply_url} target="_blank" rel="noreferrer" className="btn-secondary text-xs">
                  <ExternalLink className="h-3.5 w-3.5" /> Portal
                </a>
              )}
              <button onClick={() => setSelected(null)} className="btn-secondary text-xs">
                Close
              </button>
            </div>
          </div>
          <div className="flex flex-wrap gap-2 text-xs">
            <span className="rounded bg-sky-50 text-sky-800 px-2 py-0.5">Type: {selected.job_type}</span>
            <span className="rounded bg-slate-100 text-slate-700 px-2 py-0.5">Schedule: {selected.employment_schedule}</span>
            <span className="rounded bg-slate-100 text-slate-700 px-2 py-0.5">Portal Category: {selected.portal_category}</span>
          </div>
          {selected.matched_skills && (
            <p className="text-xs text-emerald-700">
              <strong>Matched Skills:</strong> {selected.matched_skills}
            </p>
          )}
          <pre className="whitespace-pre-wrap text-xs text-slate-700 bg-slate-50 border border-slate-200 rounded-lg p-4 max-h-64 overflow-y-auto font-sans">
            {selected.job_description}
          </pre>
        </div>
      )}
    </div>
  );
}
