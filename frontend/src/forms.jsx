import React, { useState } from 'react';
import { TriangleAlert } from 'lucide-react';
import { errorText } from './errors';
import { BTN } from './ui';

export const INPUT = 'bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs disabled:opacity-60';
export const MUTED = 'text-slate-500 dark:text-slate-400';
export const TONE = { good: 'text-emerald-700 dark:text-emerald-400', warn: 'text-amber-700 dark:text-amber-400', bad: 'text-rose-600 dark:text-rose-400', muted: MUTED };
export const when = (v) => (v ? new Date(`${v}Z`).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : 'nunca');
export const day = (v) => (v ? new Date(`${v}T12:00:00`).toLocaleDateString('pt-BR') : '–');

/** Calls of one area of the API. Throws what to tell the person. */
export const caller = (authFetch, base) => async (path, { method = 'GET', body } = {}) => {
  let res;
  try {
    res = await authFetch(`/api${base}${path}`, { method, ...(body && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
  } catch {
    throw new Error('Sem conexão com o servidor.');
  }
  if (!res.ok) throw new Error(await errorText(res, 'O servidor não conseguiu atender. Tente de novo.'));
  return res.status === 204 ? null : res.json();
};

export const Failure = ({ children }) => (children ? <p role="alert" className="flex items-start gap-1.5 text-xs text-rose-600 dark:text-rose-400"><TriangleAlert className="w-3.5 h-3.5 mt-px shrink-0" />{children}</p> : null);

export const Head = ({ cells }) => <thead className={`text-[11px] ${MUTED}`}><tr className="border-b border-slate-200 dark:border-slate-700 text-left">{cells.map((c, i) => <th key={i} className="pb-2 pr-3 font-medium">{c}</th>)}</tr></thead>;

/** A bar with its number beside it. */
export function Meter({ pct, level = 'ok', text }) {
  const color = { ok: 'var(--viz-1)', warning: 'var(--viz-warning)', critical: 'var(--viz-critical)' }[level];
  return (
    <span className="flex items-center gap-2 min-w-32">
      <span className="h-1.5 w-20 rounded-full overflow-hidden shrink-0" style={{ background: 'var(--viz-empty)' }}>
        <span className="block h-full rounded-full" style={{ width: `${Math.min(100, pct || 0)}%`, minWidth: pct > 0 ? 3 : 0, background: color }} />
      </span>
      <span className={`whitespace-nowrap ${level === 'critical' ? `font-semibold ${TONE.bad}` : level === 'warning' ? `font-semibold ${TONE.warn}` : ''}`}>{text}</span>
    </span>
  );
}

/** A form from a list of fields: { name, label, type, options, required, hint, wide, ...input }.
 * `onSave` receives the values, with empty ones as null. */
export function FormDialog({ title, note, fields, initial = {}, onSave, onClose, saveLabel = 'Salvar' }) {
  const [form, setForm] = useState(() => Object.fromEntries(fields.map((f) => [f.name, initial[f.name] ?? f.value ?? (f.type === 'checkbox' ? false : '')])));
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const values = fields.filter((f) => !f.show || f.show(form)).map((f) => {
        const v = form[f.name];
        return [f.name, v === '' ? null : f.type === 'number' || f.number ? Number(v) : v];
      });
      await onSave(Object.fromEntries(values));
      onClose();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };
  const input = (f) => {
    const { name, label, type = 'text', options, hint, wide, show, value, number, ...more } = f;
    const common = { id: `f-${name}`, value: form[name], onChange: (e) => setForm({ ...form, [name]: e.target.value }), className: `${INPUT} w-full`, ...more };
    if (type === 'select') return <select {...common}>{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>;
    if (type === 'textarea') return <textarea rows={3} {...common} />;
    return <input type={type} {...common} />;
  };
  return (
    <div className="fixed inset-0 bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4 z-50">
      <form onSubmit={submit} role="dialog" aria-modal="true" aria-label={title} onKeyDown={(e) => e.key === 'Escape' && onClose()} className="nt-card bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl p-6 w-full max-w-xl max-h-[90vh] overflow-y-auto space-y-4 shadow-xl animate-view">
        <h3 className="text-base font-bold text-slate-900 dark:text-slate-50">{title}</h3>
        {note && <p className={`text-xs ${MUTED}`}>{note}</p>}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {fields.filter((f) => !f.show || f.show(form)).map((f, i) =>
            f.type === 'checkbox' ? (
              <label key={f.name} className="flex items-center gap-2 text-xs sm:col-span-2">
                <input type="checkbox" checked={form[f.name]} onChange={(e) => setForm({ ...form, [f.name]: e.target.checked })} className="w-4 h-4 accent-emerald-600" />
                {f.label}
              </label>
            ) : (
              <div key={f.name} className={f.wide ? 'sm:col-span-2' : ''}>
                <label htmlFor={`f-${f.name}`} className="block mb-1 text-xs font-semibold text-slate-600 dark:text-slate-300">{f.label}{f.required ? '' : <span className={`font-normal ${MUTED}`}> (opcional)</span>}</label>
                {input({ ...f, autoFocus: i === 0 })}
                {f.hint && <p className={`mt-1 text-[11px] ${MUTED}`}>{f.hint}</p>}
              </div>
            )
          )}
        </div>
        <Failure>{error}</Failure>
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className={BTN.ghost}>Cancelar</button>
          <button disabled={busy} className={BTN.primary}>{saveLabel}</button>
        </div>
      </form>
    </div>
  );
}
