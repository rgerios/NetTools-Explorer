import React, { useState } from 'react';
import { errorText } from './errors';
import { BTN } from './ui';

const INPUT = 'w-full bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm mt-1';

/** With `user`, an administrator resets the password of someone else.
 * Without it, people change their own and `onSession` gets the new session. */
export default function PasswordDialog({ authFetch, user, onSession, pushToast, onClose }) {
  const [form, setForm] = useState({ current: '', next: '', repeat: '' });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    if (form.next !== form.repeat) return setError('As duas senhas novas estão diferentes.');
    setBusy(true);
    setError('');
    try {
      const res = await authFetch(user ? `/api/users/${user.id}/password` : '/api/auth/password', {
        method: user ? 'PUT' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(user ? { password: form.next } : { current: form.current, new: form.next }),
      });
      if (!res.ok) return setError(await errorText(res, 'Não foi possível trocar a senha.'));
      if (!user) onSession(await res.json());
      pushToast(user ? `Senha de ${user.username} redefinida.` : 'Senha trocada. Suas outras sessões foram encerradas.', 'success');
      onClose();
    } catch {
      setError('Sem conexão com o servidor.');
    } finally {
      setBusy(false);
    }
    return undefined;
  };

  const field = (name, label, autoComplete, min) => (
    <label className="block text-xs font-semibold text-slate-600 dark:text-slate-300">
      {label}
      <input required type="password" autoComplete={autoComplete} minLength={min} value={form[name]} onChange={(e) => setForm({ ...form, [name]: e.target.value })} className={INPUT} />
    </label>
  );

  return (
    <div className="fixed inset-0 bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4 z-50">
      <form onSubmit={submit} role="dialog" aria-modal="true" aria-label="Trocar senha" onKeyDown={(e) => e.key === 'Escape' && onClose()} className="nt-card bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl p-6 w-full max-w-sm space-y-3 shadow-xl animate-view">
        <h3 className="text-base font-bold text-slate-900 dark:text-slate-50">{user ? `Nova senha para ${user.username}` : 'Trocar senha'}</h3>
        {!user && field('current', 'Senha atual', 'current-password')}
        {field('next', 'Nova senha (mínimo 8 caracteres)', 'new-password', 8)}
        {field('repeat', 'Repita a nova senha', 'new-password', 8)}
        {error && <p role="alert" className="text-xs font-medium text-rose-600 dark:text-rose-400">{error}</p>}
        <div className="flex justify-end gap-2 pt-2">
          <button type="button" onClick={onClose} className={BTN.ghost}>Cancelar</button>
          <button type="submit" disabled={busy} className={BTN.primary}>Salvar</button>
        </div>
      </form>
    </div>
  );
}
