import type { ReactNode } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PropertyCard } from './PropertyCard';
import { MAX_COMPARE_ITEMS, useAppStore } from '../store/useAppStore';
import type { Property } from '../types';

function createWrapper() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, retryDelay: 0 },
      mutations: { retry: false },
    },
  });

  return function Wrapper({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>{children}</MemoryRouter>
      </QueryClientProvider>
    );
  };
}

function makeProperty(overrides: Partial<Property> = {}): Property {
  return {
    property_id: 'aqar-unit-1',
    title: 'شقة فاخرة بالتجمع الخامس بإطلالة حديقة',
    property_type: 'Apartment',
    location: 'التجمع الخامس، القاهرة الجديدة',
    price: 5_400_000,
    area_sqm: 180,
    bedrooms: 3,
    bathrooms: 2,
    payment_method: 'مقدم 10% وتقسيط حتى 8 سنوات',
    amenities: ['أمن وحراسة', 'جراج خاص'],
    description: 'شقة متشطبة بالكامل قريبة من محور التسعين.',
    url: 'https://www.propertyfinder.eg/en/plp/buy/apartment-for-sale-new-cairo-12345.html',
    source: 'Property Finder',
    source_type: 'website',
    price_per_sqm: 30_000,
    ...overrides,
  };
}

describe('PropertyCard', () => {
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

  it('renders Arabic price, price per sqm, and specs when present', () => {
    const property = makeProperty();
    render(<PropertyCard property={property} />, { wrapper: createWrapper() });

    expect(screen.getByText('شقة فاخرة بالتجمع الخامس بإطلالة حديقة')).toBeInTheDocument();
    expect(screen.getByText('التجمع الخامس، القاهرة الجديدة')).toBeInTheDocument();
    expect(screen.getByText('5,400,000 ج.م')).toBeInTheDocument();
    expect(screen.getByText('30,000 ج.م / م²')).toBeInTheDocument();
    expect(screen.getByText('3 غرف')).toBeInTheDocument();
    expect(screen.getByText('حمامان')).toBeInTheDocument();
    expect(screen.getByText('180 م²')).toBeInTheDocument();
    expect(screen.getByText('مقدم 10% وتقسيط حتى 8 سنوات')).toBeInTheDocument();

    const externalLink = screen.getByRole('link', { name: /فتح الإعلان/i });
    expect(externalLink).toHaveAttribute('href', property.url);
    expect(externalLink).toHaveAttribute('rel', 'noopener noreferrer');
    expect(externalLink).toHaveAttribute('target', '_blank');
  });

  it('omits fake defaults when bedrooms, bathrooms, area, and price are null', () => {
    const sparseProperty = makeProperty({
      property_id: 'aqar-sparse-2',
      title: 'وحدة سكنية تحت التسعير',
      price: null,
      price_per_sqm: null,
      area_sqm: null,
      bedrooms: null,
      bathrooms: null,
      payment_method: null,
      location: null,
      url: null,
    });

    const { container } = render(<PropertyCard property={sparseProperty} />, {
      wrapper: createWrapper(),
    });

    expect(screen.getByText('السعر عند الاستفسار')).toBeInTheDocument();
    expect(screen.getByText('الموقع غير محدد')).toBeInTheDocument();

    // Must not inject fake placeholder numbers or PROP-101 defaults
    expect(container.textContent).not.toContain('PROP-101');
    expect(screen.queryByText(/غرف|غرفة|استوديو/)).not.toBeInTheDocument();
    expect(screen.queryByText(/حمام/)).not.toBeInTheDocument();
    expect(screen.queryByText(/م²/)).not.toBeInTheDocument();
    expect(screen.queryByText(/السداد:/)).not.toBeInTheDocument();
  });

  it('displays "لا يوجد رابط" notice and renders no external anchor when url is null', () => {
    const property = makeProperty({ url: null });
    render(<PropertyCard property={property} />, { wrapper: createWrapper() });

    expect(screen.getByText(/لا يوجد رابط/)).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /فتح الإعلان/i })).not.toBeInTheDocument();
  });

  it('rejects javascript:alert(1) and generic /search?q= links safely', () => {
    const xssProperty = makeProperty({
      property_id: 'aqar-xss-1',
      url: 'javascript:alert(1)',
    });

    const { unmount } = render(<PropertyCard property={xssProperty} />, {
      wrapper: createWrapper(),
    });

    expect(screen.getByText(/لا يوجد رابط/)).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /فتح الإعلان/i })).not.toBeInTheDocument();
    const links = screen.queryAllByRole('link');
    for (const link of links) {
      expect(link.getAttribute('href') ?? '').not.toMatch(/^javascript:/i);
    }
    unmount();

    const relativeSearchProperty = makeProperty({
      property_id: 'aqar-search-rel',
      url: '/search?q=cairo',
    });
    const { unmount: unmountRel } = render(<PropertyCard property={relativeSearchProperty} />, {
      wrapper: createWrapper(),
    });
    expect(screen.getByText(/لا يوجد رابط/)).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /فتح الإعلان/i })).not.toBeInTheDocument();
    unmountRel();

    const absoluteGenericSearchProperty = makeProperty({
      property_id: 'aqar-search-abs',
      url: 'https://www.propertyfinder.eg/search?q=new-cairo',
    });
    render(<PropertyCard property={absoluteGenericSearchProperty} />, {
      wrapper: createWrapper(),
    });
    expect(screen.getByText(/لا يوجد رابط/)).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /فتح الإعلان/i })).not.toBeInTheDocument();
  });

  it('triggers compare toggle and enforces maximum compare items limit', async () => {
    const user = userEvent.setup();
    const property = makeProperty({ property_id: 'cmp-target' });

    render(<PropertyCard property={property} />, { wrapper: createWrapper() });

    const compareButton = screen.getByRole('button', { name: 'إضافة للمقارنة' });
    expect(compareButton).toHaveAttribute('aria-pressed', 'false');

    await user.click(compareButton);

    expect(useAppStore.getState().compareItems).toHaveLength(1);
    expect(useAppStore.getState().compareItems[0]?.property_id).toBe('cmp-target');
    const activeButton = screen.getByRole('button', { name: 'إزالة من المقارنة' });
    expect(activeButton).toHaveAttribute('aria-pressed', 'true');

    await user.click(activeButton);
    expect(useAppStore.getState().compareItems).toHaveLength(0);
    expect(screen.getByRole('button', { name: 'إضافة للمقارنة' })).toHaveAttribute(
      'aria-pressed',
      'false'
    );

    // Fill compare list up to MAX_COMPARE_ITEMS with other units and verify limit notice
    act(() => {
      useAppStore.setState({
        compareItems: Array.from({ length: MAX_COMPARE_ITEMS }, (_, idx) =>
          makeProperty({ property_id: `existing-${idx}`, title: `وحدة ${idx}` })
        ),
      });
    });

    await user.click(screen.getByRole('button', { name: 'إضافة للمقارنة' }));
    const notice = screen.getByRole('status');
    expect(within(notice).getByText(/الحد الأقصى للمقارنة/)).toBeInTheDocument();
    expect(useAppStore.getState().compareItems).toHaveLength(MAX_COMPARE_ITEMS);
  });

  it('invokes onOpen callback when provided', async () => {
    const user = userEvent.setup();
    const onOpen = vi.fn();
    const property = makeProperty();

    render(<PropertyCard property={property} onOpen={onOpen} />, {
      wrapper: createWrapper(),
    });

    await user.click(screen.getByRole('button', { name: 'عرض التفاصيل' }));
    expect(onOpen).toHaveBeenCalledTimes(1);
    expect(onOpen).toHaveBeenCalledWith(property);
  });
});
