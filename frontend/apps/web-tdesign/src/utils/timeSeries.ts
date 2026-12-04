import type { YearMonthRecord } from '#/utils/types';

import { calcGrowthPercent } from '#/utils/format';
import { toMonthKey } from '#/utils/period';

export function groupSumBy<T, K>(
  items: T[],
  keyFn: (item: T) => K,
  valueFn: (item: T) => number,
): Map<K, number> {
  return items.reduce((totals, item) => {
    const key = keyFn(item);
    totals.set(key, (totals.get(key) ?? 0) + valueFn(item));
    return totals;
  }, new Map<K, number>());
}

export function sortByYearMonth<T extends YearMonthRecord>(items: T[]): T[] {
  return items.toSorted((a, b) =>
    a.year === b.year ? a.month - b.month : a.year - b.year,
  );
}

export function getLatestYearMonth<T extends YearMonthRecord>(
  items: T[],
): null | YearMonthRecord {
  return items.reduce<null | YearMonthRecord>((latest, { month, year }) => {
    const isNewer =
      !latest ||
      year > latest.year ||
      (year === latest.year && month > latest.month);
    return isNewer ? { month, year } : latest;
  }, null);
}

export function maxMonthByYear<T extends YearMonthRecord>(
  items: T[],
): Map<number, number> {
  return items.reduce((maxMonths, { month, year }) => {
    maxMonths.set(year, Math.max(maxMonths.get(year) ?? 0, month));
    return maxMonths;
  }, new Map<number, number>());
}

/** 以 endYear-endMonth 为窗口末尾，连续 n 个月（含末尾月）的 YYYY-MM 列表，升序 */
export function getLastNMonthKeysEndingAt(
  endYear: number,
  endMonth: number,
  n: number,
): string[] {
  const keys: string[] = [];
  for (let offset = n - 1; offset >= 0; offset -= 1) {
    const date = new Date(endYear, endMonth - 1 - offset, 1);
    keys.push(toMonthKey(date.getFullYear(), date.getMonth() + 1));
  }
  return keys;
}

export function calcYoyByKey(
  key: string,
  map: Map<string, number>,
  getPriorKey: (key: string) => string,
): null | number {
  const current = map.get(key) ?? 0;
  return calcGrowthPercent(current, map.get(getPriorKey(key)) ?? null);
}

export function sumByYear<T extends YearMonthRecord>(
  items: T[],
  valueFn: (item: T) => number,
): Map<number, number> {
  return groupSumBy(items, (item) => item.year, valueFn);
}

/** 对 year 的 1..maxMonth 从月度 Map（YYYY-MM → 数值）累加；缺失月份按 0 */
export function sumMonthsUpTo(
  monthlyMap: Map<string, number>,
  year: number,
  maxMonth: number,
): number {
  let total = 0;
  for (let month = 1; month <= maxMonth; month += 1) {
    total += monthlyMap.get(toMonthKey(year, month)) ?? 0;
  }
  return total;
}
