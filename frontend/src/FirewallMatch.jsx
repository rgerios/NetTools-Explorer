import React, { useEffect, useState } from 'react';
import { Ban, Check, Eye } from 'lucide-react';
import { formatNumber } from './charts';

const when = (value) => new Date(`${value}Z`).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });
const plural = (n, one, many) => `${formatNumber(n, 0)} ${n === 1 ? one : many}`;

const ACTION = {
  allowed: [Check, 'Permitido', 'text-emerald-700 dark:text-emerald-400'],
  blocked: [Ban, 'Bloqueado', 'text-rose-600 dark:text-rose-400'],
  detected: [Eye, 'Detectado', 'text-amber-700 dark:text-amber-400'],
};
const CONFIDENCE = {
  high: ['Alta', 'IPs, porta, protocolo e horário coincidem'],
  medium: ['Média'],
  low: ['Baixa'],
};
const NOTHING = {
  'no-firewall': 'Nenhum firewall autorizado. Cadastre ou autorize um na tela Firewalls para ver usuário, regra e ação.',
  'no-logs': 'Nenhum log de firewall foi recebido no período deste alerta.',
  expired: 'Os logs de firewall do período deste alerta já foram removidos pela limpeza automática.',
  'no-match': 'Nenhum log do firewall corresponde a este tráfego. Ele pode não ter passado pelo firewall, ou o registro está desligado na regra.',
};

export function FirewallAction({ action }) {
  const [Icon, label, tone] = ACTION[action];
  return (
    <span className={`inline-flex items-center gap-1.5 font-semibold whitespace-nowrap ${tone}`}>
      <Icon className="w-3.5 h-3.5 shrink-0" />
      {label}
    </span>
  );
}

function Path({ row }) {
  return (
    <span className="font-mono">
      {row.src_ip || plural(row.sources, 'origem', 'origens')}
      {row.nat_src_ip && <span className="text-slate-500 dark:text-slate-400"> (NAT {row.nat_src_ip})</span>}
      {' → '}
      {row.dst_ip || plural(row.targets, 'destino', 'destinos')}
      {row.nat_dst_ip && <span className="text-slate-500 dark:text-slate-400"> (NAT {row.nat_dst_ip})</span>}
    </span>
  );
}

/** What the firewall logged about the traffic of an alert. */
export default function FirewallMatch({ alertId, authFetch }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let alive = true;
    authFetch(`/api/alerts/${alertId}/firewall`)
      .then(async (r) => {
        if (!r.ok) throw new Error();
        return r.json();
      })
      .then((d) => alive && setData(d))
      .catch(() => alive && setError('Não foi possível consultar os logs do firewall.'));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [alertId]);

  return (
    <div>
      <h4 className="eyebrow mb-3">No firewall</h4>
      {error && <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">{error}</p>}
      {!data && !error && <p className="text-xs text-slate-500 dark:text-slate-400">Procurando nos logs…</p>}
      {data && data.status !== 'matched' && <p className="text-xs text-slate-600 dark:text-slate-300">{NOTHING[data.status]}</p>}
      {data?.users.length > 0 && (
        <p className="mt-2 text-xs text-slate-600 dark:text-slate-300">
          No mesmo período, outros logs deste IP trazem {data.users.length === 1 ? 'o usuário' : 'os usuários'}{' '}
          <span className="font-semibold">{data.users.map((u) => u.user).join(', ')}</span>. Confiança baixa: não é o tráfego do alerta.
        </p>
      )}
      {data?.status === 'matched' && (
        <>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px] text-xs tabular-nums">
              <thead className="text-[11px] text-slate-500 dark:text-slate-400">
                <tr className="border-b border-slate-200 dark:border-slate-700 text-left">
                  {['Usuário', 'Ação', 'Regra', 'Tráfego', 'Período', 'Confiança'].map((h) => <th key={h} className="pb-2 pr-3 font-medium">{h}</th>)}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50 align-top">
                {data.rows.map((r, i) => (
                  <tr key={i}>
                    <td className="py-2.5 pr-3">{r.user ? <span className="font-semibold">{r.user}</span> : <span className="text-slate-500 dark:text-slate-400">Não informado no log</span>}</td>
                    <td className="py-2.5 pr-3"><FirewallAction action={r.action} /></td>
                    <td className="py-2.5 pr-3">
                      {r.rule || <span className="text-slate-500 dark:text-slate-400">Não informada no log</span>}
                      <span className="block text-[11px] text-slate-500 dark:text-slate-400">{r.firewall}</span>
                    </td>
                    <td className="py-2.5 pr-3">
                      <Path row={r} />
                      <span className="block text-[11px] text-slate-500 dark:text-slate-400">
                        {[r.app, plural(r.conversations, 'conversa', 'conversas')].filter(Boolean).join(', ')}
                      </span>
                    </td>
                    <td className="py-2.5 pr-3 whitespace-nowrap">{when(r.first_at)}<span className="block">a {when(r.last_at)}</span></td>
                    <td className="py-2.5 max-w-[14rem]">
                      <span className="font-semibold">{CONFIDENCE[r.confidence][0]}</span>
                      <span className="block text-[11px] text-slate-500 dark:text-slate-400">{r.doubts.join('; ') || CONFIDENCE.high[1]}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-3 text-[11px] text-slate-500 dark:text-slate-400">
            {formatNumber(data.matched, 0)} de {plural(data.checked, 'conversa', 'conversas')} {data.conversations > data.checked && `verificadas, as maiores de ${formatNumber(data.conversations, 0)} do alerta, `}
            {data.matched === 1 ? 'tem' : 'têm'} registro no firewall.
            {data.total_rows > data.rows.length && ` Mostrando ${data.rows.length} de ${data.total_rows} combinações.`}
          </p>
        </>
      )}
    </div>
  );
}
