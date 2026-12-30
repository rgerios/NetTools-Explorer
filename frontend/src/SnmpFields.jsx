import React, { useState } from 'react';
import { CheckCircle2, AlertTriangle } from 'lucide-react';
import { errorText } from './errors';
import { BTN, Segmented } from './ui';

const INPUT = 'w-full bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm';
const VERSIONS = [{ value: '', label: 'Não usar' }, { value: '2c', label: 'v2c' }, { value: '3', label: 'v3' }];
const AUTH = [['', 'Sem autenticação'], ['sha', 'SHA'], ['sha256', 'SHA-256'], ['sha512', 'SHA-512'], ['md5', 'MD5']];
const PRIV = [['', 'Sem criptografia'], ['aes', 'AES-128'], ['aes256', 'AES-256'], ['des', 'DES']];
const SECRETS = ['snmp_community', 'snmp_auth_password', 'snmp_priv_password'];

export const BLANK_SNMP = {
  snmp_version: '',
  snmp_port: 161,
  snmp_community: '',
  snmp_username: '',
  snmp_auth_protocol: 'sha',
  snmp_auth_password: '',
  snmp_priv_protocol: 'aes',
  snmp_priv_password: '',
};

export function snmpFromSwitch(sw) {
  if (!sw.snmp_version) return { ...BLANK_SNMP };
  const v3 = sw.snmp_version === '3';
  return {
    ...BLANK_SNMP,
    snmp_version: sw.snmp_version,
    snmp_port: sw.snmp_port || 161,
    snmp_username: sw.snmp_username || '',
    snmp_auth_protocol: v3 ? sw.snmp_auth_protocol || '' : BLANK_SNMP.snmp_auth_protocol,
    snmp_priv_protocol: v3 ? sw.snmp_priv_protocol || '' : BLANK_SNMP.snmp_priv_protocol,
  };
}

// Only what the chosen version uses; an empty password means "keep the saved one".
export function snmpPayload(form) {
  const v = form.snmp_version;
  const out = Object.fromEntries(Object.keys(BLANK_SNMP).map((k) => [k, null]));
  if (!v) return out;
  out.snmp_version = v;
  out.snmp_port = Number(form.snmp_port) || 161;
  if (v === '2c') out.snmp_community = form.snmp_community || null;
  else {
    out.snmp_username = form.snmp_username || null;
    out.snmp_auth_protocol = form.snmp_auth_protocol || null;
    out.snmp_auth_password = (form.snmp_auth_protocol && form.snmp_auth_password) || null;
    out.snmp_priv_protocol = (form.snmp_auth_protocol && form.snmp_priv_protocol) || null;
    out.snmp_priv_password = (out.snmp_priv_protocol && form.snmp_priv_password) || null;
  }
  return out;
}

export default function SnmpFields({ form, setForm, saved, authFetch, api }) {
  const [testing, setTesting] = useState(false);
  const [result, setResult] = useState(null);
  const v = form.snmp_version;
  // Same version as registered: the passwords may stay empty.
  const keep = saved?.snmp_version === v;
  const set = (key) => (e) => {
    setResult(null);
    setForm({ ...form, [key]: e.target.value });
  };
  const secret = (key, label) => (
    <input
      type="password"
      autoComplete="new-password"
      aria-label={label}
      placeholder={keep ? `${label} (deixe em branco para manter)` : label}
      value={form[key]}
      onChange={set(key)}
      className={INPUT}
    />
  );

  const test = async () => {
    setTesting(true);
    setResult(null);
    try {
      const res = await authFetch(`${api}/switches/snmp/test`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...snmpPayload(form), ip_address: form.ip_address, vendor: form.vendor, switch_id: saved?.id ?? null }),
      });
      setResult(res.ok ? await res.json() : { error: await errorText(res, 'Não foi possível testar.') });
    } catch {
      setResult({ error: 'Sem resposta do servidor.' });
    }
    setTesting(false);
  };

  return (
    <fieldset className="space-y-2 pt-3 border-t border-slate-200 dark:border-slate-700">
      <div className="flex items-center justify-between gap-2">
        <legend className="text-sm font-semibold text-slate-800 dark:text-slate-100 float-left">SNMP (opcional)</legend>
        <Segmented
          options={VERSIONS}
          value={v}
          onChange={(x) => {
            setResult(null);
            setForm({ ...form, snmp_version: x, ...Object.fromEntries(SECRETS.map((k) => [k, ''])) });
          }}
        />
      </div>
      <p className="text-[11px] text-slate-500 dark:text-slate-400">
        Traz o que o SSH não coleta: fontes, ventoinhas, temperatura, PoE, SFP, LACP, erros por porta e tabela ARP. Use uma credencial só de leitura.
      </p>

      {v && (
        <>
          <div className="grid grid-cols-[1fr_6rem] gap-2">
            {v === '2c' ? secret('snmp_community', 'Community') : <input aria-label="Usuário SNMP" placeholder="Usuário SNMP" value={form.snmp_username} onChange={set('snmp_username')} className={INPUT} />}
            <input type="number" min="1" max="65535" aria-label="Porta UDP" title="Porta UDP" value={form.snmp_port} onChange={set('snmp_port')} className={INPUT} />
          </div>
          {v === '2c' && <p className="text-[11px] text-slate-500 dark:text-slate-400">No v2c a community passa pela rede sem criptografia. Prefira v3 quando o switch permitir.</p>}
          {v === '3' && (
            <>
              <div className="grid grid-cols-[9rem_1fr] gap-2">
                <select aria-label="Autenticação" value={form.snmp_auth_protocol} onChange={set('snmp_auth_protocol')} className={INPUT}>
                  {AUTH.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
                {form.snmp_auth_protocol && secret('snmp_auth_password', 'Senha de autenticação')}
              </div>
              {form.snmp_auth_protocol && (
                <div className="grid grid-cols-[9rem_1fr] gap-2">
                  <select aria-label="Criptografia" value={form.snmp_priv_protocol} onChange={set('snmp_priv_protocol')} className={INPUT}>
                    {PRIV.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                  </select>
                  {form.snmp_priv_protocol && secret('snmp_priv_password', 'Senha de criptografia')}
                </div>
              )}
            </>
          )}
          <button type="button" disabled={testing || !form.ip_address} onClick={test} className={BTN.ghost}>
            {testing ? 'Testando…' : 'Testar SNMP'}
          </button>
          <div aria-live="polite">
            {result?.error && (
              <p className="flex gap-1.5 text-xs text-rose-700 dark:text-rose-300"><AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />{result.error}</p>
            )}
            {result?.found && (
              <div className="rounded-xl bg-emerald-50 dark:bg-emerald-500/10 p-3 text-xs text-emerald-800 dark:text-emerald-200 space-y-1.5">
                <div className="font-semibold flex items-center gap-1.5"><CheckCircle2 className="w-3.5 h-3.5" />{result.system_name || 'O switch'} respondeu</div>
                <dl className="grid grid-cols-2 gap-x-4 gap-y-0.5">
                  {result.found.map((f) => (
                    <div key={f.name} className={`flex justify-between ${f.count ? '' : 'opacity-60'}`}><dt>{f.name}</dt><dd className="font-mono">{f.count || 'não informa'}</dd></div>
                  ))}
                </dl>
              </div>
            )}
          </div>
        </>
      )}
    </fieldset>
  );
}
