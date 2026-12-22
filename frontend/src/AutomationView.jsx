import React, { useEffect, useState } from 'react';
import { CalendarClock, RefreshCw } from 'lucide-react';
import { formatNumber } from './charts';
import { BTN, CARD, PageHeader, Panel } from './ui';

const INTERVALS = [
  [15, 'A cada 15 minutos'],
  [30, 'A cada 30 minutos'],
  [60, 'A cada hora'],
  [240, 'A cada 4 horas'],
  [720, 'A cada 12 horas'],
  [1440, 'Uma vez por dia'],
];
const RETENTION = [
  [30, '30 dias'],
  [60, '60 dias'],
  [90, '90 dias'],
  [180, '180 dias'],
  [365, '1 ano'],
  [395, '13 meses'],
  [0, 'Nunca apagar'],
];
const DATASETS = [
  ['metrics_retention_days', 'Métricas', 'Ping, perda e CPU'],
  ['syslog_retention_days', 'Syslogs', 'Mensagens recebidas dos equipamentos'],
  ['flow_retention_days', 'Tráfego (sFlow)', 'Conversas e uso das interfaces, minuto a minuto'],
  ['firewall_retention_days', 'Logs de firewall', 'Conexões registradas, somadas por minuto'],
  ['dependency_retention_days', 'Dependências', 'Quem usa qual serviço, um resumo por dia'],
  ['flow_5m_retention_days', 'Tráfego a cada 5 minutos', 'Resumo das maiores conversas e uso das interfaces'],
  ['flow_1h_retention_days', 'Tráfego por hora', 'Resumo para períodos longos e comparações'],
  ['app_log_retention_days', 'Logs da aplicação', 'Falhas de coleta e avisos internos'],
];
const SILENCE = [
  [5, '5 minutos'],
  [10, '10 minutos'],
  [15, '15 minutos'],
  [30, '30 minutos'],
  [60, '1 hora'],
];
const FIELDS = ['sflow_silent_minutes', 'collect_enabled', 'collect_interval_minutes', ...DATASETS.map(([field]) => field)];

const SELECT =
  'bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-semibold disabled:opacity-60';
const when = (value) => (value ? new Date(`${value}Z`).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : 'nunca');

function Options({ list, ...props }) {
  return (
    <select {...props} className={SELECT}>
      {list.map(([value, label]) => (
        <option key={value} value={value}>
          {label}
        </option>
      ))}
    </select>
  );
}

export default function AutomationView({ authFetch, isAdmin }) {
  const [state, setState] = useState(null);
  const [form, setForm] = useState(null);
  const [message, setMessage] = useState('');
  const [saving, setSaving] = useState(false);

  const running = Boolean(state?.progress || state?.collect_pending);

  const request = async (path = '', options) => {
    const res = await authFetch(`/api/automation${path}`, options);
    if (!res.ok) {
      const { detail } = await res.json().catch(() => ({}));
      throw new Error(typeof detail === 'string' ? detail : '');
    }
    const data = await res.json();
    setState(data);
    setForm((current) => current || Object.fromEntries(FIELDS.map((f) => [f, data[f]])));
  };

  useEffect(() => {
    const load = () => request().catch(() => setMessage('Não foi possível carregar a automação.'));
    load();
    const timer = setInterval(load, running ? 3000 : 30000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running]);

  if (!form) return <div className={`${CARD} h-56 animate-pulse`}>{message && <p className="p-5 text-xs">{message}</p>}</div>;

  const dirty = FIELDS.some((f) => form[f] !== state[f]);
  const set = (field) => (e) => setForm({ ...form, [field]: Number(e.target.value) });

  const save = async () => {
    setSaving(true);
    try {
      await request('', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(form) });
      setMessage('Alterações salvas.');
    } catch (e) {
      setMessage(e.message || 'Não foi possível salvar.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-5 animate-view">
      <PageHeader icon={CalendarClock} title="Automação" subtitle="Coleta agendada dos switches e limpeza de dados antigos">
        {message && <span role="status" className="text-xs text-slate-500 dark:text-slate-400">{message}</span>}
        {isAdmin && (
          <button onClick={save} disabled={!dirty || saving} className={BTN.primary}>
            Salvar alterações
          </button>
        )}
      </PageHeader>

      <Panel
        title="Coleta automática"
        hint="Atualiza portas, VLANs, MACs, vizinhos e spanning-tree. Switches offline são pulados."
        action={
          isAdmin && (
            <button
              onClick={() => request('/collect-now', { method: 'POST' }).catch(() => setMessage('Não foi possível iniciar a coleta.'))}
              disabled={running}
              className={BTN.secondary}
            >
              <RefreshCw className={`w-3.5 h-3.5 ${running ? 'animate-spin' : ''}`} />
              {state.progress ? `Coletando ${state.progress.done} de ${state.progress.total}` : running ? 'Iniciando…' : 'Coletar todos agora'}
            </button>
          )
        }
      >
        <div className="flex flex-wrap items-center gap-5">
          <label className="flex items-center gap-2 text-[13px] font-medium">
            <input
              type="checkbox"
              checked={form.collect_enabled}
              disabled={!isAdmin}
              onChange={(e) => setForm({ ...form, collect_enabled: e.target.checked })}
              className="w-4 h-4 accent-emerald-600"
            />
            Ativada
          </label>
          <Options
            list={INTERVALS}
            aria-label="Intervalo da coleta"
            value={form.collect_interval_minutes}
            disabled={!isAdmin || !form.collect_enabled}
            onChange={set('collect_interval_minutes')}
          />
        </div>
        <dl className="mt-5 pt-4 border-t border-slate-100 dark:border-slate-700/60 grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs">
          <div>
            <dt className="text-slate-500 dark:text-slate-400">Última coleta</dt>
            <dd className="mt-1 font-semibold">{when(state.last_collect_at)}</dd>
          </div>
          <div>
            <dt className="text-slate-500 dark:text-slate-400">Resultado</dt>
            <dd className="mt-1 font-semibold">
              {state.last_collect_ok == null
                ? '–'
                : `${state.last_collect_ok} com sucesso, ${state.last_collect_failed} com falha, ${state.last_collect_skipped} offline`}
            </dd>
          </div>
          <div>
            <dt className="text-slate-500 dark:text-slate-400">Próxima</dt>
            <dd className="mt-1 font-semibold">{state.next_collect_at ? when(state.next_collect_at) : 'desativada'}</dd>
          </div>
        </dl>
      </Panel>

      <Panel title="Aviso de silêncio do sFlow" hint="Quanto tempo um switch pode ficar sem enviar dados antes de aparecer no Painel">
        <Options list={SILENCE} aria-label="Tempo até o aviso" value={form.sflow_silent_minutes} disabled={!isAdmin} onChange={set('sflow_silent_minutes')} />
      </Panel>

      <Panel
        title="Limpeza de dados antigos"
        hint={`Roda uma vez por dia. Última: ${when(state.last_cleanup_at)}${state.last_cleanup_at ? `, ${formatNumber(state.last_cleanup_removed, 0)} registros removidos` : ''}.`}
        action={<span className="text-xs text-slate-500 dark:text-slate-400">Banco: {formatNumber(state.database_bytes / 1048576, 0)} MB</span>}
      >
        <ul className="divide-y divide-slate-100 dark:divide-slate-700/60 -my-2">
          {DATASETS.map(([field, label, hint]) => (
            <li key={field} className="py-3 flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="text-[13px] font-semibold">{label}</div>
                <div className="text-xs text-slate-500 dark:text-slate-400">
                  {hint}. {formatNumber(state.storage[field].rows, 0)} registros
                  {state.storage[field].oldest && `, desde ${when(state.storage[field].oldest)}`}
                </div>
              </div>
              <Options list={RETENTION} aria-label={`Manter ${label}`} value={form[field]} disabled={!isAdmin} onChange={set(field)} />
            </li>
          ))}
        </ul>
        <p className="mt-4 text-xs text-slate-500 dark:text-slate-400">O versionamento de configuração nunca é apagado.</p>
      </Panel>
    </div>
  );
}
