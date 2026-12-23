import type {
  CandidateProfile,
  JobRow,
  NotificationItem,
  OverviewData,
  PrefillField,
  PrefillPackage,
  ProfileSummary,
} from './types';

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      msg = data.detail || msg;
    } catch {
      // ignore
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  // Multi-Profile
  listProfiles: () =>
    request<{ active_profile_id: string; profiles: ProfileSummary[] }>('/api/profiles'),
  createProfile: (display_name: string) =>
    request<{ active_profile_id: string; profile: CandidateProfile; profiles: ProfileSummary[] }>('/api/profiles', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ display_name }),
    }),
  activateProfile: (profileId: string) =>
    request<{ active_profile_id: string; profiles: ProfileSummary[] }>(`/api/profiles/${profileId}/activate`, {
      method: 'POST',
    }),
  deleteProfile: (profileId: string) =>
    request<{ deleted: string; active_profile_id: string; profiles: ProfileSummary[] }>(`/api/profiles/${profileId}`, {
      method: 'DELETE',
    }),

  health: () => request<Record<string, unknown>>('/api/health'),
  overview: () => request<OverviewData>('/api/overview'),
  logs: (limit = 100) =>
    request<{ logs: Array<{ id: number; stage: string; level: string; message: string; created_at: string }> }>(
      `/api/pipeline/logs?limit=${limit}`
    ),
  runPipeline: (opts?: { max_jobs?: number; stop_after_stage?: string; job_ids?: string[] }) =>
    request<{ started: boolean; run_id: string }>('/api/pipeline/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        max_jobs: opts?.max_jobs ?? 10,
        use_mock_if_needed: true,
        stop_after_stage: opts?.stop_after_stage,
        job_ids: opts?.job_ids,
      }),
    }),

  // Stage 0 & RAG
  getProfile: () =>
    request<{
      profile: CandidateProfile | null;
      all_job_types: string[];
      knowledge_docs: Array<{ doc_id: string; filename: string; doc_type: string; chunk_count: number; uploaded_at: string }>;
      rag_stats: OverviewData['rag_stats'];
    }>('/api/profile'),
  uploadResume: async (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return request<{ profile: CandidateProfile; chunks_indexed: number }>('/api/profile/upload-resume', {
      method: 'POST',
      body: fd,
    });
  },
  saveProfile: (profile: CandidateProfile) =>
    request<{ profile: CandidateProfile; chunks_indexed: number }>('/api/profile', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(profile),
    }),
  uploadKnowledgeDoc: async (file: File, docType = 'project_note') => {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('doc_type', docType);
    return request<{ doc_id: string; chunks_indexed: number }>('/api/rag/upload-doc', {
      method: 'POST',
      body: fd,
    });
  },
  reindexRag: () => request<{ candidate_chunks: number; job_chunks: number }>('/api/rag/reindex', { method: 'POST' }),
  ragSearch: (query: string, collection: string, top_k = 5) =>
    request<{ hits: Array<{ chunk_id: string; text: string; score: number; dense_score: number; bm25_score: number; metadata: Record<string, unknown> }> }>(
      '/api/rag/search',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query, collection, top_k }),
      }
    ),

  // Stage 1
  listJobs: (params?: { status?: string; job_type?: string; work_mode?: string; search?: string }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set('status', params.status);
    if (params?.job_type) qs.set('job_type', params.job_type);
    if (params?.work_mode) qs.set('work_mode', params.work_mode);
    if (params?.search) qs.set('search', params.search);
    return request<{ jobs: JobRow[]; counts: Record<string, number> }>(`/api/jobs?${qs.toString()}`);
  },
  skipJob: (jobId: string) =>
    request<{ job: JobRow }>(`/api/jobs/${jobId}/skip`, { method: 'POST' }),

  // Stage 2
  listGapReports: () => request<{ reports: JobRow[] }>('/api/gap-reports'),
  getGapReport: (jobId: string) => request<{ job: JobRow; markdown: string }>(`/api/gap-reports/${jobId}`),

  // Stage 3
  listResumes: () => request<{ resumes: JobRow[] }>('/api/resumes'),
  getResumeDetail: (jobId: string) =>
    request<{
      job: JobRow;
      formatted_filename: string;
      candidate: {
        full_name: string;
        email: string;
        phone: string;
        location: string;
        linkedin_url: string;
        github_url: string;
        portfolio_url: string;
      } | null;
      tailored: {
        headline: string;
        summary: string;
        core_skills_grouped: Record<string, string[]>;
        experience: Array<{
          role: string;
          company: string;
          location?: string;
          date_range: string;
          bullets: Array<{ text: string; source_chunk_ids: string[] }>;
        }>;
        education?: Array<{ degree: string; institution: string; date_range: string; details: string }>;
        certifications?: string[];
        changes_made: string[];
        honest_gaps_not_added: string[];
        integrity_check_passed: boolean;
        integrity_warnings: string[];
        ats_score_before: number;
        ats_score_after: number;
        citations: string[];
      } | null;
      base_summary: string;
      base_skills: string[];
    }>(`/api/resumes/${jobId}`),

  // Stage 4 & Approval Gate
  listPrefills: () => request<{ items: Array<{ job: JobRow; prefill: PrefillPackage }> }>('/api/prefills'),
  savePrefillDraft: (jobId: string, fields: PrefillField[], coverLetter: string) =>
    request<{ prefill: PrefillPackage }>(`/api/prefills/${jobId}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ agreed: false, fields, cover_letter: coverLetter }),
    }),
  approveAndApply: (
    jobId: string,
    payload: { agreed: boolean; fields: PrefillField[]; cover_letter: string; save_answers_to_rag: boolean }
  ) =>
    request<{ result: { ok: boolean; status: string; message: string; confirmation_ref?: string }; job: JobRow }>(
      `/api/approval/${jobId}/approve`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      }
    ),

  // Stage 5
  confirmApplied: (jobId: string, confirmationRef = '') =>
    request<{ job: JobRow }>(
      `/api/applied/${jobId}/confirm?confirmation_ref=${encodeURIComponent(confirmationRef)}`,
      { method: 'POST' }
    ),
  retryApply: (jobId: string) =>
    request<{ result: { ok: boolean; status: string; message: string }; job: JobRow }>(`/api/applied/${jobId}/retry`, {
      method: 'POST',
    }),
  auditLog: () =>
    request<{ audit: Array<{ id: number; job_id: string; action: string; notes: string; created_at: string }> }>(
      '/api/applied/audit'
    ),

  // Notifications & Scheduler
  listNotifications: () =>
    request<{ notifications: NotificationItem[]; unread_count: number }>('/api/notifications'),
  markRead: (id: number) =>
    request<{ unread_count: number }>(`/api/notifications/${id}/read`, { method: 'POST' }),
  markAllRead: () => request<{ unread_count: number }>('/api/notifications/read-all', { method: 'POST' }),
  clearNotifications: () => request<{ unread_count: number }>('/api/notifications', { method: 'DELETE' }),
  testNotification: () =>
    request<{ notification: NotificationItem }>('/api/notifications/test', { method: 'POST' }),
  toggleScheduler: (enabled: boolean) =>
    request<OverviewData['scheduler']>(`/api/scheduler/toggle?enabled=${enabled}`, { method: 'POST' }),
};
