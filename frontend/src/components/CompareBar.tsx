import { Link } from 'react-router-dom';
import { ArrowLeftRight, Trash2, X } from 'lucide-react';
import { formatPrice } from '../lib/format';
import { MAX_COMPARE_ITEMS, useAppStore } from '../store/useAppStore';

export function CompareBar() {
  const compareItems = useAppStore((state) => state.compareItems);
  const removeCompareItem = useAppStore((state) => state.removeCompareItem);
  const clearCompare = useAppStore((state) => state.clearCompare);

  if (compareItems.length === 0) {
    return null;
  }

  const canCompareNow = compareItems.length >= 2;

  return (
    <aside
      aria-label="شريط مقارنة العقارات"
      className="fixed bottom-4 inset-x-0 z-30 px-4 pointer-events-none"
    >
      <div className="max-w-6xl mx-auto pointer-events-auto bg-[#FFFFFF]/95 backdrop-blur-md border border-[#D2C9B8] rounded-2xl shadow-elevated p-3.5 sm:px-5 sm:py-4">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          {/* Header & Selected Chips */}
          <div className="flex flex-col sm:flex-row sm:items-center gap-2.5 min-w-0 flex-1">
            <div className="flex items-center gap-2 shrink-0">
              <span className="inline-flex items-center justify-center w-8 h-8 rounded-xl bg-[#E9F0EE] text-[#143F3B]">
                <ArrowLeftRight className="w-4 h-4" strokeWidth={1.85} />
              </span>
              <div className="leading-tight">
                <span className="block font-display font-bold text-sm text-[#1C1917]">
                  مقارنة الوحدات
                </span>
                <span className="tabular-nums text-xs text-[#57534E]">
                  {compareItems.length} / {MAX_COMPARE_ITEMS} محدد
                </span>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2 min-w-0">
              {compareItems.map((item) => (
                <div
                  key={item.property_id}
                  className="inline-flex items-center gap-2 max-w-[230px] bg-[#F7F5F0] border border-[#E5DFD3] rounded-xl px-2.5 py-1.5 text-xs"
                >
                  <div className="min-w-0 leading-tight">
                    <span className="block font-semibold text-[#1C1917] truncate">
                      {item.title}
                    </span>
                    <span className="tabular-nums text-[11px] text-[#143F3B] font-medium">
                      {formatPrice(item.price)}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => removeCompareItem(item.property_id)}
                    aria-label={`إزالة ${item.title} من المقارنة`}
                    className="p-1 rounded-lg text-[#78716C] hover:text-[#9E3B33] hover:bg-[#FBEEEC] transition-colors shrink-0"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
          </div>

          {/* Actions */}
          <div className="flex items-center justify-end gap-2 shrink-0">
            <button
              type="button"
              onClick={clearCompare}
              className="aqar-btn-secondary px-3 py-2 text-xs text-[#57534E] hover:text-[#9E3B33]"
            >
              <Trash2 className="w-3.5 h-3.5" />
              <span>مسح الكل</span>
            </button>

            <Link
              to="/compare"
              className={[
                'px-4 py-2 text-xs',
                canCompareNow
                  ? 'aqar-btn-primary'
                  : 'aqar-btn-secondary border-[#B46440]/40 text-[#995232]',
              ].join(' ')}
            >
              <ArrowLeftRight className="w-3.5 h-3.5" />
              <span>{canCompareNow ? 'مقارنة الوحدات' : 'مقارنة الوحدات (أضف وحدة ثانية)'}</span>
            </Link>
          </div>
        </div>
      </div>
    </aside>
  );
}

export default CompareBar;
