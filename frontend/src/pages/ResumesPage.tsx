import {
  AlertTriangle,
  CheckCircle2,
  Download,
  ExternalLink,
  Eye,
  FileText,
  GitCompare,
  RefreshCw,
} from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { api } from '../api';
import type { JobRow } from '../types';

type ViewTab = 'full' | 'pdf' | 'diff';

export function ResumesPage() {
  const [resumes, setResumes] = useState<JobRow[]>([]);
  const [selectedId, setSelectedId] = useState('');
  const [tab, setTab] = useState<ViewTab>('full');
  const [detail, setDetail] = useState<Awaited<ReturnType<typeof api.getResumeDetail>> | null>(null);
  const [loadingList, setLoadingList] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  const loadList = useCallback(async () => {
    setLoadingList(true);
    setErrorMsg('');
    try {
      const res = await api.listResumes();
      setResumes(res.resumes || []);
      if ((res.resumes || []).length > 0) {
        setSelectedId((prev) =>
          res.resumes.some((r) => r.job_id === prev) ? prev : res.resumes[0].job_id
        );
      } else {
        setSelectedId('');
        setDetail(null);
      }
    } catch (err) {
      setErrorMsg(
        `Failed to load tailored resumes: ${err instanceof Error ? err.message : 'backend unreachable'}. Make sure the FastAPI backend is running on port 8000.`
      );
    } finally {
      setLoadingList(false);
    }
  }, []);

  const loadDetail = useCallback(async (jobId: string) => {
    if (!jobId) return;
    setLoadingDetail(true);
    setErrorMsg('');
    try {
      const res = await api.getResumeDetail(jobId);
      setDetail(res);
    } catch (err) {
      setDetail(null);
      setErrorMsg(
        `Could not load resume details: ${err instanceof Error ? err.message : 'unknown error'}. Try restarting the backend server.`
      );
    } finally {
      setLoadingDetail(false);
    }
  }, []);

  useEffect(() => {
    loadList();
  }, [loadList]);

  useEffect(() => {
    if (selectedId) loadDetail(selectedId);
  }, [selectedId, loadDetail]);

  const t = detail?.tailored;
  const cand = detail?.candidate;
  const contactParts = cand
    ? [cand.location, cand.phone, cand.email, cand.linkedin_url, cand.github_url, cand.portfolio_url].filter(Boolean)
    : [];

  const integrityWarnings = t?.integrity_warnings ?? [];
  const changesMade = t?.changes_made ?? [];
  const honestGaps = t?.honest_gaps_not_added ?? [];
  const citations = t?.citations ?? [];
  const experience = t?.experience ?? [];
  const education = t?.education ?? [];
  const certifications = t?.certifications ?? [];
  const skillsGrouped = t?.core_skills_grouped ?? {};
  const pdfVersion = encodeURIComponent(detail?.job?.job_id || '');
  const previewUrl = detail ? `/api/resumes/${detail.job.job_id}/preview-pdf?v=${pdfVersion}` : '';

  return (
    <div className="space-y-4">
      {errorMsg && (
        <div className="rounded-xl border border-rose-300 bg-rose-50 px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-xs text-rose-900">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 text-rose-600 shrink-0" />
            <span>{errorMsg}</span>
          </div>
          <button onClick={loadList} className="btn-secondary text-xs py-1">
            <RefreshCw className="h-3.5 w-3.5" /> Retry
          </button>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="card overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-200 bg-slate-50 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
              <FileText className="h-4 w-4 text-violet-600" />
              Stage 3 · Tailored Resumes ({resumes.length})
            </h3>
            <button onClick={loadList} className="p-1 rounded hover:bg-slate-200 text-slate-500" title="Refresh">
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
          </div>
          <div className="divide-y divide-slate-100 max-h-[680px] overflow-y-auto">
            {loadingList ? (
              <div className="p-6 text-xs text-slate-500">Loading tailored resumes...</div>
            ) : resumes.length === 0 ? (
              <div className="p-6 text-sm text-slate-500">
                No tailored resumes yet. Agent 3 generates a clean PDF per job after Agent 2.
              </div>
            ) : (
              resumes.map((r) => (
                <button
                  key={r.job_id}
                  onClick={() => setSelectedId(r.job_id)}
                  className={`w-full px-4 py-3 text-left hover:bg-slate-50 transition ${
                    r.job_id === selectedId ? 'bg-violet-50 border-l-4 border-violet-600' : ''
                  }`}
                >
                  <div className="text-xs font-semibold text-slate-900">{r.profile_name}</div>
                  <div className="text-[11px] text-slate-500">{r.company_name}</div>
                  <div className="mt-1 flex items-center gap-2 text-[10px]">
                    <span className="rounded bg-emerald-100 text-emerald-800 px-1.5 py-0.5 font-semibold">
                      ATS {r.ats_score_before} → {r.ats_score_after}
                    </span>
                    {r.integrity_check_passed === 'YES' ? (
                      <span className="text-emerald-600 font-semibold">Verified</span>
                    ) : (
                      <span className="text-amber-600 font-semibold">Review</span>
                    )}
                  </div>
                </button>
              ))
            )}
          </div>
        </div>

        <div className="lg:col-span-2 card p-6 space-y-4">
          {loadingDetail ? (
            <div className="py-12 text-center text-sm text-slate-500">Loading tailored resume...</div>
          ) : !detail ? (
            <div className="py-12 text-center text-sm text-slate-500">
              Select a job on the left to read, preview, and compare its tailored resume.
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-200 pb-3">
                <div>
                  <h2 className="text-base font-semibold text-slate-900">{detail.job.profile_name}</h2>
                  <div className="text-[11px] text-slate-500 mt-0.5 font-mono break-all">
                    {detail.formatted_filename || `${detail.job.company_name}.pdf`}
                  </div>
                  {t && (
                    <div className="flex flex-wrap items-center gap-2 mt-1.5">
                      <span className="text-xs font-semibold text-emerald-700 bg-emerald-50 border border-emerald-200 px-2 py-0.5 rounded-full">
                        ATS Lift: {t.ats_score_before} → {t.ats_score_after} (+{Math.max(0, t.ats_score_after - t.ats_score_before)})
                      </span>
                      {t.integrity_check_passed ? (
                        <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700">
                          <CheckCircle2 className="h-3.5 w-3.5" /> Grounded Claim Check Passed
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-xs font-medium text-amber-700">
                          <AlertTriangle className="h-3.5 w-3.5" /> Review Warnings
                        </span>
                      )}
                    </div>
                  )}
                </div>
                <div className="flex flex-wrap gap-2">
                  <a href={previewUrl} target="_blank" rel="noreferrer" className="btn-secondary text-xs">
                    <ExternalLink className="h-3.5 w-3.5" /> Open PDF
                  </a>
                  <a href={`/api/resumes/${detail.job.job_id}/download/pdf`} className="btn-primary text-xs">
                    <Download className="h-3.5 w-3.5" /> PDF
                  </a>
                  <a href={`/api/resumes/${detail.job.job_id}/download/docx`} className="btn-secondary text-xs">
                    <Download className="h-3.5 w-3.5" /> DOCX
                  </a>
                </div>
              </div>

              {integrityWarnings.length > 0 && (
                <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900 space-y-1">
                  {integrityWarnings.map((w) => (
                    <div key={w}>• {w}</div>
                  ))}
                </div>
              )}

              {/* View Switcher Tabs */}
              <div className="flex gap-1 border-b border-slate-200">
                {[
                  { id: 'full' as ViewTab, label: 'Full Resume Text', icon: FileText },
                  { id: 'pdf' as ViewTab, label: 'PDF Preview', icon: Eye },
                  { id: 'diff' as ViewTab, label: 'Before vs. After Diff', icon: GitCompare },
                ].map((item) => {
                  const Icon = item.icon;
                  const active = tab === item.id;
                  return (
                    <button
                      key={item.id}
                      onClick={() => setTab(item.id)}
                      className={`inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold border-b-2 transition ${
                        active
                          ? 'border-violet-600 text-violet-700'
                          : 'border-transparent text-slate-500 hover:text-slate-800'
                      }`}
                    >
                      <Icon className="h-3.5 w-3.5" /> {item.label}
                    </button>
                  );
                })}
              </div>

              {!t ? (
                <div className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900">
                  Metadata JSON not found for this resume, so structured view is unavailable — use{' '}
                  <a href={previewUrl} target="_blank" rel="noreferrer" className="underline font-semibold">
                    Open PDF
                  </a>{' '}
                  to view the file directly.
                </div>
              ) : (
                <>
                  {/* Tab 1: Full Structured Resume Reader */}
                  {tab === 'full' && (
                    <div className="rounded-lg border border-slate-200 bg-white p-6 space-y-5 shadow-inner max-h-[680px] overflow-y-auto">
                      <div>
                        <h3 className="text-xl font-bold text-slate-900">{cand?.full_name || 'Candidate Name'}</h3>
                        <p className="text-xs font-bold uppercase text-sky-700 mt-0.5">{t.headline}</p>
                        {contactParts.length > 0 && (
                          <p className="text-[11px] text-slate-500 mt-1">{contactParts.join('  |  ')}</p>
                        )}
                      </div>

                      <div>
                        <h4 className="text-xs font-bold uppercase tracking-wide text-slate-900 border-b border-sky-600 pb-1 mb-2">
                          Professional Summary
                        </h4>
                        <p className="text-xs text-slate-800 leading-relaxed">{t.summary}</p>
                      </div>

                      {Object.keys(skillsGrouped).length > 0 && (
                        <div>
                          <h4 className="text-xs font-bold uppercase tracking-wide text-slate-900 border-b border-sky-600 pb-1 mb-2">
                            Core Technical Skills
                          </h4>
                          <div className="space-y-1.5 text-xs">
                            {Object.entries(skillsGrouped).map(([grp, skills]) => (
                              <div key={grp}>
                                <strong className="text-slate-900">{grp}:</strong>{' '}
                                <span className="text-slate-700">{(skills || []).join(', ')}</span>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {experience.length > 0 && (
                        <div>
                          <h4 className="text-xs font-bold uppercase tracking-wide text-slate-900 border-b border-sky-600 pb-1 mb-2">
                            Professional Experience
                          </h4>
                          <div className="space-y-4">
                            {experience.map((exp, i) => (
                              <div key={`${exp.company}-${i}`} className="text-xs">
                                <div className="font-bold text-slate-900">
                                  {exp.role} — {exp.company}{' '}
                                  {(exp.location || exp.date_range) && (
                                    <span className="font-normal text-slate-500">
                                      ({[exp.location, exp.date_range].filter(Boolean).join(' | ')})
                                    </span>
                                  )}
                                </div>
                                <ul className="list-disc pl-5 mt-1.5 space-y-1.5 text-slate-800">
                                  {(exp.bullets || []).map((b, bi) => (
                                    <li key={bi}>
                                      <span>{b.text}</span>
                                      {(b.source_chunk_ids || []).length > 0 && (
                                        <span className="ml-2 text-[9px] text-slate-400 font-mono">
                                          [{b.source_chunk_ids.slice(0, 2).join(', ')}]
                                        </span>
                                      )}
                                    </li>
                                  ))}
                                </ul>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {education.length > 0 && (
                        <div>
                          <h4 className="text-xs font-bold uppercase tracking-wide text-slate-900 border-b border-sky-600 pb-1 mb-2">
                            Education
                          </h4>
                          <div className="space-y-1.5 text-xs">
                            {education.map((edu, i) => (
                              <div key={i}>
                                <strong className="text-slate-900">{edu.degree}</strong> —{' '}
                                <span className="text-slate-700">
                                  {[edu.institution, edu.date_range, edu.details].filter(Boolean).join(' | ')}
                                </span>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {certifications.length > 0 && (
                        <div>
                          <h4 className="text-xs font-bold uppercase tracking-wide text-slate-900 border-b border-sky-600 pb-1 mb-2">
                            Certifications
                          </h4>
                          <ul className="list-disc pl-5 text-xs text-slate-800 space-y-1">
                            {certifications.map((c, i) => (
                              <li key={i}>{c}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>
                  )}

                  {/* Tab 2: Embedded PDF Viewer */}
                  {tab === 'pdf' && (
                    <div className="rounded-lg border border-slate-200 overflow-hidden bg-slate-100">
                      <object
                        key={detail.job.job_id}
                        data={previewUrl}
                        type="application/pdf"
                        className="w-full h-[680px] bg-white"
                      >
                        <div className="p-8 text-center text-xs text-slate-600 space-y-2">
                          <p>Your browser could not display the embedded PDF preview.</p>
                          <a href={previewUrl} target="_blank" rel="noreferrer" className="btn-primary text-xs">
                            <ExternalLink className="h-3.5 w-3.5" /> Open PDF in New Tab
                          </a>
                        </div>
                      </object>
                    </div>
                  )}

                  {/* Tab 3: Before vs. After Diff */}
                  {tab === 'diff' && (
                    <div className="space-y-4">
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                        <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
                          <div className="text-[10px] font-bold uppercase text-slate-500 mb-2">Before (Base Summary)</div>
                          <p className="text-slate-700 leading-relaxed">{detail.base_summary}</p>
                        </div>
                        <div className="rounded-lg border border-violet-200 bg-violet-50/50 p-4">
                          <div className="text-[10px] font-bold uppercase text-violet-700 mb-2">After (Tailored ATS Summary)</div>
                          <p className="text-slate-900 font-medium mb-1">{t.headline}</p>
                          <p className="text-slate-800 leading-relaxed">{t.summary}</p>
                        </div>
                      </div>

                      {changesMade.length > 0 && (
                        <div className="text-xs space-y-2">
                          <div className="font-semibold text-slate-800">Key Modifications Made</div>
                          <ul className="list-disc pl-5 text-slate-600 space-y-1">
                            {changesMade.map((c) => (
                              <li key={c}>{c}</li>
                            ))}
                          </ul>
                        </div>
                      )}

                      {honestGaps.length > 0 && (
                        <div className="rounded-lg border border-rose-200 bg-rose-50/60 p-3 text-xs">
                          <div className="font-semibold text-rose-800 mb-1">Honest Gaps (NOT Fabricated on Resume)</div>
                          <div className="flex flex-wrap gap-1.5">
                            {honestGaps.map((g) => (
                              <span key={g} className="rounded bg-white border border-rose-200 px-2 py-0.5 text-rose-700">
                                {g}
                              </span>
                            ))}
                          </div>
                        </div>
                      )}

                      {citations.length > 0 && (
                        <div className="text-[11px] text-slate-500">
                          <span className="font-semibold">RAG Source Citations:</span>{' '}
                          {citations.slice(0, 8).map((c) => (
                            <code key={c} className="mr-1.5 rounded bg-slate-100 px-1.5 py-0.5 text-slate-700">
                              {c}
                            </code>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
