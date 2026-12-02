const INTEGER_FORMATTER = new Intl.NumberFormat('ar-EG-u-nu-latn', {
  maximumFractionDigits: 0,
});

const NUMBER_FORMATTER = new Intl.NumberFormat('ar-EG-u-nu-latn', {
  maximumFractionDigits: 2,
});

const DATE_FORMATTER = new Intl.DateTimeFormat('ar-EG-u-nu-latn', {
  year: 'numeric',
  month: 'short',
  day: 'numeric',
});

const DATE_TIME_FORMATTER = new Intl.DateTimeFormat('ar-EG-u-nu-latn', {
  year: 'numeric',
  month: 'short',
  day: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
});

/** Format an EGP property price with tabular-friendly Latin digits or return an Arabic inquiry label. */
export function formatPrice(price?: number | null): string {
  if (price === null || price === undefined || !Number.isFinite(price) || price <= 0) {
    return 'السعر عند الاستفسار';
  }
  return `${INTEGER_FORMATTER.format(Math.round(price))} ج.م`;
}

/** Format price per square meter in EGP. */
export function formatPricePerSqm(ppsqm?: number | null): string {
  if (ppsqm === null || ppsqm === undefined || !Number.isFinite(ppsqm) || ppsqm <= 0) {
    return 'غير محدد';
  }
  return `${INTEGER_FORMATTER.format(Math.round(ppsqm))} ج.م / م²`;
}

/** Format a numeric metric cleanly with up to 2 fractional digits. */
export function formatNumber(val: number): string {
  if (!Number.isFinite(val)) {
    return '0';
  }
  return NUMBER_FORMATTER.format(val);
}

/** Format an ISO-8601 date string in localized Arabic. */
export function formatDate(iso?: string | null, includeTime = false): string {
  if (!iso) {
    return '—';
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return '—';
  }
  return includeTime ? DATE_TIME_FORMATTER.format(date) : DATE_FORMATTER.format(date);
}

/**
 * Validate and normalize an external listing URL.
 * Permits only http/https schemes and rejects unsafe schemes or generic /search?q= fallback links.
 */
export function safeHttpUrl(url?: string | null): string | null {
  if (!url || typeof url !== 'string') {
    return null;
  }
  const trimmed = url.trim();
  if (!trimmed) {
    return null;
  }

  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    return null;
  }

  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    return null;
  }

  if (!parsed.hostname) {
    return null;
  }

  const pathname = parsed.pathname.toLowerCase();
  const isGenericSearchPath =
    pathname === '/search' ||
    (pathname.endsWith('/search') && (parsed.searchParams.has('q') || parsed.searchParams.has('query')));

  if (isGenericSearchPath) {
    return null;
  }

  return parsed.toString();
}
