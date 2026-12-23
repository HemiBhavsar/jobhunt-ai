import {
  CheckCircle2,
  ClipboardCheck,
  FileSearch,
  FileText,
  Hand,
  Search,
  Send,
  Upload,
} from 'lucide-react';
import type { OverviewData, PageId } from '../types';

interface Props {
  overview: OverviewData | null;
  onNavigate: (page: PageId) => void;
}

export function PipelineStepper({ overview, onNavigate }: Props) {
  const sp = overview?.stage_progress;
  const activeStage = overview?.current_stage || 'idle';

  const steps: Array<{
    id: string;
    label: string;
    sub: string;
    count: number;
    page: PageId;
    icon: typeof Upload;
    highlight?: 'amber' | 'emerald' | 'sky';
  }> = [
    {
      id: 'stage0',
      label: '0. Resume & RAG',
      sub: sp?.stage0_resume ? 'Indexed' : 'Upload',
      count: sp?.stage0_resume ?? 0,
      page: 'profile',
      icon: Upload,
      highlight: sp?.stage0_resume ? 'emerald' : undefined,
    },
    {
      id: 'agent1',
      label: '1. Discovered',
      sub: 'Agent 1 · CSV',
      count: sp?.stage1_discovered ?? 0,
      page: 'jobs',
      icon: Search,
    },
    {
      id: 'agent2',
      label: '2. Gap Analyzed',
      sub: 'Agent 2',
      count: sp?.stage2_analyzed ?? 0,
      page: 'gaps',
      icon: FileSearch,
    },
    {
      id: 'agent3',
      label: '3. Resumes Ready',
      sub: 'Agent 3 · ATS',
      count: sp?.stage3_resumes_ready ?? 0,
      page: 'resumes',
      icon: FileText,
    },
    {
      id: 'agent4',
      label: '4. Prefilled Forms',
      sub: 'Agent 4',
      count: (sp?.stage4_awaiting_approval ?? 0) + (sp?.stage5_applied ?? 0) + (sp?.stage5_manual ?? 0),
      page: 'approval',
      icon: ClipboardCheck,
    },
    {
      id: 'gate',
      label: 'Approval Gate',
      sub: 'Human in Loop',
      count: sp?.stage4_awaiting_approval ?? 0,
      page: 'approval',
      icon: Hand,
      highlight: (sp?.stage4_awaiting_approval ?? 0) > 0 ? 'amber' : undefined,
    },
    {
      id: 'agent5',
      label: '5. Applied',
      sub: 'Agent 5',
      count: sp?.stage5_applied ?? 0,
      page: 'applied',
      icon: Send,
      highlight: (sp?.stage5_applied ?? 0) > 0 ? 'emerald' : undefined,
    },
  ];

  return (
    <div className="bg-white border-b border-slate-200 px-6 py-3 overflow-x-auto">
      <div className="flex items-center gap-2 min-w-max">
        {steps.map((step, idx) => {
          const Icon = step.icon;
          const isRunningHere = overview?.is_running && activeStage === step.id;
          const ringClass = isRunningHere
            ? 'border-sky-500 bg-sky-50 ring-2 ring-sky-200'
            : step.highlight === 'amber'
              ? 'border-amber-400 bg-amber-50'
              : step.highlight === 'emerald'
                ? 'border-emerald-300 bg-emerald-50/70'
                : 'border-slate-200 bg-slate-50 hover:bg-slate-100';

          return (
            <div key={step.id} className="flex items-center gap-2">
              <button
                onClick={() => onNavigate(step.page)}
                className={`flex items-center gap-2.5 rounded-lg border px-3 py-1.5 text-left transition ${ringClass}`}
              >
                <div className="relative">
                  <Icon
                    className={`h-4 w-4 ${
                      isRunningHere
                        ? 'text-sky-600 animate-pulse'
                        : step.highlight === 'amber'
                          ? 'text-amber-600'
                          : step.highlight === 'emerald'
                            ? 'text-emerald-600'
                            : 'text-slate-500'
                    }`}
                  />
                  {step.highlight === 'emerald' && step.id === 'stage0' && (
                    <CheckCircle2 className="h-2.5 w-2.5 text-emerald-600 absolute -bottom-1 -right-1 bg-white rounded-full" />
                  )}
                </div>
                <div>
                  <div className="flex items-center gap-1.5">
                    <span className="text-xs font-semibold text-slate-800 whitespace-nowrap">{step.label}</span>
                    <span
                      className={`text-[10px] font-bold px-1.5 py-0.2 rounded-full ${
                        step.highlight === 'amber'
                          ? 'bg-amber-500 text-white'
                          : step.highlight === 'emerald'
                            ? 'bg-emerald-600 text-white'
                            : 'bg-slate-200 text-slate-700'
                      }`}
                    >
                      {step.count}
                    </span>
                  </div>
                  <div className="text-[10px] text-slate-500">{isRunningHere ? 'Running...' : step.sub}</div>
                </div>
              </button>
              {idx < steps.length - 1 && <div className="w-3 h-px bg-slate-300" />}
            </div>
          );
        })}
      </div>
    </div>
  );
}
