import { Link } from 'react-router-dom';
import {
  ArrowLeftRight,
  ArrowRight,
  CheckCircle2,
  ExternalLink,
  MapPin,
  Search,
  Trash2,
  X,
} from 'lucide-react';
import {
  calculateInstallmentEstimate,
  formatBathroomsLabel,
  formatBedroomsLabel,
  getEffectivePricePerSqm,
} from '../components/PropertyCard';
import { formatNumber, formatPrice, formatPricePerSqm, safeHttpUrl } from '../lib/format';
import { MAX_COMPARE_ITEMS, useAppStore } from '../store/useAppStore';

export function ComparePage() {
  const compareItems = useAppStore((state) => state.compareItems);
  const removeCompareItem = useAppStore((state) => state.removeCompareItem);
  const clearCompare = useAppStore((state) => state.clearCompare);

  if (compareItems.length < 2) {
    return (
      <div className="space-y-6">
        <div className="aqar-card p-8 sm:p-10 text-center space-y-5 max-w-2xl mx-auto">
          <div className="w-12 h-12 rounded-2xl bg-[#E9F0EE] text-[#143F3B] flex items-center justify-center mx-auto">
            <ArrowLeftRight className="w-6 h-6" strokeWidth={1.85} />
          </div>

          <div className="space-y-2">
            <h1 className="font-display font-bold text-2xl text-[#1C1917]">
              مقارنة العقارات جنباً إلى جنب
            </h1>
            <p className="text-sm text-[#57534E] leading-relaxed">
              {compareItems.length === 1
                ? 'لقد حددت وحدة واحدة فقط. أضف وحدة واحدة على الأقل (حتى 4 وحدات) لمقارنة الأسعار وسعر المتر والأقساط التقديرية بوضوح.'
                : 'اختر وحدتين إلى أربع وحدات من نتائج البحث أو المفضلة لعرض مقارنة تفصيلية بين السعر، المساحة، سعر المتر، وخطط السداد.'}
            </p>
          </div>

          {compareItems.length === 1 && (
            <div className="bg-[#F7F5F0] border border-[#E5DFD3] rounded-2xl p-4 flex items-center justify-between gap-3 text-right max-w-md mx-auto">
              <div className="min-w-0">
                <span className="block text-[11px] text-[#78716C]">الوحدة المحددة حالياً</span>
                <span className="block font-display font-bold text-sm text-[#1C1917] truncate">
                  {compareItems[0].title}
                </span>
                <span className="tabular-nums text-xs font-semibold text-[#143F3B]">
                  {formatPrice(compareItems[0].price)}
                </span>
              </div>
              <button
                type="button"
                onClick={() => removeCompareItem(compareItems[0].property_id)}
                aria-label="إزالة الوحدة من المقارنة"
                className="p-2 rounded-xl border border-[#E5DFD3] bg-[#FFFFFF] text-[#57534E] hover:text-[#9E3B33] shrink-0"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-center gap-3 pt-1">
            <Link to="/" className="aqar-btn-primary px-5 py-2.5 text-sm">
              <Search className="w-4 h-4" />
              <span>استكشف العقارات وأضف للمقارنة</span>
            </Link>
            {compareItems.length === 1 && (
              <button
                type="button"
                onClick={clearCompare}
                className="aqar-btn-secondary px-4 py-2.5 text-sm text-[#57534E]"
              >
                مسح الاختيار
              </button>
            )}
          </div>
        </div>
      </div>
    );
  }

  const validPrices = compareItems
    .map((item) => item.price)
    .filter((price): price is number => price !== null && price !== undefined && Number.isFinite(price) && price > 0);
  const lowestPrice =
    new Set(validPrices).size > 1 ? Math.min(...validPrices) : null;

  const ppsqmByItem = compareItems.map((item) => getEffectivePricePerSqm(item));
  const validPpsqm = ppsqmByItem.filter(
    (val): val is number => val !== null && Number.isFinite(val) && val > 0
  );
  const lowestPpsqm =
    new Set(validPpsqm).size > 1 ? Math.min(...validPpsqm) : null;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2.5">
            <h1 className="font-display font-bold text-2xl text-[#1C1917]">
              مقارنة العقارات المختارة
            </h1>
            <span className="tabular-nums inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-[#E9F0EE] text-[#143F3B] border border-[#143F3B]/15">
              {compareItems.length} / {MAX_COMPARE_ITEMS}
            </span>
          </div>
          <p className="text-sm text-[#57534E]">
            مقارنة موضوعية للأسعار والمساحات وتقديرات السداد الأولية بين الوحدات المحددة.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link to="/" className="aqar-btn-secondary px-4 py-2 text-xs">
            <ArrowRight className="w-3.5 h-3.5" />
            <span>العودة للبحث</span>
          </Link>
          <button
            type="button"
            onClick={clearCompare}
            className="aqar-btn-secondary px-4 py-2 text-xs text-[#9E3B33] hover:bg-[#FBEEEC]"
          >
            <Trash2 className="w-3.5 h-3.5" />
            <span>مسح المقارنة</span>
          </button>
        </div>
      </div>

      {/* Responsive Comparison Table */}
      <div className="aqar-card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] border-collapse text-sm">
            <thead>
              <tr className="bg-[#FAF8F4] border-b border-[#E5DFD3]">
                <th
                  scope="col"
                  className="w-48 p-4 text-start font-display font-bold text-xs text-[#57534E] align-top border-e border-[#E5DFD3]"
                >
                  المعيار العقاري
                </th>
                {compareItems.map((property) => (
                  <th
                    key={property.property_id}
                    scope="col"
                    className="p-4 text-start align-top border-e last:border-e-0 border-[#E5DFD3] min-w-[210px]"
                  >
                    <div className="space-y-2.5">
                      <div className="flex items-center justify-between gap-2">
                        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-[#E9F0EE] text-[#143F3B]">
                          {property.property_type || 'عقار'}
                        </span>
                        <button
                          type="button"
                          onClick={() => removeCompareItem(property.property_id)}
                          aria-label={`إزالة ${property.title} من المقارنة`}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[11px] font-medium text-[#78716C] hover:text-[#9E3B33] hover:bg-[#FBEEEC] transition-colors"
                        >
                          <X className="w-3.5 h-3.5" />
                          <span>إزالة</span>
                        </button>
                      </div>

                      <Link
                        to={`/properties/${encodeURIComponent(property.property_id)}`}
                        className="block font-display font-bold text-sm text-[#1C1917] hover:text-[#143F3B] line-clamp-2 leading-snug"
                      >
                        {property.title}
                      </Link>
                    </div>
                  </th>
                ))}
              </tr>
            </thead>

            <tbody className="divide-y divide-[#E5DFD3]">
              {/* السعر */}
              <tr>
                <th scope="row" className="p-4 text-start font-display font-semibold text-xs text-[#57534E] bg-[#FAF8F4]/70 border-e border-[#E5DFD3]">
                  السعر
                </th>
                {compareItems.map((property) => {
                  const isLowest =
                    lowestPrice !== null &&
                    property.price !== null &&
                    property.price !== undefined &&
                    property.price === lowestPrice;
                  return (
                    <td
                      key={property.property_id}
                      className={[
                        'p-4 align-top border-e last:border-e-0 border-[#E5DFD3]',
                        isLowest ? 'bg-[#EDF5F0]' : '',
                      ].join(' ')}
                    >
                      <div className="space-y-1">
                        <span className="tabular-nums font-display font-bold text-base text-[#143F3B] block">
                          {formatPrice(property.price)}
                        </span>
                        {isLowest && (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-[#FFFFFF] text-[#2D6A4F] border border-[#2D6A4F]/25">
                            <CheckCircle2 className="w-3 h-3" />
                            <span>الأقل سعراً</span>
                          </span>
                        )}
                      </div>
                    </td>
                  );
                })}
              </tr>

              {/* المساحة */}
              <tr>
                <th scope="row" className="p-4 text-start font-display font-semibold text-xs text-[#57534E] bg-[#FAF8F4]/70 border-e border-[#E5DFD3]">
                  المساحة
                </th>
                {compareItems.map((property) => (
                  <td
                    key={property.property_id}
                    className="p-4 align-top tabular-nums font-medium text-[#1C1917] border-e last:border-e-0 border-[#E5DFD3]"
                  >
                    {property.area_sqm != null && property.area_sqm > 0
                      ? `${formatNumber(property.area_sqm)} م²`
                      : 'غير محدد'}
                  </td>
                ))}
              </tr>

              {/* سعر المتر */}
              <tr>
                <th scope="row" className="p-4 text-start font-display font-semibold text-xs text-[#57534E] bg-[#FAF8F4]/70 border-e border-[#E5DFD3]">
                  سعر المتر
                </th>
                {compareItems.map((property, idx) => {
                  const ppsqm = ppsqmByItem[idx];
                  const isBestPpsqm =
                    lowestPpsqm !== null && ppsqm !== null && ppsqm === lowestPpsqm;
                  return (
                    <td
                      key={property.property_id}
                      className={[
                        'p-4 align-top border-e last:border-e-0 border-[#E5DFD3]',
                        isBestPpsqm ? 'bg-[#EDF5F0]' : '',
                      ].join(' ')}
                    >
                      <div className="space-y-1">
                        <span className="tabular-nums font-semibold text-[#1C1917] block">
                          {ppsqm !== null ? formatPricePerSqm(ppsqm) : 'غير محدد'}
                        </span>
                        {isBestPpsqm && (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-[#FFFFFF] text-[#2D6A4F] border border-[#2D6A4F]/25">
                            <CheckCircle2 className="w-3 h-3" />
                            <span>أفضل سعر للمتر</span>
                          </span>
                        )}
                      </div>
                    </td>
                  );
                })}
              </tr>

              {/* الغرف */}
              <tr>
                <th scope="row" className="p-4 text-start font-display font-semibold text-xs text-[#57534E] bg-[#FAF8F4]/70 border-e border-[#E5DFD3]">
                  الغرف
                </th>
                {compareItems.map((property) => (
                  <td
                    key={property.property_id}
                    className="p-4 align-top tabular-nums text-[#1C1917] border-e last:border-e-0 border-[#E5DFD3]"
                  >
                    {formatBedroomsLabel(property.bedrooms) ?? 'غير محدد'}
                  </td>
                ))}
              </tr>

              {/* الحمامات */}
              <tr>
                <th scope="row" className="p-4 text-start font-display font-semibold text-xs text-[#57534E] bg-[#FAF8F4]/70 border-e border-[#E5DFD3]">
                  الحمامات
                </th>
                {compareItems.map((property) => (
                  <td
                    key={property.property_id}
                    className="p-4 align-top tabular-nums text-[#1C1917] border-e last:border-e-0 border-[#E5DFD3]"
                  >
                    {formatBathroomsLabel(property.bathrooms) ?? 'غير محدد'}
                  </td>
                ))}
              </tr>

              {/* الموقع */}
              <tr>
                <th scope="row" className="p-4 text-start font-display font-semibold text-xs text-[#57534E] bg-[#FAF8F4]/70 border-e border-[#E5DFD3]">
                  الموقع
                </th>
                {compareItems.map((property) => (
                  <td
                    key={property.property_id}
                    className="p-4 align-top text-[#1C1917] border-e last:border-e-0 border-[#E5DFD3]"
                  >
                    <span className="inline-flex items-start gap-1.5">
                      <MapPin className="w-4 h-4 text-[#B46440] shrink-0 mt-0.5" />
                      <span>{property.location || 'غير محدد'}</span>
                    </span>
                  </td>
                ))}
              </tr>

              {/* طريقة السداد */}
              <tr>
                <th scope="row" className="p-4 text-start font-display font-semibold text-xs text-[#57534E] bg-[#FAF8F4]/70 border-e border-[#E5DFD3]">
                  طريقة السداد
                </th>
                {compareItems.map((property) => (
                  <td
                    key={property.property_id}
                    className="p-4 align-top text-[#57534E] border-e last:border-e-0 border-[#E5DFD3]"
                  >
                    {property.payment_method || 'غير محددة'}
                  </td>
                ))}
              </tr>

              {/* مقدم 10% تقديري */}
              <tr>
                <th scope="row" className="p-4 text-start font-display font-semibold text-xs text-[#57534E] bg-[#FAF8F4]/70 border-e border-[#E5DFD3]">
                  مقدم 10% تقديري
                </th>
                {compareItems.map((property) => {
                  const est = calculateInstallmentEstimate(property.price, 10, 8);
                  return (
                    <td
                      key={property.property_id}
                      className="p-4 align-top tabular-nums font-semibold text-[#1C1917] border-e last:border-e-0 border-[#E5DFD3]"
                    >
                      {est ? formatPrice(est.downPayment) : 'غير متاح'}
                    </td>
                  );
                })}
              </tr>

              {/* قسط شهري 8 سنوات تقديري */}
              <tr>
                <th scope="row" className="p-4 text-start font-display font-semibold text-xs text-[#57534E] bg-[#FAF8F4]/70 border-e border-[#E5DFD3]">
                  قسط شهري 8 سنوات تقديري
                </th>
                {compareItems.map((property) => {
                  const est = calculateInstallmentEstimate(property.price, 10, 8);
                  return (
                    <td
                      key={property.property_id}
                      className="p-4 align-top tabular-nums font-semibold text-[#143F3B] border-e last:border-e-0 border-[#E5DFD3]"
                    >
                      {est ? formatPrice(est.monthlyInstallment) : 'غير متاح'}
                    </td>
                  );
                })}
              </tr>

              {/* المصدر والرابط */}
              <tr>
                <th scope="row" className="p-4 text-start font-display font-semibold text-xs text-[#57534E] bg-[#FAF8F4]/70 border-e border-[#E5DFD3]">
                  المصدر والرابط
                </th>
                {compareItems.map((property) => {
                  const validUrl = safeHttpUrl(property.url);
                  return (
                    <td
                      key={property.property_id}
                      className="p-4 align-top space-y-2 border-e last:border-e-0 border-[#E5DFD3]"
                    >
                      <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-[#EFECE4] text-[#57534E] border border-[#E5DFD3]">
                        {property.source || 'مصدر مفهرس'}
                      </span>
                      <div className="flex flex-wrap items-center gap-3 pt-1">
                        <Link
                          to={`/properties/${encodeURIComponent(property.property_id)}`}
                          className="text-xs font-semibold text-[#143F3B] hover:text-[#B46440] underline underline-offset-4"
                        >
                          التفاصيل الكاملة
                        </Link>
                        {validUrl ? (
                          <a
                            href={validUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 text-xs font-semibold text-[#995232] hover:text-[#7D4126]"
                          >
                            <span>فتح الإعلان</span>
                            <ExternalLink className="w-3.5 h-3.5" />
                          </a>
                        ) : (
                          <span className="text-xs text-[#78716C]">لا يوجد رابط مباشر</span>
                        )}
                      </div>
                    </td>
                  );
                })}
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <p className="text-xs text-[#78716C] leading-relaxed">
        تنويه: قيم المقدم (10%) والقسط الشهري (8 سنوات / 96 شهراً) تقديرات استرشادية مبسطة بدون فوائد بغرض المقارنة الأولية فقط.
      </p>
    </div>
  );
}

export default ComparePage;
