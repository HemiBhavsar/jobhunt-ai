export type PageId =
  | 'overview'
  | 'profile'
  | 'jobs'
  | 'gaps'
  | 'resumes'
  | 'approval'
  | 'applied'
  | 'settings';

export interface ProfileSummary {
  profile_id: string;
  display_name: string;
  full_name: string;
  headline: string;
  source_resume_filename: string;
  has_resume: boolean;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface OverviewData {
  active_profile_id: string;
  profile_loaded: boolean;
  profile_name: string;
  profiles: ProfileSummary[];
  is_running: boolean;
  active_run_id: string | null;
  current_stage: string;
  counts: Record<string, number>;
  stage_progress: {
    stage0_resume: number;
    stage1_discovered: number;
    stage2_analyzed: number;
    stage3_resumes_ready: number;
    stage4_awaiting_approval: number;
    stage5_applied: number;
    stage5_manual: number;
  };
  avg_ats_lift: number;
  job_type_breakdown: Record<string, number>;
  recurring_gaps: Array<{ skill: string; count: number }>;
  rag_stats: {
    backend: string;
    embedding_model: string;
    total_chunks: number;
    collections: Record<string, number>;
  };
  scheduler: {
    enabled: boolean;
    timezone: string;
    hours: number[];
    current_local_time: string;
    next_run_time: string;
    window_label: string;
  };
  unread_notifications: number;
  recent_runs: Array<{
    run_id: string;
    trigger_source: string;
    status: string;
    current_stage: string;
    started_at: string;
    finished_at: string;
    summary: Record<string, unknown>;
  }>;
}

export interface JobRow {
  job_id: string;
  source: string;
  status: string;
  profile_name: string;
  company_name: string;
  company_details: string;
  location: string;
  work_mode: string;
  job_type: string;
  employment_schedule: string;
  contract_duration: string;
  raw_job_type: string;
  salary_min: string;
  salary_max: string;
  currency: string;
  posted_at: string;
  job_description: string;
  apply_portal: string;
  portal_category: string;
  apply_url: string;
  match_score: string;
  match_reason: string;
  matched_skills: string;
  missing_skills: string;
  removable_items: string;
  ats_score_before: string;
  ats_score_after: string;
  integrity_check_passed: string;
  gap_report_md_path: string;
  gap_report_docx_path: string;
  tailored_resume_pdf_path: string;
  tailored_resume_docx_path: string;
  prefill_json_path: string;
  prefill_screenshot_path: string;
  needs_user_input_count: string;
  approved_by_user: string;
  approved_at: string;
  application_mode: string;
  applied_flag: string;
  applied_at: string;
  confirmation_ref: string;
  error_or_notes: string;
}

export interface PrefillField {
  field_key: string;
  label: string;
  value: string;
  field_type: string;
  required: boolean;
  status: string;
  source: string;
  options: string[];
  warning: string;
}

export interface PrefillPackage {
  job_id: string;
  profile_name: string;
  company_name: string;
  portal_category: string;
  apply_portal: string;
  apply_url: string;
  resume_pdf_path: string;
  resume_docx_path: string;
  cover_letter: string;
  fields: PrefillField[];
  warnings: string[];
  needs_user_input_count: number;
  screenshot_path: string;
  prepared_at: string;
  approved_by_user: boolean;
  approved_at: string;
  qa_citation_ids: string[];
}

export interface NotificationItem {
  id: number;
  event_type: string;
  title: string;
  message: string;
  severity: string;
  link_path: string;
  job_id: string;
  is_read: boolean;
  created_at: string;
}

export interface CandidateProfile {
  profile_id?: string;
  display_name?: string;
  full_name: string;
  headline: string;
  email: string;
  phone: string;
  location: string;
  linkedin_url: string;
  github_url: string;
  portfolio_url: string;
  summary: string;
  years_experience: number;
  seniority_level: string;
  target_roles: string[];
  skills: string[];
  search_queries: string[];
  preferred_locations: string[];
  enabled_job_types: string[];
  excluded_titles: string[];
  min_match_score: number;
  notice_period: string;
  right_to_work_uk: string;
  visa_sponsorship_needed: string;
  salary_expectation: string;
  source_resume_filename?: string;
}
