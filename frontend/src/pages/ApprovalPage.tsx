import {
  AlertCircle,
  CheckCircle2,
  ClipboardCheck,
  Download,
  ExternalLink,
  Eye,
  Hand,
  Save,
  Send,
  XCircle,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { api } from '../api';
import type { JobRow, PrefillField, PrefillPackage } from '../types';

interface Props {
  onStateChanged: () => void;
}

export function ApprovalPage({ onStateChanged }: Props) {
  const [items, setItems] = useState<Array<{ job: JobRow; prefill: PrefillPackage }>>([]);
  const [selectedId, setSelectedId] = useState('');
  const [fields, setFields] = useState<PrefillField[]>([]);
  const [coverLetter, setCoverLetter] = useState('');
  const [agreed, setAgreed] = useState(false);
  const [saveToRag, setSaveToRag] = useState(true);
  const [showResumePreview, setShowResumePreview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState('');

  const load = async () => {
    const res = await api.listPrefills();
    setItems(res.items);
    if (res.items.length > 0) {
      const stillExists = res.items.find((x) => x.job.job_id === selectedId);
      const pick = stillExists || res.items[0];
      setSelectedId(pick.job.job_id);
      setFields(pick.prefill.fields);
      setCoverLetter(pick.prefill.cover_letter);
      setAgreed(false);
    }
  };

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const selectItem = (item: { job: JobRow; prefill: PrefillPackage }) => {
    setSelectedId(item.job.job_id);
    setFields(item.prefill.fields);
    setCoverLetter(item.prefill.cover_letter);
    setAgreed(false);
    setFeedback('');
  };

  const active = items.find((i) => i.job.job_id === selectedId);

  const updateField = (key: string, value: string) => {
    setFields((prev) =>
      prev.map((f) =>
        f.field_key === key
          ? { ...f, value, status: value.trim() ? 'prefilled' : f.required ? 'needs_user_input' : f.status }
          : f
      )
    );
  };

  const handleSaveDraft = async () => {
    if (!active) return;
    setBusy(true);
    try {
      await api.savePrefillDraft(active.job.job_id, fields, coverLetter);
      setFeedback('Draft edits saved.');
      await load();
    } finally {
      setBusy(false);
    }
  };

  const handleApproveAndApply = async () => {
    if (!active || !agreed) return;
    setBusy(true);
    setFeedback('');
    try {
      const res = await api.approveAndApply(active.job.job_id, {
        agreed: true,
        fields,
        cover_letter: coverLetter,
        save_answers_to_rag: saveToRag,
      });
      setFeedback(`Agent 5 (${res.result.status}): ${res.result.message}`);
      await load();
      onStateChanged();
    } catch (err) {
      setFeedback(`Error: ${err instanceof Error ? err.message : 'Approval failed'}`);
    } finally {
      setBusy(false);
    }
  };

  const handleSkip = async () => {
    if (!active) return;
    setBusy(true);
    try {
      await api.skipJob(active.job.job_id);
      setFeedback('Job skipped and updated in jobs.csv.');
      await load();
      onStateChanged();
    } finally {
      setBusy(false);
    }
  };

  const awaitingCount = items.filter((i) => i.job.status === 'awaiting_approval').length;

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-amber-300 bg-amber-50 px-5 py-3.5 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-3">
          <Hand className="h-5 w-5 text-amber-600 shrink-0" />
          <div>
            <h2 className="text-sm font-semibold text-amber-950">
              Stage 4 · Prefilled Forms & Human-in-the-Loop Approval Gate
            </h2>
            <p className="text-xs text-amber-900">
              Review every field prefilled by Agent 4. Nothing is sent until you check the agreement box and click{' '}
              <strong>Approve &amp; Proceed to Agent 5</strong>.
            </p>
          </div>
        </div>
        <span className="rounded-full bg-amber-500 px-3 py-1 text-xs font-bold text-white">
          {awaitingCount} Awaiting Approval
        </span>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="card overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-200 bg-slate-50">
            <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
              <ClipboardCheck className="h-4 w-4 text-amber-600" />
              Prepared Applications ({items.length})
            </h3>
          </div>
          <div className="divide-y divide-slate-100 max-h-[680px] overflow-y-auto">
            {items.length === 0 ? (
              <div className="p-6 text-sm text-slate-500">
                No prefilled forms ready yet. Run the pipeline to let Agent 4 prepare applications for review.
              </div>
            ) : (
              items.map((item) => {
                const isWaiting = item.job.status === 'awaiting_approval';
                return (
                  <button
                    key={item.job.job_id}
                    onClick={() => selectItem(item)}
                    className={`w-full px-4 py-3 text-left hover:bg-slate-50 transition ${
                      item.job.job_id === selectedId ? 'bg-amber-50 border-l-4 border-amber-500' : ''
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-900">{item.job.profile_name}</span>
                      {isWaiting ? (
                        <span className="rounded-full bg-amber-500 px-2 py-0.5 text-[9px] font-bold text-white shrink-0">
                          REVIEW
                        </span>
                      ) : (
                        <span className="rounded-full bg-emerald-100 text-emerald-800 px-2 py-0.5 text-[9px] font-bold shrink-0">
                          {item.job.status}
                        </span>
                      )}
                    </div>
                    <div className="text-[11px] text-slate-500 mt-0.5">
                      {item.job.company_name} · {item.job.job_type}
                    </div>
                    <div className="text-[10px] text-slate-400 mt-0.5">
                      Portal: {item.prefill.portal_category}
                      {item.prefill.needs_user_input_count > 0 && (
                        <span className="text-amber-700 font-semibold">
                          {' '}· {item.prefill.needs_user_input_count} input(s) needed
                        </span>
                      )}
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </div>

        <div className="lg:col-span-2 card p-6 space-y-5">
          {!active ? (
            <div className="text-sm text-slate-500">Select a prefilled application on the left to review and approve.</div>
          ) : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-200 pb-3">
                <div>
                  <h3 className="text-base font-semibold text-slate-900">
                    {active.job.profile_name} — {active.job.company_name}
                  </h3>
                  <p className="text-xs text-slate-500 mt-0.5">
                    {active.prefill.apply_portal} ({active.prefill.portal_category}) · {active.job.job_type} · {active.job.location}
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    onClick={() => setShowResumePreview((v) => !v)}
                    className="btn-secondary text-xs"
                  >
                    <Eye className="h-3.5 w-3.5" /> {showResumePreview ? 'Hide Resume' : 'Preview Resume'}
                  </button>
                  <a href={`/api/resumes/${active.job.job_id}/download/pdf`} className="btn-secondary text-xs">
                    <Download className="h-3.5 w-3.5" /> Tailored PDF
                  </a>
                  {active.prefill.apply_url && (
                    <a href={active.prefill.apply_url} target="_blank" rel="noreferrer" className="btn-secondary text-xs">
                      <ExternalLink className="h-3.5 w-3.5" /> Open Portal
                    </a>
                  )}
                </div>
              </div>

              {showResumePreview && (
                <div className="rounded-lg border border-violet-200 overflow-hidden bg-slate-100">
                  <div className="flex items-center justify-between px-3 py-2 bg-violet-50 border-b border-violet-200 text-xs">
                    <span className="font-semibold text-violet-900">Tailored Resume Preview (Attached for Agent 5)</span>
                    <a
                      href={`/api/resumes/${active.job.job_id}/preview-pdf`}
                      target="_blank"
                      rel="noreferrer"
                      className="text-violet-700 hover:underline font-medium"
                    >
                      Open in new tab ↗
                    </a>
                  </div>
                  <iframe
                    key={active.job.job_id}
                    src={`/api/resumes/${active.job.job_id}/preview-pdf`}
                    title="Attached tailored resume preview"
                    className="w-full h-[520px] bg-white"
                  />
                </div>
              )}

              {active.prefill.warnings.length > 0 && (
                <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900 space-y-1">
                  {active.prefill.warnings.map((w) => (
                    <div key={w} className="flex items-start gap-2">
                      <AlertCircle className="h-3.5 w-3.5 mt-0.5 shrink-0" />
                      <span>{w}</span>
                    </div>
                  ))}
                </div>
              )}

              {/* Editable Prefilled Fields */}
              <div className="space-y-2.5">
                <h4 className="text-xs font-bold uppercase tracking-wide text-slate-500">
                  Prefilled Application Form Fields
                </h4>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                  {fields.map((f) => {
                    const needsInput = f.status === 'needs_user_input' && !f.value.trim();
                    return (
                      <div
                        key={f.field_key}
                        className={`rounded-lg border p-3 ${
                          needsInput ? 'border-amber-400 bg-amber-50/70' : 'border-slate-200 bg-slate-50/50'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2 mb-1">
                          <label className="font-semibold text-slate-800">
                            {f.label} {f.required && <span className="text-rose-500">*</span>}
                          </label>
                          <span
                            className={`text-[9px] uppercase font-bold px-1.5 py-0.5 rounded ${
                              needsInput
                                ? 'bg-amber-200 text-amber-900'
                                : f.source === 'qa_memory'
                                  ? 'bg-indigo-100 text-indigo-800'
                                  : 'bg-slate-200 text-slate-600'
                            }`}
                          >
                            {needsInput ? 'Needs Input' : f.source}
                          </span>
                        </div>
                        {f.field_type === 'select' && f.options.length > 0 ? (
                          <select
                            value={f.value}
                            onChange={(e) => updateField(f.field_key, e.target.value)}
                            className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                          >
                            <option value="">Select...</option>
                            {f.options.map((opt) => (
                              <option key={opt} value={opt}>
                                {opt}
                              </option>
                            ))}
                          </select>
                        ) : (
                          <input
                            value={f.value}
                            readOnly={f.field_type === 'file'}
                            onChange={(e) => updateField(f.field_key, e.target.value)}
                            className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs read-only:bg-slate-100"
                          />
                        )}
                        {f.warning && !f.value.trim() && (
                          <p className="mt-1 text-[10px] text-amber-800">{f.warning}</p>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Cover Letter */}
              <div className="space-y-1.5">
                <label className="text-xs font-bold uppercase tracking-wide text-slate-500">
                  Drafted Cover Note (Editable)
                </label>
                <textarea
                  rows={6}
                  value={coverLetter}
                  onChange={(e) => setCoverLetter(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 p-3 text-xs leading-relaxed focus:border-sky-500 focus:outline-none"
                />
              </div>

              {/* Optional Playwright Screenshot */}
              {active.prefill.screenshot_path && (
                <div className="space-y-1.5">
                  <div className="text-xs font-bold uppercase tracking-wide text-slate-500">
                    Portal Preview Screenshot (Agent 4 Read-Only)
                  </div>
                  <img
                    src={`/api/prefills/${active.job.job_id}/screenshot`}
                    alt="Portal preview"
                    className="rounded-lg border border-slate-200 max-h-72 object-contain bg-slate-50"
                  />
                </div>
              )}

              {/* Human-in-the-Loop Agreement & Trigger Agent 5 */}
              <div className="rounded-xl border-2 border-emerald-300 bg-emerald-50/70 p-4 space-y-3">
                <label className="flex items-start gap-2.5 text-xs text-slate-800 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={agreed}
                    onChange={(e) => setAgreed(e.target.checked)}
                    className="mt-0.5 h-4 w-4 accent-emerald-600"
                  />
                  <span>
                    <strong>Human-in-the-Loop Agreement:</strong> I have reviewed the prefilled form details, cover note, and
                    Agent 3 tailored resume. I confirm everything is accurate and authorize <strong>Agent 5</strong> to proceed.
                  </span>
                </label>
                <label className="flex items-center gap-2 text-[11px] text-slate-600 cursor-pointer pl-6">
                  <input
                    type="checkbox"
                    checked={saveToRag}
                    onChange={(e) => setSaveToRag(e.target.checked)}
                    className="accent-indigo-600"
                  />
                  Save my confirmed answers to RAG <code>qa_memory</code> for future applications
                </label>

                <div className="flex flex-wrap items-center gap-2 pt-1">
                  <button
                    onClick={handleApproveAndApply}
                    disabled={!agreed || busy || active.job.status === 'applied'}
                    className="btn-approve"
                  >
                    <Send className="h-4 w-4" />
                    {active.job.status === 'applied'
                      ? 'Already Applied'
                      : busy
                        ? 'Dispatching Agent 5...'
                        : 'Approve & Proceed to Agent 5'}
                  </button>
                  <button onClick={handleSaveDraft} disabled={busy} className="btn-secondary text-xs">
                    <Save className="h-3.5 w-3.5" /> Save Draft Edits
                  </button>
                  <button onClick={handleSkip} disabled={busy} className="btn-secondary text-xs text-rose-600 hover:bg-rose-50">
                    <XCircle className="h-3.5 w-3.5" /> Skip Job
                  </button>
                </div>

                {feedback && (
                  <div className="flex items-center gap-2 text-xs font-medium text-emerald-900 bg-white border border-emerald-200 rounded-lg px-3 py-2">
                    <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0" />
                    <span>{feedback}</span>
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
