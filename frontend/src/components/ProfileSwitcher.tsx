import { Check, ChevronDown, Plus, Trash2, Users } from 'lucide-react';
import { useState } from 'react';
import type { ProfileSummary } from '../types';

interface Props {
  profiles: ProfileSummary[];
  activeProfileId: string;
  onSelect: (profileId: string) => void;
  onCreate: (displayName: string) => Promise<void>;
  onDelete: (profileId: string) => Promise<void>;
}

export function ProfileSwitcher({ profiles, activeProfileId, onSelect, onCreate, onDelete }: Props) {
  const [open, setOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const [newName, setNewName] = useState('');
  const [busy, setBusy] = useState(false);

  const active = profiles.find((p) => p.profile_id === activeProfileId);
  const activeLabel = active?.full_name || active?.display_name || 'Default Profile';

  const handleCreate = async () => {
    if (!newName.trim()) return;
    setBusy(true);
    try {
      await onCreate(newName.trim());
      setNewName('');
      setCreating(false);
      setOpen(false);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="relative">
      <button
        onClick={() => setOpen((o) => !o)}
        className="w-full flex items-center justify-between gap-2 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-2 text-left hover:bg-slate-800 transition"
      >
        <div className="flex items-center gap-2 min-w-0">
          <Users className="h-3.5 w-3.5 text-sky-400 shrink-0" />
          <div className="min-w-0">
            <div className="text-[10px] uppercase tracking-wider text-slate-400">Active Profile</div>
            <div className="text-xs font-semibold text-white truncate">{activeLabel}</div>
          </div>
        </div>
        <ChevronDown className="h-3.5 w-3.5 text-slate-400 shrink-0" />
      </button>

      {open && (
        <>
          <div className="fixed inset-0 z-30" onClick={() => setOpen(false)} />
          <div className="absolute left-0 right-0 mt-1.5 z-40 rounded-xl border border-slate-700 bg-slate-900 shadow-2xl overflow-hidden">
            <div className="max-h-60 overflow-y-auto divide-y divide-slate-800">
              {profiles.map((p) => {
                const isAct = p.profile_id === activeProfileId;
                return (
                  <div
                    key={p.profile_id}
                    className={`flex items-center justify-between px-3 py-2 text-xs hover:bg-slate-800 transition ${
                      isAct ? 'bg-slate-800/70' : ''
                    }`}
                  >
                    <button
                      onClick={() => {
                        onSelect(p.profile_id);
                        setOpen(false);
                      }}
                      className="flex-1 text-left flex items-center gap-2 min-w-0"
                    >
                      {isAct ? (
                        <Check className="h-3.5 w-3.5 text-emerald-400 shrink-0" />
                      ) : (
                        <span className="w-3.5 shrink-0" />
                      )}
                      <div className="min-w-0">
                        <div className="font-semibold text-slate-100 truncate">
                          {p.full_name || p.display_name}
                        </div>
                        <div className="text-[10px] text-slate-400 truncate">
                          {p.has_resume ? p.source_resume_filename : 'No resume uploaded'}
                        </div>
                      </div>
                    </button>
                    {profiles.length > 1 && (
                      <button
                        onClick={async (e) => {
                          e.stopPropagation();
                          if (confirm(`Delete profile "${p.full_name || p.display_name}" and all its jobs/resumes?`)) {
                            await onDelete(p.profile_id);
                            setOpen(false);
                          }
                        }}
                        className="p-1 text-slate-500 hover:text-rose-400"
                        title="Delete profile"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                );
              })}
            </div>

            <div className="border-t border-slate-800 p-2.5 bg-slate-950/60">
              {creating ? (
                <div className="space-y-2">
                  <input
                    value={newName}
                    onChange={(e) => setNewName(e.target.value)}
                    onKeyDown={(e) => e.key === 'Enter' && handleCreate()}
                    placeholder="Candidate name..."
                    autoFocus
                    className="w-full rounded border border-slate-700 bg-slate-800 px-2.5 py-1.5 text-xs text-white placeholder-slate-400 focus:border-sky-500 focus:outline-none"
                  />
                  <div className="flex gap-1.5">
                    <button
                      onClick={handleCreate}
                      disabled={busy || !newName.trim()}
                      className="flex-1 rounded bg-sky-600 px-2 py-1 text-[11px] font-semibold text-white hover:bg-sky-700 disabled:opacity-50"
                    >
                      {busy ? 'Creating...' : 'Create'}
                    </button>
                    <button
                      onClick={() => setCreating(false)}
                      className="rounded border border-slate-700 px-2 py-1 text-[11px] text-slate-300 hover:bg-slate-800"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <button
                  onClick={() => setCreating(true)}
                  className="w-full flex items-center justify-center gap-1.5 rounded-lg bg-sky-600/20 border border-sky-500/40 px-2.5 py-1.5 text-xs font-semibold text-sky-300 hover:bg-sky-600/30 transition"
                >
                  <Plus className="h-3.5 w-3.5" /> New Candidate Profile
                </button>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
