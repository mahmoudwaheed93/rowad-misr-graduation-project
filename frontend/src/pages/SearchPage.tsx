import { useMemo, useState, type FormEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  AlertCircle,
  Building2,
  Filter,
  MapPin,
  RotateCcw,
  Search,
  SlidersHorizontal,
  X,
} from 'lucide-react';
import { ApiError, api } from '../api/client';
import CompareBar from '../components/CompareBar';
import PropertyCard from '../components/PropertyCard';
import PropertyModal from '../components/PropertyModal';
import { formatNumber } from '../lib/format';
import { useAppStore } from '../store/useAppStore';
import type { Property, SearchRequest } from '../types';

const QUICK_DISTRICTS = [
  'التجمع الخامس',
  'الشيخ زايد',
  '6 أكتوبر',
  'المعادي',
  'العاصمة الإدارية',
  'مدينتي',
  'الساحل الشمالي',
] as const;

function normalizeLocationToken(value: string): string {
  return value
    .trim()
    .toLowerCase()
    .replace(/[\u064B-\u065F\u0670\u0640]/g, '')
    .replace(/[أإآ]/g, 'ا')
    .replace(/ى/g, 'ي')
    .replace(/ة/g, 'ه')
    .replace(/\s+/g, ' ');
}

const BARE_LOCATION_NAMES = new Set<string>(
  [
    ...QUICK_DISTRICTS,
    'مدينة نصر',
    'القاهرة الجديدة',
    'مصر الجديدة',
    'هليوبوليس',
    'هيليوبوليس',
    'المهندسين',
    'الدقي',
    'الزمالك',
    'الرحاب',
    'الشروق',
    'حدائق الاهرام',
    'حدائق اكتوبر',
    'فيصل',
    'الهرم',
    'الجيزة',
    'الاسكندرية',
    'شبرا',
    'المقطم',
    'العبور',
    'بدر',
    'العين السخنة',
    'الساحل',
    'الجونة',
    'الغردقة',
    'القاهرة',
    'التجمع',
    'زايد',
    'اكتوبر',
    '6 اكتوبر',
    'السادس من اكتوبر',
    'العاصمة الادارية الجديدة',
    'مستقبل سيتي',
    'مدينة المستقبل',
    'nasr city',
    'new cairo',
    'fifth settlement',
    '5th settlement',
    'heliopolis',
    'maadi',
    'zamalek',
    'dokki',
    'mohandessin',
    'mohandiseen',
    'rehab',
    'rehab city',
    'madinaty',
    'sheikh zayed',
    'zayed',
    'october',
    '6th of october',
    '6th october',
    'new administrative capital',
    'new capital',
    'north coast',
    'sahel',
    'sokhna',
    'ain sokhna',
    'hurghada',
    'el gouna',
    'gouna',
    'giza',
    'alexandria',
    'alex',
    'cairo',
    'mokattam',
    'obour',
    'shorouk',
  ].map(normalizeLocationToken)
);

function isBareLocationQuery(value: string): boolean {
  const normalized = normalizeLocationToken(value);
  return normalized.length > 0 && BARE_LOCATION_NAMES.has(normalized);
}

const DEFAULT_PROPERTY_TYPE_OPTIONS: Array<{ value: string; label: string }> = [
  { value: 'Apartment', label: 'شقة (Apartment)' },
  { value: 'Villa', label: 'فيلا (Villa)' },
  { value: 'Townhouse', label: 'تاون هاوس (Townhouse)' },
  { value: 'Twin House', label: 'توين هاوس (Twin House)' },
  { value: 'Duplex', label: 'دوبلكس (Duplex)' },
  { value: 'Penthouse', label: 'بنتهاوس (Penthouse)' },
  { value: 'Chalet', label: 'شاليه (Chalet)' },
  { value: 'Studio', label: 'استوديو (Studio)' },
];

const PROPERTY_TYPE_LABELS: Record<string, string> = Object.fromEntries(
  DEFAULT_PROPERTY_TYPE_OPTIONS.map((item) => [item.value.toLowerCase(), item.label])
);

const DEFAULT_SOURCES = ['Property Finder', 'Nawy', 'Aqarmap'];
const RESULT_COUNT_OPTIONS = [6, 12, 18, 20] as const;

function composeFallbackQuery(
  rawQuery: string,
  location?: string,
  propertyType?: string
): string {
  const trimmed = rawQuery.trim();
  if (trimmed.length >= 2) {
    return trimmed;
  }

  const parts: string[] = [];
  if (propertyType?.trim()) {
    parts.push(propertyType.trim());
  } else {
    parts.push('عقارات');
  }
  if (location?.trim()) {
    parts.push(`في ${location.trim()}`);
  } else {
    parts.push('في مصر');
  }
  return parts.join(' ');
}

function buildInitialRequest(searchParams: URLSearchParams): {
  initialQueryInput: string;
  initialLocationInput: string;
  initialRequest: SearchRequest;
} {
  const urlQuery = (searchParams.get('q') ?? '').trim();
  const urlLocation = (searchParams.get('location') ?? '').trim();

  const effectiveQuery =
    urlQuery.length >= 2
      ? urlQuery
      : urlLocation.length >= 2
        ? `عقارات في ${urlLocation}`
        : 'عقارات في مصر';

  return {
    initialQueryInput: urlQuery,
    initialLocationInput: urlLocation,
    initialRequest: {
      query: effectiveQuery,
      location_keyword: urlLocation || undefined,
      k: 6,
    },
  };
}

function SearchResultsSkeleton() {
  return (
    <div
      aria-label="جارٍ تحميل نتائج البحث"
      className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5"
    >
      {Array.from({ length: 6 }).map((_, idx) => (
        <div
          key={idx}
          className="aqar-card p-5 space-y-4 animate-pulse"
        >
          <div className="flex items-center justify-between">
            <div className="flex gap-2">
              <div className="h-6 w-16 rounded-full bg-[#EFECE4]" />
              <div className="h-6 w-24 rounded-full bg-[#EFECE4]" />
            </div>
            <div className="flex gap-1.5">
              <div className="h-8 w-8 rounded-xl bg-[#EFECE4]" />
              <div className="h-8 w-8 rounded-xl bg-[#EFECE4]" />
            </div>
          </div>
          <div className="space-y-2">
            <div className="h-5 w-4/5 rounded bg-[#EFECE4]" />
            <div className="h-4 w-1/2 rounded bg-[#EFECE4]" />
          </div>
          <div className="h-12 w-full rounded-xl bg-[#F7F5F0] border border-[#E5DFD3]" />
          <div className="flex gap-4">
            <div className="h-4 w-16 rounded bg-[#EFECE4]" />
            <div className="h-4 w-16 rounded bg-[#EFECE4]" />
            <div className="h-4 w-20 rounded bg-[#EFECE4]" />
          </div>
          <div className="pt-3 border-t border-[#E5DFD3] flex justify-between">
            <div className="h-8 w-28 rounded-xl bg-[#EFECE4]" />
            <div className="h-8 w-20 rounded-xl bg-[#EFECE4]" />
          </div>
        </div>
      ))}
    </div>
  );
}

export function SearchPage() {
  const [searchParams] = useSearchParams();
  const compareCount = useAppStore((state) => state.compareItems.length);

  const [{ initialQueryInput, initialLocationInput, initialRequest }] = useState(() =>
    buildInitialRequest(searchParams)
  );

  const [queryInput, setQueryInput] = useState(initialQueryInput);
  const [locationKeyword, setLocationKeyword] = useState(initialLocationInput);
  const [transactionType, setTransactionType] = useState<'' | 'sale' | 'rent'>(
    initialRequest.transaction_type ?? ''
  );
  const [propertyType, setPropertyType] = useState('');
  const [maxPriceMillions, setMaxPriceMillions] = useState('');
  const [minBedrooms, setMinBedrooms] = useState('');
  const [minArea, setMinArea] = useState('');
  const [selectedSource, setSelectedSource] = useState('');
  const [k, setK] = useState<number>(6);
  const [showAdvancedFilters, setShowAdvancedFilters] = useState(true);
  const [formError, setFormError] = useState<string | null>(null);

  const [activeSearch, setActiveSearch] = useState<SearchRequest>(initialRequest);
  const [modalProperty, setModalProperty] = useState<Property | null>(null);

  const {
    data: searchData,
    isPending,
    isFetching,
    isError,
    error,
    refetch,
  } = useQuery({
    queryKey: ['search', activeSearch],
    queryFn: () => api.search(activeSearch),
    staleTime: 60_000,
    retry: 1,
  });

  const { data: marketStats } = useQuery({
    queryKey: ['market-stats', transactionType || 'sale'],
    queryFn: () => api.getMarketStats(transactionType === 'rent' ? 'rent' : 'sale'),
    staleTime: 5 * 60_000,
    retry: 0,
  });

  const propertyTypeOptions = useMemo(() => {
    const seen = new Set<string>();
    const list: Array<{ value: string; label: string }> = [];

    for (const item of DEFAULT_PROPERTY_TYPE_OPTIONS) {
      seen.add(item.value.toLowerCase());
      list.push(item);
    }

    if (marketStats?.property_types) {
      for (const rawType of Object.keys(marketStats.property_types)) {
        const cleaned = rawType.trim();
        if (!cleaned || cleaned.toLowerCase() === 'unknown') continue;
        const lower = cleaned.toLowerCase();
        if (seen.has(lower)) continue;
        seen.add(lower);
        list.push({
          value: cleaned,
          label: PROPERTY_TYPE_LABELS[lower] ?? cleaned,
        });
      }
    }
    return list;
  }, [marketStats]);

  const sourceOptions = useMemo(() => {
    const seen = new Set<string>();
    const list: string[] = [];

    const candidates = marketStats?.sources
      ? [...Object.keys(marketStats.sources), ...DEFAULT_SOURCES]
      : DEFAULT_SOURCES;

    for (const rawSource of candidates) {
      const cleaned = rawSource.trim();
      if (!cleaned || cleaned.toLowerCase() === 'unknown') continue;
      const lower = cleaned.toLowerCase();
      if (seen.has(lower)) continue;
      seen.add(lower);
      list.push(cleaned);
    }
    return list;
  }, [marketStats]);

  const buildRequestFromInputs = (overrides?: {
    query?: string;
    location?: string;
    transactionType?: '' | 'sale' | 'rent';
    propertyType?: string;
    maxPriceMillions?: string;
    minBedrooms?: string;
    minArea?: string;
    selectedSource?: string;
    k?: number;
  }): SearchRequest | null => {
    setFormError(null);

    const trimmedQuery = (overrides?.query ?? queryInput).trim();
    if (trimmedQuery.length === 1) {
      setFormError('يرجى إدخال حرفين على الأقل في خانة البحث.');
      return null;
    }

    const nextLocation = (overrides?.location ?? locationKeyword).trim();
    const nextTransactionType = overrides?.transactionType ?? transactionType;
    const nextType = overrides?.propertyType ?? propertyType;
    const nextMaxPriceStr = (overrides?.maxPriceMillions ?? maxPriceMillions).trim();
    const nextMinBedStr = (overrides?.minBedrooms ?? minBedrooms).trim();
    const nextMinAreaStr = (overrides?.minArea ?? minArea).trim();
    const nextSource = (overrides?.selectedSource ?? selectedSource).trim();
    const nextK = overrides?.k ?? k;

    let parsedMaxPrice: number | undefined;
    if (nextMaxPriceStr !== '') {
      const numericMillions = Number(nextMaxPriceStr);
      if (!Number.isFinite(numericMillions) || numericMillions <= 0) {
        setFormError(
          nextTransactionType === 'rent'
            ? 'يرجى إدخال قيمة صحيحة للحد الأقصى للإيجار الشهري بالجنيه.'
            : 'يرجى إدخال قيمة صحيحة للحد الأقصى للسعر بالمليون جنيه.'
        );
        return null;
      }
      parsedMaxPrice = Math.round(
        nextTransactionType === 'rent' ? numericMillions : numericMillions * 1_000_000
      );
    }

    let parsedMinBedrooms: number | undefined;
    if (nextMinBedStr !== '') {
      const beds = Number.parseInt(nextMinBedStr, 10);
      if (!Number.isFinite(beds) || beds < 0 || beds > 50) {
        setFormError('يرجى اختيار عدد غرف صالح.');
        return null;
      }
      parsedMinBedrooms = beds;
    }

    let parsedMinArea: number | undefined;
    if (nextMinAreaStr !== '') {
      const area = Number(nextMinAreaStr);
      if (!Number.isFinite(area) || area <= 0) {
        setFormError('يرجى إدخال مساحة دنيا صالحة بالمتر المربع.');
        return null;
      }
      parsedMinArea = area;
    }

    const effectiveQuery = composeFallbackQuery(trimmedQuery, nextLocation, nextType);

    return {
      query: effectiveQuery,
      transaction_type: nextTransactionType || undefined,
      location_keyword: nextLocation || undefined,
      property_type: nextType || undefined,
      max_price: parsedMaxPrice,
      min_bedrooms: parsedMinBedrooms,
      min_area: parsedMinArea,
      sources: nextSource ? [nextSource] : undefined,
      k: nextK,
    };
  };

  const applySearchRequest = (req: SearchRequest) => {
    const isSame = JSON.stringify(req) === JSON.stringify(activeSearch);
    if (isSame) {
      void refetch();
    } else {
      setActiveSearch(req);
    }
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const req = buildRequestFromInputs();
    if (!req) return;
    applySearchRequest(req);
  };

  const handleDistrictChipClick = (district: string) => {
    const nextLocation = locationKeyword.trim() === district ? '' : district;
    setLocationKeyword(nextLocation);
    const shouldClearBareLocation = isBareLocationQuery(queryInput);
    if (shouldClearBareLocation) {
      setQueryInput('');
      setFormError(null);
    }
    const req = buildRequestFromInputs(
      shouldClearBareLocation
        ? { query: '', location: nextLocation }
        : { location: nextLocation }
    );
    if (req) {
      applySearchRequest(req);
    }
  };

  const handleRelaxFilters = () => {
    setPropertyType('');
    setTransactionType('');
    setMaxPriceMillions('');
    setMinBedrooms('');
    setMinArea('');
    setSelectedSource('');
    setFormError(null);
    const req = buildRequestFromInputs({
      propertyType: '',
      transactionType: '',
      maxPriceMillions: '',
      minBedrooms: '',
      minArea: '',
      selectedSource: '',
    });
    if (req) {
      applySearchRequest(req);
    }
  };

  const handleResetAll = () => {
    setQueryInput('');
    setLocationKeyword('');
    setTransactionType('');
    setPropertyType('');
    setMaxPriceMillions('');
    setMinBedrooms('');
    setMinArea('');
    setSelectedSource('');
    setK(6);
    setFormError(null);
    applySearchRequest({
      query: 'عقارات في مصر',
      k: 6,
    });
  };

  const activeFilterChips: Array<{ key: string; label: string; onClear: () => void }> = [];
  if (activeSearch.location_keyword) {
    activeFilterChips.push({
      key: 'location',
      label: `المنطقة: ${activeSearch.location_keyword}`,
      onClear: () => {
        setLocationKeyword('');
        const req = buildRequestFromInputs({ location: '' });
        if (req) applySearchRequest(req);
      },
    });
  }
  if (activeSearch.property_type) {
    const displayType =
      PROPERTY_TYPE_LABELS[activeSearch.property_type.toLowerCase()] ?? activeSearch.property_type;
    activeFilterChips.push({
      key: 'type',
      label: `النوع: ${displayType}`,
      onClear: () => {
        setPropertyType('');
        const req = buildRequestFromInputs({ propertyType: '' });
        if (req) applySearchRequest(req);
      },
    });
  }
  if (activeSearch.transaction_type) {
    activeFilterChips.push({
      key: 'transaction_type',
      label: activeSearch.transaction_type === 'rent' ? 'إيجار شهري' : 'شراء',
      onClear: () => {
        setTransactionType('');
        const req = buildRequestFromInputs({ transactionType: '' });
        if (req) applySearchRequest(req);
      },
    });
  }
  if (activeSearch.max_price != null) {
    activeFilterChips.push({
      key: 'max_price',
      label:
        activeSearch.transaction_type === 'rent'
          ? `حتى ${formatNumber(activeSearch.max_price)} ج.م شهرياً`
          : `حتى ${formatNumber(activeSearch.max_price / 1_000_000)} مليون ج.م`,
      onClear: () => {
        setMaxPriceMillions('');
        const req = buildRequestFromInputs({ maxPriceMillions: '' });
        if (req) applySearchRequest(req);
      },
    });
  }
  if (activeSearch.min_bedrooms != null) {
    activeFilterChips.push({
      key: 'min_bedrooms',
      label:
        activeSearch.min_bedrooms === 0
          ? 'استوديو فأكثر'
          : `${activeSearch.min_bedrooms}+ غرف`,
      onClear: () => {
        setMinBedrooms('');
        const req = buildRequestFromInputs({ minBedrooms: '' });
        if (req) applySearchRequest(req);
      },
    });
  }
  if (activeSearch.min_area != null) {
    activeFilterChips.push({
      key: 'min_area',
      label: `المساحة ≥ ${formatNumber(activeSearch.min_area)} م²`,
      onClear: () => {
        setMinArea('');
        const req = buildRequestFromInputs({ minArea: '' });
        if (req) applySearchRequest(req);
      },
    });
  }
  if (activeSearch.sources && activeSearch.sources.length > 0) {
    activeFilterChips.push({
      key: 'source',
      label: `المصدر: ${activeSearch.sources.join('، ')}`,
      onClear: () => {
        setSelectedSource('');
        const req = buildRequestFromInputs({ selectedSource: '' });
        if (req) applySearchRequest(req);
      },
    });
  }

  const errorDetail =
    error instanceof ApiError
      ? error.detail
      : isError
        ? 'تعذر تنفيذ البحث حالياً، يرجى التحقق من اتصال الخادم والمحاولة مجدداً.'
        : null;

  const properties = searchData?.properties ?? [];

  return (
    <div className={compareCount > 0 ? 'space-y-8 pb-28' : 'space-y-8'}>
      {/* Editorial Hero Search Panel */}
      <section className="aqar-card p-6 sm:p-8 space-y-6 bg-gradient-to-b from-[#FFFFFF] to-[#FAF8F4]">
        <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4">
          <div className="space-y-2 max-w-2xl">
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-[#E9F0EE] text-[#143F3B] border border-[#143F3B]/15">
              <Building2 className="w-3.5 h-3.5" />
              <span>محرك البحث العقاري الدلالي</span>
            </span>
            <h1 className="font-display font-bold text-2xl sm:text-3xl text-[#1C1917] leading-tight">
              ابحث عن عقارك المناسب بثقة ووضوح
            </h1>
            <p className="text-sm sm:text-base text-[#57534E] leading-relaxed">
              تصفّح العقارات المصرية المفهرسة ببيانات موثقة من مصادرها، مع فلاتر دقيقة للمنطقة والميزانية والمساحة.
            </p>
          </div>

          {marketStats && marketStats.total_properties > 0 && (
            <div className="inline-flex items-center gap-3 px-4 py-2.5 rounded-2xl bg-[#EFECE4] border border-[#E5DFD3] text-xs shrink-0 self-start lg:self-auto">
              <div>
                <span className="block text-[#78716C]">
                  {transactionType === 'rent' ? 'وحدات الإيجار المفهرسة' : 'وحدات البيع المفهرسة'}
                </span>
                <span className="tabular-nums font-display font-bold text-base text-[#143F3B]">
                  {formatNumber(marketStats.total_properties)} وحدة
                </span>
              </div>
            </div>
          )}
        </div>

        {/* Search & Filters Form */}
        <form onSubmit={handleSubmit} className="space-y-5" noValidate>
          <div className="flex flex-col sm:flex-row gap-3">
            <div className="relative flex-1">
              <Search
                className="w-4 h-4 text-[#78716C] absolute top-1/2 -translate-y-1/2 start-3.5 pointer-events-none"
                strokeWidth={1.85}
              />
              <input
                type="search"
                aria-label="نص البحث العقاري"
                minLength={2}
                maxLength={500}
                value={queryInput}
                onChange={(e) => {
                  setQueryInput(e.target.value);
                  if (formError) setFormError(null);
                }}
                placeholder="صف ما تبحث عنه، مثل: شقة بإطلالة حديقة أو فيلا قريبة من الخدمات..."
                className="aqar-input ps-10 pe-10 py-3 text-sm"
              />
              {queryInput.length > 0 && (
                <button
                  type="button"
                  onClick={() => {
                    setQueryInput('');
                    setFormError(null);
                  }}
                  aria-label="مسح البحث"
                  className="absolute top-1/2 -translate-y-1/2 end-3 p-1 rounded-full text-[#78716C] hover:text-[#1C1917] hover:bg-[#EFECE4] transition-colors"
                >
                  <X className="w-4 h-4" strokeWidth={2} />
                </button>
              )}
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setShowAdvancedFilters((prev) => !prev)}
                aria-expanded={showAdvancedFilters}
                className="aqar-btn-secondary px-4 py-3 text-sm shrink-0"
              >
                <SlidersHorizontal className="w-4 h-4" />
                <span className="hidden sm:inline">الفلاتر</span>
              </button>

              <button
                type="submit"
                disabled={isFetching}
                className="aqar-btn-primary px-6 py-3 text-sm shrink-0"
              >
                <Search className="w-4 h-4" />
                <span>{isFetching ? 'جارٍ البحث...' : 'بحث'}</span>
              </button>
            </div>
          </div>

          {formError && (
            <div
              role="alert"
              className="flex items-center gap-2 rounded-xl border border-[#9E3B33]/25 bg-[#FBEEEC] px-3.5 py-2.5 text-xs text-[#9E3B33]"
            >
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{formError}</span>
            </div>
          )}

          {/* Quick Egyptian District Chips */}
          <div className="space-y-2">
            <div className="flex items-center gap-1.5 text-xs font-medium text-[#57534E]">
              <MapPin className="w-3.5 h-3.5 text-[#B46440]" />
              <span>مناطق شائعة:</span>
            </div>
            <div className="flex flex-wrap gap-2">
              {QUICK_DISTRICTS.map((district) => {
                const isSelected = locationKeyword.trim() === district;
                return (
                  <button
                    key={district}
                    type="button"
                    onClick={() => handleDistrictChipClick(district)}
                    aria-pressed={isSelected}
                    className={[
                      'px-3 py-1.5 rounded-full text-xs font-medium border transition-colors',
                      isSelected
                        ? 'bg-[#143F3B] text-white border-[#143F3B]'
                        : 'bg-[#FFFFFF] text-[#57534E] border-[#E5DFD3] hover:bg-[#EFECE4] hover:text-[#1C1917]',
                    ].join(' ')}
                  >
                    {district}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Multi-filter Panel */}
          {showAdvancedFilters && (
            <div className="pt-4 border-t border-[#E5DFD3] grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
              <div className="space-y-1.5">
                <label htmlFor="filter-transaction-type" className="block text-xs font-semibold text-[#1C1917]">
                  نوع المعاملة
                </label>
                <select
                  id="filter-transaction-type"
                  value={transactionType}
                  onChange={(e) => setTransactionType(e.target.value as '' | 'sale' | 'rent')}
                  className="aqar-input"
                >
                  <option value="">بيع وإيجار</option>
                  <option value="sale">شراء</option>
                  <option value="rent">إيجار شهري</option>
                </select>
              </div>

              <div className="space-y-1.5">
                <label htmlFor="filter-location" className="block text-xs font-semibold text-[#1C1917]">
                  المنطقة / الحي
                </label>
                <input
                  id="filter-location"
                  type="text"
                  maxLength={120}
                  value={locationKeyword}
                  onChange={(e) => setLocationKeyword(e.target.value)}
                  placeholder="أي منطقة في مصر"
                  className="aqar-input"
                />
              </div>

              <div className="space-y-1.5">
                <label htmlFor="filter-property-type" className="block text-xs font-semibold text-[#1C1917]">
                  نوع العقار
                </label>
                <select
                  id="filter-property-type"
                  value={propertyType}
                  onChange={(e) => setPropertyType(e.target.value)}
                  className="aqar-input"
                >
                  <option value="">جميع الأنواع</option>
                  {propertyTypeOptions.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>

              <div className="space-y-1.5">
                <label htmlFor="filter-max-price" className="block text-xs font-semibold text-[#1C1917]">
                  {transactionType === 'rent' ? 'الحد الأقصى للإيجار الشهري (ج.م)' : 'الحد الأقصى للسعر (مليون ج.م)'}
                </label>
                <input
                  id="filter-max-price"
                  type="number"
                  min={transactionType === 'rent' ? '50000' : '0.1'}
                  step={transactionType === 'rent' ? '5000' : '0.5'}
                  value={maxPriceMillions}
                  onChange={(e) => setMaxPriceMillions(e.target.value)}
                  placeholder={transactionType === 'rent' ? 'ج.م شهرياً' : 'بدون حد أقصى'}
                  className="aqar-input tabular-nums"
                />
              </div>

              <div className="space-y-1.5">
                <label htmlFor="filter-min-bedrooms" className="block text-xs font-semibold text-[#1C1917]">
                  الحد الأدنى لغرف النوم
                </label>
                <select
                  id="filter-min-bedrooms"
                  value={minBedrooms}
                  onChange={(e) => setMinBedrooms(e.target.value)}
                  className="aqar-input tabular-nums"
                >
                  <option value="">أي عدد غرف</option>
                  <option value="0">استوديو فأكثر</option>
                  <option value="1">1+ غرفة</option>
                  <option value="2">2+ غرف</option>
                  <option value="3">3+ غرف</option>
                  <option value="4">4+ غرف</option>
                  <option value="5">5+ غرف</option>
                </select>
              </div>

              <div className="space-y-1.5">
                <label htmlFor="filter-min-area" className="block text-xs font-semibold text-[#1C1917]">
                  الحد الأدنى للمساحة (م²)
                </label>
                <input
                  id="filter-min-area"
                  type="number"
                  min="10"
                  step="10"
                  value={minArea}
                  onChange={(e) => setMinArea(e.target.value)}
                  placeholder="بدون حد أدنى"
                  className="aqar-input tabular-nums"
                />
              </div>

              <div className="space-y-1.5">
                <label htmlFor="filter-source" className="block text-xs font-semibold text-[#1C1917]">
                  المصدر (اختياري)
                </label>
                <select
                  id="filter-source"
                  value={selectedSource}
                  onChange={(e) => setSelectedSource(e.target.value)}
                  className="aqar-input"
                >
                  <option value="">جميع المصادر</option>
                  {sourceOptions.map((src) => (
                    <option key={src} value={src}>
                      {src}
                    </option>
                  ))}
                </select>
              </div>

              <div className="space-y-1.5">
                <label htmlFor="filter-k" className="block text-xs font-semibold text-[#1C1917]">
                  عدد النتائج المعروضة
                </label>
                <select
                  id="filter-k"
                  value={k}
                  onChange={(e) => setK(Number(e.target.value))}
                  className="aqar-input tabular-nums"
                >
                  {RESULT_COUNT_OPTIONS.map((count) => (
                    <option key={count} value={count}>
                      {count} نتائج
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex items-end">
                <button
                  type="button"
                  onClick={handleResetAll}
                  className="aqar-btn-secondary w-full px-4 py-2.5 text-xs text-[#57534E]"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  <span>إعادة ضبط الفلاتر</span>
                </button>
              </div>
            </div>
          )}
        </form>
      </section>

      {/* Active Filter Summary & Result Count */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="font-display font-bold text-lg text-[#1C1917]">نتائج البحث</h2>
            {!isPending && !isError && (
              <span className="tabular-nums inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-[#EFECE4] text-[#1C1917] border border-[#E5DFD3]">
                {formatNumber(properties.length)} وحدة
              </span>
            )}
            {searchData?.cached && (
              <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-[#E9F0EE] text-[#143F3B]">
                نتائج مخزنة مؤقتاً
              </span>
            )}
            {isFetching && !isPending && (
              <span className="text-xs text-[#78716C]">جارٍ تحديث النتائج...</span>
            )}
          </div>

          {activeFilterChips.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <Filter className="w-3.5 h-3.5 text-[#78716C]" />
              {activeFilterChips.map((chip) => (
                <button
                  key={chip.key}
                  type="button"
                  onClick={chip.onClear}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs bg-[#FFFFFF] border border-[#E5DFD3] text-[#57534E] hover:border-[#B46440] hover:text-[#1C1917] transition-colors"
                >
                  <span>{chip.label}</span>
                  <X className="w-3 h-3" />
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Error State */}
        {errorDetail && (
          <div
            role="alert"
            className="rounded-2xl border border-[#9E3B33]/25 bg-[#FBEEEC] p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4"
          >
            <div className="flex items-start gap-3">
              <AlertCircle className="w-5 h-5 text-[#9E3B33] shrink-0 mt-0.5" />
              <div className="space-y-1">
                <h3 className="font-display font-bold text-sm text-[#9E3B33]">
                  تعذر جلب نتائج البحث
                </h3>
                <p className="text-xs text-[#57534E] leading-relaxed">{errorDetail}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => void refetch()}
              className="aqar-btn-secondary px-4 py-2 text-xs shrink-0"
            >
              إعادة المحاولة
            </button>
          </div>
        )}

        {/* Loading Skeleton */}
        {isPending && <SearchResultsSkeleton />}

        {/* Honest Empty State */}
        {!isPending && !isError && properties.length === 0 && (
          <div className="aqar-card p-8 sm:p-10 text-center space-y-4 max-w-2xl mx-auto">
            <div className="w-12 h-12 rounded-2xl bg-[#EFECE4] text-[#57534E] flex items-center justify-center mx-auto">
              <Search className="w-6 h-6" strokeWidth={1.75} />
            </div>
            <div className="space-y-1.5">
              <h3 className="font-display font-bold text-lg text-[#1C1917]">
                لم نعثر على عقارات مطابقة تماماً لهذه الفلاتر
              </h3>
              <p className="text-sm text-[#57534E] leading-relaxed">
                للحصول على نتائج أكثر دقة، ننصح بتخفيف أحد القيود — مثل رفع الحد الأقصى للميزانية، تقليل الحد الأدنى للمساحة أو الغرف، أو اختيار اسم منطقة أوسع.
              </p>
            </div>
            <div className="flex flex-wrap items-center justify-center gap-3 pt-1">
              <button
                type="button"
                onClick={handleRelaxFilters}
                className="aqar-btn-primary px-5 py-2.5 text-sm"
              >
                تخفيف الفلاتر المقيدة
              </button>
              <button
                type="button"
                onClick={handleResetAll}
                className="aqar-btn-secondary px-5 py-2.5 text-sm"
              >
                إعادة ضبط البحث بالكامل
              </button>
            </div>
          </div>
        )}

        {/* Results Grid */}
        {!isPending && !isError && properties.length > 0 && (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
            {properties.map((property) => (
              <PropertyCard
                key={property.property_id}
                property={property}
                onOpen={setModalProperty}
              />
            ))}
          </div>
        )}
      </section>

      <PropertyModal
        property={modalProperty}
        onClose={() => setModalProperty(null)}
      />

      <CompareBar />
    </div>
  );
}

export default SearchPage;
