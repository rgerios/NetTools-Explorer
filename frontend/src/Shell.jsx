import React, { useEffect, useMemo, useState } from 'react';
import { Bell, CornerDownLeft, FileDiff, HardDrive, Menu, Moon, Network, Router, Search, Server, Shield, Sparkles, Sun, Wifi, X } from 'lucide-react';
import { BinaryRain, reducedMotion } from './effects';

const TILES = [
  { Icon: Network, left: '66%', top: '26%', size: 190, blur: 2.5, opacity: 0.85, d: 18, r: 0 },
  { Icon: Server, left: '7%', top: '10%', size: 140, blur: 2, opacity: 0.8, d: 16, r: -4 },
  { Icon: Router, left: '22%', top: '62%', size: 104, blur: 1.5, opacity: 0.75, d: 20, r: 3 },
  { Icon: Wifi, left: '84%', top: '7%', size: 70, blur: 1, opacity: 0.6, d: 14, r: 5 },
  { Icon: Shield, left: '12%', top: '80%', size: 60, blur: 1, opacity: 0.55, d: 15, r: -6 },
  { Icon: HardDrive, left: '86%', top: '72%', size: 86, blur: 2, opacity: 0.6, d: 22, r: -3 },
  { Icon: Search, left: '38%', top: '9%', size: 50, blur: 0.5, opacity: 0.6, d: 13, r: 2 },
];

export function LoginBackdrop() {
  return (
    <div className="login-backdrop" aria-hidden="true">
      <BinaryRain />
      {TILES.map(({ Icon, size, d, r, blur, ...t }, i) => (
        <span
          key={t.left}
          className="login-tile"
          style={{ left: t.left, top: t.top, opacity: t.opacity, width: size, height: size, filter: `blur(${blur}px)`, animationDelay: `${-i * 3}s`, '--d': `${d}s`, '--r': `${r}deg` }}
        >
          <Icon style={{ width: size * 0.48, height: size * 0.48 }} strokeWidth={1.4} />
        </span>
      ))}
      <div className="login-vignette" />
    </div>
  );
}

const ICON_BTN =
  'relative w-9 h-9 grid place-items-center rounded-full border border-slate-200 dark:border-slate-700 text-slate-500 dark:text-slate-300 hover:text-emerald-600 dark:hover:text-emerald-300 hover:border-emerald-400 transition';

export function ThemeButton({ theme, onToggle, className = '' }) {
  const label = theme === 'dark' ? 'Mudar para tema claro' : 'Mudar para tema escuro';
  return (
    <button onClick={onToggle} className={`${ICON_BTN} ${className}`} title={label} aria-label={label}>
      {theme === 'dark' ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4" />}
    </button>
  );
}

function ChangesPanel({ changes, onSelect, onClose }) {
  return (
    <div className="absolute top-full right-0 mt-2 w-80 max-w-[calc(100vw-1.5rem)] max-h-96 overflow-y-auto bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl shadow-2xl animate-view">
      <div className="px-4 py-3 border-b border-slate-100 dark:border-slate-700/60 flex items-center justify-between">
        <span className="eyebrow">Mudanças de configuração</span>
        <button onClick={onClose} aria-label="Fechar" className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200">
          <X className="w-3.5 h-3.5" />
        </button>
      </div>
      {changes.length === 0 && <div className="p-5 text-xs text-slate-500 dark:text-slate-400 text-center">Nenhuma mudança de configuração registrada ainda.</div>}
      <div className="divide-y divide-slate-100 dark:divide-slate-700/60">
        {changes.map((c) => (
          <button key={c.snapshot_id} onClick={() => onSelect(c)} className="w-full text-left px-4 py-3 hover:bg-emerald-50 dark:hover:bg-emerald-500/10 transition flex items-start gap-2.5">
            <FileDiff className="w-3.5 h-3.5 text-amber-500 mt-0.5 shrink-0" />
            <span className="min-w-0">
              <span className="block text-xs font-semibold text-slate-800 dark:text-slate-100 truncate">{c.switch_name}</span>
              <span className="block text-[11px] text-slate-500 dark:text-slate-400">
                {c.snapshot_date}, <span className="text-emerald-600 dark:text-emerald-400 font-mono">+{c.lines_added}</span>{' '}
                <span className="text-rose-600 dark:text-rose-400 font-mono">−{c.lines_removed}</span> linhas
              </span>
            </span>
          </button>
        ))}
      </div>
    </div>
  );
}

export function TopBar({ onMenu, menuOpen, group, page, criticalCount, onAlerts, onSearch, changes, unread, changesOpen, onToggleChanges, onSelectChange, effectsOn, onToggleEffects, theme, onToggleTheme }) {
  const effectsLabel = effectsOn ? 'Desligar efeitos de fundo e do mouse' : `Ligar efeitos de fundo e do mouse${reducedMotion() ? ' (este computador pede menos animações, por isso começam desligados)' : ''}`;
  return (
    <header className="brand-topline sticky top-0 z-30 h-16 px-3 sm:px-5 lg:px-7 flex items-center gap-1.5 sm:gap-2.5 border-b border-slate-200 dark:border-slate-700 bg-white/85 dark:bg-slate-900/85 backdrop-blur-md">
      <button onClick={onMenu} className={`${ICON_BTN} lg:hidden shrink-0`} aria-label="Abrir menu" aria-expanded={menuOpen} aria-controls="menu">
        <Menu className="w-4 h-4" />
      </button>
      <nav aria-label="Localização" className="mr-auto min-w-0 truncate text-sm">
        <span className="hidden sm:inline text-slate-500 dark:text-slate-400">{group}</span>
        <span className="hidden sm:inline mx-2 text-slate-300 dark:text-slate-600">/</span>
        <span className="font-semibold text-slate-900 dark:text-white">{page}</span>
      </nav>
      <button onClick={onSearch} aria-label="Buscar" className="shrink-0 flex items-center justify-center gap-2 h-9 w-9 sm:w-auto sm:px-3.5 rounded-full border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-500 dark:text-slate-300 hover:border-emerald-400 transition">
        <Search className="w-3.5 h-3.5" /> <span className="hidden sm:inline">Buscar</span>
        <kbd className="hidden md:inline ml-1 px-1.5 rounded border border-slate-200 dark:border-slate-600 text-[10px] font-mono">Ctrl K</kbd>
      </button>
      {criticalCount > 0 && (
        <button onClick={onAlerts} aria-label={`${criticalCount} ${criticalCount === 1 ? 'problema crítico' : 'problemas críticos'}`} className="shrink-0 flex items-center gap-2 h-9 px-3 sm:px-3.5 rounded-full border border-rose-300 dark:border-rose-500/40 bg-rose-50 dark:bg-rose-500/15 text-xs font-semibold text-rose-700 dark:text-rose-200 hover:shadow-[0_0_16px_-3px_rgb(244_63_94/0.7)] transition">
          <span className="glow-dot" style={{ '--c': 'var(--viz-critical)' }} />
          {criticalCount} <span className="hidden sm:inline">{criticalCount === 1 ? 'crítico' : 'críticos'}</span>
        </button>
      )}
      <div className="relative">
        <button onClick={onToggleChanges} className={ICON_BTN} title="Mudanças de configuração" aria-label="Mudanças de configuração" aria-expanded={changesOpen}>
          <Bell className="w-4 h-4" />
          {unread > 0 && <span className="absolute -top-1 -right-1 min-w-4 h-4 px-1 rounded-full bg-rose-600 text-white text-[9px] font-bold grid place-items-center">{unread > 9 ? '9+' : unread}</span>}
        </button>
        {changesOpen && <ChangesPanel changes={changes} onSelect={onSelectChange} onClose={onToggleChanges} />}
      </div>
      <button onClick={onToggleEffects} className={`${ICON_BTN} hidden sm:grid shrink-0 ${effectsOn ? '!text-emerald-600 dark:!text-emerald-300' : ''}`} title={effectsLabel} aria-label={effectsLabel} aria-pressed={effectsOn}>
        <Sparkles className="w-4 h-4" />
      </button>
      <ThemeButton theme={theme} onToggle={onToggleTheme} />
    </header>
  );
}

const plain = (text) => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

/** Ctrl+K search over screens and switches. Items: { id, label, hint, icon, run }. */
export function CommandPalette({ items, onClose }) {
  const [query, setQuery] = useState('');
  const [cursor, setCursor] = useState(0);
  const found = useMemo(() => {
    const words = plain(query).split(/\s+/);
    return items.filter((i) => words.every((w) => plain(`${i.label} ${i.hint}`).includes(w))).slice(0, 12);
  }, [items, query]);
  useEffect(() => setCursor(0), [query]);

  const run = (item) => {
    if (!item) return;
    onClose();
    item.run();
  };
  const onKeyDown = (e) => {
    if (e.key === 'Escape') onClose();
    else if (e.key === 'Enter') run(found[cursor]);
    else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      setCursor((c) => (c + (e.key === 'ArrowDown' ? 1 : -1) + found.length) % Math.max(1, found.length));
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-950/50 backdrop-blur-sm flex items-start justify-center p-4 pt-[14vh]" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label="Buscar" onClick={(e) => e.stopPropagation()} onKeyDown={onKeyDown} className="nt-card w-full max-w-lg rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 overflow-hidden animate-view">
        <div className="flex items-center gap-3 px-4 border-b border-slate-200 dark:border-slate-700">
          <Search className="w-4 h-4 text-emerald-500 shrink-0" />
          <input autoFocus value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Tela, switch, IP ou localidade" aria-label="Buscar" className="flex-1 bg-transparent py-4 text-sm focus:outline-none" />
        </div>
        <ul className="p-2 max-h-[50vh] overflow-y-auto">
          {found.map((item, i) => (
            <li key={item.id}>
              <button
                onClick={() => run(item)}
                onMouseMove={() => setCursor(i)}
                className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-left text-[13px] ${i === cursor ? 'bg-emerald-50 dark:bg-emerald-500/15' : ''}`}
              >
                <item.icon className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
                <span className="font-semibold text-slate-900 dark:text-white truncate">{item.label}</span>
                <span className="ml-auto text-[11px] text-slate-500 dark:text-slate-400 truncate">{item.hint}</span>
                {i === cursor && <CornerDownLeft className="w-3.5 h-3.5 text-slate-400 shrink-0" />}
              </button>
            </li>
          ))}
          {found.length === 0 && <li className="py-8 text-center text-xs text-slate-500 dark:text-slate-400">Nada encontrado.</li>}
        </ul>
      </div>
    </div>
  );
}
