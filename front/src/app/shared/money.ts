/** Scale for prices stored as integers. EUR cents = 100, TND millimes = 1000. */

const FACTOR_BY_CODE: Record<string, number> = {
  TND: 1000,
  BHD: 1000,
  KWD: 1000,
  OMR: 1000,
  JPY: 1,
  KRW: 1,
};

export function minorUnitFactor(currencyCode: string | null | undefined): number {
  const code = (currencyCode || '').trim().toUpperCase();
  return FACTOR_BY_CODE[code] ?? 100;
}

export function minorFractionDigits(currencyCode: string | null | undefined): number {
  const factor = minorUnitFactor(currencyCode);
  if (factor >= 1000) return 3;
  if (factor <= 1) return 0;
  return 2;
}

export function minorToMajor(minor: number, currencyCode?: string | null): number {
  return (minor || 0) / minorUnitFactor(currencyCode);
}

export function majorToMinor(major: number, currencyCode?: string | null): number {
  return Math.round((major || 0) * minorUnitFactor(currencyCode));
}

export function minorInputStep(currencyCode?: string | null): string {
  const digits = minorFractionDigits(currencyCode);
  if (digits <= 0) return '1';
  if (digits >= 3) return '0.001';
  return '0.01';
}
