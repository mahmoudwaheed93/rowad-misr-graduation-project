import { useEffect, useState, type FormEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertCircle,
  Ban,
  Building2,
  CheckCircle2,
  Clock,
  ExternalLink,
  Eye,
  EyeOff,
  FileText,
  Loader2,
  Lock,
  LogIn,
  LogOut,
  Mail,
  MapPin,
  Phone,
  RefreshCw,
  ShieldCheck,
  Trash2,
  User,
  UserCheck,
  UserPlus,
} from 'lucide-react';
import { ApiError, api } from '../api/client';
import { formatDate, formatPrice, safeHttpUrl } from '../lib/format';
import { useAppStore } from '../store/useAppStore';
import type { InterestOut, InterestStatus } from '../types';

type AuthMode = 'login' | 'register';

function getInterestStatusMeta(status: string) {
  switch (status) {
    case 'pending':
      return {
        label: 'قيد المراجعة',
        className: 'bg-[#FDF6E7] text-[#9A6700] border-[#9A6700]/25',
      };
    case 'contacted':
      return {
        label: 'تم التواصل',
        className: 'bg-[#E9F0EE] text-[#143F3B] border-[#143F3B]/25',
      };
    case 'scheduled':
      return {
        label: 'موعد معاينة مجدول',
        className: 'bg-[#EDF5F0] text-[#2D6A4F] border-[#2D6A4F]/25',
      };
    case 'closed':
      return {
        label: 'مكتمل',
        className: 'bg-[#EFECE4] text-[#57534E] border-[#D2C9B8]',
      };
    case 'cancelled':
      return {
        label: 'ملغي',
        className: 'bg-[#FBEEEC] text-[#9E3B33] border-[#9E3B33]/25',
      };
    default:
      return {
        label: status || 'قيد المراجعة',
        className: 'bg-[#EFECE4] text-[#57534E] border-[#D2C9B8]',
      };
  }
}

function getSafeRedirectTarget(rawNext: string | null): string | null {
  if (!rawNext) return null;
  const trimmed = rawNext.trim();
  if (trimmed.startsWith('/') && !trimmed.startsWith('//')) {
    return trimmed;
  }
  return null;
}

export function AuthPage() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const token = useAppStore((s) => s.token);
  const storedUser = useAppStore((s) => s.user);
  const setAuth = useAppStore((s) => s.setAuth);
  const setUser = useAppStore((s) => s.setUser);
  const clearAuth = useAppStore((s) => s.clearAuth);

  const [mode, setMode] = useState<AuthMode>(() =>
    searchParams.get('tab') === 'register' ? 'register' : 'login'
  );

  // Login form state
  const [loginEmail, setLoginEmail] = useState('');
  const [loginPassword, setLoginPassword] = useState('');
  const [showLoginPassword, setShowLoginPassword] = useState(false);

  // Register form state
  const [regName, setRegName] = useState('');
  const [regEmail, setRegEmail] = useState('');
  const [regPhone, setRegPhone] = useState('');
  const [regPassword, setRegPassword] = useState('');
  const [showRegPassword, setShowRegPassword] = useState(false);

  const [formError, setFormError] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);

  const redirectTarget = getSafeRedirectTarget(searchParams.get('next'));

  const meQuery = useQuery({
    queryKey: ['auth-me', token],
    queryFn: () => api.me(),
    enabled: Boolean(token),
    retry: false,
    staleTime: 60_000,
  });

  useEffect(() => {
    if (meQuery.data) {
      setUser(meQuery.data);
    }
  }, [meQuery.data, setUser]);

  useEffect(() => {
    if (meQuery.error instanceof ApiError && meQuery.error.status === 401) {
      clearAuth();
    }
  }, [meQuery.error, clearAuth]);

  const interestsQuery = useQuery({
    queryKey: ['my-interests', token],
    queryFn: () => api.listInterests(),
    enabled: Boolean(token),
    staleTime: 15_000,
    retry: 1,
  });

  const loginMutation = useMutation({
    mutationFn: () =>
      api.login({
        email: loginEmail.trim(),
        password: loginPassword,
      }),
    onSuccess: (res) => {
      setAuth(res.access_token, res.user);
      setFormError(null);
      setActionNotice('تم تسجيل الدخول بنجاح.');
      void queryClient.invalidateQueries({ queryKey: ['my-interests'] });
      if (redirectTarget) {
        navigate(redirectTarget, { replace: true });
      }
    },
    onError: (err) => {
      setFormError(
        err instanceof ApiError
          ? err.detail
          : 'تعذر تسجيل الدخول. يرجى التحقق من البريد الإلكتروني وكلمة المرور.'
      );
    },
  });

  const registerMutation = useMutation({
    mutationFn: () =>
      api.register({
        full_name: regName.trim(),
        email: regEmail.trim(),
        phone: regPhone.trim() || null,
        password: regPassword,
      }),
    onSuccess: (res) => {
      setAuth(res.access_token, res.user);
      setFormError(null);
      setActionNotice('تم إنشاء الحساب وتسجيل الدخول بنجاح.');
      void queryClient.invalidateQueries({ queryKey: ['my-interests'] });
      if (redirectTarget) {
        navigate(redirectTarget, { replace: true });
      }
    },
    onError: (err) => {
      setFormError(
        err instanceof ApiError
          ? err.detail
          : 'تعذر إنشاء الحساب حالياً. يرجى المحاولة مرة أخرى.'
      );
    },
  });

  const cancelInterestMutation = useMutation({
    mutationFn: (id: string) =>
      api.updateInterest(id, { status: 'cancelled' as InterestStatus }),
    onSuccess: () => {
      setActionNotice('تم إلغاء طلب الاهتمام.');
      void queryClient.invalidateQueries({ queryKey: ['my-interests'] });
    },
    onError: (err) => {
      setFormError(
        err instanceof ApiError ? err.detail : 'تعذر تحديث حالة الطلب حالياً.'
      );
    },
  });

  const deleteInterestMutation = useMutation({
    mutationFn: (id: string) => api.deleteInterest(id),
    onSuccess: () => {
      setActionNotice('تم حذف طلب الاهتمام من سجلك.');
      void queryClient.invalidateQueries({ queryKey: ['my-interests'] });
    },
    onError: (err) => {
      setFormError(
        err instanceof ApiError ? err.detail : 'تعذر حذف طلب الاهتمام حالياً.'
      );
    },
  });

  const handleLoginSubmit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setFormError(null);
    setActionNotice(null);

    if (!loginEmail.trim() || !loginPassword) {
      setFormError('يرجى إدخال البريد الإلكتروني وكلمة المرور.');
      return;
    }
    loginMutation.mutate();
  };

  const handleRegisterSubmit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setFormError(null);
    setActionNotice(null);

    if (regName.trim().length < 2) {
      setFormError('يرجى إدخال الاسم الكامل (حرفان على الأقل).');
      return;
    }
    if (!regEmail.trim()) {
      setFormError('يرجى إدخال بريد إلكتروني صحيح.');
      return;
    }
    if (regPassword.length < 8) {
      setFormError('يجب أن تتكون كلمة المرور من 8 أحرف على الأقل.');
      return;
    }
    registerMutation.mutate();
  };

  const handleLogout = () => {
    clearAuth();
    setFormError(null);
    setActionNotice(null);
    queryClient.removeQueries({ queryKey: ['auth-me'] });
    queryClient.removeQueries({ queryKey: ['my-interests'] });
  };

  const activeUser = meQuery.data ?? storedUser;

  // Signed-in Profile & Registered Interests Dashboard
  if (token) {
    const interests: InterestOut[] = interestsQuery.data ?? [];

    return (
      <div className="space-y-6">
        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <div className="inline-flex items-center gap-2 text-xs font-semibold text-[#143F3B] bg-[#E9F0EE] border border-[#143F3B]/15 px-3 py-1 rounded-full mb-2">
              <UserCheck className="w-3.5 h-3.5" strokeWidth={1.85} />
              <span>الحساب الشخصي</span>
            </div>
            <h1 className="font-display text-2xl sm:text-3xl font-bold text-[#1C1917]">
              مرحباً، {activeUser?.full_name ?? 'مستخدم عقار ذكي'}
            </h1>
            <p className="text-sm text-[#57534E] mt-1">
              إدارة بيانات حسابك ومتابعة طلبات الاهتمام والمعاينة المسجلة.
            </p>
          </div>

          <button
            type="button"
            onClick={handleLogout}
            className="aqar-btn-secondary px-4 py-2 text-xs sm:text-sm text-[#9E3B33] hover:bg-[#FBEEEC] hover:border-[#9E3B33]/30 self-start sm:self-auto"
          >
            <LogOut className="w-4 h-4" />
            <span>تسجيل الخروج</span>
          </button>
        </div>

        {actionNotice && (
          <div className="flex items-center justify-between gap-3 px-4 py-3 rounded-xl bg-[#EDF5F0] border border-[#2D6A4F]/25 text-[#2D6A4F] text-sm">
            <span className="inline-flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>{actionNotice}</span>
            </span>
            <button
              type="button"
              onClick={() => setActionNotice(null)}
              className="text-xs font-semibold underline"
            >
              إغلاق
            </button>
          </div>
        )}

        {formError && (
          <div
            role="alert"
            className="flex items-center gap-2 px-4 py-3 rounded-xl bg-[#FBEEEC] border border-[#9E3B33]/25 text-[#9E3B33] text-sm"
          >
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{formError}</span>
          </div>
        )}

        {/* Profile Summary Card */}
        <section aria-label="بيانات الحساب" className="aqar-card p-5 sm:p-6">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 pb-4 border-b border-[#E5DFD3]">
            <div className="flex items-center gap-3.5">
              <div className="w-12 h-12 rounded-2xl bg-[#143F3B] text-[#F7F5F0] flex items-center justify-center shrink-0">
                <User className="w-6 h-6" strokeWidth={1.75} />
              </div>
              <div>
                <h2 className="font-display text-lg font-bold text-[#1C1917]">
                  {activeUser?.full_name ?? '—'}
                </h2>
                <p className="text-xs text-[#78716C]">
                  {meQuery.isFetching ? 'جارٍ تحديث بيانات الملف...' : 'حساب موثق ونشط'}
                </p>
              </div>
            </div>

            <div className="flex flex-wrap gap-2">
              <Link to="/" className="aqar-btn-secondary px-3.5 py-2 text-xs">
                استكشاف العقارات
              </Link>
              <Link to="/chat" className="aqar-btn-primary px-3.5 py-2 text-xs">
                فتح المساعد الذكي
              </Link>
            </div>
          </div>

          <div className="mt-4 grid grid-cols-1 sm:grid-cols-3 gap-4 text-sm">
            <div className="aqar-surface-soft p-3.5 space-y-1">
              <span className="inline-flex items-center gap-1.5 text-[11px] text-[#78716C]">
                <Mail className="w-3.5 h-3.5" />
                <span>البريد الإلكتروني</span>
              </span>
              <p dir="ltr" className="font-medium text-[#1C1917] text-end truncate">
                {activeUser?.email ?? '—'}
              </p>
            </div>

            <div className="aqar-surface-soft p-3.5 space-y-1">
              <span className="inline-flex items-center gap-1.5 text-[11px] text-[#78716C]">
                <Phone className="w-3.5 h-3.5" />
                <span>رقم الهاتف</span>
              </span>
              <p dir="ltr" className="font-medium text-[#1C1917] text-end tabular-nums">
                {activeUser?.phone || 'غير مسجل'}
              </p>
            </div>

            <div className="aqar-surface-soft p-3.5 space-y-1">
              <span className="inline-flex items-center gap-1.5 text-[11px] text-[#78716C]">
                <Clock className="w-3.5 h-3.5" />
                <span>تاريخ الانضمام</span>
              </span>
              <p className="font-medium text-[#1C1917] tabular-nums">
                {formatDate(activeUser?.created_at)}
              </p>
            </div>
          </div>
        </section>

        {/* Registered Buyer Interests Section */}
        <section aria-label="طلبات الاهتمام المسجلة" className="aqar-card p-5 sm:p-6 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-[#E5DFD3]">
            <div className="flex items-center gap-2.5">
              <div className="w-9 h-9 rounded-xl bg-[#F7ECE6] text-[#B46440] flex items-center justify-center shrink-0">
                <Building2 className="w-4 h-4" strokeWidth={1.85} />
              </div>
              <div>
                <h2 className="font-display text-lg font-bold text-[#1C1917]">
                  طلبات الاهتمام المسجلة
                </h2>
                <p className="text-xs text-[#78716C]">
                  طلبات الاهتمام المبدئية غير الملزمة لمتابعة المعاينة أو التواصل مع المبيعات
                </p>
              </div>
            </div>

            <button
              type="button"
              onClick={() => void interestsQuery.refetch()}
              disabled={interestsQuery.isFetching}
              className="aqar-btn-secondary px-3 py-1.5 text-xs self-start sm:self-auto"
            >
              <RefreshCw
                className={`w-3.5 h-3.5 ${interestsQuery.isFetching ? 'animate-spin' : ''}`}
              />
              <span>تحديث القائمة</span>
            </button>
          </div>

          {interestsQuery.isLoading ? (
            <div className="py-10 flex items-center justify-center gap-2.5 text-sm text-[#57534E]">
              <Loader2 className="w-5 h-5 animate-spin text-[#143F3B]" />
              <span>جارٍ تحميل طلبات الاهتمام...</span>
            </div>
          ) : interestsQuery.isError ? (
            <div className="p-4 rounded-xl bg-[#FBEEEC] border border-[#9E3B33]/25 text-xs text-[#9E3B33] flex items-center justify-between gap-3">
              <span>
                {interestsQuery.error instanceof ApiError
                  ? interestsQuery.error.detail
                  : 'تعذر تحميل طلبات الاهتمام حالياً.'}
              </span>
              <button
                type="button"
                onClick={() => void interestsQuery.refetch()}
                className="font-semibold underline shrink-0"
              >
                إعادة المحاولة
              </button>
            </div>
          ) : interests.length === 0 ? (
            <div className="py-10 px-4 text-center space-y-3">
              <p className="font-display text-base font-semibold text-[#1C1917]">
                لا توجد طلبات اهتمام مسجلة حتى الآن
              </p>
              <p className="text-xs text-[#78716C] max-w-md mx-auto leading-relaxed">
                عند تصفح العقارات أو التحدث مع المساعد الذكي يمكنك تسجيل طلب اهتمام مبدئي ليظهر هنا مع كافة بيانات العقار والمصدر.
              </p>
              <Link to="/" className="aqar-btn-primary px-4 py-2 text-xs">
                تصفح العقارات المتاحة
              </Link>
            </div>
          ) : (
            <div className="space-y-3">
              {interests.map((item) => {
                const statusMeta = getInterestStatusMeta(item.status);
                const safeListingHref = safeHttpUrl(item.listing_url);
                const isCancelling =
                  cancelInterestMutation.isPending &&
                  cancelInterestMutation.variables === item.id;
                const isDeleting =
                  deleteInterestMutation.isPending &&
                  deleteInterestMutation.variables === item.id;

                return (
                  <article
                    key={item.id}
                    className="rounded-2xl border border-[#E5DFD3] bg-[#FAF8F4]/70 p-4 space-y-3"
                  >
                    <div className="flex flex-col md:flex-row md:items-start justify-between gap-3">
                      <div className="space-y-1 min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span
                            className={`inline-flex items-center px-2.5 py-0.5 rounded-full border text-[11px] font-semibold ${statusMeta.className}`}
                          >
                            {statusMeta.label}
                          </span>
                          <span className="text-[11px] text-[#78716C] bg-[#FFFFFF] border border-[#E5DFD3] px-2 py-0.5 rounded-full">
                            {item.source}
                          </span>
                          <span className="text-[11px] text-[#78716C] tabular-nums">
                            {formatDate(item.created_at, true)}
                          </span>
                        </div>

                        <Link
                          to={`/properties/${encodeURIComponent(item.property_id)}`}
                          className="block font-display text-base font-bold text-[#143F3B] hover:text-[#B46440] transition-colors"
                        >
                          {item.property_title}
                        </Link>

                        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-[#57534E]">
                          {item.location && (
                            <span className="inline-flex items-center gap-1">
                              <MapPin className="w-3.5 h-3.5 text-[#B46440]" />
                              <span>{item.location}</span>
                            </span>
                          )}
                          <span className="tabular-nums font-semibold text-[#1C1917]">
                            السعر: {formatPrice(item.price_egp)}
                          </span>
                          {item.down_payment_egp !== null &&
                            item.down_payment_egp !== undefined && (
                              <span className="tabular-nums">
                                المقدم التقديري: {formatPrice(item.down_payment_egp)}
                              </span>
                            )}
                          {item.estimated_monthly_egp !== null &&
                            item.estimated_monthly_egp !== undefined && (
                              <span className="tabular-nums">
                                القسط الشهري: {formatPrice(item.estimated_monthly_egp)}
                              </span>
                            )}
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center gap-2 shrink-0">
                        {item.status !== 'cancelled' && (
                          <button
                            type="button"
                            onClick={() => cancelInterestMutation.mutate(item.id)}
                            disabled={isCancelling || isDeleting}
                            className="aqar-btn-secondary px-3 py-1.5 text-xs text-[#9A6700] hover:bg-[#FDF6E7]"
                          >
                            {isCancelling ? (
                              <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            ) : (
                              <Ban className="w-3.5 h-3.5" />
                            )}
                            <span>إلغاء الطلب</span>
                          </button>
                        )}

                        <button
                          type="button"
                          onClick={() => deleteInterestMutation.mutate(item.id)}
                          disabled={isCancelling || isDeleting}
                          className="aqar-btn-secondary px-3 py-1.5 text-xs text-[#9E3B33] hover:bg-[#FBEEEC] hover:border-[#9E3B33]/30"
                        >
                          {isDeleting ? (
                            <Loader2 className="w-3.5 h-3.5 animate-spin" />
                          ) : (
                            <Trash2 className="w-3.5 h-3.5" />
                          )}
                          <span>حذف</span>
                        </button>
                      </div>
                    </div>

                    <div className="pt-2 border-t border-[#E5DFD3]/80 flex flex-wrap items-center justify-between gap-2 text-xs text-[#57534E]">
                      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                        <span>
                          الاسم: <strong className="text-[#1C1917]">{item.buyer_name}</strong>
                        </span>
                        <span dir="ltr" className="tabular-nums">
                          {item.buyer_phone}
                        </span>
                        {item.payment_plan && <span>خطة الدفع: {item.payment_plan}</span>}
                        {item.notes && <span>ملاحظات: {item.notes}</span>}
                      </div>

                      <div className="flex items-center gap-3">
                        {safeListingHref ? (
                          <a
                            href={safeListingHref}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 font-semibold text-[#143F3B] hover:text-[#B46440] underline"
                          >
                            <span>رابط الإعلان</span>
                            <ExternalLink className="w-3 h-3" />
                          </a>
                        ) : item.chunk_id || item.source_file ? (
                          <span className="inline-flex items-center gap-1 text-[11px] text-[#78716C]">
                            <FileText className="w-3.5 h-3.5" />
                            <span dir="ltr" className="font-mono">
                              {item.chunk_id ?? item.source_file}
                            </span>
                          </span>
                        ) : null}
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </section>
      </div>
    );
  }

  // Signed-out Sign In / Create Account View
  return (
    <div className="max-w-xl mx-auto py-4 sm:py-8 space-y-6">
      <div className="text-center space-y-2">
        <div className="inline-flex items-center gap-2 text-xs font-semibold text-[#143F3B] bg-[#E9F0EE] border border-[#143F3B]/15 px-3 py-1 rounded-full">
          <ShieldCheck className="w-3.5 h-3.5" strokeWidth={1.85} />
          <span>بوابة حسابات عقار ذكي</span>
        </div>
        <h1 className="font-display text-2xl sm:text-3xl font-bold text-[#1C1917]">
          {mode === 'login' ? 'تسجيل الدخول إلى حسابك' : 'إنشاء حساب جديد'}
        </h1>
        <p className="text-sm text-[#57534E]">
          احفظ عقاراتك المفضلة، استعرض محادثاتك السابقة مع المساعد الذكي، وتابع طلبات الاهتمام المسجلة.
        </p>
      </div>

      <div className="aqar-card p-5 sm:p-7 space-y-5">
        {/* Tabs */}
        <div
          role="tablist"
          aria-label="خيارات الحساب"
          className="grid grid-cols-2 gap-1.5 p-1 rounded-xl bg-[#EFECE4] border border-[#E5DFD3]"
        >
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'login'}
            onClick={() => {
              setMode('login');
              setFormError(null);
            }}
            className={`inline-flex items-center justify-center gap-2 py-2.5 px-3 rounded-lg text-xs sm:text-sm font-display font-bold transition-colors ${
              mode === 'login'
                ? 'bg-[#FFFFFF] text-[#143F3B] shadow-xs border border-[#E5DFD3]'
                : 'text-[#57534E] hover:text-[#1C1917]'
            }`}
          >
            <LogIn className="w-4 h-4" />
            <span>تسجيل الدخول</span>
          </button>

          <button
            type="button"
            role="tab"
            aria-selected={mode === 'register'}
            onClick={() => {
              setMode('register');
              setFormError(null);
            }}
            className={`inline-flex items-center justify-center gap-2 py-2.5 px-3 rounded-lg text-xs sm:text-sm font-display font-bold transition-colors ${
              mode === 'register'
                ? 'bg-[#FFFFFF] text-[#143F3B] shadow-xs border border-[#E5DFD3]'
                : 'text-[#57534E] hover:text-[#1C1917]'
            }`}
          >
            <UserPlus className="w-4 h-4" />
            <span>إنشاء حساب</span>
          </button>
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

        {mode === 'login' ? (
          <form onSubmit={handleLoginSubmit} className="space-y-4" noValidate>
            <div>
              <label
                htmlFor="login-email"
                className="block text-xs font-semibold text-[#1C1917] mb-1.5"
              >
                البريد الإلكتروني
              </label>
              <div className="relative">
                <Mail className="w-4 h-4 text-[#78716C] absolute top-1/2 -translate-y-1/2 start-3 pointer-events-none" />
                <input
                  id="login-email"
                  type="email"
                  autoComplete="email"
                  required
                  dir="ltr"
                  value={loginEmail}
                  onChange={(e) => setLoginEmail(e.target.value)}
                  placeholder="name@example.com"
                  className="aqar-input pe-10 text-end"
                />
              </div>
            </div>

            <div>
              <label
                htmlFor="login-password"
                className="block text-xs font-semibold text-[#1C1917] mb-1.5"
              >
                كلمة المرور
              </label>
              <div className="relative">
                <Lock className="w-4 h-4 text-[#78716C] absolute top-1/2 -translate-y-1/2 start-3 pointer-events-none" />
                <input
                  id="login-password"
                  type={showLoginPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  required
                  dir="ltr"
                  value={loginPassword}
                  onChange={(e) => setLoginPassword(e.target.value)}
                  placeholder="••••••••"
                  className="aqar-input ps-10 pe-10 text-end"
                />
                <button
                  type="button"
                  onClick={() => setShowLoginPassword((prev) => !prev)}
                  aria-label={showLoginPassword ? 'إخفاء كلمة المرور' : 'إظهار كلمة المرور'}
                  className="absolute top-1/2 -translate-y-1/2 end-2.5 p-1 text-[#78716C] hover:text-[#1C1917]"
                >
                  {showLoginPassword ? (
                    <EyeOff className="w-4 h-4" />
                  ) : (
                    <Eye className="w-4 h-4" />
                  )}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={loginMutation.isPending}
              className="aqar-btn-primary w-full py-2.5 px-4 text-sm"
            >
              {loginMutation.isPending ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  <span>جارٍ التحقق...</span>
                </>
              ) : (
                <>
                  <LogIn className="w-4 h-4" />
                  <span>تسجيل الدخول</span>
                </>
              )}
            </button>
          </form>
        ) : (
          <form onSubmit={handleRegisterSubmit} className="space-y-4" noValidate>
            <div>
              <label
                htmlFor="reg-name"
                className="block text-xs font-semibold text-[#1C1917] mb-1.5"
              >
                الاسم الكامل *
              </label>
              <div className="relative">
                <User className="w-4 h-4 text-[#78716C] absolute top-1/2 -translate-y-1/2 start-3 pointer-events-none" />
                <input
                  id="reg-name"
                  type="text"
                  autoComplete="name"
                  required
                  minLength={2}
                  maxLength={120}
                  value={regName}
                  onChange={(e) => setRegName(e.target.value)}
                  placeholder="مثال: أحمد محمد علي"
                  className="aqar-input ps-10"
                />
              </div>
            </div>

            <div>
              <label
                htmlFor="reg-email"
                className="block text-xs font-semibold text-[#1C1917] mb-1.5"
              >
                البريد الإلكتروني *
              </label>
              <div className="relative">
                <Mail className="w-4 h-4 text-[#78716C] absolute top-1/2 -translate-y-1/2 start-3 pointer-events-none" />
                <input
                  id="reg-email"
                  type="email"
                  autoComplete="email"
                  required
                  dir="ltr"
                  value={regEmail}
                  onChange={(e) => setRegEmail(e.target.value)}
                  placeholder="name@example.com"
                  className="aqar-input pe-10 text-end"
                />
              </div>
            </div>

            <div>
              <label
                htmlFor="reg-phone"
                className="block text-xs font-semibold text-[#1C1917] mb-1.5"
              >
                رقم الهاتف المصري (اختياري)
              </label>
              <div className="relative">
                <Phone className="w-4 h-4 text-[#78716C] absolute top-1/2 -translate-y-1/2 start-3 pointer-events-none" />
                <input
                  id="reg-phone"
                  type="tel"
                  autoComplete="tel"
                  maxLength={40}
                  dir="ltr"
                  value={regPhone}
                  onChange={(e) => setRegPhone(e.target.value)}
                  placeholder="01012345678"
                  className="aqar-input pe-10 text-end tabular-nums"
                />
              </div>
            </div>

            <div>
              <label
                htmlFor="reg-password"
                className="block text-xs font-semibold text-[#1C1917] mb-1.5"
              >
                كلمة المرور (8 أحرف على الأقل) *
              </label>
              <div className="relative">
                <Lock className="w-4 h-4 text-[#78716C] absolute top-1/2 -translate-y-1/2 start-3 pointer-events-none" />
                <input
                  id="reg-password"
                  type={showRegPassword ? 'text' : 'password'}
                  autoComplete="new-password"
                  required
                  minLength={8}
                  maxLength={128}
                  dir="ltr"
                  value={regPassword}
                  onChange={(e) => setRegPassword(e.target.value)}
                  placeholder="8 أحرف أو أكثر"
                  className="aqar-input ps-10 pe-10 text-end"
                />
                <button
                  type="button"
                  onClick={() => setShowRegPassword((prev) => !prev)}
                  aria-label={showRegPassword ? 'إخفاء كلمة المرور' : 'إظهار كلمة المرور'}
                  className="absolute top-1/2 -translate-y-1/2 end-2.5 p-1 text-[#78716C] hover:text-[#1C1917]"
                >
                  {showRegPassword ? (
                    <EyeOff className="w-4 h-4" />
                  ) : (
                    <Eye className="w-4 h-4" />
                  )}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={registerMutation.isPending}
              className="aqar-btn-primary w-full py-2.5 px-4 text-sm"
            >
              {registerMutation.isPending ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  <span>جارٍ إنشاء الحساب...</span>
                </>
              ) : (
                <>
                  <UserPlus className="w-4 h-4" />
                  <span>إنشاء حساب جديد</span>
                </>
              )}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}

export default AuthPage;
