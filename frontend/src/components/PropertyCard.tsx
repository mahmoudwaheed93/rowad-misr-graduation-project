import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import {
  Bath,
  BedDouble,
  ExternalLink,
  Heart,
  MapPin,
  Maximize2,
  Scale,
  X,
} from 'lucide-react';
import { ApiError, api } from '../api/client';
import { formatNumber, formatPrice, formatPricePerSqm, safeHttpUrl } from '../lib/format';
import { MAX_COMPARE_ITEMS, useAppStore } from '../store/useAppStore';
import type { Property } from '../types';

export interface PropertyCardProps {
  property: Property;
  onOpen?: (property: Property) => void;
  onFavoriteRemoved?: (propertyId: string) => void;
}

export interface InstallmentEstimate {
  downPayment: number;
  financedAmount: number;
  months: number;
  monthlyInstallment: number;
  downPaymentPercent: number;
  years: number;
}

export function getEffectivePricePerSqm(property: Property): number | null {
  if (
    property.price_per_sqm !== null &&
    property.price_per_sqm !== undefined &&
    Number.isFinite(property.price_per_sqm) &&
    property.price_per_sqm > 0
  ) {
    return property.price_per_sqm;
  }
  if (
    property.price !== null &&
    property.price !== undefined &&
    Number.isFinite(property.price) &&
    property.price > 0 &&
    property.area_sqm !== null &&
    property.area_sqm !== undefined &&
    Number.isFinite(property.area_sqm) &&
    property.area_sqm > 0
  ) {
    return property.price / property.area_sqm;
  }
  return null;
}

export function formatBedroomsLabel(bedrooms?: number | null): string | null {
  if (bedrooms === null || bedrooms === undefined || !Number.isFinite(bedrooms)) {
    return null;
  }
  const rounded = Math.round(bedrooms);
  if (rounded === 0) return 'استوديو';
  if (rounded === 1) return 'غرفة واحدة';
  if (rounded === 2) return 'غرفتان';
  if (rounded >= 3 && rounded <= 10) return `${rounded} غرف`;
  return `${rounded} غرفة`;
}

export function formatBathroomsLabel(bathrooms?: number | null): string | null {
  if (bathrooms === null || bathrooms === undefined || !Number.isFinite(bathrooms)) {
    return null;
  }
  const rounded = Math.round(bathrooms);
  if (rounded === 1) return 'حمام واحد';
  if (rounded === 2) return 'حمامان';
  if (rounded >= 3 && rounded <= 10) return `${rounded} حمامات`;
  return `${rounded} حمام`;
}

export function calculateInstallmentEstimate(
  price?: number | null,
  downPaymentPercent = 10,
  years = 8
): InstallmentEstimate | null {
  if (price === null || price === undefined || !Number.isFinite(price) || price <= 0) {
    return null;
  }
  const safeDownPct = Math.min(95, Math.max(0, downPaymentPercent));
  const safeYears = Math.min(30, Math.max(1, Math.round(years)));
  const downPayment = price * (safeDownPct / 100);
  const financedAmount = Math.max(0, price - downPayment);
  const months = safeYears * 12;
  const monthlyInstallment = financedAmount / months;

  return {
    downPayment,
    financedAmount,
    months,
    monthlyInstallment,
    downPaymentPercent: safeDownPct,
    years: safeYears,
  };
}

export function usePropertyActions(
  property: Property,
  options?: { onFavoriteRemoved?: (propertyId: string) => void }
) {
  const queryClient = useQueryClient();
  const token = useAppStore((state) => state.token);
  const clearAuth = useAppStore((state) => state.clearAuth);
  const favoriteIds = useAppStore((state) => state.favoriteIds);
  const addFavoriteId = useAppStore((state) => state.addFavoriteId);
  const removeFavoriteId = useAppStore((state) => state.removeFavoriteId);
  const compareItems = useAppStore((state) => state.compareItems);
  const toggleCompareItem = useAppStore((state) => state.toggleCompareItem);

  const [favoriteBusy, setFavoriteBusy] = useState(false);
  const [favoriteError, setFavoriteError] = useState<string | null>(null);
  const [authPromptVisible, setAuthPromptVisible] = useState(false);
  const [compareLimitNotice, setCompareLimitNotice] = useState(false);

  const isFavorited = Boolean(token) && favoriteIds.includes(property.property_id);
  const isCompared = compareItems.some((item) => item.property_id === property.property_id);

  useEffect(() => {
    setFavoriteError(null);
    setAuthPromptVisible(false);
    setCompareLimitNotice(false);
  }, [property.property_id]);

  useEffect(() => {
    if (!compareLimitNotice) return undefined;
    const timer = window.setTimeout(() => setCompareLimitNotice(false), 3500);
    return () => window.clearTimeout(timer);
  }, [compareLimitNotice]);

  const handleToggleFavorite = async () => {
    if (favoriteBusy) return;
    setFavoriteError(null);

    if (!token) {
      setAuthPromptVisible(true);
      return;
    }

    setAuthPromptVisible(false);
    setFavoriteBusy(true);

    try {
      if (isFavorited) {
        try {
          await api.removeFavorite(property.property_id);
        } catch (err) {
          if (err instanceof ApiError && err.status === 404) {
            // Already absent on server; keep local state synchronized.
          } else {
            throw err;
          }
        }
        removeFavoriteId(property.property_id);
        await queryClient.invalidateQueries({ queryKey: ['favorites'] });
        options?.onFavoriteRemoved?.(property.property_id);
      } else {
        await api.addFavorite({
          property_id: property.property_id,
          property_data: property,
        });
        addFavoriteId(property.property_id);
        await queryClient.invalidateQueries({ queryKey: ['favorites'] });
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        clearAuth();
        setAuthPromptVisible(true);
      } else if (err instanceof ApiError) {
        setFavoriteError(err.detail);
      } else {
        setFavoriteError('تعذر تحديث المفضلة حالياً، يرجى المحاولة مرة أخرى.');
      }
    } finally {
      setFavoriteBusy(false);
    }
  };

  const handleToggleCompare = () => {
    if (!isCompared && compareItems.length >= MAX_COMPARE_ITEMS) {
      setCompareLimitNotice(true);
      return;
    }
    setCompareLimitNotice(false);
    toggleCompareItem(property);
  };

  return {
    isFavorited,
    favoriteBusy,
    favoriteError,
    authPromptVisible,
    dismissAuthPrompt: () => setAuthPromptVisible(false),
    handleToggleFavorite,
    isCompared,
    compareLimitNotice,
    dismissCompareNotice: () => setCompareLimitNotice(false),
    handleToggleCompare,
  };
}

export function PropertyCard({ property, onOpen, onFavoriteRemoved }: PropertyCardProps) {
  const {
    isFavorited,
    favoriteBusy,
    favoriteError,
    authPromptVisible,
    dismissAuthPrompt,
    handleToggleFavorite,
    isCompared,
    compareLimitNotice,
    dismissCompareNotice,
    handleToggleCompare,
  } = usePropertyActions(property, { onFavoriteRemoved });

  const detailUrl = `/properties/${encodeURIComponent(property.property_id)}`;
  const validExternalUrl = safeHttpUrl(property.url);
  const effectivePpsqm = getEffectivePricePerSqm(property);
  const bedroomsLabel = formatBedroomsLabel(property.bedrooms);
  const bathroomsLabel = formatBathroomsLabel(property.bathrooms);
  const hasArea =
    property.area_sqm !== null &&
    property.area_sqm !== undefined &&
    Number.isFinite(property.area_sqm) &&
    property.area_sqm > 0;
  const hasAnySpec = Boolean(bedroomsLabel || bathroomsLabel || hasArea);

  return (
    <article className="aqar-card-interactive flex flex-col justify-between p-5">
      <div className="space-y-3.5">
        {/* Top Provenance Band */}
        <div className="flex items-start justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5 min-w-0">
            <span className="inline-flex items-center px-2.5 py-1 rounded-full text-xs font-semibold bg-[#E9F0EE] text-[#143F3B] border border-[#143F3B]/15">
              {property.property_type || 'عقار'}
            </span>
            <span className="inline-flex items-center px-2.5 py-1 rounded-full text-xs font-semibold bg-[#F7ECE6] text-[#995232] border border-[#B46440]/20">
              {property.transaction_type === 'rent'
                ? property.price_period === 'monthly' ? 'إيجار شهري' : 'إيجار (الفترة غير محددة)'
                : property.transaction_type === 'sale' ? 'للبيع' : 'نوع المعاملة غير محدد'}
            </span>
            <span className="inline-flex items-center px-2.5 py-1 rounded-full text-xs font-medium bg-[#EFECE4] text-[#57534E] border border-[#E5DFD3] truncate max-w-[140px]">
              {property.source || 'مصدر مفهرس'}
            </span>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={handleToggleFavorite}
              disabled={favoriteBusy}
              aria-pressed={isFavorited}
              aria-label={isFavorited ? 'إزالة من المفضلة' : 'حفظ في المفضلة'}
              title={isFavorited ? 'إزالة من المفضلة' : 'حفظ في المفضلة'}
              className={[
                'p-2 rounded-xl border transition-colors disabled:opacity-50',
                isFavorited
                  ? 'bg-[#F7ECE6] text-[#B46440] border-[#B46440]/35'
                  : 'bg-[#FFFFFF] text-[#57534E] border-[#E5DFD3] hover:text-[#B46440] hover:border-[#B46440]/40 hover:bg-[#F7ECE6]/50',
              ].join(' ')}
            >
              <Heart
                className="w-4 h-4"
                strokeWidth={1.85}
                fill={isFavorited ? 'currentColor' : 'none'}
              />
            </button>

            <button
              type="button"
              onClick={handleToggleCompare}
              aria-pressed={isCompared}
              aria-label={isCompared ? 'إزالة من المقارنة' : 'إضافة للمقارنة'}
              title={isCompared ? 'مضاف للمقارنة' : 'إضافة للمقارنة'}
              className={[
                'p-2 rounded-xl border transition-colors',
                isCompared
                  ? 'bg-[#143F3B] text-white border-[#143F3B]'
                  : 'bg-[#FFFFFF] text-[#57534E] border-[#E5DFD3] hover:text-[#143F3B] hover:border-[#143F3B]/40 hover:bg-[#E9F0EE]/60',
              ].join(' ')}
            >
              <Scale className="w-4 h-4" strokeWidth={1.85} />
            </button>
          </div>
        </div>

        {/* Inline Feedback Notices */}
        {authPromptVisible && (
          <div
            role="status"
            className="flex items-center justify-between gap-2 px-3 py-2 rounded-xl bg-[#FDF6E7] border border-[#9A6700]/20 text-xs text-[#9A6700]"
          >
            <span className="leading-snug">
              لحفظ العقار في المفضلة،{' '}
              <Link to="/auth" className="font-bold underline text-[#143F3B]">
                سجّل الدخول
              </Link>
              .
            </span>
            <button
              type="button"
              onClick={dismissAuthPrompt}
              aria-label="إغلاق التنبيه"
              className="p-0.5 rounded hover:bg-[#9A6700]/10"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {compareLimitNotice && (
          <div
            role="status"
            className="flex items-center justify-between gap-2 px-3 py-2 rounded-xl bg-[#F7ECE6] border border-[#B46440]/25 text-xs text-[#995232]"
          >
            <span>الحد الأقصى للمقارنة {MAX_COMPARE_ITEMS} وحدات في وقت واحد.</span>
            <button
              type="button"
              onClick={dismissCompareNotice}
              aria-label="إغلاق التنبيه"
              className="p-0.5 rounded hover:bg-[#B46440]/10"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {favoriteError && (
          <p role="alert" className="text-xs text-[#9E3B33] bg-[#FBEEEC] px-3 py-1.5 rounded-lg">
            {favoriteError}
          </p>
        )}

        {/* Title & Location */}
        <div className="space-y-1.5">
          <h3 className="font-display font-bold text-base sm:text-[17px] text-[#1C1917] leading-snug line-clamp-2">
            <Link to={detailUrl} className="hover:text-[#143F3B] transition-colors">
              {property.title}
            </Link>
          </h3>

          <div className="flex items-center gap-1.5 text-sm text-[#57534E]">
            <MapPin className="w-4 h-4 shrink-0 text-[#B46440]" strokeWidth={1.85} />
            <span className="truncate">{property.location || 'الموقع غير محدد'}</span>
          </div>
        </div>

        {/* Price & Price per sqm */}
        <div className="bg-[#F7F5F0] border border-[#E5DFD3] rounded-xl px-3.5 py-3 flex flex-wrap items-center justify-between gap-2">
          <span className="tabular-nums font-display font-bold text-lg sm:text-xl text-[#143F3B]">
            {formatPrice(property.price)}{property.price_period === 'monthly' ? ' / شهر' : ''}
          </span>
          {effectivePpsqm !== null && (
            <span className="tabular-nums inline-flex items-center px-2.5 py-1 rounded-full text-xs font-semibold bg-[#FFFFFF] text-[#57534E] border border-[#E5DFD3]">
              {formatPricePerSqm(effectivePpsqm)}{property.price_period === 'monthly' ? ' / شهر' : ''}
            </span>
          )}
        </div>

        {/* Honest Specs Row */}
        {hasAnySpec && (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs font-medium text-[#57534E] pt-0.5">
            {bedroomsLabel && (
              <span className="inline-flex items-center gap-1.5 tabular-nums">
                <BedDouble className="w-4 h-4 text-[#78716C]" strokeWidth={1.75} />
                <span>{bedroomsLabel}</span>
              </span>
            )}
            {bathroomsLabel && (
              <span className="inline-flex items-center gap-1.5 tabular-nums">
                <Bath className="w-4 h-4 text-[#78716C]" strokeWidth={1.75} />
                <span>{bathroomsLabel}</span>
              </span>
            )}
            {hasArea && property.area_sqm !== null && property.area_sqm !== undefined && (
              <span className="inline-flex items-center gap-1.5 tabular-nums">
                <Maximize2 className="w-4 h-4 text-[#78716C]" strokeWidth={1.75} />
                <span>{formatNumber(property.area_sqm)} م²</span>
              </span>
            )}
          </div>
        )}

        {property.payment_method && (
          <p className="text-xs text-[#78716C] truncate">
            السداد: <span className="text-[#57534E] font-medium">{property.payment_method}</span>
          </p>
        )}
      </div>

      {/* Action Footer */}
      <div className="pt-3.5 mt-4 border-t border-[#E5DFD3] flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          {onOpen ? (
            <>
              <button
                type="button"
                onClick={() => onOpen(property)}
                className="aqar-btn-primary px-3.5 py-2 text-xs"
              >
                عرض التفاصيل
              </button>
              <Link to={detailUrl} className="aqar-btn-secondary px-3 py-2 text-xs">
                صفحة العقار
              </Link>
            </>
          ) : (
            <Link to={detailUrl} className="aqar-btn-primary px-3.5 py-2 text-xs">
              عرض التفاصيل
            </Link>
          )}
        </div>

        {validExternalUrl ? (
          <a
            href={validExternalUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold text-[#143F3B] hover:text-[#B46440] hover:bg-[#EFECE4]/70 transition-colors"
          >
            <span>فتح الإعلان</span>
            <ExternalLink className="w-3.5 h-3.5" strokeWidth={1.85} />
          </a>
        ) : (
          <span className="text-xs text-[#78716C] px-1">لا يوجد رابط مباشر</span>
        )}
      </div>
    </article>
  );
}

export default PropertyCard;
