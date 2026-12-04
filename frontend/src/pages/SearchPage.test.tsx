import type { ReactNode } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError, api } from '../api/client';
import { useAppStore } from '../store/useAppStore';
import type { MarketStatsOut, Property, SearchResponse } from '../types';
import { SearchPage } from './SearchPage';

function renderSearchPage(initialEntries: string[] = ['/']) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, retryDelay: 0 },
      mutations: { retry: false },
    },
  });

  function Wrapper({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={initialEntries}>{children}</MemoryRouter>
      </QueryClientProvider>
    );
  }

  return render(<SearchPage />, { wrapper: Wrapper });
}

function makeProperty(overrides: Partial<Property> = {}): Property {
  return {
    property_id: 'prop-search-1',
    title: 'شقة حديثة بإطلالة حديقة في التجمع الخامس',
    property_type: 'Apartment',
    location: 'التجمع الخامس، القاهرة الجديدة',
    price: 5_500_000,
    area_sqm: 175,
    bedrooms: 3,
    bathrooms: 2,
    payment_method: 'مقدم 10% وتقسيط 8 سنوات',
    amenities: ['أمن 24 ساعة', 'جراج'],
    description: 'شقة مميزة قريبة من شارع التسعين.',
    url: 'https://www.propertyfinder.eg/en/plp/buy/apartment-new-cairo-555.html',
    source: 'Property Finder',
    source_type: 'website',
    price_per_sqm: 31_429,
    ...overrides,
  };
}

function makeMarketStats(overrides: Partial<MarketStatsOut> = {}): MarketStatsOut {
  return {
    total_properties: 1_250,
    avg_price: 6_800_000,
    median_price: 5_900_000,
    avg_price_per_sqm: 40_000,
    median_price_per_sqm: 36_500,
    sources: { 'Property Finder': 700, Nawy: 400, Aqarmap: 150 },
    property_types: { Apartment: 800, Villa: 300, Loft: 150 },
    top_locations: [
      {
        location: 'التجمع الخامس',
        count: 420,
        median_price_per_sqm: 38_000,
      },
    ],
    ...overrides,
  };
}

describe('SearchPage', () => {
  beforeEach(() => {
    localStorage.clear();
    useAppStore.setState({
      token: null,
      user: null,
      compareItems: [],
      favoriteIds: [],
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('executes initial search from URL parameters and displays results, cached badge, and market stats', async () => {
    const props = [
      makeProperty({ property_id: 'p-1', title: 'شقة فاخرة بالتجمع الخامس' }),
      makeProperty({
        property_id: 'p-2',
        title: 'دوبلكس مميز في النرجس',
        property_type: 'Duplex',
        price: 7_200_000,
        area_sqm: 240,
        price_per_sqm: 30_000,
        source: 'Nawy',
      }),
    ];

    const searchSpy = vi.spyOn(api, 'search').mockResolvedValue({
      query: 'شقة حديقة',
      total: 2,
      cached: true,
      properties: props,
    } satisfies SearchResponse);
    vi.spyOn(api, 'getMarketStats').mockResolvedValue(makeMarketStats());

    renderSearchPage(['/?q=شقة حديقة&location=التجمع الخامس']);

    expect(screen.getByLabelText('جارٍ تحميل نتائج البحث')).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText('شقة فاخرة بالتجمع الخامس')).toBeInTheDocument();
    });

    expect(searchSpy).toHaveBeenCalledWith({
      query: 'شقة حديقة',
      location_keyword: 'التجمع الخامس',
      k: 6,
    });
    expect(screen.getByText('دوبلكس مميز في النرجس')).toBeInTheDocument();
    expect(screen.getByText('2 وحدة')).toBeInTheDocument();
    expect(screen.getByText('نتائج مخزنة مؤقتاً')).toBeInTheDocument();
    expect(screen.getByText('1,250 وحدة')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /المنطقة: التجمع الخامس/ })).toBeInTheDocument();
  });

  it('toggles district chips and submits combined search filters accurately', async () => {
    const user = userEvent.setup();
    const searchSpy = vi.spyOn(api, 'search').mockResolvedValue({
      query: 'عقارات في مصر',
      total: 1,
      cached: false,
      properties: [makeProperty()],
    });
    vi.spyOn(api, 'getMarketStats').mockResolvedValue(makeMarketStats());

    renderSearchPage();

    await waitFor(() => {
      expect(searchSpy).toHaveBeenCalledTimes(1);
    });

    const zayedChip = screen.getByRole('button', { name: 'الشيخ زايد' });
    await user.click(zayedChip);

    await waitFor(() => {
      expect(searchSpy).toHaveBeenLastCalledWith(
        expect.objectContaining({
          query: 'عقارات في الشيخ زايد',
          location_keyword: 'الشيخ زايد',
          k: 6,
        })
      );
    });
    expect(zayedChip).toHaveAttribute('aria-pressed', 'true');

    // Toggle the same chip off
    await user.click(zayedChip);
    await waitFor(() => {
      expect(zayedChip).toHaveAttribute('aria-pressed', 'false');
    });

    // Fill search input & multi-filter controls
    await user.type(screen.getByLabelText('نص البحث العقاري'), 'فيلا مستقلة');
    await user.selectOptions(screen.getByLabelText('نوع العقار'), 'Villa');
    await user.type(screen.getByLabelText('الحد الأقصى للسعر (مليون ج.م)'), '8');
    await user.selectOptions(screen.getByLabelText('الحد الأدنى لغرف النوم'), '3');
    await user.type(screen.getByLabelText('الحد الأدنى للمساحة (م²)'), '220');
    await user.selectOptions(screen.getByLabelText('المصدر (اختياري)'), 'Nawy');
    await user.selectOptions(screen.getByLabelText('عدد النتائج المعروضة'), '12');

    await user.click(screen.getByRole('button', { name: /^بحث$/ }));

    await waitFor(() => {
      expect(searchSpy).toHaveBeenLastCalledWith({
        query: 'فيلا مستقلة',
        location_keyword: undefined,
        property_type: 'Villa',
        max_price: 8_000_000,
        min_bedrooms: 3,
        min_area: 220,
        sources: ['Nawy'],
        k: 12,
      });
    });

    // Clear one active chip and verify query updates
    const priceChip = screen.getByRole('button', { name: /حتى 8 مليون ج\.م/ });
    await user.click(priceChip);

    await waitFor(() => {
      expect(searchSpy).toHaveBeenLastCalledWith(
        expect.objectContaining({
          query: 'فيلا مستقلة',
          max_price: undefined,
        })
      );
    });
  });

  it('validates single-character query, non-positive max price, and invalid min area', async () => {
    const user = userEvent.setup();
    const searchSpy = vi.spyOn(api, 'search').mockResolvedValue({
      query: 'عقارات في مصر',
      total: 0,
      cached: false,
      properties: [],
    });
    vi.spyOn(api, 'getMarketStats').mockResolvedValue(makeMarketStats());

    renderSearchPage();

    await waitFor(() => {
      expect(searchSpy).toHaveBeenCalledTimes(1);
    });

    const queryInput = screen.getByLabelText('نص البحث العقاري');
    await user.type(queryInput, 'أ');
    await user.click(screen.getByRole('button', { name: /^بحث$/ }));

    expect(screen.getByRole('alert')).toHaveTextContent(
      'يرجى إدخال حرفين على الأقل في خانة البحث.'
    );
    expect(searchSpy).toHaveBeenCalledTimes(1);

    await user.type(queryInput, 'حمد');
    await user.type(screen.getByLabelText('الحد الأقصى للسعر (مليون ج.م)'), '0');
    await user.click(screen.getByRole('button', { name: /^بحث$/ }));

    expect(screen.getByRole('alert')).toHaveTextContent(
      'يرجى إدخال قيمة صحيحة للحد الأقصى للسعر بالمليون جنيه.'
    );
    expect(searchSpy).toHaveBeenCalledTimes(1);

    await user.clear(screen.getByLabelText('الحد الأقصى للسعر (مليون ج.م)'));
    await user.type(screen.getByLabelText('الحد الأدنى للمساحة (م²)'), '-10');
    await user.click(screen.getByRole('button', { name: /^بحث$/ }));

    expect(screen.getByRole('alert')).toHaveTextContent(
      'يرجى إدخال مساحة دنيا صالحة بالمتر المربع.'
    );
    expect(searchSpy).toHaveBeenCalledTimes(1);
  });

  it('shows honest empty state and allows relaxing restrictive filters or full reset', async () => {
    const user = userEvent.setup();
    const searchSpy = vi.spyOn(api, 'search').mockImplementation(async (req) => {
      if (req.property_type === 'Penthouse' || (req.min_area && req.min_area >= 900)) {
        return {
          query: req.query,
          total: 0,
          cached: false,
          properties: [],
        };
      }
      return {
        query: req.query,
        total: 1,
        cached: false,
        properties: [makeProperty({ title: 'شقة بالمعادي متاحة' })],
      };
    });
    vi.spyOn(api, 'getMarketStats').mockResolvedValue(makeMarketStats());

    renderSearchPage(['/?q=شقة بالمعادي&location=المعادي']);

    await waitFor(() => {
      expect(screen.getByText('شقة بالمعادي متاحة')).toBeInTheDocument();
    });

    await user.selectOptions(screen.getByLabelText('نوع العقار'), 'Penthouse');
    await user.type(screen.getByLabelText('الحد الأقصى للسعر (مليون ج.م)'), '4');
    await user.click(screen.getByRole('button', { name: /^بحث$/ }));

    await waitFor(() => {
      expect(
        screen.getByText('لم نعثر على عقارات مطابقة تماماً لهذه الفلاتر')
      ).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: 'تخفيف الفلاتر المقيدة' }));

    await waitFor(() => {
      expect(screen.getByText('شقة بالمعادي متاحة')).toBeInTheDocument();
    });
    expect(screen.getByLabelText('نوع العقار')).toHaveValue('');
    expect(screen.getByLabelText('الحد الأقصى للسعر (مليون ج.م)')).toHaveValue(null);
    expect(screen.getByRole('button', { name: /المنطقة: المعادي/ })).toBeInTheDocument();

    // Trigger empty state again via high min_area, then test full reset
    await user.type(screen.getByLabelText('الحد الأدنى للمساحة (م²)'), '950');
    await user.click(screen.getByRole('button', { name: /^بحث$/ }));

    await waitFor(() => {
      expect(
        screen.getByText('لم نعثر على عقارات مطابقة تماماً لهذه الفلاتر')
      ).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: 'إعادة ضبط البحث بالكامل' }));

    await waitFor(() => {
      expect(searchSpy).toHaveBeenLastCalledWith({
        query: 'عقارات في مصر',
        k: 6,
      });
    });
    expect(screen.getByLabelText('نص البحث العقاري')).toHaveValue('');
    expect(screen.getByLabelText('المنطقة / الحي')).toHaveValue('');
  });

  it('renders error alert on search failure and retries cleanly', async () => {
    const user = userEvent.setup();
    const searchSpy = vi
      .spyOn(api, 'search')
      .mockRejectedValue(new ApiError(503, 'خدمة البحث غير متاحة مؤقتاً'));
    vi.spyOn(api, 'getMarketStats').mockResolvedValue(makeMarketStats());

    renderSearchPage();

    const alert = await screen.findByRole('alert');
    expect(within(alert).getByText('تعذر جلب نتائج البحث')).toBeInTheDocument();
    expect(within(alert).getByText('خدمة البحث غير متاحة مؤقتاً')).toBeInTheDocument();

    searchSpy.mockResolvedValueOnce({
      query: 'عقارات في مصر',
      total: 1,
      cached: false,
      properties: [makeProperty({ title: 'شقة بعد إعادة المحاولة' })],
    });

    await user.click(screen.getByRole('button', { name: 'إعادة المحاولة' }));

    await waitFor(() => {
      expect(screen.getByText('شقة بعد إعادة المحاولة')).toBeInTheDocument();
    });
  });

  it('opens PropertyModal and updates CompareBar from search results', async () => {
    const user = userEvent.setup();
    const prop = makeProperty({ property_id: 'modal-prop-1', title: 'شقة مدينة نصر' });
    vi.spyOn(api, 'search').mockResolvedValue({
      query: 'عقارات في مصر',
      total: 1,
      cached: false,
      properties: [prop],
    });
    vi.spyOn(api, 'getMarketStats').mockResolvedValue(makeMarketStats());

    renderSearchPage();

    await waitFor(() => {
      expect(screen.getByText('شقة مدينة نصر')).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: 'إضافة للمقارنة' }));

    const compareBar = screen.getByRole('complementary', { name: 'شريط مقارنة العقارات' });
    expect(within(compareBar).getByText('شقة مدينة نصر')).toBeInTheDocument();
    expect(within(compareBar).getByText('1 / 4 محدد')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'عرض التفاصيل' }));
    const dialog = screen.getByRole('dialog');
    expect(within(dialog).getByText('شقة مدينة نصر')).toBeInTheDocument();

    await user.click(within(dialog).getByRole('button', { name: 'إغلاق النافذة' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('clears bare location query on district chip click while preserving descriptive queries and supports the clear button', async () => {
    const user = userEvent.setup();
    const searchSpy = vi.spyOn(api, 'search').mockResolvedValue({
      query: 'عقارات في مصر',
      total: 1,
      cached: false,
      properties: [makeProperty()],
    });
    vi.spyOn(api, 'getMarketStats').mockResolvedValue(makeMarketStats());

    renderSearchPage();

    await waitFor(() => {
      expect(searchSpy).toHaveBeenCalledTimes(1);
    });

    const queryInput = screen.getByLabelText('نص البحث العقاري');
    expect(screen.queryByRole('button', { name: 'مسح البحث' })).not.toBeInTheDocument();

    // Clear button clears text and validation error
    await user.type(queryInput, 'أ');
    await user.click(screen.getByRole('button', { name: /^بحث$/ }));
    expect(screen.getByRole('alert')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'مسح البحث' }));
    expect(queryInput).toHaveValue('');
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'مسح البحث' })).not.toBeInTheDocument();

    // Bare location name is cleared when switching to a district chip
    await user.type(queryInput, 'مدينة نصر');
    await user.click(screen.getByRole('button', { name: 'الشيخ زايد' }));

    await waitFor(() => {
      expect(searchSpy).toHaveBeenLastCalledWith(
        expect.objectContaining({
          query: 'عقارات في الشيخ زايد',
          location_keyword: 'الشيخ زايد',
        })
      );
    });
    expect(queryInput).toHaveValue('');

    // Descriptive query is preserved when selecting a district chip
    await user.type(queryInput, 'شقة 3 غرف');
    await user.click(screen.getByRole('button', { name: 'المعادي' }));

    await waitFor(() => {
      expect(searchSpy).toHaveBeenLastCalledWith(
        expect.objectContaining({
          query: 'شقة 3 غرف',
          location_keyword: 'المعادي',
        })
      );
    });
    expect(queryInput).toHaveValue('شقة 3 غرف');
  });
});
