import { formatNumber } from './charts';

const UNITS = ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];

export function formatBytes(value) {
  if (value == null) return '–';
  let v = value;
  let i = 0;
  while (v >= 1000 && i < UNITS.length - 1) {
    v /= 1000;
    i += 1;
  }
  return `${formatNumber(v, v < 10 && i ? 1 : 0)} ${UNITS[i]}`;
}
