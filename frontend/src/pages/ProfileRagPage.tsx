import { Database, RefreshCw, Save, Search, Upload } from 'lucide-react';
import { useEffect, useState } from 'react';
import { api } from '../api';
import type { CandidateProfile } from '../types';

interface Props {
  onUpdated: () => void;
}

export function ProfileRagPage({ onUpdated }: Props) {
  const [profile, setProfile] = useState<CandidateProfile | null>(null);
  const [allTypes, setAllTypes] = useState<string[]>([]);
  const [ragStats, setRagStats] = useState<{ backend: string; embedding_model: string; total_chunks: number; collections: Record<string, number> } | null>(null);
  const [docs, setDocs] = useState<Array<{ doc_id: string; filename: string; doc_type: string; chunk_count: number; uploaded_at: string }>>([]);
  const [uploading, setUploading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState('');

  // RAG search tester
  const [query, setQuery] = useState('RAG pipelines LangChain AWS');
  const [collection, setCollection] = useState('candidate_knowledge');
  const [hits, setHits] = useState<Array<{ chunk_id: string; text: string; score: number; dense_score: number; bm25_score: number }>>([]);

  const load = async () => {
    const res = await api.getProfile();
    setProfile(res.profile);
    setAllTypes(res.all_job_types);
    setRagStats(res.rag_stats);
    setDocs(res.knowledge_docs);
  };

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const handleResumeUpload = async (file: File) => {
    setUploading(true);
    setMsg('');
    try {
      const res = await api.uploadResume(file);
      setProfile(res.profile);
      setMsg(`Resume parsed and indexed into RAG (${res.chunks_indexed} verified chunks).`);
      await load();
      onUpdated();
    } catch (err) {
      setMsg(`Upload error: ${err instanceof Error ? err.message : 'failed'}`);
    } finally {
      setUploading(false);
    }
  };

  const handleExtraDoc = async (file: File) => {
    try {
      const res = await api.uploadKnowledgeDoc(file, 'project_note');
      setMsg(`Indexed extra knowledge doc (${res.chunks_indexed} chunks).`);
      await load();
    } catch (err) {
      setMsg(`Doc upload error: ${err instanceof Error ? err.message : 'failed'}`);
    }
  };

  const handleSave = async () => {
    if (!profile) return;
    setSaving(true);
    try {
      const res = await api.saveProfile(profile);
      setMsg(`Profile saved & re-indexed (${res.chunks_indexed} chunks).`);
      await load();
      onUpdated();
    } finally {
      setSaving(false);
    }
  };

  const handleRagSearch = async () => {
    const res = await api.ragSearch(query, collection, 5);
    setHits(res.hits);
  };

  const toggleJobType = (jt: string) => {
    if (!profile) return;
    const set = new Set(profile.enabled_job_types);
    if (set.has(jt)) set.delete(jt);
    else set.add(jt);
    setProfile({ ...profile, enabled_job_types: Array.from(set) });
  };

  return (
    <div className="space-y-6">
      {/* Resume Upload */}
      <div className="card p-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Stage 0 · Base Resume Upload</h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Upload any PDF, DOCX, TXT, or Markdown resume. Gemini parses your profile and indexes verified chunks into Hybrid RAG.
            </p>
          </div>
          <label className="btn-primary cursor-pointer">
            <Upload className="h-4 w-4" />
            {uploading ? 'Parsing & Indexing...' : profile ? 'Replace Resume' : 'Upload Resume'}
            <input
              type="file"
              accept=".pdf,.docx,.txt,.md"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) handleResumeUpload(f);
              }}
            />
          </label>
        </div>
        {profile?.source_resume_filename && (
          <p className="mt-3 text-xs text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-lg px-3 py-2">
            Active resume: <strong>{profile.source_resume_filename}</strong> · {profile.skills.length} skills extracted
          </p>
        )}
        {msg && <p className="mt-2 text-xs text-sky-700">{msg}</p>}
      </div>

      {profile && (
        <div className="card p-6 space-y-5">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900">Extracted Profile & Application Defaults</h3>
            <button onClick={handleSave} disabled={saving} className="btn-primary">
              <Save className="h-4 w-4" />
              {saving ? 'Saving...' : 'Save & Re-index'}
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
            {[
              ['Full Name', 'full_name'],
              ['Headline', 'headline'],
              ['Email', 'email'],
              ['Phone', 'phone'],
              ['Location', 'location'],
              ['LinkedIn URL', 'linkedin_url'],
              ['GitHub URL', 'github_url'],
              ['Notice Period', 'notice_period'],
              ['Salary Expectation', 'salary_expectation'],
            ].map(([label, key]) => (
              <label key={key} className="block">
                <span className="text-slate-600 font-medium">{label}</span>
                <input
                  value={String((profile as unknown as Record<string, unknown>)[key] ?? '')}
                  onChange={(e) => setProfile({ ...profile, [key]: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs focus:border-sky-500 focus:outline-none"
                />
              </label>
            ))}

            <label className="block">
              <span className="text-slate-600 font-medium">UK Right to Work</span>
              <select
                value={profile.right_to_work_uk}
                onChange={(e) => setProfile({ ...profile, right_to_work_uk: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              >
                <option value="">Ask me in Stage 4</option>
                <option value="Yes">Yes</option>
                <option value="No">No</option>
                <option value="Require Sponsorship">Require Sponsorship</option>
              </select>
            </label>

            <label className="block">
              <span className="text-slate-600 font-medium">Visa Sponsorship Needed?</span>
              <select
                value={profile.visa_sponsorship_needed}
                onChange={(e) => setProfile({ ...profile, visa_sponsorship_needed: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              >
                <option value="">Ask me in Stage 4</option>
                <option value="No">No</option>
                <option value="Yes">Yes</option>
              </select>
            </label>

            <label className="block">
              <span className="text-slate-600 font-medium">Min Match Score (0–100)</span>
              <input
                type="number"
                value={profile.min_match_score}
                onChange={(e) => setProfile({ ...profile, min_match_score: Number(e.target.value) })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              />
            </label>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
            <label className="block">
              <span className="text-slate-600 font-medium">Target Roles (comma-separated)</span>
              <input
                value={profile.target_roles.join(', ')}
                onChange={(e) =>
                  setProfile({ ...profile, target_roles: e.target.value.split(',').map((s) => s.trim()).filter(Boolean) })
                }
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              />
            </label>
            <label className="block">
              <span className="text-slate-600 font-medium">Preferred Locations (comma-separated)</span>
              <input
                value={profile.preferred_locations.join(', ')}
                onChange={(e) =>
                  setProfile({
                    ...profile,
                    preferred_locations: e.target.value.split(',').map((s) => s.trim()).filter(Boolean),
                  })
                }
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              />
            </label>
          </div>

          <div>
            <span className="text-xs font-medium text-slate-600 block mb-2">
              Enabled Job Types (Agent 1 records all selected types inside jobs.csv)
            </span>
            <div className="flex flex-wrap gap-2">
              {allTypes.map((jt) => {
                const active = profile.enabled_job_types.includes(jt);
                return (
                  <button
                    key={jt}
                    onClick={() => toggleJobType(jt)}
                    className={`rounded-full px-3 py-1 text-xs font-medium border transition ${
                      active
                        ? 'bg-sky-600 text-white border-sky-600'
                        : 'bg-white text-slate-600 border-slate-300 hover:bg-slate-50'
                    }`}
                  >
                    {jt}
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      )}

      {/* Hybrid RAG Knowledge Base Panel */}
      <div className="card p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
              <Database className="h-4 w-4 text-indigo-600" />
              Hybrid RAG Knowledge Base ({ragStats?.backend})
            </h3>
            <p className="text-xs text-slate-500">
              Embedding model: <code>{ragStats?.embedding_model}</code> · Dense Vector + BM25 + RRF Fusion
            </p>
          </div>
          <div className="flex gap-2">
            <label className="btn-secondary cursor-pointer text-xs">
              <Upload className="h-3.5 w-3.5" /> Add Project / Brag Note
              <input
                type="file"
                accept=".md,.txt,.pdf,.docx"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) handleExtraDoc(f);
                }}
              />
            </label>
            <button
              onClick={async () => {
                await api.reindexRag();
                await load();
                setMsg('Re-indexed all candidate & job RAG chunks.');
              }}
              className="btn-secondary text-xs"
            >
              <RefreshCw className="h-3.5 w-3.5" /> Re-index
            </button>
          </div>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          {Object.entries(ragStats?.collections ?? {}).map(([col, cnt]) => (
            <div key={col} className="rounded-lg border border-slate-200 bg-slate-50 p-3">
              <div className="text-[11px] font-medium text-slate-500">{col}</div>
              <div className="text-xl font-bold text-slate-900">{cnt}</div>
              <div className="text-[10px] text-slate-400">indexed chunks</div>
            </div>
          ))}
        </div>

        {docs.length > 0 && (
          <div className="text-xs text-slate-600">
            <span className="font-semibold">Indexed Documents:</span>{' '}
            {docs.map((d) => `${d.filename} (${d.chunk_count})`).join(' · ')}
          </div>
        )}

        <div className="border-t border-slate-100 pt-4 space-y-3">
          <div className="flex flex-wrap gap-2">
            <select
              value={collection}
              onChange={(e) => setCollection(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
            >
              <option value="candidate_knowledge">candidate_knowledge</option>
              <option value="job_descriptions">job_descriptions</option>
              <option value="qa_memory">qa_memory</option>
              <option value="gap_history">gap_history</option>
            </select>
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Test Hybrid RAG retrieval..."
              className="flex-1 min-w-[200px] rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
            <button onClick={handleRagSearch} className="btn-secondary text-xs">
              <Search className="h-3.5 w-3.5" /> Test Retrieval
            </button>
          </div>
          {hits.length > 0 && (
            <div className="space-y-2">
              {hits.map((h) => (
                <div key={h.chunk_id} className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                  <div className="flex items-center justify-between text-[10px] text-slate-500 mb-1">
                    <code>{h.chunk_id}</code>
                    <span>
                      RRF: {h.score} · Dense: {h.dense_score} · BM25: {h.bm25_score}
                    </span>
                  </div>
                  <p className="text-slate-800">{h.text}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
