import React, { useEffect, useState } from 'react';
import { KeyRound, Plus, Trash2, UserCog } from 'lucide-react';
import PasswordDialog from './PasswordDialog';
import { errorText } from './errors';
import { BTN, CARD, PageHeader } from './ui';

const API = '/api';

export default function UsersView({ authFetch, me, pushToast }) {
  const [users, setUsers] = useState([]);
  const [newUserForm, setNewUserForm] = useState({ username: '', password: '', role: 'analyst' });
  const [resetting, setResetting] = useState(null);

  const fetchUsers = async () => {
    const res = await authFetch(`${API}/users`);
    if (res.ok) setUsers(await res.json());
  };

  const handleCreateUser = async (e) => {
    e.preventDefault();
    const res = await authFetch(`${API}/users`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(newUserForm),
    });
    if (res.ok) {
      setNewUserForm({ username: '', password: '', role: 'analyst' });
      fetchUsers();
      pushToast('Usuário criado.', 'success');
    } else {
      pushToast(await errorText(res, 'Erro ao criar usuário.'), 'error');
    }
  };

  const handleDeleteUser = async (userId) => {
    if (!confirm('Remover este usuário?')) return;
    const res = await authFetch(`${API}/users/${userId}`, { method: 'DELETE' });
    if (res.ok) {
      fetchUsers();
      pushToast('Usuário removido.', 'success');
    } else {
      pushToast(await errorText(res, 'Erro ao remover usuário.'), 'error');
    }
  };

  useEffect(() => {
    fetchUsers().catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="space-y-5 animate-view">
      <PageHeader
        icon={UserCog}
        title="Usuários"
        subtitle="Crie acessos administrativos ou somente-leitura: usuários somente-leitura podem ver switches, topologia e syslogs, mas não editar, adicionar ou remover nada"
      />

      <form onSubmit={handleCreateUser} className={`${CARD} p-4 flex flex-wrap items-end gap-3`}>
        <div className="flex-1 min-w-[160px]">
          <label className="text-[11px] font-semibold uppercase text-slate-400 dark:text-slate-500">Usuário</label>
          <input
            required
            value={newUserForm.username}
            onChange={(e) => setNewUserForm({ ...newUserForm, username: e.target.value })}
            placeholder="ex: joao.silva"
            className="w-full bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm mt-1"
          />
        </div>
        <div className="flex-1 min-w-[160px]">
          <label className="text-[11px] font-semibold uppercase text-slate-400 dark:text-slate-500">Senha</label>
          <input
            required
            type="password"
            minLength={8}
            value={newUserForm.password}
            onChange={(e) => setNewUserForm({ ...newUserForm, password: e.target.value })}
            placeholder="mínimo 8 caracteres"
            className="w-full bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm mt-1"
          />
        </div>
        <div className="min-w-[180px]">
          <label className="text-[11px] font-semibold uppercase text-slate-400 dark:text-slate-500">Perfil</label>
          <select
            value={newUserForm.role}
            onChange={(e) => setNewUserForm({ ...newUserForm, role: e.target.value })}
            className="w-full bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm mt-1"
          >
            <option value="analyst">Somente Leitura</option>
            <option value="admin">Administrador</option>
          </select>
        </div>
        <button type="submit" className={BTN.primary}>
          <Plus className="w-3.5 h-3.5" /> Criar Usuário
        </button>
      </form>

      <div className={`${CARD} overflow-x-auto`}>
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-slate-100 dark:border-slate-700/60 text-left text-[11px] font-semibold uppercase text-slate-400 dark:text-slate-500">
              <th className="px-4 py-3">Usuário</th>
              <th className="px-4 py-3">Perfil</th>
              <th className="px-4 py-3">Criado em</th>
              <th className="px-4 py-3"></th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-700/60">
            {users.map((u) => (
              <tr key={u.id}>
                <td className="px-4 py-3 font-semibold text-slate-900 dark:text-slate-50">{u.username}</td>
                <td className="px-4 py-3">
                  <span
                    className={`text-[11px] px-2.5 py-0.5 rounded-full font-semibold ${
                      u.role === 'admin'
                        ? 'bg-emerald-50 dark:bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                        : 'bg-slate-100 dark:bg-slate-700/60 text-slate-600 dark:text-slate-300'
                    }`}
                  >
                    {u.role === 'admin' ? 'Administrador' : 'Somente Leitura'}
                  </span>
                </td>
                <td className="px-4 py-3 text-slate-500 dark:text-slate-400">
                  {new Date(u.created_at + 'Z').toLocaleDateString('pt-BR')}
                </td>
                <td className="px-4 py-3 text-right">
                    {u.id !== me.id && (
                      <div className="flex justify-end gap-3">
                        <button onClick={() => setResetting(u)} title="Redefinir senha" aria-label={`Redefinir a senha de ${u.username}`} className="text-slate-500 hover:text-emerald-600 dark:text-slate-400">
                          <KeyRound className="w-4 h-4" />
                        </button>
                        <button onClick={() => handleDeleteUser(u.id)} title="Remover" aria-label={`Remover ${u.username}`} className="text-rose-500 hover:text-rose-700">
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    )}
                </td>
              </tr>
            ))}
            {users.length === 0 && (
              <tr>
                <td colSpan={4} className="px-4 py-8 text-center text-slate-400 dark:text-slate-500 text-xs">
                  Nenhum usuário encontrado.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {resetting && <PasswordDialog authFetch={authFetch} user={resetting} pushToast={pushToast} onClose={() => setResetting(null)} />}
    </div>
  );
}
