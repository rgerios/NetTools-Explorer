import React, { useEffect, useState } from 'react';
import { ChartHint, Legend, TimeSeries } from './charts';
import { Panel, Segmented } from './ui';

const LINES = {
  in: { key: 'in_mbps', label: 'Entrada', color: 'var(--viz-1)' },
  out: { key: 'out_mbps', label: 'Saída', color: 'var(--viz-2)' },
};
const PERIODS = [
  { value: 1, label: '1h' },
  { value: 24, label: '24h' },
  { value: 168, label: '7 dias' },
  { value: 720, label: '30 dias' },
];

/** `onUsage(filter)` opens who used the link in the selected interval.
 *  Traffic of one interface. With one direction selected, shows what is usual for each hour. */
export default function LinkChart({ interfaceId, name, place, authFetch, onUsage, direction = 'both' }) {
  const [hours, setHours] = useState(24);
  const [side, setSide] = useState(direction);
  const [data, setData] = useState(null);

  useEffect(() => setSide(direction), [interfaceId, direction]);
  useEffect(() => {
    let active = true;
    const load = async () => {
      const res = await authFetch(`/api/sflow/interfaces/${interfaceId}/series?hours=${hours}`);
      if (active && res.ok) setData(await res.json());
    };
    load();
    const timer = setInterval(load, 60000);
    return () => {
      active = false;
      clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [interfaceId, hours]);

  const lines = side === 'both' ? [LINES.in, LINES.out] : [LINES[side]];
  const band = side !== 'both' && data?.learned ? { expected: `${side}_expected`, limit: `${side}_limit` } : null;
  const days = data?.data_since ? Math.floor((Date.now() - new Date(`${data.data_since}Z`)) / 86400000) : 0;

  return (
    <Panel
      title={`Uso de ${name}`}
      hint={`${place}, média em Mbit/s medida pelos contadores`}
      action={
        <div className="flex flex-wrap items-center gap-3">
          <Segmented options={[{ value: 'both', label: 'Ambos' }, { value: 'in', label: 'Entrada' }, { value: 'out', label: 'Saída' }]} value={side} onChange={setSide} />
          <Segmented options={PERIODS} value={hours} onChange={setHours} />
        </div>
      }
    >
      <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
        <Legend items={[...lines, ...(band ? [{ label: 'Normal para o horário', color: 'var(--viz-neutral)' }] : [])]} />
        {data && !data.learned && (
          <span className="text-xs text-slate-500 dark:text-slate-400">
            Em aprendizado: {days} de {data.learning_days} dias
          </span>
        )}
        {data?.learned && !band && <span className="text-xs text-slate-500 dark:text-slate-400">Escolha entrada ou saída para comparar com o normal</span>}
      </div>
      {data ? <TimeSeries data={data.series} lines={lines} band={band} bucketSeconds={data.bucket_seconds} unit=" Mbit/s" onRange={onUsage && ((from, to) => onUsage({ interfaceId, direction: side, start: from, end: to }))} /> : <div className="h-[230px]" />}
      <ChartHint>{onUsage && 'Arraste sobre um pico para ampliar e ver quem usou o link.'}</ChartHint>
    </Panel>
  );
}
