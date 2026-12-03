import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  AlertCircle,
  ArrowRight,
  BarChart3,
  Bath,
  BedDouble,
  Calculator,
  Database,
  ExternalLink,
  FileText,
  Heart,
  MapPin,
  Maximize2,
  Scale,
  X,
} from 'lucide-react';
import { ApiError, api } from '../api/client';
import CompareBar from '../components/CompareBar';
import {
  calculateInstallmentEstimate,
  formatBathroomsLabel,
  formatBedroomsLabel,
  getEffectivePricePerSqm,
  usePropertyActions,
} from '../components/PropertyCard';
import { PropertyInterestForm } from '../components/PropertyModal';
import {
  formatDate,
  formatNumber,
  formatPrice,
  formatPricePerSqm,
  safeHttpUrl,
} from '../lib/format';
import { useAppStore } from '../store/useAppStore';
import type { LocationPriceStatsOut, Property } from '../types';

function DetailsSkeleton() {
  return (
    <div aria-label="جارٍ تحميل تفاصيل العقار" className="space-y-6 animate-pulse">
      <div className="h-5 w-40 rounded bg-[#EFECE4]" />
      <div className="aqar-card p-6 sm:p-8 space-y-4">
        <div className="flex gap-2">
          <div className="h-6 w-20 rounded-full bg-[#EFECE4]" />
          <div className="h-6 w-28 rounded-full bg-[#EFECE4]" />
        </div>
        <div className="h-8 w-3/4 rounded bg-[#EFECE4]" />
        <div className="h-4 w-1/3 rounded bg-[#EFECE4]" />
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-4">
          <div className="h-24 rounded-2xl bg-[#EFECE4]" />
          <div className="h-24 rounded-2xl bg-[#EFECE4]" />
          <div className="h-24 rounded-2xl bg-[#EFECE4]" />
        </div>
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 h-72 rounded-2xl bg-[#FFFFFF] border border-[#E5DFD3]" />
        <div className="h-72 rounded-2xl bg-[#FFFFFF] border border-[#E5DFD3]" />
      </div>
    </div>
  );
}

function DistrictBenchmarkCard({
  property,
  stats,
  isLoading,
}: {
  property: Property;
  stats: LocationPriceStatsOut | undefined;
  isLoading: boolean;
}) {
  const effectivePpsqm = getEffectivePricePerSqm(property);

  if (isLoading) {
    return (
      <div className="aqar-card p-5 space-y-3 animate-pulse">
        <div className="h-5 w-48 rounded bg-[#EFECE4]" />
        <div className="h-16 w-full rounded-xl bg-[#EFECE4]" />
      </div>
    );
  }

  if (!stats || stats.count === 0 || !stats.median_price_per_sqm) {
    return (
      <div className="aqar-card p-5 space-y-2">
        <div className="flex items-center gap-2 text-[#143F3B]">
          <BarChart3 className="w-4 h-4" />
          <h2 className="font-display font-bold text-base">مقارنة سعر المتر بالمنطقة</h2>
        </div>
        <p className="text-xs text-[#78716C] leading-relaxed">
          لا تتوفر إحصاءات مقارنة كافية للمتر المربع في «{property.location}» ضمن الفهرس الحالي.
        </p>
      </div>
    );
  }

  const medianPpsqm = stats.median_price_per_sqm;
  const diffPct =
    effectivePpsqm !== null && medianPpsqm > 0
      ? ((effectivePpsqm - medianPpsqm) / medianPpsqm) * 100
      : null;

  let badgeMeta = {
    className: 'bg-[#E9F0EE] text-[#143F3B] border-[#143F3B]/15',
    label: 'متقارب مع وسيط المنطقة',
  };
  if (diffPct !== null) {
    if (diffPct <= -5) {
      badgeMeta = {
        className: 'bg-[#EDF5F0] text-[#2D6A4F] border-[#2D6A4F]/20',
        label: `أقل من وسيط المنطقة بـ ${formatNumber(Math.abs(diffPct))}%`,
      };
    } else if (diffPct >= 5) {
      badgeMeta = {
        className: 'bg-[#FDF6E7] text-[#9A6700] border-[#9A6700]/20',
        label: `أعلى من وسيط المنطقة بـ ${formatNumber(diffPct)}%`,
      };
    }
  }

  return (
    <section className="aqar-card p-5 sm:p-6 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-[#143F3B]">
          <BarChart3 className="w-5 h-5" />
          <h2 className="font-display font-bold text-base sm:text-lg">
            مؤشر سعر المتر في {stats.location}
          </h2>
        </div>

        {diffPct !== null && (
          <span
            className={`tabular-nums inline-flex items-center px-3 py-1 rounded-full text-xs font-semibold border ${badgeMeta.className}`}
          >
            {badgeMeta.label}
          </span>
        )}
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div className="bg-[#F7F5F0] border border-[#E5DFD3] rounded-xl p-3.5">
          <span className="block text-xs text-[#78716C]">سعر المتر لهذه الوحدة</span>
          <span className="tabular-nums font-display font-bold text-base text-[#1C1917]">
            {effectivePpsqm !== null ? formatPricePerSqm(effectivePpsqm) : 'غير محدد'}
          </span>
        </div>

        <div className="bg-[#E9F0EE]/60 border border-[#143F3B]/15 rounded-xl p-3.5">
          <span className="block text-xs text-[#57534E]">وسيط سعر المتر بالمنطقة</span>
          <span className="tabular-nums font-display font-bold text-base text-[#143F3B]">
            {formatPricePerSqm(medianPpsqm)}
          </span>
        </div>

        <div className="bg-[#F7F5F0] border border-[#E5DFD3] rounded-xl p-3.5">
          <span className="block text-xs text-[#78716C]">النطاق السعري المعتاد (P25–P75)</span>
          <span className="tabular-nums font-semibold text-xs sm:text-sm text-[#1C1917]">
            {stats.p25_price_per_sqm && stats.p75_price_per_sqm
              ? `${formatNumber(Math.round(stats.p25_price_per_sqm))} – ${formatNumber(Math.round(stats.p75_price_per_sqm))} ج.م/م²`
              : stats.avg_price_per_sqm
                ? `المتوسط: ${formatPricePerSqm(stats.avg_price_per_sqm)}`
                : 'غير متاح'}
          </span>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#78716C]">
        <span className="tabular-nums">
          استناداً إلى {formatNumber(stats.count)} وحدة مفهرسة في المنطقة.
        </span>
        <Link
          to="/evaluate"
          className="font-semibold text-[#143F3B] hover:text-[#B46440] underline underline-offset-4"
        >
          انتقل لأداة تقييم السعر العادل
        </Link>
      </div>
    </section>
  );
}

function PropertyDetailsContent({ property }: { property: Property }) {
  const compareCount = useAppStore((state) => state.compareItems.length);
  const {
    isFavorited,
    favoriteBusy,
    favoriteError,
    authPromptVisible,
    dismissAuthPrompt,
    handleToggleFavorite,
    isCompared,
    compareLimitNotice,
    handleToggleCompare,
  } = usePropertyActions(property);

  const [downPaymentPercent, setDownPaymentPercent] = useState(10);
  const [installmentYears, setInstallmentYears] = useState(8);

  const locationToQuery = property.location?.trim() ?? '';
  const transactionType = property.transaction_type === 'rent' ? 'rent' : 'sale';
  const { data: locationStats, isLoading: statsLoading } = useQuery({
    queryKey: ['location-price-stats', locationToQuery, transactionType],
    queryFn: () =>
      api.getLocationPriceStats({ location: locationToQuery, transaction_type: transactionType }),
    enabled: locationToQuery.length >= 2,
    staleTime: 5 * 60_000,
    retry: 0,
  });

  const validExternalUrl = safeHttpUrl(property.url);
  const effectivePpsqm = getEffectivePricePerSqm(property);
  const bedroomsLabel = formatBedroomsLabel(property.bedrooms);
  const bathroomsLabel = formatBathroomsLabel(property.bathrooms);
  const installment =
    property.transaction_type === 'sale' && property.price_period !== 'monthly'
      ? calculateInstallmentEstimate(property.price, downPaymentPercent, installmentYears)
      : null;
  const monthlyPrice = property.price_period === 'monthly';

  return (
    <div className={compareCount > 0 ? 'space-y-6 pb-28' : 'space-y-6'}>
      {/* Breadcrumb */}
      <nav aria-label="مسار التنقل" className="flex items-center gap-2 text-xs text-[#57534E]">
        <Link
          to="/"
          className="inline-flex items-center gap-1.5 font-semibold text-[#143F3B] hover:text-[#B46440] transition-colors"
        >
          <ArrowRight className="w-3.5 h-3.5" />
          <span>العودة إلى البحث</span>
        </Link>
        <span>/</span>
        <span className="truncate text-[#78716C]">{property.title}</span>
      </nav>

      {/* Main Property Header Card */}
      <section className="aqar-card p-6 sm:p-8 space-y-6">
        <div className="flex flex-col lg:flex-row lg:items-start justify-between gap-4">
          <div className="space-y-3 min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center px-3 py-1 rounded-full text-xs font-semibold bg-[#E9F0EE] text-[#143F3B] border border-[#143F3B]/15">
                {property.property_type || 'عقار'}
              </span>
              <span className="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium bg-[#EFECE4] text-[#57534E] border border-[#E5DFD3]">
                {property.source || 'مصدر مفهرس'}
              </span>
            </div>

            <h1 className="font-display font-bold text-2xl sm:text-3xl text-[#1C1917] leading-snug">
              {property.title}
            </h1>

            <div className="flex items-center gap-2 text-sm text-[#57534E]">
              <MapPin className="w-4 h-4 shrink-0 text-[#B46440]" />
              <span>{property.location || 'الموقع غير محدد'}</span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5 shrink-0">
            <button
              type="button"
              onClick={handleToggleFavorite}
              disabled={favoriteBusy}
              aria-pressed={isFavorited}
              className={[
                'px-4 py-2.5 rounded-xl border text-xs font-display font-semibold inline-flex items-center gap-2 transition-colors',
                isFavorited
                  ? 'bg-[#F7ECE6] text-[#B46440] border-[#B46440]/35'
                  : 'bg-[#FFFFFF] text-[#1C1917] border-[#E5DFD3] hover:bg-[#EFECE4]',
              ].join(' ')}
            >
              <Heart className="w-4 h-4" fill={isFavorited ? 'currentColor' : 'none'} />
              <span>{isFavorited ? 'في المفضلة' : 'حفظ بالمفضلة'}</span>
            </button>

            <button
              type="button"
              onClick={handleToggleCompare}
              aria-pressed={isCompared}
              className={[
                'px-4 py-2.5 rounded-xl border text-xs font-display font-semibold inline-flex items-center gap-2 transition-colors',
                isCompared
                  ? 'bg-[#143F3B] text-white border-[#143F3B]'
                  : 'bg-[#FFFFFF] text-[#1C1917] border-[#E5DFD3] hover:bg-[#EFECE4]',
              ].join(' ')}
            >
              <Scale className="w-4 h-4" />
              <span>{isCompared ? 'مضاف للمقارنة' : 'أضف للمقارنة'}</span>
            </button>

            {validExternalUrl ? (
              <a
                href={validExternalUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="aqar-btn-primary px-4 py-2.5 text-xs"
              >
                <span>فتح الإعلان الأصلي</span>
                <ExternalLink className="w-3.5 h-3.5" />
              </a>
            ) : (
              <span className="px-3.5 py-2.5 rounded-xl bg-[#EFECE4] border border-[#E5DFD3] text-xs text-[#78716C]">
                لا يوجد رابط مباشر
              </span>
            )}
          </div>
        </div>

        {authPromptVisible && (
          <div
            role="status"
            className="flex items-center justify-between gap-2 px-4 py-3 rounded-xl bg-[#FDF6E7] border border-[#9A6700]/20 text-xs text-[#9A6700]"
          >
            <span>
              يرجى{' '}
              <Link to="/auth" className="font-bold underline text-[#143F3B]">
                تسجيل الدخول
              </Link>{' '}
              لحفظ العقار في قائمة المفضلة الخاصة بك.
            </span>
            <button type="button" onClick={dismissAuthPrompt} aria-label="إغلاق التنبيه">
              <X className="w-4 h-4" />
            </button>
          </div>
        )}

        {compareLimitNotice && (
          <div role="status" className="px-4 py-3 rounded-xl bg-[#F7ECE6] text-xs text-[#995232]">
            الحد الأقصى للمقارنة 4 وحدات في وقت واحد. يمكنك إدارة المقارنة من الشريط السفلي.
          </div>
        )}

        {favoriteError && (
          <p role="alert" className="px-4 py-2.5 rounded-xl bg-[#FBEEEC] text-xs text-[#9E3B33]">
            {favoriteError}
          </p>
        )}

        {/* Key Metrics Strip */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3.5">
          <div className="bg-[#F7F5F0] border border-[#E5DFD3] rounded-2xl p-4 col-span-2 md:col-span-1">
            <span className="block text-xs text-[#78716C] mb-1">
              {monthlyPrice ? 'الإيجار الشهري المعلن' : 'السعر المعلن'}
            </span>
            <span className="tabular-nums font-display font-bold text-xl sm:text-2xl text-[#143F3B]">
              {formatPrice(property.price)}{monthlyPrice ? ' / شهر' : ''}
            </span>
          </div>

          <div className="bg-[#FFFFFF] border border-[#E5DFD3] rounded-2xl p-4">
            <span className="block text-xs text-[#78716C] mb-1">
              {monthlyPrice ? 'إيجار المتر الشهري' : 'سعر المتر'}
            </span>
            <span className="tabular-nums font-display font-bold text-base text-[#1C1917]">
              {effectivePpsqm !== null
                ? `${formatPricePerSqm(effectivePpsqm)}${monthlyPrice ? ' / شهر' : ''}`
                : 'غير محدد'}
            </span>
          </div>

          {property.area_sqm != null && property.area_sqm > 0 && (
            <div className="bg-[#FFFFFF] border border-[#E5DFD3] rounded-2xl p-4 flex items-center gap-3">
              <Maximize2 className="w-5 h-5 text-[#B46440] shrink-0" />
              <div>
                <span className="block text-xs text-[#78716C]">المساحة</span>
                <span className="tabular-nums font-display font-bold text-base text-[#1C1917]">
                  {formatNumber(property.area_sqm)} م²
                </span>
              </div>
            </div>
          )}

          {(bedroomsLabel || bathroomsLabel) && (
            <div className="bg-[#FFFFFF] border border-[#E5DFD3] rounded-2xl p-4 flex flex-col justify-center gap-1.5">
              {bedroomsLabel && (
                <span className="inline-flex items-center gap-2 text-sm font-semibold text-[#1C1917] tabular-nums">
                  <BedDouble className="w-4 h-4 text-[#B46440]" />
                  <span>{bedroomsLabel}</span>
                </span>
              )}
              {bathroomsLabel && (
                <span className="inline-flex items-center gap-2 text-sm font-semibold text-[#1C1917] tabular-nums">
                  <Bath className="w-4 h-4 text-[#B46440]" />
                  <span>{bathroomsLabel}</span>
                </span>
              )}
            </div>
          )}
        </div>
      </section>

      {/* Main Content Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 items-start">
        <div className="lg:col-span-2 space-y-6">
          {/* District Benchmark */}
          {locationToQuery.length >= 2 && (
            <DistrictBenchmarkCard
              property={property}
              stats={locationStats}
              isLoading={statsLoading}
            />
          )}

          {/* Description & Amenities */}
          <section className="aqar-card p-6 space-y-5">
            <div className="space-y-2.5">
              <h2 className="font-display font-bold text-lg text-[#1C1917]">
                تفاصيل العقار والوصف
              </h2>
              {property.description ? (
                <p className="text-sm text-[#57534E] leading-loose whitespace-pre-line">
                  {property.description}
                </p>
              ) : (
                <p className="text-sm text-[#78716C] italic">
                  لا يوجد وصف نصي إضافي مرفق لهذا العقار في المصدر الأصلي.
                </p>
              )}
            </div>

            {property.payment_method && (
              <div className="pt-4 border-t border-[#E5DFD3] flex flex-wrap items-center gap-2 text-sm">
                <span className="font-semibold text-[#1C1917]">طريقة السداد المعلنة:</span>
                <span className="px-3 py-1 rounded-full bg-[#EFECE4] border border-[#E5DFD3] text-xs font-medium text-[#1C1917]">
                  {property.payment_method}
                </span>
              </div>
            )}

            {property.amenities.length > 0 && (
              <div className="pt-4 border-t border-[#E5DFD3] space-y-3">
                <h3 className="font-display font-bold text-base text-[#1C1917]">
                  المزايا والمرافق المتوفرة
                </h3>
                <div className="flex flex-wrap gap-2">
                  {property.amenities.map((amenity, idx) => (
                    <span
                      key={`${amenity}-${idx}`}
                      className="inline-flex items-center px-3 py-1.5 rounded-full text-xs font-medium bg-[#EFECE4] text-[#1C1917] border border-[#E5DFD3]"
                    >
                      {amenity}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </section>

          {/* Interactive Installment Calculator */}
          <section className="aqar-card p-6 space-y-5">
            <div className="flex items-center gap-2 text-[#143F3B]">
              <Calculator className="w-5 h-5" />
              <h2 className="font-display font-bold text-lg text-[#1C1917]">
                حاسبة الأقساط الاسترشادية
              </h2>
            </div>

            {installment ? (
              <>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
                  <div className="space-y-2.5 bg-[#F7F5F0] border border-[#E5DFD3] rounded-2xl p-4">
                    <div className="flex items-center justify-between gap-2">
                      <label htmlFor="calc-down-payment" className="text-xs font-semibold text-[#1C1917]">
                        نسبة المقدم (%)
                      </label>
                      <input
                        id="calc-down-payment-num"
                        type="number"
                        min={5}
                        max={60}
                        step={5}
                        aria-label="نسبة المقدم بالنسب المئوية"
                        value={downPaymentPercent}
                        onChange={(e) => {
                          const next = Number(e.target.value);
                          if (Number.isFinite(next)) {
                            setDownPaymentPercent(Math.min(60, Math.max(0, next)));
                          }
                        }}
                        className="w-20 aqar-input py-1 px-2 text-center tabular-nums font-bold"
                      />
                    </div>
                    <input
                      id="calc-down-payment"
                      type="range"
                      min={5}
                      max={60}
                      step={5}
                      value={downPaymentPercent}
                      onChange={(e) => setDownPaymentPercent(Number(e.target.value))}
                      className="w-full accent-[#143F3B] cursor-pointer"
                    />
                    <div className="flex justify-between text-[11px] text-[#78716C] tabular-nums">
                      <span>5%</span>
                      <span>30%</span>
                      <span>60%</span>
                    </div>
                  </div>

                  <div className="space-y-2.5 bg-[#F7F5F0] border border-[#E5DFD3] rounded-2xl p-4">
                    <div className="flex items-center justify-between gap-2">
                      <label htmlFor="calc-years" className="text-xs font-semibold text-[#1C1917]">
                        مدة التقسيط (سنوات)
                      </label>
                      <input
                        id="calc-years-num"
                        type="number"
                        min={1}
                        max={15}
                        step={1}
                        aria-label="مدة التقسيط بالسنوات"
                        value={installmentYears}
                        onChange={(e) => {
                          const next = Number(e.target.value);
                          if (Number.isFinite(next)) {
                            setInstallmentYears(Math.min(15, Math.max(1, Math.round(next))));
                          }
                        }}
                        className="w-20 aqar-input py-1 px-2 text-center tabular-nums font-bold"
                      />
                    </div>
                    <input
                      id="calc-years"
                      type="range"
                      min={1}
                      max={15}
                      step={1}
                      value={installmentYears}
                      onChange={(e) => setInstallmentYears(Number(e.target.value))}
                      className="w-full accent-[#B46440] cursor-pointer"
                    />
                    <div className="flex justify-between text-[11px] text-[#78716C] tabular-nums">
                      <span>1 سنة</span>
                      <span>8 سنوات</span>
                      <span>15 سنة</span>
                    </div>
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
                  <div className="bg-[#EFECE4]/70 border border-[#E5DFD3] rounded-2xl p-4">
                    <span className="block text-xs text-[#57534E]">قيمة المقدم ({downPaymentPercent}%)</span>
                    <span className="tabular-nums font-display font-bold text-lg text-[#1C1917]">
                      {formatPrice(installment.downPayment)}
                    </span>
                  </div>
                  <div className="bg-[#EFECE4]/70 border border-[#E5DFD3] rounded-2xl p-4">
                    <span className="block text-xs text-[#57534E]">المتبقي للتقسيط</span>
                    <span className="tabular-nums font-display font-bold text-lg text-[#1C1917]">
                      {formatPrice(installment.financedAmount)}
                    </span>
                  </div>
                  <div className="bg-[#E9F0EE] border border-[#143F3B]/20 rounded-2xl p-4">
                    <span className="block text-xs text-[#143F3B]">
                      القسط الشهري التقديري ({installment.months} شهراً)
                    </span>
                    <span className="tabular-nums font-display font-bold text-lg text-[#143F3B]">
                      {formatPrice(installment.monthlyInstallment)}
                    </span>
                  </div>
                </div>

                <p className="text-xs text-[#78716C] leading-relaxed">
                  تنويه: هذه الحاسبة استرشادية وتفترض أقساطاً شهرية متساوية بدون احتساب فوائد بنكية أو دفعات استلام؛ يرجى مراجعة جدول السداد الرسمي للمطور أو البائع.
                </p>
              </>
            ) : monthlyPrice ? (
              <p className="text-sm text-[#78716C]">
                السعر إيجار شهري؛ حاسبة مقدم الشراء والتقسيط لا تنطبق على هذا العقار.
              </p>
            ) : (
              <p className="text-sm text-[#78716C]">
                حاسبة التقسيط غير متاحة لأن السعر غير محدد في الإعلان.
              </p>
            )}
          </section>

          {/* Provenance Card */}
          <section className="aqar-surface-soft p-5 space-y-2.5">
            <div className="flex items-center gap-2 text-sm font-display font-bold text-[#1C1917]">
              <Database className="w-4 h-4 text-[#143F3B]" />
              <span>توثيق المصدر وسجل الفهرسة</span>
            </div>
            <div className="flex flex-wrap gap-x-6 gap-y-2 text-xs text-[#57534E]">
              <span>
                المعرف: <code className="font-mono text-[#1C1917]" dir="ltr">{property.property_id}</code>
              </span>
              <span>
                المصدر: <strong className="text-[#1C1917]">{property.source}</strong>
              </span>
              {property.source_type && (
                <span>
                  النوع:{' '}
                  <strong className="text-[#1C1917]">
                    {property.source_type === 'website' ? 'بوابة إلكترونية' : 'بيانات مفهرسة (CSV)'}
                  </strong>
                </span>
              )}
              {property.scraped_at && (
                <span>
                  تاريخ الفهرسة: <strong className="text-[#1C1917]">{formatDate(property.scraped_at)}</strong>
                </span>
              )}
            </div>

            {(property.source_file || property.chunk_id) && (
              <div className="flex flex-wrap items-center gap-3 pt-1 text-[11px] text-[#78716C]">
                {property.source_file && (
                  <span className="inline-flex items-center gap-1 font-mono" dir="ltr">
                    <FileText className="w-3.5 h-3.5" />
                    <span>{property.source_file}</span>
                  </span>
                )}
                {property.chunk_id && (
                  <span className="font-mono bg-[#FFFFFF] border border-[#E5DFD3] px-2 py-0.5 rounded" dir="ltr">
                    chunk: {property.chunk_id}
                  </span>
                )}
              </div>
            )}
          </section>
        </div>

        {/* Sticky Interest Form Column */}
        <aside className="aqar-card p-6 lg:sticky lg:top-24">
          <PropertyInterestForm
            property={property}
            heading="تسجيل طلب اهتمام"
            paymentPlan={
              installment
                ? `مقدم ${downPaymentPercent}% / تقسيط ${installmentYears} سنوات`
                : monthlyPrice
                  ? 'استفسار عن إيجار شهري ومعاينة'
                  : property.payment_method ?? null
            }
          />
        </aside>
      </div>

      <CompareBar />
    </div>
  );
}

export function PropertyDetailsPage() {
  const { id } = useParams<{ id: string }>();
  const propertyId = id ?? '';

  const {
    data: property,
    isPending,
    isError,
    error,
    refetch,
  } = useQuery({
    queryKey: ['property', propertyId],
    queryFn: () => api.getProperty(propertyId),
    enabled: Boolean(propertyId),
    retry: 1,
  });

  if (!propertyId) {
    return (
      <div className="aqar-card p-8 text-center space-y-4 max-w-xl mx-auto">
        <h1 className="font-display font-bold text-xl text-[#1C1917]">معرّف العقار غير صالح</h1>
        <Link to="/" className="aqar-btn-primary px-5 py-2.5 text-sm">
          العودة إلى صفحة البحث
        </Link>
      </div>
    );
  }

  if (isPending) {
    return <DetailsSkeleton />;
  }

  if (isError || !property) {
    const isNotFound = error instanceof ApiError && error.status === 404;
    const message =
      error instanceof ApiError
        ? error.detail
        : 'تعذر تحميل بيانات العقار المطلوب حالياً.';

    return (
      <div className="aqar-card p-8 text-center space-y-4 max-w-xl mx-auto">
        <div className="w-12 h-12 rounded-2xl bg-[#FBEEEC] text-[#9E3B33] flex items-center justify-center mx-auto">
          <AlertCircle className="w-6 h-6" />
        </div>
        <div className="space-y-1.5">
          <h1 className="font-display font-bold text-xl text-[#1C1917]">
            {isNotFound ? 'العقار غير موجود في الفهرس' : 'تعذر تحميل تفاصيل العقار'}
          </h1>
          <p className="text-sm text-[#57534E]">{message}</p>
        </div>
        <div className="flex items-center justify-center gap-3">
          {!isNotFound && (
            <button
              type="button"
              onClick={() => void refetch()}
              className="aqar-btn-secondary px-4 py-2.5 text-sm"
            >
              إعادة المحاولة
            </button>
          )}
          <Link to="/" className="aqar-btn-primary px-5 py-2.5 text-sm">
            العودة إلى البحث
          </Link>
        </div>
      </div>
    );
  }

  return <PropertyDetailsContent property={property} />;
}

export default PropertyDetailsPage;
