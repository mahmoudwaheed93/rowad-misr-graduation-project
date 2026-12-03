import type { ReactNode } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError, api } from '../api/client';
import { useAppStore } from '../store/useAppStore';
import type {
  EvaluatePropertyOut,
  LocationPriceStatsOut,
  MarketStatsOut,
  Property,
} from '../types';
import { EvaluationPage } from './EvaluationPage';

function renderEvaluationPage() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, retryDelay: 0 },
      mutations: { retry: false },
    },
  });

  function Wrapper({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>{children}</MemoryRouter>
      </QueryClientProvider>
    );
  }

  return render(<EvaluationPage />, { wrapper: Wrapper });
}

function makeComparable(overrides: Partial<Property> = {}): Property {
  return {
    property_id: 'eval-comp-1',
    title: 'شقة مشابهة باللوتس الشمالية',
    property_type: 'Apartment',
    location: 'التجمع الخامس',
    price: 6_240_000,
    area_sqm: 160,
    bedrooms: 3,
    bathrooms: 2,
    payment_method: 'كاش أو تقسيط 5 سنوات',
    amenities: ['أمن', 'مصعد'],
    description: 'وحدة مقارنة حقيقية.',
    url: 'https://www.propertyfinder.eg/en/plp/buy/lotus-160.html',
    source: 'Property Finder',
    source_type: 'website',
    price_per_sqm: 39_000,
    ...overrides,
  };
}

function makeMarketStats(overrides: Partial<MarketStatsOut> = {}): MarketStatsOut {
  return {
    total_properties: 1_500,
    avg_price: 7_200_000,
    median_price: 6_000_000,
    avg_price_per_sqm: 41_200,
    median_price_per_sqm: 38_000,
    sources: { 'Property Finder': 850, Nawy: 450, Aqarmap: 200 },
    property_types: { Apartment: 950, Villa: 350 },
    top_locations: [
      { location: 'التجمع الخامس', count: 520, median_price_per_sqm: 40_000 },
      { location: 'الشيخ زايد', count: 390, median_price_per_sqm: 44_500 },
    ],
    ...overrides,
  };
}

function makeEvaluation(overrides: Partial<EvaluatePropertyOut> = {}): EvaluatePropertyOut {
  return {
    location: 'التجمع الخامس',
    transaction_type: 'sale',
    price_period: 'one_time',
    area_sqm: 160,
    asking_price: 6_400_000,
    asking_price_per_sqm: 40_000,
    comparable_count: 18,
    market_median_price_per_sqm: 39_500,
    market_avg_price_per_sqm: 41_000,
    estimated_fair_price: 6_320_000,
    deviation_percent: 1.27,
    verdict: 'fair',
    comparables: [
      makeComparable({ property_id: 'comp-1', title: 'شقة باللوتس 155 م²' }),
      makeComparable({ property_id: 'comp-2', title: 'شقة بالأندلس 165 م²', price: 6_500_000 }),
    ],
    ...overrides,
  };
}

function makeLocationStats(
  overrides: Partial<LocationPriceStatsOut> = {}
): LocationPriceStatsOut {
  return {
    location: 'التجمع الخامس',
    property_type: null,
    count: 18,
    min_price: 4_800_000,
    max_price: 9_200_000,
    avg_price: 6_500_000,
    median_price: 6_320_000,
    min_price_per_sqm: 30_000,
    max_price_per_sqm: 56_000,
    avg_price_per_sqm: 41_000,
    median_price_per_sqm: 39_500,
    p25_price_per_sqm: 35_000,
    p75_price_per_sqm: 46_000,
    ...overrides,
  };
}

describe('EvaluationPage', () => {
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

  it('renders market KPIs, top locations chart, and populates evaluator location on click', async () => {
    const user = userEvent.setup();
    vi.spyOn(api, 'getMarketStats').mockResolvedValue(makeMarketStats());

    renderEvaluationPage();

    await waitFor(() => {
      expect(screen.getByText('1,500')).toBeInTheDocument();
    });

    expect(screen.getByText('38,000 ج.م / م²')).toBeInTheDocument();
    expect(screen.getByText('41,200 ج.م / م²')).toBeInTheDocument();
    expect(screen.getByText('Property Finder')).toBeInTheDocument();
    expect(screen.getByText('850')).toBeInTheDocument();

    const zayedButton = screen.getByRole('button', { name: /الشيخ زايد/ });
    await user.click(zayedButton);

    expect(screen.getByLabelText('المنطقة أو الكمبوند *')).toHaveValue('الشيخ زايد');
  });

  it('handles zero indexed properties and market stats API errors honestly', async () => {
    const user = userEvent.setup();
    const statsSpy = vi
      .spyOn(api, 'getMarketStats')
      .mockRejectedValue(new ApiError(502, 'تعذر الاتصال بخدمة الإحصاءات'));

    renderEvaluationPage();

    const alert = await screen.findByRole('alert');
    expect(within(alert).getByText('تعذر الاتصال بخدمة الإحصاءات')).toBeInTheDocument();

    statsSpy.mockResolvedValueOnce(
      makeMarketStats({
        total_properties: 0,
        sources: {},
        property_types: {},
        top_locations: [],
      })
    );

    await user.click(screen.getByRole('button', { name: 'إعادة المحاولة' }));

    await waitFor(() => {
      expect(
        screen.getByText('فهرس العقارات فارغ حالياً (0 وحدة مفهرسة)')
      ).toBeInTheDocument();
    });
  });

  it('submits fair-value evaluation, renders quartile band, comparables, and syncs price to planner', async () => {
    const user = userEvent.setup();
    vi.spyOn(api, 'getMarketStats').mockResolvedValue(makeMarketStats());
    const evalSpy = vi.spyOn(api, 'evaluateProperty').mockResolvedValue(
      makeEvaluation({
        asking_price: 7_200_000,
        asking_price_per_sqm: 45_000,
        verdict: 'above_market',
        deviation_percent: 13.92,
      })
    );
    const locSpy = vi.spyOn(api, 'getLocationPriceStats').mockResolvedValue(makeLocationStats());

    renderEvaluationPage();

    await user.selectOptions(screen.getByLabelText('نوع العقار (اختياري)'), 'Apartment');
    await user.type(screen.getByLabelText('عدد الغرف (اختياري)'), '3');
    const askingPriceInput = screen.getByLabelText('السعر المطلوب (ج.م) *');
    await user.clear(askingPriceInput);
    await user.type(askingPriceInput, '7200000');

    await user.click(screen.getByRole('button', { name: 'احسب التقييم العادل' }));

    await waitFor(() => {
      expect(screen.getByText('نتيجة تقييم سعر البيع')).toBeInTheDocument();
    });

    expect(evalSpy).toHaveBeenCalledWith({
      location: 'التجمع الخامس',
      transaction_type: 'sale',
      area_sqm: 160,
      asking_price: 7_200_000,
      property_type: 'Apartment',
      bedrooms: 3,
    });
    expect(locSpy).toHaveBeenCalledWith({
      location: 'التجمع الخامس',
      property_type: 'Apartment',
      transaction_type: 'sale',
    });

    expect(screen.getByText('أعلى من متوسط السوق')).toBeInTheDocument();
    expect(screen.getByText('+13.92%')).toBeInTheDocument();
    expect(screen.getByText('35,000 ج.م / م²')).toBeInTheDocument();
    expect(screen.getByText('46,000 ج.م / م²')).toBeInTheDocument();
    expect(screen.getByText('وحدات مشابهة من السوق (2)')).toBeInTheDocument();
    expect(screen.getByText('شقة باللوتس 155 م²')).toBeInTheDocument();
    expect(screen.getByText('شقة بالأندلس 165 م²')).toBeInTheDocument();

    // Transfer evaluated price to installment planner
    await user.click(screen.getByRole('button', { name: 'نقل السعر لحاسبة الأقساط' }));
    expect(screen.getByLabelText('سعر الوحدة (ج.م)')).toHaveValue(7_200_000);
    expect(screen.getByText('720,000 ج.م')).toBeInTheDocument(); // 10% down payment on 7.2M
  });

  it('validates evaluator inputs and displays API errors cleanly', async () => {
    const user = userEvent.setup();
    vi.spyOn(api, 'getMarketStats').mockResolvedValue(makeMarketStats());
    const evalSpy = vi
      .spyOn(api, 'evaluateProperty')
      .mockRejectedValue(new ApiError(500, 'تعذر حساب التقييم السعري حالياً'));
    vi.spyOn(api, 'getLocationPriceStats').mockResolvedValue(makeLocationStats());

    renderEvaluationPage();

    const locInput = screen.getByLabelText('المنطقة أو الكمبوند *');
    const areaInput = screen.getByLabelText('المساحة (م²) *');
    const priceInput = screen.getByLabelText('السعر المطلوب (ج.م) *');
    const bedroomsInput = screen.getByLabelText('عدد الغرف (اختياري)');
    const submitBtn = screen.getByRole('button', { name: 'احسب التقييم العادل' });

    // Short location
    await user.clear(locInput);
    await user.type(locInput, 'أ');
    await user.click(submitBtn);
    expect(screen.getByRole('alert')).toHaveTextContent(
      'يرجى إدخال اسم المنطقة أو الحي (حرفان على الأقل).'
    );
    expect(evalSpy).not.toHaveBeenCalled();

    // Invalid area
    await user.clear(locInput);
    await user.type(locInput, 'المعادي');
    await user.clear(areaInput);
    await user.type(areaInput, '8');
    await user.click(submitBtn);
    expect(screen.getByRole('alert')).toHaveTextContent(
      'يجب أن تكون المساحة أكبر من 10 م² وأقل من 50,000 م².'
    );
    expect(evalSpy).not.toHaveBeenCalled();

    // Invalid price
    await user.clear(areaInput);
    await user.type(areaInput, '150');
    await user.clear(priceInput);
    await user.type(priceInput, '5000');
    await user.click(submitBtn);
    expect(screen.getByRole('alert')).toHaveTextContent(
      'يجب أن يكون السعر المطلوب أكبر من 10,000 ج.م.'
    );
    expect(evalSpy).not.toHaveBeenCalled();

    // Non-integer bedrooms
    await user.clear(priceInput);
    await user.type(priceInput, '4500000');
    await user.type(bedroomsInput, '2.5');
    await user.click(submitBtn);
    expect(screen.getByRole('alert')).toHaveTextContent(
      'عدد الغرف يجب أن يكون رقماً صحيحاً بين 0 و 50.'
    );
    expect(evalSpy).not.toHaveBeenCalled();

    // Valid inputs triggering server error
    await user.clear(bedroomsInput);
    await user.type(bedroomsInput, '3');
    await user.click(submitBtn);

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('تعذر حساب التقييم السعري حالياً');
    });
  });

  it('computes installment planner payments live for zero and non-zero annual interest', async () => {
    const user = userEvent.setup();
    vi.spyOn(api, 'getMarketStats').mockResolvedValue(makeMarketStats());

    renderEvaluationPage();

    // Default: 6,000,000 EGP, 10% down (600,000), 8 years (96 months), 0% interest
    expect(screen.getByText('600,000 ج.م')).toBeInTheDocument();
    expect(screen.getByText('56,250 ج.م')).toBeInTheDocument();
    expect(screen.getByText('168,750 ج.م')).toBeInTheDocument();
    expect(screen.getByText('6,000,000 ج.م')).toBeInTheDocument();
    expect(screen.getByText('لمدة 96 شهراً')).toBeInTheDocument();

    // Quick preset: 10 years -> 5,400,000 / 120 = 45,000 EGP/mo
    const tenYearsBtn = screen.getByRole('button', { name: '10 سنوات' });
    await user.click(tenYearsBtn);

    expect(tenYearsBtn).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByText('لمدة 120 شهراً')).toBeInTheDocument();
    expect(screen.getByText('45,000 ج.م')).toBeInTheDocument();

    // Non-zero interest rate (12%) -> monthly installment rises above 45,000 EGP
    const interestInput = screen.getByLabelText('الفائدة السنوية (%)');
    await user.clear(interestInput);
    await user.type(interestInput, '12');

    expect(screen.getByText('بفائدة سنوية 12%')).toBeInTheDocument();
    expect(screen.getByText('77,474 ج.م')).toBeInTheDocument(); // 5.4M at 12% annual over 120 months
  });
});
