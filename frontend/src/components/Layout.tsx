import { useState, type ReactNode } from 'react';
import { Link, NavLink, Outlet } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  ArrowLeftRight,
  Heart,
  LogOut,
  Menu,
  MessageSquareText,
  Scale,
  Search,
  User,
  UserCheck,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import { useAppStore } from '../store/useAppStore';
import type { HealthResponse } from '../types';

interface LayoutProps {
  children?: ReactNode;
}

interface NavItem {
  to: string;
  label: string;
  icon: typeof Search;
  end: boolean;
  badgeKey?: 'compare' | 'favorites';
}

const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'البحث', icon: Search, end: true },
  { to: '/chat', label: 'المساعد الذكي', icon: MessageSquareText, end: false },
  { to: '/evaluate', label: 'تقييم السعر', icon: Scale, end: false },
  { to: '/compare', label: 'المقارنة', icon: ArrowLeftRight, end: false, badgeKey: 'compare' },
  { to: '/favorites', label: 'المفضلة', icon: Heart, end: false, badgeKey: 'favorites' },
];

function BrandMark() {
  return (
    <svg
      width="38"
      height="38"
      viewBox="0 0 36 36"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
      className="shrink-0"
    >
      <rect width="36" height="36" rx="10" fill="#143F3B" />
      <path
        d="M9 26.5V15.5L18 9L27 15.5V26.5"
        stroke="#F7F5F0"
        strokeWidth="1.85"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M14.25 26.5V20C14.25 18.2051 15.7051 16.75 17.5 16.75H18.5C20.2949 16.75 21.75 18.2051 21.75 20V26.5"
        stroke="#F7F5F0"
        strokeWidth="1.75"
        strokeLinecap="round"
      />
      <circle cx="18" cy="13.25" r="1.65" fill="#B46440" />
      <path d="M7.5 26.5H28.5" stroke="#E5DFD3" strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  );
}

function getHealthMeta(
  health: HealthResponse | undefined,
  isLoading: boolean,
  isError: boolean
) {
  if (isLoading) {
    return {
      dotClass: 'bg-[#78716C] animate-pulse',
      pillClass: 'bg-[#EFECE4] text-[#57534E] border-[#E5DFD3]',
      label: 'فحص الجاهزية',
      title: 'جارٍ التحقق من اتصال الخدمات الخلفية',
    };
  }
  if (isError || !health) {
    return {
      dotClass: 'bg-[#9E3B33]',
      pillClass: 'bg-[#FBEEEC] text-[#9E3B33] border-[#9E3B33]/20',
      label: 'غير متصل',
      title: 'تعذر الوصول إلى خادم عقار ذكي',
    };
  }

  const details = `قاعدة البيانات: ${health.database === 'connected' ? 'متصلة' : 'غير متاحة'} • البحث الدلالي: ${health.qdrant === 'connected' ? 'متصل' : 'غير متاح'} • الذاكرة المؤقتة: ${health.redis === 'connected' ? 'متصلة' : 'غير متاحة'}`;

  if (health.status === 'ok') {
    return {
      dotClass: 'bg-[#2D6A4F]',
      pillClass: 'bg-[#EDF5F0] text-[#2D6A4F] border-[#2D6A4F]/20',
      label: 'النظام متصل',
      title: details,
    };
  }

  return {
    dotClass: 'bg-[#9A6700]',
    pillClass: 'bg-[#FDF6E7] text-[#9A6700] border-[#9A6700]/20',
    label: 'جاهزية جزئية',
    title: details,
  };
}

export function Layout({ children }: LayoutProps) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const user = useAppStore((state) => state.user);
  const compareCount = useAppStore((state) => state.compareItems.length);
  const favoritesCount = useAppStore((state) => state.favoriteIds.length);
  const clearAuth = useAppStore((state) => state.clearAuth);

  const {
    data: health,
    isLoading: healthLoading,
    isError: healthError,
  } = useQuery({
    queryKey: ['health'],
    queryFn: () => api.health(),
    staleTime: 60_000,
    refetchInterval: 60_000,
    retry: 1,
  });

  const healthMeta = getHealthMeta(health, healthLoading, healthError);

  const getBadgeCount = (badgeKey?: NavItem['badgeKey']) => {
    if (badgeKey === 'compare') return compareCount;
    if (badgeKey === 'favorites') return favoritesCount;
    return 0;
  };

  return (
    <div className="min-h-screen flex flex-col bg-[#F7F5F0] text-[#1C1917]">
      <header className="sticky top-0 z-40 bg-[#FFFFFF]/90 backdrop-blur-md border-b border-[#E5DFD3]">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-[72px] flex items-center justify-between gap-4">
          {/* Brand Identity */}
          <Link
            to="/"
            onClick={() => setMobileMenuOpen(false)}
            className="flex items-center gap-3 group shrink-0"
          >
            <BrandMark />
            <div className="flex flex-col leading-tight">
              <span className="font-display text-lg font-bold text-[#1C1917] group-hover:text-[#143F3B] transition-colors">
                عقار ذكي
              </span>
              <span className="text-[11px] font-medium text-[#78716C]">
                مستشار العقارات المصري
              </span>
            </div>
          </Link>

          {/* Desktop Navigation */}
          <nav
            aria-label="التنقل الرئيسي"
            className="hidden lg:flex items-center gap-1.5 bg-[#F7F5F0]/80 border border-[#E5DFD3] rounded-2xl p-1"
          >
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const badgeCount = getBadgeCount(item.badgeKey);
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    [
                      'inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-sm font-medium whitespace-nowrap transition-colors',
                      isActive
                        ? 'bg-[#FFFFFF] text-[#143F3B] shadow-xs border border-[#E5DFD3]'
                        : 'text-[#57534E] hover:text-[#1C1917] hover:bg-[#EFECE4]/70 border border-transparent',
                    ].join(' ')
                  }
                >
                  <Icon className="w-4 h-4 shrink-0" strokeWidth={1.75} />
                  <span>{item.label}</span>
                  {badgeCount > 0 && (
                    <span
                      className={[
                        'tabular-nums inline-flex items-center justify-center min-w-[20px] h-5 px-1.5 rounded-full text-[11px] font-semibold',
                        item.badgeKey === 'compare'
                          ? 'bg-[#B46440] text-white'
                          : 'bg-[#E9F0EE] text-[#143F3B]',
                      ].join(' ')}
                    >
                      {badgeCount}
                    </span>
                  )}
                </NavLink>
              );
            })}
          </nav>

          {/* Status & Account Actions */}
          <div className="hidden lg:flex items-center gap-2.5 shrink-0">
            <div
              title={healthMeta.title}
              aria-label={healthMeta.title}
              className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-full border text-xs font-medium whitespace-nowrap ${healthMeta.pillClass}`}
            >
              <span className={`w-2 h-2 rounded-full ${healthMeta.dotClass}`} />
              <span>{healthMeta.label}</span>
            </div>

            {user ? (
              <div className="inline-flex items-center gap-1 rounded-full bg-[#EFECE4] border border-[#E5DFD3] p-1 ps-3">
                <Link
                  to="/auth"
                  className="inline-flex items-center gap-2 text-xs font-semibold text-[#1C1917] hover:text-[#143F3B] transition-colors"
                >
                  <UserCheck className="w-3.5 h-3.5 text-[#143F3B]" strokeWidth={1.85} />
                  <span className="max-w-[130px] truncate">{user.full_name}</span>
                </Link>
                <button
                  type="button"
                  onClick={clearAuth}
                  title="تسجيل الخروج"
                  aria-label="تسجيل الخروج"
                  className="p-1.5 rounded-full text-[#57534E] hover:text-[#9E3B33] hover:bg-[#FBEEEC] transition-colors"
                >
                  <LogOut className="w-3.5 h-3.5" strokeWidth={1.85} />
                </button>
              </div>
            ) : (
              <Link
                to="/auth"
                className="inline-flex items-center gap-2 px-4 py-2 rounded-full text-xs font-semibold whitespace-nowrap bg-[#143F3B] text-white hover:bg-[#0E2F2C] transition-colors"
              >
                <User className="w-3.5 h-3.5" strokeWidth={1.85} />
                <span>تسجيل الدخول</span>
              </Link>
            )}
          </div>

          {/* Mobile Controls */}
          <div className="flex lg:hidden items-center gap-2">
            <span
              title={healthMeta.title}
              aria-label={healthMeta.title}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-[11px] font-medium ${healthMeta.pillClass}`}
            >
              <span className={`w-2 h-2 rounded-full ${healthMeta.dotClass}`} />
              <span className="hidden sm:inline">{healthMeta.label}</span>
            </span>

            <button
              type="button"
              onClick={() => setMobileMenuOpen((prev) => !prev)}
              aria-expanded={mobileMenuOpen}
              aria-label={mobileMenuOpen ? 'إغلاق القائمة' : 'فتح القائمة'}
              className="p-2 rounded-xl border border-[#E5DFD3] bg-[#FFFFFF] text-[#1C1917] hover:bg-[#EFECE4] transition-colors"
            >
              {mobileMenuOpen ? (
                <X className="w-5 h-5" strokeWidth={1.85} />
              ) : (
                <Menu className="w-5 h-5" strokeWidth={1.85} />
              )}
            </button>
          </div>
        </div>

        {/* Mobile Navigation Drawer */}
        {mobileMenuOpen && (
          <div className="lg:hidden border-t border-[#E5DFD3] bg-[#FFFFFF] px-4 py-4 space-y-3">
            <nav aria-label="التنقل على الجوال" className="flex flex-col gap-1.5">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon;
                const badgeCount = getBadgeCount(item.badgeKey);
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.end}
                    onClick={() => setMobileMenuOpen(false)}
                    className={({ isActive }) =>
                      [
                        'flex items-center justify-between px-3.5 py-2.5 rounded-xl text-sm font-medium transition-colors',
                        isActive
                          ? 'bg-[#E9F0EE] text-[#143F3B] border border-[#143F3B]/15'
                          : 'text-[#57534E] hover:bg-[#EFECE4] hover:text-[#1C1917]',
                      ].join(' ')
                    }
                  >
                    <span className="inline-flex items-center gap-2.5">
                      <Icon className="w-4 h-4 shrink-0" strokeWidth={1.75} />
                      <span>{item.label}</span>
                    </span>
                    {badgeCount > 0 && (
                      <span
                        className={[
                          'tabular-nums inline-flex items-center justify-center min-w-[22px] h-5 px-1.5 rounded-full text-xs font-semibold',
                          item.badgeKey === 'compare'
                            ? 'bg-[#B46440] text-white'
                            : 'bg-[#FFFFFF] text-[#143F3B] border border-[#E5DFD3]',
                        ].join(' ')}
                      >
                        {badgeCount}
                      </span>
                    )}
                  </NavLink>
                );
              })}
            </nav>

            <div className="pt-3 border-t border-[#E5DFD3] flex items-center justify-between gap-3">
              {user ? (
                <>
                  <Link
                    to="/auth"
                    onClick={() => setMobileMenuOpen(false)}
                    className="inline-flex items-center gap-2 text-sm font-semibold text-[#1C1917]"
                  >
                    <UserCheck className="w-4 h-4 text-[#143F3B]" strokeWidth={1.85} />
                    <span>{user.full_name}</span>
                  </Link>
                  <button
                    type="button"
                    onClick={() => {
                      clearAuth();
                      setMobileMenuOpen(false);
                    }}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium text-[#9E3B33] bg-[#FBEEEC] border border-[#9E3B33]/20"
                  >
                    <LogOut className="w-3.5 h-3.5" strokeWidth={1.85} />
                    <span>خروج</span>
                  </button>
                </>
              ) : (
                <Link
                  to="/auth"
                  onClick={() => setMobileMenuOpen(false)}
                  className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl text-sm font-semibold bg-[#143F3B] text-white hover:bg-[#0E2F2C] transition-colors"
                >
                  <User className="w-4 h-4" strokeWidth={1.85} />
                  <span>تسجيل الدخول أو إنشاء حساب</span>
                </Link>
              )}
            </div>
          </div>
        )}
      </header>

      <main className="flex-1 w-full max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
        {children ?? <Outlet />}
      </main>

      <footer className="border-t border-[#E5DFD3] bg-[#EFECE4]/60 mt-auto">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 flex flex-col md:flex-row items-start md:items-center justify-between gap-4 text-xs text-[#57534E]">
          <div className="space-y-1">
            <p className="font-display font-semibold text-[#1C1917]">
              عقار ذكي — منصة البحث والتقييم العقاري في السوق المصري
            </p>
            <p className="text-[#78716C] leading-relaxed">
              مصادر البيانات: قاعدة البيانات المفهرسة، Property Finder مصر، Nawy، وAqarmap.
            </p>
          </div>
          <p className="text-[#78716C] max-w-xl leading-relaxed">
            تنويه أكاديمي واسترشادي: المؤشرات السعرية وتقديرات القيمة العادلة والأقساط الشهرية مبنية على بيانات السوق المتاحة لأغراض البحث والمقارنة، ولا تغني عن المعاينة الميدانية أو التقييم العقاري والقانوني المعتمد.
          </p>
        </div>
      </footer>
    </div>
  );
}

export default Layout;
