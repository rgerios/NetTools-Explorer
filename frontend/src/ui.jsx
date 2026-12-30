import React from 'react';

export const BTN = {
  primary:
    'btn-primary inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-full text-white text-xs font-semibold transition active:scale-[0.97] disabled:opacity-50 disabled:pointer-events-none',
  secondary:
    'inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-full bg-emerald-50 dark:bg-emerald-500/10 hover:bg-emerald-100 dark:hover:bg-emerald-500/20 text-emerald-800 dark:text-emerald-300 text-xs font-semibold border border-emerald-200 dark:border-emerald-500/30 transition active:scale-[0.97] disabled:opacity-50 disabled:pointer-events-none',
  ghost:
    'inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-full bg-white dark:bg-slate-800 hover:bg-slate-50 dark:hover:bg-slate-700 hover:border-emerald-300 dark:hover:border-emerald-500/50 text-slate-600 dark:text-slate-300 text-xs font-semibold border border-slate-200 dark:border-slate-700 transition active:scale-[0.97] disabled:opacity-50 disabled:pointer-events-none',
  danger:
    'inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-full bg-rose-50 dark:bg-rose-500/10 hover:bg-rose-100 dark:hover:bg-rose-500/20 text-rose-600 dark:text-rose-400 text-xs font-semibold border border-rose-200 dark:border-rose-500/30 transition active:scale-[0.97]',
};

export const CARD = 'nt-card bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl';

export function PageHeader({ title, subtitle, icon: Icon, children }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-4">
      <div className="flex items-center gap-3.5 min-w-0">
        {Icon && (
          <span className="page-icon">
            <Icon className="w-5 h-5" />
          </span>
        )}
        <div className="min-w-0">
          <h2 className="text-[22px] leading-tight font-bold text-slate-900 dark:text-slate-50 tracking-tight">{title}</h2>
          {subtitle && <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">{subtitle}</p>}
        </div>
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}

export function StatPill({ label, value, accent = 'text-slate-900 dark:text-slate-50', glow, note }) {
  return (
    <div className={`${CARD} nt-lift p-4`} style={glow && { '--glow': glow }}>
      <div className="eyebrow">{label}</div>
      <div className={`text-3xl font-bold mt-1.5 tracking-tight tabular-nums ${accent}`}>{value}</div>
      {note && <div className="mt-2 text-[11px] leading-relaxed text-slate-500 dark:text-slate-400">{note}</div>}
    </div>
  );
}

export function Panel({ title, hint, action, className = '', glow, children }) {
  return (
    <section className={`${CARD} p-5 min-w-0 ${className}`} style={glow && { '--glow': glow }}>
      <div className="flex flex-wrap items-start justify-between gap-3 mb-4">
        <div>
          <h3 className="eyebrow">{title}</h3>
          {hint && <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">{hint}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

export function Segmented({ options, value, onChange }) {
  return (
    <div className="inline-flex flex-wrap p-1 rounded-full bg-slate-100 dark:bg-slate-900/70 border border-slate-200 dark:border-slate-700">
      {options.map((o) => (
        <button
          type="button"
          key={o.value}
          onClick={() => onChange(o.value)}
          aria-pressed={value === o.value}
          className={`px-3 py-1 rounded-full text-xs font-semibold transition ${
            value === o.value ? 'pill-active text-white' : 'text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

const TONE = {
  bad: 'bg-rose-100 dark:bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-500/30',
  warn: 'bg-amber-100 dark:bg-amber-500/15 text-amber-800 dark:text-amber-300 border-amber-200 dark:border-amber-500/30',
  neutral: 'bg-slate-100 dark:bg-slate-700/50 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-600',
};

export function severityClass(label) {
  if (['EMERG', 'ALERT', 'CRIT', 'ERR'].includes(label)) return TONE.bad;
  return label === 'WARN' ? TONE.warn : TONE.neutral;
}

export function logLevelClass(level) {
  return { error: TONE.bad, warning: TONE.warn }[level] || TONE.neutral;
}

export function StatusDot({ online }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={`w-2 h-2 rounded-full ${online ? 'bg-emerald-500' : 'bg-slate-400'}`} />
    </span>
  );
}
