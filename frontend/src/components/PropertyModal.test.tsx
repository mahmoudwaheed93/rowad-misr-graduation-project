import { useState, type ReactNode } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Property } from '../types';
import { PropertyModal } from './PropertyModal';

function createWrapper() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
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

function makeProperty(): Property {
  return {
    property_id: 'keyboard-modal-1',
    title: 'شقة بالتجمع الخامس',
    property_type: 'Apartment',
    location: 'التجمع الخامس',
    price: 5_000_000,
    area_sqm: 150,
    bedrooms: 3,
    bathrooms: 2,
    payment_method: null,
    amenities: [],
    description: null,
    url: null,
    source: 'Property Finder',
    source_type: 'csv',
    price_per_sqm: null,
  };
}

function ModalHarness({ onClose }: { onClose: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>
        Open property details
      </button>
      <PropertyModal
        property={open ? makeProperty() : null}
        onClose={() => {
          onClose();
          setOpen(false);
        }}
      />
    </>
  );
}

describe('PropertyModal keyboard accessibility', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('moves focus into the dialog, contains Tab navigation, and restores focus after Escape', async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    const previousOverflow = document.body.style.overflow;

    render(<ModalHarness onClose={onClose} />, { wrapper: createWrapper() });

    const trigger = screen.getByRole('button', { name: 'Open property details' });
    await user.click(trigger);

    const dialog = screen.getByRole('dialog', { name: 'شقة بالتجمع الخامس' });
    expect(document.activeElement).toBe(dialog);
    expect(document.body.style.overflow).toBe('hidden');

    const focusable = within(dialog).getAllByRole('button').concat(
      within(dialog).getAllByRole('link'),
      within(dialog).getAllByRole('textbox'),
      within(dialog).getAllByRole('button', { name: /تسجيل اهتمام بالمعاينة/ })
    );
    const firstFocusable = focusable[0];
    const lastFocusable = focusable[focusable.length - 1];
    expect(firstFocusable).toBeDefined();
    expect(lastFocusable).toBeDefined();

    await user.tab();
    expect(document.activeElement).toBe(firstFocusable);

    await user.keyboard('{Shift>}{Tab}{/Shift}');
    expect(document.activeElement).toBe(lastFocusable);

    await user.tab();
    expect(document.activeElement).toBe(firstFocusable);

    await user.keyboard('{Escape}');
    expect(onClose).toHaveBeenCalledTimes(1);
    await user.keyboard('{Escape}');
    expect(document.activeElement).toBe(trigger);
    expect(document.body.style.overflow).toBe(previousOverflow);
  });
});
