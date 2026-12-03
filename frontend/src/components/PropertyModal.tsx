import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type MouseEvent,
  type RefObject,
} from 'react';
import { Link } from 'react-router-dom';
import { useMutation } from '@tanstack/react-query';
import {
  AlertCircle,
  ArrowUpRight,
  Bath,
  BedDouble,
  Calculator,
  CheckCircle2,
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
import {
  formatDate,
  formatNumber,
  formatPrice,
  formatPricePerSqm,
  safeHttpUrl,
} from '../lib/format';
import { useAppStore } from '../store/useAppStore';
import type { InterestOut, Property } from '../types';
import {
  calculateInstallmentEstimate,
  formatBathroomsLabel,
  formatBedroomsLabel,
  getEffectivePricePerSqm,
  usePropertyActions,
} from './PropertyCard';

const EGYPTIAN_MOBILE_RE = /^(?:\+20|0)1[0125][0-9]{8}$/;

function normalizeEgyptianPhone(raw: string): string {
  const arabicDigits = '٠١٢٣٤٥٦٧٨٩';
  const easternDigits = '۰۱۲۳۴۵۶۷۸۹';
  let converted = '';
  for (const ch of raw.trim()) {
    const arIdx = arabicDigits.indexOf(ch);
    if (arIdx !== -1) {
      converted += String(arIdx);
      continue;
    }
    const faIdx = easternDigits.indexOf(ch);
    if (faIdx !== -1) {
      converted += String(faIdx);
      continue;
    }
    converted += ch;
  }
  return converted.replace(/[\s-]+/g, '');
}

export interface PropertyInterestFormProps {
  property: Property;
  sessionId?: string | null;
  paymentPlan?: string | null;
  heading?: string;
}

export function PropertyInterestForm({
  property,
  sessionId,
  paymentPlan,
  heading = 'تسجيل اهتمام بالمعاينة',
}: PropertyInterestFormProps) {
  const user = useAppStore((state) => state.user);

  const [buyerName, setBuyerName] = useState(user?.full_name ?? '');
  const [buyerPhone, setBuyerPhone] = useState(user?.phone ?? '');
  const [notes, setNotes] = useState('');
  const [validationError, setValidationError] = useState<string | null>(null);
  const [submittedInterest, setSubmittedInterest] = useState<InterestOut | null>(null);

  useEffect(() => {
    setBuyerName(user?.full_name ?? '');
    setBuyerPhone(user?.phone ?? '');
    setNotes('');
    setValidationError(null);
    setSubmittedInterest(null);
  }, [property.property_id, user?.full_name, user?.phone]);

  const mutation = useMutation({
    mutationFn: (payload: Parameters<typeof api.createInterest>[0]) => api.createInterest(payload),
    onSuccess: (created) => {
      setSubmittedInterest(created);
      setValidationError(null);
    },
  });

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setValidationError(null);

    const cleanedName = buyerName.trim();
    if (cleanedName.length < 3) {
      setValidationError('يرجى إدخال الاسم الكامل (3 أحرف على الأقل).');
      return;
    }

    const normalizedPhone = normalizeEgyptianPhone(buyerPhone);
    if (!EGYPTIAN_MOBILE_RE.test(normalizedPhone)) {
      setValidationError(
        'يرجى إدخال رقم موبايل مصري صحيح (مثل 01012345678 أو ‎+201012345678).'
      );
      return;
    }

    const cleanedNotes = notes.trim();
    const effectivePlan =
      paymentPlan?.trim() ||
      property.payment_method?.trim() ||
      (property.transaction_type === 'rent' || property.price_period === 'monthly'
        ? 'استفسار عن إيجار شهري ومعاينة'
        : property.price && property.price > 0
          ? 'مقدم 10% / تقسيط 8 سنوات (استرشادي)'
          : null);

    mutation.mutate({
      property_id: property.property_id,
      transaction_type: property.transaction_type ?? 'unknown',
      price_period: property.price_period ?? 'unknown',
      property_title: property.title,
      location: property.location ?? null,
      price_egp: property.price ?? null,
      source: property.source || 'Unknown',
      source_type: property.source_type ?? null,
      listing_url: safeHttpUrl(property.url),
      source_file: property.source_file ?? null,
      chunk_id: property.chunk_id ?? null,
      session_id: sessionId ?? null,
      buyer_name: cleanedName,
      buyer_phone: normalizedPhone,
      buyer_email: user?.email?.trim() ? user.email.trim() : null,
      notes: cleanedNotes || null,
      payment_plan: effectivePlan,
    });
  };

  if (submittedInterest) {
    return (
      <div
        role="status"
        className="rounded-2xl border border-[#2D6A4F]/25 bg-[#EDF5F0] p-5 space-y-3"
      >
        <div className="flex items-start gap-2.5">
          <CheckCircle2 className="w-5 h-5 text-[#2D6A4F] shrink-0 mt-0.5" />
          <div className="space-y-1">
            <h4 className="font-display font-bold text-base text-[#143F3B]">
              تم تسجيل طلب الاهتمام بالمعاينة بنجاح
            </h4>
            <p className="text-xs text-[#57534E] leading-relaxed">
              رقم المرجع:{' '}
              <span className="font-mono font-semibold text-[#1C1917]" dir="ltr">
                {submittedInterest.id.slice(0, 8)}
              </span>{' '}
              • الحالة: <span className="font-semibold text-[#2D6A4F]">قيد المتابعة</span>
            </p>
          </div>
        </div>

        {(submittedInterest.down_payment_egp || submittedInterest.estimated_monthly_egp) && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-1 text-xs">
            {submittedInterest.down_payment_egp != null && (
              <div className="bg-[#FFFFFF] border border-[#E5DFD3] rounded-xl px-3 py-2">
                <span className="text-[#78716C] block">المقدم الاسترشادي المسجل (10%)</span>
                <span className="tabular-nums font-bold text-[#143F3B]">
                  {formatPrice(submittedInterest.down_payment_egp)}
                </span>
              </div>
            )}
            {submittedInterest.estimated_monthly_egp != null && (
              <div className="bg-[#FFFFFF] border border-[#E5DFD3] rounded-xl px-3 py-2">
                <span className="text-[#78716C] block">القسط الشهري التقديري (8 سنوات)</span>
                <span className="tabular-nums font-bold text-[#143F3B]">
                  {formatPrice(submittedInterest.estimated_monthly_egp)}
                </span>
              </div>
            )}
          </div>
        )}

        <p className="text-xs text-[#57534E] leading-relaxed">
          تنويه: هذا التسجيل مخصص لطلب التواصل والمعاينة فقط، وهو غير ملزم قانونياً أو مالياً.
        </p>

        <button
          type="button"
          onClick={() => {
            setSubmittedInterest(null);
            setNotes('');
            mutation.reset();
          }}
          className="aqar-btn-secondary px-3.5 py-2 text-xs"
        >
          تعديل أو إرسال استفسار آخر
        </button>
      </div>
    );
  }

  const serverError =
    mutation.error instanceof ApiError
      ? mutation.error.detail
      : mutation.isError
        ? 'تعذر تسجيل طلب الاهتمام حالياً، يرجى المحاولة مرة أخرى.'
        : null;

  const displayError = validationError ?? serverError;

  return (
    <form onSubmit={handleSubmit} className="space-y-4" noValidate>
      <div className="space-y-1">
        <h4 className="font-display font-bold text-base text-[#1C1917]">{heading}</h4>
        <p className="text-xs text-[#57534E] leading-relaxed">
          اترك بياناتك لتوثيق رغبتك في معاينة هذه الوحدة. طلب الاهتمام غير ملزم ولا يُعد حجزاً مالياً أو تعاقداً.
        </p>
      </div>

      {displayError && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-xl border border-[#9E3B33]/25 bg-[#FBEEEC] px-3.5 py-2.5 text-xs text-[#9E3B33]"
        >
          <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
          <span>{displayError}</span>
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div className="space-y-1.5">
          <label htmlFor={`interest-name-${property.property_id}`} className="block text-xs font-semibold text-[#1C1917]">
            الاسم الكامل <span className="text-[#9E3B33]">*</span>
          </label>
          <input
            id={`interest-name-${property.property_id}`}
            type="text"
            required
            minLength={3}
            maxLength={120}
            value={buyerName}
            onChange={(e) => setBuyerName(e.target.value)}
            placeholder="مثال: أحمد محمد محمود"
            className="aqar-input"
          />
        </div>

        <div className="space-y-1.5">
          <label htmlFor={`interest-phone-${property.property_id}`} className="block text-xs font-semibold text-[#1C1917]">
            رقم الموبايل المصري <span className="text-[#9E3B33]">*</span>
          </label>
          <input
            id={`interest-phone-${property.property_id}`}
            type="tel"
            dir="ltr"
            required
            value={buyerPhone}
            onChange={(e) => setBuyerPhone(e.target.value)}
            placeholder="01012345678"
            className="aqar-input text-right tabular-nums"
          />
        </div>
      </div>

      <div className="space-y-1.5">
        <label htmlFor={`interest-notes-${property.property_id}`} className="block text-xs font-semibold text-[#1C1917]">
          ملاحظات إضافية (اختياري)
        </label>
        <textarea
          id={`interest-notes-${property.property_id}`}
          rows={2}
          maxLength={2000}
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          placeholder="مواعيد المعاينة المناسبة أو أي استفسار حول التشطيب والسداد..."
          className="aqar-input resize-none"
        />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
        <span className="text-[11px] text-[#78716C]">
          طلب استفسار ومعاينة غير ملزم — بدون أي رسوم
        </span>
        <button
          type="submit"
          disabled={mutation.isPending}
          className="aqar-btn-accent px-5 py-2.5 text-sm"
        >
          {mutation.isPending ? 'جارٍ التسجيل...' : 'تسجيل اهتمام بالمعاينة'}
        </button>
      </div>
    </form>
  );
}

export interface PropertyModalProps {
  property: Property | null;
  onClose: () => void;
  sessionId?: string | null;
}

export function PropertyModal({ property, onClose, sessionId }: PropertyModalProps) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!property) return undefined;

    const dialog = dialogRef.current;
    if (!dialog) return undefined;

    const previousActiveElement =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    dialog.focus();

    const getFocusableElements = () =>
      Array.from(
        dialog.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
        )
      ).filter(
        (element) =>
          !element.closest('[hidden], [aria-hidden="true"], [inert]') &&
          !element.matches(':disabled') &&
          element.tabIndex >= 0
      );

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onCloseRef.current();
        return;
      }

      if (event.key !== 'Tab') {
        return;
      }

      const focusableElements = getFocusableElements();
      const firstFocusable = focusableElements[0];
      const lastFocusable = focusableElements[focusableElements.length - 1];
      if (!firstFocusable || !lastFocusable) {
        event.preventDefault();
        dialog.focus();
        return;
      }

      const activeElement = document.activeElement;
      const focusIsOutsideDialog = !dialog.contains(activeElement);
      if (
        event.shiftKey &&
        (activeElement === firstFocusable || activeElement === dialog || focusIsOutsideDialog)
      ) {
        event.preventDefault();
        lastFocusable.focus();
      } else if (!event.shiftKey && (activeElement === lastFocusable || focusIsOutsideDialog)) {
        event.preventDefault();
        firstFocusable.focus();
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener('keydown', handleKeyDown);
      if (previousActiveElement?.isConnected) {
        previousActiveElement.focus();
      }
    };
  }, [property]);

  if (!property) {
    return null;
  }

  return (
    <PropertyModalContent
      property={property}
      onClose={onClose}
      sessionId={sessionId}
      dialogRef={dialogRef}
    />
  );
}

function PropertyModalContent({
  property,
  onClose,
  sessionId,
  dialogRef,
}: {
  property: Property;
  onClose: () => void;
  sessionId?: string | null;
  dialogRef: RefObject<HTMLDivElement | null>;
}) {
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

  const validExternalUrl = safeHttpUrl(property.url);
  const effectivePpsqm = getEffectivePricePerSqm(property);
  const bedroomsLabel = formatBedroomsLabel(property.bedrooms);
  const bathroomsLabel = formatBathroomsLabel(property.bathrooms);
  const installment =
    property.transaction_type === 'sale' && property.price_period !== 'monthly'
      ? calculateInstallmentEstimate(property.price, 10, 8)
      : null;
  const monthlyPrice = property.price_period === 'monthly';
  const detailUrl = `/properties/${encodeURIComponent(property.property_id)}`;

  const handleBackdropClick = (event: MouseEvent<HTMLDivElement>) => {
    if (event.target === event.currentTarget) {
      onClose();
    }
  };

  return (
    <div
      ref={dialogRef}
      role="dialog"
      aria-modal="true"
      aria-labelledby="property-modal-title"
      tabIndex={-1}
      onClick={handleBackdropClick}
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#1C1917]/55 backdrop-blur-xs p-3 sm:p-6 overflow-y-auto"
    >
      <div className="relative w-full max-w-3xl max-h-[92vh] overflow-y-auto bg-[#FFFFFF] border border-[#E5DFD3] rounded-2xl shadow-elevated">
        {/* Sticky Modal Header */}
        <div className="sticky top-0 z-10 bg-[#FFFFFF]/95 backdrop-blur-md border-b border-[#E5DFD3] px-5 sm:px-6 py-4 flex items-start justify-between gap-4">
          <div className="space-y-2 min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-[#E9F0EE] text-[#143F3B] border border-[#143F3B]/15">
                {property.property_type || 'عقار'}
              </span>
              <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-[#EFECE4] text-[#57534E] border border-[#E5DFD3]">
                {property.source || 'مصدر مفهرس'}
              </span>
            </div>

            <h2
              id="property-modal-title"
              className="font-display font-bold text-lg sm:text-xl text-[#1C1917] leading-snug"
            >
              {property.title}
            </h2>

            <div className="flex items-center gap-1.5 text-sm text-[#57534E]">
              <MapPin className="w-4 h-4 shrink-0 text-[#B46440]" />
              <span>{property.location || 'الموقع غير محدد'}</span>
            </div>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={handleToggleFavorite}
              disabled={favoriteBusy}
              aria-pressed={isFavorited}
              aria-label={isFavorited ? 'إزالة من المفضلة' : 'حفظ في المفضلة'}
              className={[
                'p-2 rounded-xl border transition-colors',
                isFavorited
                  ? 'bg-[#F7ECE6] text-[#B46440] border-[#B46440]/35'
                  : 'bg-[#FFFFFF] text-[#57534E] border-[#E5DFD3] hover:text-[#B46440]',
              ].join(' ')}
            >
              <Heart className="w-4 h-4" fill={isFavorited ? 'currentColor' : 'none'} />
            </button>

            <button
              type="button"
              onClick={handleToggleCompare}
              aria-pressed={isCompared}
              aria-label={isCompared ? 'إزالة من المقارنة' : 'إضافة للمقارنة'}
              className={[
                'p-2 rounded-xl border transition-colors',
                isCompared
                  ? 'bg-[#143F3B] text-white border-[#143F3B]'
                  : 'bg-[#FFFFFF] text-[#57534E] border-[#E5DFD3] hover:text-[#143F3B]',
              ].join(' ')}
            >
              <Scale className="w-4 h-4" />
            </button>

            <button
              type="button"
              onClick={onClose}
              aria-label="إغلاق النافذة"
              className="p-2 rounded-xl border border-[#E5DFD3] bg-[#F7F5F0] text-[#1C1917] hover:bg-[#EFECE4] transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="p-5 sm:p-6 space-y-6">
          {authPromptVisible && (
            <div
              role="status"
              className="flex items-center justify-between gap-2 px-3.5 py-2.5 rounded-xl bg-[#FDF6E7] border border-[#9A6700]/20 text-xs text-[#9A6700]"
            >
              <span>
                يرجى{' '}
                <Link to="/auth" onClick={onClose} className="font-bold underline text-[#143F3B]">
                  تسجيل الدخول
                </Link>{' '}
                لحفظ العقار في المفضلة.
              </span>
              <button type="button" onClick={dismissAuthPrompt} aria-label="إغلاق التنبيه">
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          )}

          {compareLimitNotice && (
            <div role="status" className="px-3.5 py-2.5 rounded-xl bg-[#F7ECE6] text-xs text-[#995232]">
              وصلت للحد الأقصى للمقارنة (4 وحدات). يمكنك استبدال وحدة من شريط المقارنة بالأسفل.
            </div>
          )}

          {favoriteError && (
            <p role="alert" className="px-3.5 py-2 rounded-xl bg-[#FBEEEC] text-xs text-[#9E3B33]">
              {favoriteError}
            </p>
          )}

          {/* Price & Specs Summary */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="bg-[#F7F5F0] border border-[#E5DFD3] rounded-2xl p-4 space-y-1.5">
              <span className="text-xs font-medium text-[#78716C]">
                {monthlyPrice ? 'الإيجار الشهري المطلوب' : 'السعر المطلوب'}
              </span>
              <div className="tabular-nums font-display font-bold text-2xl text-[#143F3B]">
                {formatPrice(property.price)}{monthlyPrice ? ' / شهر' : ''}
              </div>
              {effectivePpsqm !== null && (
                <p className="tabular-nums text-xs font-semibold text-[#57534E]">
                  متوسط سعر المتر: {formatPricePerSqm(effectivePpsqm)}{monthlyPrice ? ' / شهر' : ''}
                </p>
              )}
              {property.payment_method && (
                <p className="text-xs text-[#57534E] pt-1">
                  طريقة السداد المعلنة:{' '}
                  <span className="font-semibold text-[#1C1917]">{property.payment_method}</span>
                </p>
              )}
            </div>

            <div className="bg-[#FFFFFF] border border-[#E5DFD3] rounded-2xl p-4 grid grid-cols-2 gap-3 content-center">
              {property.area_sqm != null && property.area_sqm > 0 && (
                <div className="flex items-center gap-2 text-sm">
                  <Maximize2 className="w-4 h-4 text-[#B46440] shrink-0" />
                  <div>
                    <span className="block text-[11px] text-[#78716C]">المساحة</span>
                    <span className="tabular-nums font-semibold text-[#1C1917]">
                      {formatNumber(property.area_sqm)} م²
                    </span>
                  </div>
                </div>
              )}

              {bedroomsLabel && (
                <div className="flex items-center gap-2 text-sm">
                  <BedDouble className="w-4 h-4 text-[#B46440] shrink-0" />
                  <div>
                    <span className="block text-[11px] text-[#78716C]">غرف النوم</span>
                    <span className="tabular-nums font-semibold text-[#1C1917]">
                      {bedroomsLabel}
                    </span>
                  </div>
                </div>
              )}

              {bathroomsLabel && (
                <div className="flex items-center gap-2 text-sm">
                  <Bath className="w-4 h-4 text-[#B46440] shrink-0" />
                  <div>
                    <span className="block text-[11px] text-[#78716C]">الحمامات</span>
                    <span className="tabular-nums font-semibold text-[#1C1917]">
                      {bathroomsLabel}
                    </span>
                  </div>
                </div>
              )}

              <div className="col-span-2 pt-1">
                <Link
                  to={detailUrl}
                  onClick={onClose}
                  className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#143F3B] hover:text-[#B46440] transition-colors"
                >
                  <span>فتح صفحة العقار الكاملة والتفاصيل</span>
                  <ArrowUpRight className="w-3.5 h-3.5" />
                </Link>
              </div>
            </div>
          </div>

          {/* Indicative Installment Estimate */}
          {installment && (
            <div className="aqar-surface-soft p-4 space-y-2.5">
              <div className="flex items-center gap-2 text-[#143F3B]">
                <Calculator className="w-4 h-4 shrink-0" />
                <h3 className="font-display font-bold text-sm">
                  تقدير استرشادي للسداد (مقدم 10% على 8 سنوات)
                </h3>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                <div className="bg-[#FFFFFF] border border-[#E5DFD3] rounded-xl px-3.5 py-2.5">
                  <span className="block text-[#78716C]">المقدم التقديري (10%)</span>
                  <span className="tabular-nums font-bold text-sm text-[#1C1917]">
                    {formatPrice(installment.downPayment)}
                  </span>
                </div>
                <div className="bg-[#FFFFFF] border border-[#E5DFD3] rounded-xl px-3.5 py-2.5">
                  <span className="block text-[#78716C]">المتبقي للتقسيط</span>
                  <span className="tabular-nums font-bold text-sm text-[#1C1917]">
                    {formatPrice(installment.financedAmount)}
                  </span>
                </div>
                <div className="bg-[#FFFFFF] border border-[#E5DFD3] rounded-xl px-3.5 py-2.5">
                  <span className="block text-[#78716C]">القسط الشهري التقديري (96 شهراً)</span>
                  <span className="tabular-nums font-bold text-sm text-[#143F3B]">
                    {formatPrice(installment.monthlyInstallment)}
                  </span>
                </div>
              </div>
              <p className="text-[11px] text-[#78716C]">
                حسبة استرشادية مبسطة بدون فوائد بغرض المقارنة الأولية؛ تختلف خطط السداد الفعلية حسب المطور أو البائع.
              </p>
            </div>
          )}
          {property.transaction_type === 'rent' && (
            <p className="rounded-xl bg-[#F7F5F0] px-3.5 py-2.5 text-xs text-[#57534E]">
              السعر المعروض إيجار شهري؛ حاسبة مقدم الشراء والتقسيط لا تنطبق على الإيجارات.
            </p>
          )}

          {/* Description */}
          <div className="space-y-2">
            <h3 className="font-display font-bold text-sm text-[#1C1917]">وصف الوحدة</h3>
            {property.description ? (
              <p className="text-sm text-[#57534E] leading-relaxed whitespace-pre-line">
                {property.description}
              </p>
            ) : (
              <p className="text-sm text-[#78716C] italic">
                لا يوجد وصف نصي إضافي مرفق لهذا الإعلان في المصدر.
              </p>
            )}
          </div>

          {/* Amenities */}
          {property.amenities.length > 0 && (
            <div className="space-y-2.5">
              <h3 className="font-display font-bold text-sm text-[#1C1917]">المزايا والمرافق</h3>
              <div className="flex flex-wrap gap-2">
                {property.amenities.map((amenity, idx) => (
                  <span
                    key={`${amenity}-${idx}`}
                    className="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium bg-[#EFECE4] text-[#1C1917] border border-[#E5DFD3]"
                  >
                    {amenity}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* Provenance */}
          <div className="rounded-2xl border border-[#E5DFD3] bg-[#F7F5F0] p-4 space-y-2.5">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <div className="flex items-center gap-2 text-xs font-semibold text-[#1C1917]">
                <Database className="w-4 h-4 text-[#143F3B]" />
                <span>توثيق المصدر والبيانات</span>
              </div>

              {validExternalUrl ? (
                <a
                  href={validExternalUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#143F3B] hover:text-[#B46440] underline underline-offset-4"
                >
                  <span>فتح الإعلان في المصدر</span>
                  <ExternalLink className="w-3.5 h-3.5" />
                </a>
              ) : (
                <span className="text-xs text-[#78716C]">لا يوجد رابط مباشر</span>
              )}
            </div>

            <div className="flex flex-wrap gap-x-5 gap-y-1.5 text-xs text-[#57534E]">
              <span>
                المصدر: <strong className="text-[#1C1917]">{property.source}</strong>
              </span>
              {property.source_type && (
                <span>
                  نوع الفهرسة:{' '}
                  <strong className="text-[#1C1917]">
                    {property.source_type === 'website' ? 'بوابة إلكترونية' : 'بيانات مفهرسة (CSV)'}
                  </strong>
                </span>
              )}
              {property.scraped_at && (
                <span>
                  تاريخ التحديث:{' '}
                  <strong className="text-[#1C1917]">{formatDate(property.scraped_at)}</strong>
                </span>
              )}
            </div>

            {(property.source_file || property.chunk_id) && (
              <div className="flex flex-wrap items-center gap-3 pt-1 text-[11px] text-[#78716C]">
                {property.source_file && (
                  <span className="inline-flex items-center gap-1 font-mono" dir="ltr">
                    <FileText className="w-3.5 h-3.5 shrink-0" />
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
          </div>

          {/* Embedded Interest Form */}
          <div className="border-t border-[#E5DFD3] pt-5">
            <PropertyInterestForm property={property} sessionId={sessionId} />
          </div>
        </div>
      </div>
    </div>
  );
}

export default PropertyModal;
