import { useMemo, useState, type FormEvent } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import {
  AlertCircle,
  BarChart3,
  Building2,
  Calculator,
  CheckCircle2,
  Info,
  Loader2,
  MapPin,
  RefreshCw,
  Scale,
  TrendingDown,
  TrendingUp,
} from 'lucide-react';
import { ApiError, api } from '../api/client';
import { CompareBar } from '../components/CompareBar';
import { PropertyCard } from '../components/PropertyCard';
import { PropertyModal } from '../components/PropertyModal';
import { formatNumber, formatPrice, formatPricePerSqm } from '../lib/format';
import { useAppStore } from '../store/useAppStore';
import type {
  EvaluatePropertyOut,
  EvaluateVerdict,
  LocationPriceStatsOut,
  Property,
} from '../types';

interface EvaluationBundle {
  evaluation: EvaluatePropertyOut;
  locationStats: LocationPriceStatsOut;
}

const POPULAR_LOCATIONS = [
  'التجمع الخامس',
  'الشيخ زايد',
  '6 أكتوبر',
  'المعادي',
  'العاصمة الإدارية',
  'مدينتي',
  'الساحل الشمالي',
  'مصر الجديدة',
];

const PROPERTY_TYPE_OPTIONS = [
  { value: '', label: 'جميع الأنواع (اختياري)' },
  { value: 'Apartment', label: 'شقة (Apartment)' },
  { value: 'Villa', label: 'فيلا (Villa)' },
  { value: 'Townhouse', label: 'تاون هاوس (Townhouse)' },
  { value: 'Twin House', label: 'توين هاوس (Twin House)' },
  { value: 'Duplex', label: 'دوبلكس (Duplex)' },
  { value: 'Penthouse', label: 'بنتهاوس (Penthouse)' },
  { value: 'Chalet', label: 'شاليه (Chalet)' },
  { value: 'Studio', label: 'استوديو (Studio)' },
];

function getVerdictMeta(verdict: EvaluateVerdict) {
  switch (verdict) {
    case 'fair':
      return {
        label: 'سعر عادل',
        badgeClass: 'bg-[#EDF5F0] text-[#2D6A4F] border-[#2D6A4F]/25',
        description:
          'السعر المطلوب يقع ضمن النطاق العادل لمتوسط أسعار الوحدات المشابهة في المنطقة.',
        icon: CheckCircle2,
      };
    case 'below_market':
      return {
        label: 'فرصة أقل من متوسط السوق',
        badgeClass: 'bg-[#E9F0EE] text-[#143F3B] border-[#143F3B]/25',
        description:
          'سعر المتر المطلوب أقل من وسيط السوق في هذه المنطقة، ما قد يمثل فرصة مميزة.',
        icon: TrendingDown,
      };
    case 'above_market':
      return {
        label: 'أعلى من متوسط السوق',
        badgeClass: 'bg-[#FBEEEC] text-[#9E3B33] border-[#9E3B33]/25',
        description:
          'السعر المطلوب أعلى من وسيط السوق في المنطقة؛ يُنصح بمراجعة المميزات أو التفاوض.',
        icon: TrendingUp,
      };
    case 'insufficient_data':
      return {
        label: 'بيانات غير كافية للمقارنة',
        badgeClass: 'bg-[#FDF6E7] text-[#9A6700] border-[#9A6700]/25',
        description:
          'لا توجد وحدات مقارنة كافية بهذه المواصفات في الفهرس الحالي لإصدار تقييم دقيق.',
        icon: Info,
      };
  }
}

function clampPercent(value: number): number {
  if (!Number.isFinite(value)) return 50;
  return Math.max(2, Math.min(98, value));
}

export function EvaluationPage() {
  const compareCount = useAppStore((s) => s.compareItems.length);
  const [selectedProperty, setSelectedProperty] = useState<Property | null>(null);

  // Evaluator form state
  const [location, setLocation] = useState('التجمع الخامس');
  const [transactionType, setTransactionType] = useState<'sale' | 'rent'>('sale');
  const [areaSqm, setAreaSqm] = useState('160');
  const [askingPrice, setAskingPrice] = useState('6400000');
  const [propertyType, setPropertyType] = useState('');
  const [bedrooms, setBedrooms] = useState('');
  const [formError, setFormError] = useState<string | null>(null);

  // Installment Planner state
  const [planPrice, setPlanPrice] = useState('6000000');
  const [downPaymentPct, setDownPaymentPct] = useState('10');
  const [durationYears, setDurationYears] = useState('8');
  const [annualInterestPct, setAnnualInterestPct] = useState('0');

  const marketStatsQuery = useQuery({
    queryKey: ['market-stats', transactionType],
    queryFn: () => api.getMarketStats(transactionType),
    staleTime: 60_000,
    retry: 1,
  });

  const evaluateMutation = useMutation<EvaluationBundle, Error, void>({
    mutationFn: async () => {
      const cleanedLocation = location.trim();
      const parsedArea = Number(areaSqm);
      const parsedPrice = Number(askingPrice);
      const cleanedType = propertyType.trim() || null;
      const parsedBedrooms =
        bedrooms.trim() === '' ? null : Number.parseInt(bedrooms, 10);

      const [evaluation, locationStats] = await Promise.all([
        api.evaluateProperty({
          location: cleanedLocation,
          transaction_type: transactionType,
          area_sqm: parsedArea,
          asking_price: parsedPrice,
          property_type: cleanedType,
          bedrooms: parsedBedrooms,
        }),
        api.getLocationPriceStats({
          location: cleanedLocation,
          property_type: cleanedType,
          transaction_type: transactionType,
        }),
      ]);

      return { evaluation, locationStats };
    },
  });

  const handleEvaluateSubmit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setFormError(null);

    const cleanedLocation = location.trim();
    if (cleanedLocation.length < 2) {
      setFormError('يرجى إدخال اسم المنطقة أو الحي (حرفان على الأقل).');
      return;
    }

    const parsedArea = Number(areaSqm);
    if (!Number.isFinite(parsedArea) || parsedArea <= 10 || parsedArea > 50000) {
      setFormError('يجب أن تكون المساحة أكبر من 10 م² وأقل من 50,000 م².');
      return;
    }

    const parsedPrice = Number(askingPrice);
    if (!Number.isFinite(parsedPrice) || parsedPrice <= 10000) {
      setFormError(
        transactionType === 'rent'
          ? 'يجب أن يكون الإيجار الشهري المطلوب أكبر من 10,000 ج.م.'
          : 'يجب أن يكون السعر المطلوب أكبر من 10,000 ج.م.'
      );
      return;
    }

    if (bedrooms.trim() !== '') {
      const parsedBedrooms = Number(bedrooms);
      if (
        !Number.isInteger(parsedBedrooms) ||
        parsedBedrooms < 0 ||
        parsedBedrooms > 50
      ) {
        setFormError('عدد الغرف يجب أن يكون رقماً صحيحاً بين 0 و 50.');
        return;
      }
    }

    evaluateMutation.mutate();
  };

  // Installment calculations
  const installmentSummary = useMemo(() => {
    const price = Math.max(0, Number(planPrice) || 0);
    const downPct = Math.min(95, Math.max(0, Number(downPaymentPct) || 0));
    const years = Math.min(35, Math.max(1, Number(durationYears) || 1));
    const annualRate = Math.min(50, Math.max(0, Number(annualInterestPct) || 0));

    const downPaymentAmount = price * (downPct / 100);
    const principal = Math.max(0, price - downPaymentAmount);
    const totalMonths = Math.round(years * 12);
    const totalQuarters = Math.round(years * 4);

    let monthlyPayment = 0;
    let quarterlyPayment = 0;
    let totalPayable = downPaymentAmount + principal;

    if (principal > 0 && totalMonths > 0) {
      if (annualRate === 0) {
        monthlyPayment = principal / totalMonths;
        quarterlyPayment = principal / Math.max(1, totalQuarters);
        totalPayable = downPaymentAmount + principal;
      } else {
        const monthlyRate = annualRate / 100 / 12;
        monthlyPayment =
          (principal * monthlyRate) /
          (1 - Math.pow(1 + monthlyRate, -totalMonths));

        const quarterlyRate = annualRate / 100 / 4;
        quarterlyPayment =
          (principal * quarterlyRate) /
          (1 - Math.pow(1 + quarterlyRate, -Math.max(1, totalQuarters)));

        totalPayable = downPaymentAmount + monthlyPayment * totalMonths;
      }
    }

    return {
      price,
      downPct,
      years,
      annualRate,
      downPaymentAmount,
      principal,
      monthlyPayment,
      quarterlyPayment,
      totalPayable,
      totalMonths,
    };
  }, [planPrice, downPaymentPct, durationYears, annualInterestPct]);

  const marketStats = marketStatsQuery.data;
  const formatRate = (value: number | null | undefined) =>
    `${formatPricePerSqm(value)}${transactionType === 'rent' ? ' / شهر' : ''}`;
  const sourceEntries = marketStats ? Object.entries(marketStats.sources) : [];
  const topLocations = marketStats?.top_locations ?? [];
  const maxLocationCount = topLocations.reduce(
    (max, item) => Math.max(max, item.count),
    1
  );

  const bundle = evaluateMutation.data;
  const evaluation = bundle?.evaluation;
  const locationStats = bundle?.locationStats;

  // Quartile track positioning
  const quartileTrack = useMemo(() => {
    if (!evaluation || !locationStats) {
      return null;
    }
    const p25 = locationStats.p25_price_per_sqm;
    const median =
      locationStats.median_price_per_sqm ?? evaluation.market_median_price_per_sqm;
    const p75 = locationStats.p75_price_per_sqm;

    if (p25 == null || median == null || p75 == null) {
      return null;
    }

    const domainMin = Math.min(
      locationStats.min_price_per_sqm ?? p25 * 0.8,
      p25 * 0.85,
      evaluation.asking_price_per_sqm
    );
    const domainMax = Math.max(
      locationStats.max_price_per_sqm ?? p75 * 1.2,
      p75 * 1.15,
      evaluation.asking_price_per_sqm
    );
    const span = Math.max(1, domainMax - domainMin);

    const toPct = (val: number) => clampPercent(((val - domainMin) / span) * 100);

    const p25Pct = toPct(p25);
    const medianPct = toPct(median);
    const p75Pct = toPct(p75);
    const askingPct = toPct(evaluation.asking_price_per_sqm);

    return {
      p25,
      median,
      p75,
      p25Pct,
      medianPct,
      p75Pct,
      askingPct,
      bandStart: Math.min(p25Pct, p75Pct),
      bandWidth: Math.max(4, Math.abs(p75Pct - p25Pct)),
    };
  }, [evaluation, locationStats]);

  return (
    <div className={`space-y-8 ${compareCount > 0 ? 'pb-24' : ''}`}>
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div>
          <div className="inline-flex items-center gap-2 text-xs font-semibold text-[#143F3B] bg-[#E9F0EE] border border-[#143F3B]/15 px-3 py-1 rounded-full mb-2">
            <BarChart3 className="w-3.5 h-3.5" strokeWidth={1.85} />
            <span>مؤشرات السوق والتقييم العادل</span>
          </div>
          <h1 className="font-display text-2xl sm:text-3xl font-bold text-[#1C1917]">
            تحليل السوق وتقييم السعر العقاري
          </h1>
          <p className="text-sm text-[#57534E] mt-1">
            قارن السعر المطلوب بمتوسط ووسيط أسعار السوق الفعلي في نفس المنطقة واحسب خطة التقسيط المناسبة.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void marketStatsQuery.refetch()}
          disabled={marketStatsQuery.isFetching}
          className="aqar-btn-secondary px-3.5 py-2 text-xs self-start sm:self-auto"
        >
          <RefreshCw
            className={`w-3.5 h-3.5 ${marketStatsQuery.isFetching ? 'animate-spin' : ''}`}
          />
          <span>تحديث المؤشرات</span>
        </button>
      </div>

      {/* Section 1: Market Overview */}
      <section aria-label="نظرة عامة على السوق" className="space-y-4">
        {marketStatsQuery.isLoading ? (
          <div className="aqar-card p-8 flex items-center justify-center gap-3 text-sm text-[#57534E]">
            <Loader2 className="w-5 h-5 animate-spin text-[#143F3B]" />
            <span>جارٍ تحميل إحصائيات السوق العقاري...</span>
          </div>
        ) : marketStatsQuery.isError ? (
          <div
            role="alert"
            className="aqar-card p-6 border-[#9E3B33]/25 bg-[#FBEEEC]/60 flex items-center justify-between gap-4 text-sm text-[#9E3B33]"
          >
            <div className="flex items-center gap-2.5">
              <AlertCircle className="w-5 h-5 shrink-0" />
              <span>
                {marketStatsQuery.error instanceof ApiError
                  ? marketStatsQuery.error.detail
                  : 'تعذر تحميل مؤشرات السوق حالياً.'}
              </span>
            </div>
            <button
              type="button"
              onClick={() => void marketStatsQuery.refetch()}
              className="aqar-btn-secondary px-3 py-1.5 text-xs"
            >
              إعادة المحاولة
            </button>
          </div>
        ) : marketStats && marketStats.total_properties === 0 ? (
          <div className="aqar-card p-6 sm:p-8 bg-[#FDF6E7]/50 border-[#9A6700]/25">
            <div className="flex items-start gap-3.5">
              <div className="w-10 h-10 rounded-xl bg-[#FDF6E7] border border-[#9A6700]/25 text-[#9A6700] flex items-center justify-center shrink-0">
                <Info className="w-5 h-5" strokeWidth={1.85} />
              </div>
              <div className="space-y-1.5">
                <h2 className="font-display text-base font-bold text-[#1C1917]">
                  فهرس العقارات فارغ حالياً (0 وحدة مفهرسة)
                </h2>
                <p className="text-sm text-[#57534E] leading-relaxed">
                  لم يتم فهرسة أي عقارات في قاعدة البحث المتجهي حتى الآن، ولذلك لا تتوفر إحصائيات سوقية أو مقارنات سعرية بعد. بمجرد فهرسة بيانات السوق ستظهر المؤشرات الحقيقية هنا تلقائياً دون أي أرقام افتراضية.
                </p>
                <p className="text-xs text-[#78716C]">
                  لا يزال بإمكانك استخدام حاسبة الأقساط التفاعلية أدناه لتقدير خطط السداد.
                </p>
              </div>
            </div>
          </div>
        ) : marketStats ? (
          <>
            {/* Top KPI Cards */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="aqar-card p-4 sm:p-5 space-y-1.5">
                <span className="text-xs font-medium text-[#78716C]">
                  {transactionType === 'rent' ? 'وحدات الإيجار المفهرسة' : 'وحدات البيع المفهرسة'}
                </span>
                <p className="font-display text-2xl font-bold text-[#143F3B] tabular-nums">
                  {formatNumber(marketStats.total_properties)}
                </p>
                <span className="text-[11px] text-[#57534E] block">
                  وحدة موثقة في قاعدة البيانات
                </span>
              </div>

              <div className="aqar-card p-4 sm:p-5 space-y-1.5">
                <span className="text-xs font-medium text-[#78716C]">
                  {transactionType === 'rent' ? 'وسيط إيجار المتر الشهري' : 'وسيط سعر المتر (Median)'}
                </span>
                <p className="font-display text-2xl font-bold text-[#1C1917] tabular-nums">
                  {formatRate(marketStats.median_price_per_sqm)}
                </p>
                <span className="text-[11px] text-[#57534E] block">
                  المؤشر المرجعي الأكثر دقة للسوق
                </span>
              </div>

              <div className="aqar-card p-4 sm:p-5 space-y-1.5">
                <span className="text-xs font-medium text-[#78716C]">
                  {transactionType === 'rent' ? 'متوسط إيجار المتر الشهري' : 'متوسط سعر المتر (Average)'}
                </span>
                <p className="font-display text-2xl font-bold text-[#B46440] tabular-nums">
                  {formatRate(marketStats.avg_price_per_sqm)}
                </p>
                <span className="text-[11px] text-[#57534E] block">
                  {transactionType === 'rent' ? 'وسيط الإيجار الشهري: ' : 'وسيط القيمة الإجمالية: '}
                  {formatPrice(marketStats.median_price)}{transactionType === 'rent' ? ' / شهر' : ''}
                </span>
              </div>

              <div className="aqar-card p-4 sm:p-5 space-y-2">
                <span className="text-xs font-medium text-[#78716C]">
                  توزيع المصادر
                </span>
                {sourceEntries.length === 0 ? (
                  <p className="text-xs text-[#78716C]">لا توجد بيانات مصادر</p>
                ) : (
                  <div className="flex flex-wrap gap-1.5">
                    {sourceEntries.map(([sourceName, count]) => (
                      <span
                        key={sourceName}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-[#EFECE4] border border-[#E5DFD3] text-[11px] font-medium text-[#1C1917] tabular-nums"
                      >
                        <span>{sourceName}</span>
                        <span className="font-bold text-[#143F3B]">
                          {formatNumber(count)}
                        </span>
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>

            {/* Top Locations Proportional CSS Bar Chart */}
            {topLocations.length > 0 && (
              <div className="aqar-card p-5 space-y-4">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div>
                    <h2 className="font-display text-base font-bold text-[#1C1917]">
                      أبرز المناطق النشطة في السوق
                    </h2>
                    <p className="text-xs text-[#78716C]">
                      اضغط على أي منطقة لتعبئة نموذج التقييم السعري تلقائياً
                    </p>
                  </div>
                  <span className="text-[11px] text-[#57534E]">
                    أعلى {topLocations.length} مناطق حسب حجم المعروض
                  </span>
                </div>

                <div className="space-y-3">
                  {topLocations.map((loc) => {
                    const widthPct = Math.max(
                      6,
                      Math.round((loc.count / maxLocationCount) * 100)
                    );
                    return (
                      <button
                        key={loc.location}
                        type="button"
                        onClick={() => setLocation(loc.location)}
                        className="w-full text-start group rounded-xl p-2 -mx-2 hover:bg-[#EFECE4]/60 transition-colors"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 text-xs mb-1.5">
                          <span className="inline-flex items-center gap-1.5 font-semibold text-[#1C1917] group-hover:text-[#143F3B]">
                            <MapPin className="w-3.5 h-3.5 text-[#B46440]" />
                            <span>{loc.location}</span>
                          </span>
                          <div className="flex items-center gap-3 text-[11px] text-[#57534E] tabular-nums">
                            <span>
                              الوسيط:{' '}
                              <strong className="text-[#143F3B]">
                                {formatRate(loc.median_price_per_sqm)}
                              </strong>
                            </span>
                            <span className="px-2 py-0.5 rounded-full bg-[#EFECE4] text-[#1C1917] font-semibold">
                              {formatNumber(loc.count)} وحدة
                            </span>
                          </div>
                        </div>
                        <div className="w-full h-2.5 rounded-full bg-[#EFECE4] overflow-hidden">
                          <div
                            className="h-full rounded-full bg-[#143F3B] group-hover:bg-[#B46440] transition-all duration-300"
                            style={{ width: `${widthPct}%` }}
                          />
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
          </>
        ) : null}
      </section>

      {/* Section 2: Fair-Value Property Evaluator + Result */}
      <section aria-label="تقييم السعر العادل للعقار" className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Form Card */}
        <form
          onSubmit={handleEvaluateSubmit}
          className="lg:col-span-5 aqar-card p-5 sm:p-6 space-y-4"
          noValidate
        >
          <div className="flex items-center gap-2.5 pb-3 border-b border-[#E5DFD3]">
            <div className="w-9 h-9 rounded-xl bg-[#E9F0EE] text-[#143F3B] flex items-center justify-center shrink-0">
              <Scale className="w-4 h-4" strokeWidth={1.85} />
            </div>
            <div>
              <h2 className="font-display text-base font-bold text-[#1C1917]">
                تقييم عدالة السعر المطلوب
              </h2>
              <p className="text-xs text-[#78716C]">
                أدخل بيانات الوحدة لمقارنتها بمثيلاتها في السوق
              </p>
            </div>
          </div>

          <div className="space-y-3.5">
            <div>
              <label
                htmlFor="eval-transaction-type"
                className="block text-xs font-semibold text-[#1C1917] mb-1.5"
              >
                نوع المعاملة
              </label>
              <select
                id="eval-transaction-type"
                value={transactionType}
                onChange={(e) => setTransactionType(e.target.value as 'sale' | 'rent')}
                className="aqar-input"
              >
                <option value="sale">شراء / بيع</option>
                <option value="rent">إيجار شهري</option>
              </select>
            </div>

            <div>
              <label
                htmlFor="eval-location"
                className="block text-xs font-semibold text-[#1C1917] mb-1.5"
              >
                المنطقة أو الكمبوند *
              </label>
              <input
                id="eval-location"
                type="text"
                list="egypt-locations-list"
                value={location}
                onChange={(e) => setLocation(e.target.value)}
                placeholder="مثال: التجمع الخامس، الشيخ زايد، المعادي..."
                required
                className="aqar-input"
              />
              <datalist id="egypt-locations-list">
                {POPULAR_LOCATIONS.map((locName) => (
                  <option key={locName} value={locName} />
                ))}
              </datalist>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label
                  htmlFor="eval-area"
                  className="block text-xs font-semibold text-[#1C1917] mb-1.5"
                >
                  المساحة (م²) *
                </label>
                <input
                  id="eval-area"
                  type="number"
                  min={11}
                  max={50000}
                  step="any"
                  value={areaSqm}
                  onChange={(e) => setAreaSqm(e.target.value)}
                  placeholder="160"
                  required
                  dir="ltr"
                  className="aqar-input tabular-nums text-end"
                />
              </div>

              <div>
                <label
                  htmlFor="eval-price"
                  className="block text-xs font-semibold text-[#1C1917] mb-1.5"
                >
                  {transactionType === 'rent' ? 'الإيجار الشهري المطلوب (ج.م) *' : 'السعر المطلوب (ج.م) *'}
                </label>
                <input
                  id="eval-price"
                  type="number"
                  min={10001}
                  step="any"
                  value={askingPrice}
                  onChange={(e) => setAskingPrice(e.target.value)}
                  placeholder="6400000"
                  required
                  dir="ltr"
                  className="aqar-input tabular-nums text-end"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label
                  htmlFor="eval-type"
                  className="block text-xs font-semibold text-[#1C1917] mb-1.5"
                >
                  نوع العقار (اختياري)
                </label>
                <select
                  id="eval-type"
                  value={propertyType}
                  onChange={(e) => setPropertyType(e.target.value)}
                  className="aqar-input"
                >
                  {PROPERTY_TYPE_OPTIONS.map((opt) => (
                    <option key={opt.value || 'all'} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label
                  htmlFor="eval-bedrooms"
                  className="block text-xs font-semibold text-[#1C1917] mb-1.5"
                >
                  عدد الغرف (اختياري)
                </label>
                <input
                  id="eval-bedrooms"
                  type="number"
                  min={0}
                  max={50}
                  step={1}
                  value={bedrooms}
                  onChange={(e) => setBedrooms(e.target.value)}
                  placeholder="مثال: 3"
                  dir="ltr"
                  className="aqar-input tabular-nums text-end"
                />
              </div>
            </div>
          </div>

          {formError && (
            <div
              role="alert"
              className="flex items-start gap-2 p-3 rounded-xl bg-[#FBEEEC] border border-[#9E3B33]/25 text-xs text-[#9E3B33]"
            >
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{formError}</span>
            </div>
          )}

          {evaluateMutation.isError && (
            <div
              role="alert"
              className="flex items-start gap-2 p-3 rounded-xl bg-[#FBEEEC] border border-[#9E3B33]/25 text-xs text-[#9E3B33]"
            >
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>
                {evaluateMutation.error instanceof ApiError
                  ? evaluateMutation.error.detail
                  : 'تعذر إتمام التقييم السعري حالياً.'}
              </span>
            </div>
          )}

          <button
            type="submit"
            disabled={evaluateMutation.isPending}
            className="aqar-btn-primary w-full py-2.5 px-4 text-sm"
          >
            {evaluateMutation.isPending ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin" />
                <span>جارٍ التحليل والمقارنة...</span>
              </>
            ) : (
              <>
                <Scale className="w-4 h-4" />
                <span>احسب التقييم العادل</span>
              </>
            )}
          </button>
        </form>

        {/* Evaluation Result Panel */}
        <div className="lg:col-span-7 space-y-5">
          {!evaluation && !evaluateMutation.isPending ? (
            <div className="aqar-card p-8 text-center space-y-3">
              <div className="w-12 h-12 rounded-2xl bg-[#EFECE4] text-[#143F3B] flex items-center justify-center mx-auto">
                <Building2 className="w-6 h-6" strokeWidth={1.75} />
              </div>
              <h3 className="font-display text-base font-bold text-[#1C1917]">
                تقرير التقييم السعري التقديري
              </h3>
              <p className="text-sm text-[#57534E] max-w-md mx-auto leading-relaxed">
                أدخل المنطقة والمساحة والسعر المطلوب في النموذج المقابل للحصول على مقارنة سعر المتر، النطاق الربيعي (P25 – P75)، وأقرب 4 عقارات مشابهة من السوق.
              </p>
            </div>
          ) : evaluateMutation.isPending ? (
            <div className="aqar-card p-10 flex flex-col items-center justify-center gap-3 text-sm text-[#57534E]">
              <Loader2 className="w-6 h-6 animate-spin text-[#143F3B]" />
              <span>جارٍ استخراج العقارات المشابهة وحساب المؤشرات السعرية...</span>
            </div>
          ) : evaluation ? (
            <>
              {/* Main Verdict Card */}
              {(() => {
                const verdictMeta = getVerdictMeta(evaluation.verdict);
                const VerdictIcon = verdictMeta.icon;
                const dev = evaluation.deviation_percent;
                const monthly = evaluation.price_period === 'monthly';
                const formatEvaluationRate = (value: number | null | undefined) =>
                  `${formatPricePerSqm(value)}${monthly ? ' / شهر' : ''}`;
                const confidenceLabel = {
                  insufficient: 'بيانات غير كافية',
                  low: 'ثقة منخفضة',
                  moderate: 'ثقة متوسطة',
                  high: 'عينة جيدة',
                }[evaluation.sample_confidence ?? 'insufficient'];
                const devText =
                  dev === null || dev === undefined
                    ? 'غير متاح'
                    : `${dev > 0 ? '+' : ''}${formatNumber(dev)}%`;

                return (
                  <div className="aqar-card p-5 sm:p-6 space-y-5">
                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 border-b border-[#E5DFD3]">
                      <div className="space-y-1">
                        <div className="flex items-center gap-2 text-xs text-[#78716C]">
                          <MapPin className="w-3.5 h-3.5 text-[#B46440]" />
                          <span>{evaluation.location}</span>
                          <span>•</span>
                          <span className="tabular-nums">
                            {formatNumber(evaluation.area_sqm)} م²
                          </span>
                          <span>•</span>
                          <span className="tabular-nums">
                            عينة المقارنة: {formatNumber(evaluation.comparable_count)} وحدة
                          </span>
                          <span>•</span>
                          <span>{confidenceLabel}</span>
                          {evaluation.latest_data_at && (
                            <>
                              <span>•</span>
                              <span>
                                أحدث بيانات: {new Date(evaluation.latest_data_at).toLocaleDateString('ar-EG')}
                              </span>
                            </>
                          )}
                        </div>
                        <h3 className="font-display text-lg font-bold text-[#1C1917]">
                          {monthly ? 'نتيجة تقييم الإيجار الشهري' : 'نتيجة تقييم سعر البيع'}
                        </h3>
                      </div>

                      <span
                        className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full border text-xs font-bold shrink-0 ${verdictMeta.badgeClass}`}
                      >
                        <VerdictIcon className="w-4 h-4 shrink-0" />
                        <span>{verdictMeta.label}</span>
                      </span>
                    </div>

                    <p className="text-sm text-[#57534E] leading-relaxed">
                      {verdictMeta.description}
                    </p>

                    {/* 4 Metrics Grid */}
                    <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
                      <div className="aqar-surface-soft p-3.5 space-y-1">
                        <span className="text-[11px] text-[#78716C] block">
                          {monthly ? 'الإيجار المطلوب للمتر شهرياً' : 'سعر المتر المطلوب'}
                        </span>
                        <span className="font-display text-base font-bold text-[#1C1917] tabular-nums block">
                          {formatEvaluationRate(evaluation.asking_price_per_sqm)}
                        </span>
                      </div>

                      <div className="aqar-surface-soft p-3.5 space-y-1">
                        <span className="text-[11px] text-[#78716C] block">
                          {monthly ? 'وسيط الإيجار للمتر شهرياً' : 'وسيط سعر المتر بالمنطقة'}
                        </span>
                        <span className="font-display text-base font-bold text-[#143F3B] tabular-nums block">
                          {formatEvaluationRate(evaluation.market_median_price_per_sqm)}
                        </span>
                      </div>

                      <div className="aqar-surface-soft p-3.5 space-y-1">
                        <span className="text-[11px] text-[#78716C] block">
                          {monthly ? 'الإيجار العادل الشهري التقديري' : 'السعر العادل التقديري'}
                        </span>
                        <span className="font-display text-base font-bold text-[#1C1917] tabular-nums block">
                          {evaluation.estimated_fair_price
                            ? `${formatPrice(evaluation.estimated_fair_price)}${monthly ? ' / شهر' : ''}`
                            : 'غير متاح'}
                        </span>
                      </div>

                      <div className="aqar-surface-soft p-3.5 space-y-1">
                        <span className="text-[11px] text-[#78716C] block">
                          نسبة الانحراف عن وسيط {monthly ? 'الإيجار الشهري' : 'البيع'}
                        </span>
                        <span
                          dir="ltr"
                          className={`font-display text-base font-bold tabular-nums inline-block ${
                            dev === null || dev === undefined
                              ? 'text-[#57534E]'
                              : dev >= 10
                                ? 'text-[#9E3B33]'
                                : dev <= -10
                                  ? 'text-[#143F3B]'
                                  : 'text-[#2D6A4F]'
                          }`}
                        >
                          {devText}
                        </span>
                      </div>
                    </div>

                    {/* Quartile Band Visualization (P25 - Median - P75) */}
                    <div className="p-4 rounded-xl bg-[#F7F5F0] border border-[#E5DFD3] space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <h4 className="font-display text-xs font-bold text-[#1C1917]">
                          {monthly
                            ? 'نطاق الإيجار الشهري للمتر في الحي (P25 — الوسيط — P75)'
                            : 'النطاق السعري للحي (سعر المتر P25 — الوسيط — P75)'}
                        </h4>
                        {locationStats && (
                          <span className="text-[11px] text-[#78716C] tabular-nums">
                            المتوسط: {formatEvaluationRate(locationStats.avg_price_per_sqm)}
                          </span>
                        )}
                      </div>

                      {quartileTrack ? (
                        <div className="space-y-3">
                          <div className="relative h-8 flex items-center">
                            {/* Full Track */}
                            <div className="w-full h-2.5 rounded-full bg-[#E5DFD3] relative overflow-hidden">
                              {/* P25..P75 Band */}
                              <div
                                className="absolute top-0 bottom-0 bg-[#143F3B]/25 rounded-full"
                                style={{
                                  insetInlineStart: `${quartileTrack.bandStart}%`,
                                  width: `${quartileTrack.bandWidth}%`,
                                }}
                              />
                            </div>

                            {/* Median Marker */}
                            <div
                              title={`الوسيط: ${formatEvaluationRate(quartileTrack.median)}`}
                              className="absolute top-1 bottom-1 w-0.5 bg-[#143F3B]"
                              style={{ insetInlineStart: `${quartileTrack.medianPct}%` }}
                            />

                            {/* Asking Price Marker */}
                            <div
                              title={`${monthly ? 'الإيجار المطلوب' : 'السعر المطلوب'}: ${formatEvaluationRate(evaluation.asking_price_per_sqm)}`}
                              className="absolute top-1/2 -translate-y-1/2 w-4 h-4 rounded-full bg-[#B46440] border-2 border-white shadow-sm"
                              style={{
                                insetInlineStart: `${quartileTrack.askingPct}%`,
                                marginInlineStart: '-8px',
                              }}
                            />
                          </div>

                          <div className="grid grid-cols-3 gap-2 text-center text-xs tabular-nums">
                            <div className="rounded-lg bg-[#FFFFFF] border border-[#E5DFD3] p-2">
                              <span className="block text-[10px] text-[#78716C]">
                                الربع الأدنى (P25)
                              </span>
                              <strong className="text-[#1C1917]">
                                {formatEvaluationRate(quartileTrack.p25)}
                              </strong>
                            </div>
                            <div className="rounded-lg bg-[#E9F0EE] border border-[#143F3B]/20 p-2">
                              <span className="block text-[10px] text-[#143F3B]">
                                الوسيط (Median)
                              </span>
                              <strong className="text-[#143F3B]">
                                {formatEvaluationRate(quartileTrack.median)}
                              </strong>
                            </div>
                            <div className="rounded-lg bg-[#FFFFFF] border border-[#E5DFD3] p-2">
                              <span className="block text-[10px] text-[#78716C]">
                                الربع الأعلى (P75)
                              </span>
                              <strong className="text-[#1C1917]">
                                {formatEvaluationRate(quartileTrack.p75)}
                              </strong>
                            </div>
                          </div>

                          <div className="flex flex-wrap items-center gap-4 text-[11px] text-[#57534E]">
                            <span className="inline-flex items-center gap-1.5">
                              <span className="w-2.5 h-2.5 rounded-full bg-[#B46440]" />
                              <span>{monthly ? 'الإيجار المطلوب' : 'السعر المطلوب'} ({formatEvaluationRate(evaluation.asking_price_per_sqm)})</span>
                            </span>
                            <span className="inline-flex items-center gap-1.5">
                              <span className="w-3 h-2 rounded-xs bg-[#143F3B]/30 border border-[#143F3B]/40" />
                              <span>النطاق الطبيعي للسوق (P25 – P75)</span>
                            </span>
                          </div>
                        </div>
                      ) : (
                        <p className="text-xs text-[#78716C]">
                          لا تتوفر شرائح سعرية كافية (P25 / P75) لهذه المنطقة أو نوع العقار حالياً.
                        </p>
                      )}
                    </div>

                    {evaluation.estimated_fair_price && evaluation.transaction_type === 'sale' && (
                      <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                        <span className="text-xs text-[#78716C]">
                          يمكنك تجربة خطة التقسيط لهذا العقار مباشرة في الحاسبة أدناه.
                        </span>
                        <button
                          type="button"
                          onClick={() =>
                            setPlanPrice(String(Math.round(evaluation.asking_price)))
                          }
                          className="text-xs font-semibold text-[#143F3B] hover:text-[#B46440] underline"
                        >
                          نقل السعر لحاسبة الأقساط
                        </button>
                      </div>
                    )}
                  </div>
                );
              })()}

              {/* Comparable Real Listings */}
              {evaluation.comparables.length > 0 && (
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <h3 className="font-display text-base font-bold text-[#1C1917]">
                      وحدات مشابهة من السوق ({Math.min(4, evaluation.comparables.length)})
                    </h3>
                    <span className="text-xs text-[#78716C]">
                      أقرب العقارات المطابقة من حيث المنطقة والمساحة
                    </span>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    {evaluation.comparables.slice(0, 4).map((comp) => (
                      <PropertyCard
                        key={comp.property_id}
                        property={comp}
                        onOpen={setSelectedProperty}
                      />
                    ))}
                  </div>
                </div>
              )}
            </>
          ) : null}
        </div>
      </section>

      {/* Section 3: Standalone Interactive Installment Planner */}
      <section aria-label="حاسبة الأقساط والتمويل" className="aqar-card p-5 sm:p-6 space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-4 border-b border-[#E5DFD3]">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-[#F7ECE6] text-[#B46440] flex items-center justify-center shrink-0">
              <Calculator className="w-4 h-4" strokeWidth={1.85} />
            </div>
            <div>
              <h2 className="font-display text-lg font-bold text-[#1C1917]">
                مخطط الأقساط التفاعلي
              </h2>
              <p className="text-xs text-[#78716C]">
                احسب المقدم والأقساط الشهرية والربع سنوية وإجمالي المستحق فوراً
              </p>
            </div>
          </div>

          <span className="text-[11px] font-medium text-[#57534E] bg-[#EFECE4] px-3 py-1 rounded-full self-start sm:self-auto">
            تقديرات استرشادية فورية
          </span>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
          {/* Controls */}
          <div className="lg:col-span-6 grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label
                htmlFor="plan-price"
                className="block text-xs font-semibold text-[#1C1917] mb-1.5"
              >
                سعر الوحدة (ج.م)
              </label>
              <input
                id="plan-price"
                type="number"
                min={0}
                step={50000}
                value={planPrice}
                onChange={(e) => setPlanPrice(e.target.value)}
                dir="ltr"
                className="aqar-input tabular-nums text-end"
              />
            </div>

            <div>
              <label
                htmlFor="plan-down"
                className="block text-xs font-semibold text-[#1C1917] mb-1.5"
              >
                نسبة المقدم (%)
              </label>
              <input
                id="plan-down"
                type="number"
                min={0}
                max={95}
                step={1}
                value={downPaymentPct}
                onChange={(e) => setDownPaymentPct(e.target.value)}
                dir="ltr"
                className="aqar-input tabular-nums text-end"
              />
            </div>

            <div>
              <label
                htmlFor="plan-years"
                className="block text-xs font-semibold text-[#1C1917] mb-1.5"
              >
                مدة السداد (سنوات)
              </label>
              <input
                id="plan-years"
                type="number"
                min={1}
                max={35}
                step={1}
                value={durationYears}
                onChange={(e) => setDurationYears(e.target.value)}
                dir="ltr"
                className="aqar-input tabular-nums text-end"
              />
              <div className="mt-1.5 flex gap-1.5">
                {[5, 7, 8, 10].map((yr) => (
                  <button
                    key={yr}
                    type="button"
                    aria-pressed={Number(durationYears) === yr}
                    onClick={() => setDurationYears(String(yr))}
                    className={`px-2 py-0.5 rounded-md text-[11px] font-medium border transition-colors ${
                      Number(durationYears) === yr
                        ? 'bg-[#143F3B] text-white border-[#143F3B]'
                        : 'bg-[#F7F5F0] text-[#57534E] border-[#E5DFD3] hover:bg-[#EFECE4]'
                    }`}
                  >
                    {yr} سنوات
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label
                htmlFor="plan-interest"
                className="block text-xs font-semibold text-[#1C1917] mb-1.5"
              >
                الفائدة السنوية (%)
              </label>
              <input
                id="plan-interest"
                type="number"
                min={0}
                max={50}
                step={0.5}
                value={annualInterestPct}
                onChange={(e) => setAnnualInterestPct(e.target.value)}
                dir="ltr"
                className="aqar-input tabular-nums text-end"
              />
              <span className="mt-1 block text-[11px] text-[#78716C]">
                اتركه 0% لخطط تقسيط المطورين بدون فوائد
              </span>
            </div>
          </div>

          {/* Live Output Cards */}
          <div className="lg:col-span-6 grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="p-4 rounded-xl bg-[#E9F0EE] border border-[#143F3B]/15 space-y-1">
              <span className="text-xs font-medium text-[#143F3B] block">
                القسط الشهري التقديري
              </span>
              <span className="font-display text-xl font-bold text-[#143F3B] tabular-nums block">
                {formatPrice(installmentSummary.monthlyPayment)}
              </span>
              <span className="text-[11px] text-[#57534E] tabular-nums block">
                لمدة {formatNumber(installmentSummary.totalMonths)} شهراً
              </span>
            </div>

            <div className="p-4 rounded-xl bg-[#F7ECE6] border border-[#B46440]/20 space-y-1">
              <span className="text-xs font-medium text-[#995232] block">
                القسط الربع سنوي التقديري
              </span>
              <span className="font-display text-xl font-bold text-[#995232] tabular-nums block">
                {formatPrice(installmentSummary.quarterlyPayment)}
              </span>
              <span className="text-[11px] text-[#57534E] tabular-nums block">
                كل 3 أشهر
              </span>
            </div>

            <div className="p-4 rounded-xl bg-[#F7F5F0] border border-[#E5DFD3] space-y-1">
              <span className="text-xs font-medium text-[#78716C] block">
                قيمة المقدم ({formatNumber(installmentSummary.downPct)}%)
              </span>
              <span className="font-display text-lg font-bold text-[#1C1917] tabular-nums block">
                {formatPrice(installmentSummary.downPaymentAmount)}
              </span>
              <span className="text-[11px] text-[#57534E] tabular-nums block">
                المتبقي للتقسيط: {formatPrice(installmentSummary.principal)}
              </span>
            </div>

            <div className="p-4 rounded-xl bg-[#F7F5F0] border border-[#E5DFD3] space-y-1">
              <span className="text-xs font-medium text-[#78716C] block">
                إجمالي المبلغ المستحق
              </span>
              <span className="font-display text-lg font-bold text-[#1C1917] tabular-nums block">
                {formatPrice(installmentSummary.totalPayable)}
              </span>
              <span className="text-[11px] text-[#57534E] tabular-nums block">
                بفائدة سنوية {formatNumber(installmentSummary.annualRate)}%
              </span>
            </div>
          </div>
        </div>
      </section>

      <PropertyModal
        property={selectedProperty}
        onClose={() => setSelectedProperty(null)}
      />

      <CompareBar />
    </div>
  );
}

export default EvaluationPage;
