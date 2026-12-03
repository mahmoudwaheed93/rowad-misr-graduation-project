import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { AlertCircle, Heart, LogIn, Search } from 'lucide-react';
import { ApiError, api } from '../api/client';
import CompareBar from '../components/CompareBar';
import PropertyCard from '../components/PropertyCard';
import PropertyModal from '../components/PropertyModal';
import { formatDate, formatNumber } from '../lib/format';
import { useAppStore } from '../store/useAppStore';
import type { Property } from '../types';

function FavoritesSkeleton() {
  return (
    <div aria-label="جارٍ تحميل المفضلة" className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
      {Array.from({ length: 3 }).map((_, idx) => (
        <div key={idx} className="aqar-card p-5 space-y-4 animate-pulse">
          <div className="flex justify-between">
            <div className="h-6 w-20 rounded-full bg-[#EFECE4]" />
            <div className="h-8 w-16 rounded-xl bg-[#EFECE4]" />
          </div>
          <div className="h-5 w-4/5 rounded bg-[#EFECE4]" />
          <div className="h-4 w-1/2 rounded bg-[#EFECE4]" />
          <div className="h-12 w-full rounded-xl bg-[#F7F5F0]" />
          <div className="h-8 w-full rounded-xl bg-[#EFECE4]" />
        </div>
      ))}
    </div>
  );
}

export function FavoritesPage() {
  const token = useAppStore((state) => state.token);
  const clearAuth = useAppStore((state) => state.clearAuth);
  const setFavoriteIds = useAppStore((state) => state.setFavoriteIds);
  const compareCount = useAppStore((state) => state.compareItems.length);

  const [modalProperty, setModalProperty] = useState<Property | null>(null);

  const {
    data: favorites,
    isPending,
    isError,
    error,
    refetch,
  } = useQuery({
    queryKey: ['favorites', token],
    queryFn: () => api.listFavorites(),
    enabled: Boolean(token),
    retry: 1,
  });

  useEffect(() => {
    if (favorites) {
      setFavoriteIds(favorites.map((item) => item.property_id));
    }
  }, [favorites, setFavoriteIds]);

  useEffect(() => {
    if (error instanceof ApiError && error.status === 401) {
      clearAuth();
    }
  }, [error, clearAuth]);

  if (!token) {
    return (
      <div className={compareCount > 0 ? 'pb-28' : ''}>
        <div className="aqar-card p-8 sm:p-10 text-center space-y-5 max-w-xl mx-auto">
          <div className="w-12 h-12 rounded-2xl bg-[#F7ECE6] text-[#B46440] flex items-center justify-center mx-auto">
            <Heart className="w-6 h-6" strokeWidth={1.85} />
          </div>

          <div className="space-y-2">
            <h1 className="font-display font-bold text-2xl text-[#1C1917]">
              قائمة العقارات المفضلة
            </h1>
            <p className="text-sm text-[#57534E] leading-relaxed">
              سجّل الدخول لحفظ الوحدات التي تهمك ومزامنتها عبر جلساتك والرجوع إليها للمقارنة وطلب المعاينة في أي وقت.
            </p>
          </div>

          <div className="flex flex-wrap items-center justify-center gap-3 pt-1">
            <Link to="/auth" className="aqar-btn-primary px-5 py-2.5 text-sm">
              <LogIn className="w-4 h-4" />
              <span>تسجيل الدخول أو إنشاء حساب</span>
            </Link>
            <Link to="/" className="aqar-btn-secondary px-5 py-2.5 text-sm">
              <Search className="w-4 h-4" />
              <span>تصفح العقارات</span>
            </Link>
          </div>
        </div>
        <CompareBar />
      </div>
    );
  }

  const errorDetail =
    error instanceof ApiError
      ? error.detail
      : isError
        ? 'تعذر تحميل قائمة المفضلة حالياً، يرجى المحاولة مرة أخرى.'
        : null;

  const favoriteItems = favorites ?? [];

  return (
    <div className={compareCount > 0 ? 'space-y-6 pb-28' : 'space-y-6'}>
      <header className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2.5">
            <h1 className="font-display font-bold text-2xl text-[#1C1917]">العقارات المفضلة</h1>
            {!isPending && !isError && (
              <span className="tabular-nums inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-[#F7ECE6] text-[#995232] border border-[#B46440]/20">
                {formatNumber(favoriteItems.length)} عقار
              </span>
            )}
          </div>
          <p className="text-sm text-[#57534E]">
            الوحدات المحفوظة في حسابك لسهولة المراجعة والمقارنة وطلب المعاينة.
          </p>
        </div>

        <Link to="/" className="aqar-btn-secondary px-4 py-2 text-xs self-start sm:self-auto">
          <Search className="w-3.5 h-3.5" />
          <span>إضافة عقارات أخرى</span>
        </Link>
      </header>

      {isPending && <FavoritesSkeleton />}

      {errorDetail && (
        <div
          role="alert"
          className="rounded-2xl border border-[#9E3B33]/25 bg-[#FBEEEC] p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4"
        >
          <div className="flex items-start gap-3">
            <AlertCircle className="w-5 h-5 text-[#9E3B33] shrink-0 mt-0.5" />
            <div className="space-y-1">
              <h2 className="font-display font-bold text-sm text-[#9E3B33]">
                تعذر تحميل المفضلة
              </h2>
              <p className="text-xs text-[#57534E]">{errorDetail}</p>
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

      {!isPending && !isError && favoriteItems.length === 0 && (
        <div className="aqar-card p-8 sm:p-10 text-center space-y-4 max-w-xl mx-auto">
          <div className="w-12 h-12 rounded-2xl bg-[#EFECE4] text-[#57534E] flex items-center justify-center mx-auto">
            <Heart className="w-6 h-6" strokeWidth={1.75} />
          </div>
          <div className="space-y-1.5">
            <h2 className="font-display font-bold text-lg text-[#1C1917]">
              لا توجد عقارات محفوظة في المفضلة بعد
            </h2>
            <p className="text-sm text-[#57534E] leading-relaxed">
              اضغط على أيقونة القلب في أي بطاقة عقار لحفظه هنا والعودة إليه بسهولة.
            </p>
          </div>
          <Link to="/" className="aqar-btn-primary px-5 py-2.5 text-sm">
            <Search className="w-4 h-4" />
            <span>ابدأ البحث عن عقارات</span>
          </Link>
        </div>
      )}

      {!isPending && !isError && favoriteItems.length > 0 && (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
          {favoriteItems.map((fav) => (
            <div key={fav.id} className="flex flex-col gap-1.5">
              <PropertyCard
                property={fav.property_data}
                onOpen={setModalProperty}
              />
              <span className="text-[11px] text-[#78716C] px-2">
                تم الحفظ في {formatDate(fav.created_at)}
              </span>
            </div>
          ))}
        </div>
      )}

      <PropertyModal
        property={modalProperty}
        onClose={() => setModalProperty(null)}
      />

      <CompareBar />
    </div>
  );
}

export default FavoritesPage;
