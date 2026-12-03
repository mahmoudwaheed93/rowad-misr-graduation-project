import type { ReactNode } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError, api } from '../api/client';
import { useAppStore } from '../store/useAppStore';
import type {
  ChatEvent,
  ChatSessionDetailOut,
  ChatSessionOut,
  Property,
  UserOut,
} from '../types';
import { ChatPage } from './ChatPage';

function renderChatPage(initialEntries: string[] = ['/chat']) {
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

  return render(<ChatPage />, { wrapper: Wrapper });
}

function makeUser(overrides: Partial<UserOut> = {}): UserOut {
  return {
    id: 'user-1',
    email: 'buyer@aqar.ai',
    full_name: 'أحمد محمود',
    phone: '01012345678',
    is_active: true,
    created_at: '2026-01-15T10:00:00Z',
    ...overrides,
  };
}

function makeProperty(overrides: Partial<Property> = {}): Property {
  return {
    property_id: 'chat-prop-1',
    title: 'شقة 3 غرف بالتجمع الخامس كمبوند ميفيدا',
    property_type: 'Apartment',
    location: 'التجمع الخامس، القاهرة الجديدة',
    price: 6_200_000,
    area_sqm: 185,
    bedrooms: 3,
    bathrooms: 2,
    payment_method: 'مقدم 15% وتقسيط 7 سنوات',
    amenities: ['نادي رياضي', 'أمن'],
    description: 'تشطيب كامل بالفرش الجزئي.',
    url: 'https://www.nawy.com/compound/mivida/unit-1',
    source: 'Nawy',
    source_type: 'website',
    price_per_sqm: 33_514,
    ...overrides,
  };
}

describe('ChatPage', () => {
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

  it('renders guest sign-in prompt, quick prompts, and prefills prompt from URL query', () => {
    const listSessionsSpy = vi.spyOn(api, 'listSessions');

    renderChatPage(['/chat?prompt=ابحث عن فيلا في الشيخ زايد']);

    expect(listSessionsSpy).not.toHaveBeenCalled();
    expect(
      screen.getByText('سجّل الدخول لحفظ محادثاتك العقارية والرجوع إليها في أي وقت.')
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'تسجيل الدخول' })).toHaveAttribute('href', '/auth');

    expect(screen.getByText('مرحباً بك في مستشار عقار ذكي')).toBeInTheDocument();
    expect(screen.getByText('بحث عن شقة بالتجمع')).toBeInTheDocument();
    expect(screen.getByText('مقارنة وحدات')).toBeInTheDocument();
    expect(screen.getByText('تقييم سعر السوق')).toBeInTheDocument();
    expect(screen.getByText('حساب خطة أقساط')).toBeInTheDocument();

    const textarea = screen.getByLabelText('اكتب رسالتك للمستشار العقاري');
    expect(textarea).toHaveValue('ابحث عن فيلا في الشيخ زايد');
  });

  it('streams tool badges, markdown tokens, and property cards, and opens PropertyModal', async () => {
    const user = userEvent.setup();
    const attachedProp = makeProperty();

    let capturedOnEvent: ((event: ChatEvent) => void) | null = null;
    let resolveStream!: () => void;

    const streamSpy = vi.spyOn(api, 'streamChat').mockImplementation(
      (_req, onEvent) =>
        new Promise<void>((resolve) => {
          capturedOnEvent = onEvent;
          resolveStream = resolve;
        })
    );

    renderChatPage();

    const textarea = screen.getByLabelText('اكتب رسالتك للمستشار العقاري');
    await user.type(textarea, 'أريد شقة 3 غرف في التجمع الخامس');
    await user.click(screen.getByRole('button', { name: 'إرسال' }));

    expect(streamSpy).toHaveBeenCalledTimes(1);
    expect(streamSpy.mock.calls[0]?.[0]).toEqual({
      message: 'أريد شقة 3 غرف في التجمع الخامس',
      session_id: expect.stringMatching(/^sess_/),
      session_token: expect.stringMatching(/^[a-f0-9]{64}$/),
    });

    expect(screen.getByText('أريد شقة 3 غرف في التجمع الخامس')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'إيقاف' })).toBeInTheDocument();

    await act(async () => {
      capturedOnEvent?.({
        type: 'tool',
        data: { name: 'search_properties', status: 'started' },
      });
    });

    expect(screen.getByText('البحث في العقارات المتاحة')).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('');

    await act(async () => {
      capturedOnEvent?.({
        type: 'tool',
        data: {
          name: 'search_properties',
          status: 'completed',
          summary: 'وحدة واحدة مطابقة',
        },
      });
      capturedOnEvent?.({
        type: 'token',
        data: '### نتائج مرشحة\nرشحنا لك **شقة ميفيدا** كأفضل خيار.',
      });
      capturedOnEvent?.({
        type: 'properties',
        data: [attachedProp, attachedProp], // includes duplicate to verify deduping
      });
      capturedOnEvent?.({
        type: 'done',
        data: { session_id: 'sess_done' },
      });
      resolveStream();
    });

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'إرسال' })).toBeInTheDocument();
    });
    expect(screen.getByRole('status')).toHaveTextContent('اكتمل رد المستشار العقاري رقم 1.');

    expect(
      screen.getByRole('heading', { level: 3, name: 'نتائج مرشحة' })
    ).toBeInTheDocument();
    expect(screen.getByText('شقة ميفيدا').tagName).toBe('STRONG');
    expect(screen.getByText('العقارات المرتبطة بهذه الإجابة (1)')).toBeInTheDocument();
    expect(screen.getByText('شقة 3 غرف بالتجمع الخامس كمبوند ميفيدا')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'عرض التفاصيل' }));
    const dialog = screen.getByRole('dialog');
    expect(
      within(dialog).getByText('شقة 3 غرف بالتجمع الخامس كمبوند ميفيدا')
    ).toBeInTheDocument();
  });

  it('triggers sendMessage from quick-prompt pill and supports stopping active stream', async () => {
    const user = userEvent.setup();
    let capturedSignal: AbortSignal | undefined;

    vi.spyOn(api, 'streamChat').mockImplementation(
      (_req, _onEvent, signal) =>
        new Promise<void>((_resolve, reject) => {
          capturedSignal = signal;
          signal?.addEventListener('abort', () => {
            reject(new DOMException('The operation was aborted.', 'AbortError'));
          });
        })
    );

    renderChatPage();

    await user.click(screen.getByRole('button', { name: /حساب خطة أقساط/ }));

    expect(
      screen.getByText('احسب خطة أقساط لعقار بقيمة 6,000,000 ج.م بمقدم 10% على 8 سنوات')
    ).toBeInTheDocument();

    const stopBtn = screen.getByRole('button', { name: 'إيقاف' });
    await user.click(stopBtn);

    expect(capturedSignal?.aborted).toBe(true);
    await waitFor(() => {
      expect(screen.getByText('تم إيقاف الاستجابة بناءً على طلبك.')).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: 'إرسال' })).toBeInTheDocument();
  });

  it('displays stream errors, rejected API errors, and Enter / Shift+Enter keyboard handling', async () => {
    const user = userEvent.setup();

    vi.spyOn(api, 'streamChat')
      .mockImplementationOnce(async (_req, onEvent) => {
        onEvent({
          type: 'error',
          data: { detail: 'تعذر تحليل الاستفسار حالياً.' },
        });
      })
      .mockRejectedValueOnce(new ApiError(429, 'تم تجاوز الحد الأقصى للطلبات'));

    renderChatPage();

    const textarea = screen.getByLabelText('اكتب رسالتك للمستشار العقاري');
    // Shift + Enter adds newline without submitting
    await user.type(textarea, 'السطر الأول{Shift>}{Enter}{/Shift}السطر الثاني');
    expect(textarea).toHaveValue('السطر الأول\nالسطر الثاني');

    // Enter alone submits
    await user.keyboard('{Enter}');

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('تعذر تحليل الاستفسار حالياً.');
    });

    await user.type(textarea, 'رسالة ثانية');
    await user.click(screen.getByRole('button', { name: 'إرسال' }));

    await waitFor(() => {
      const alerts = screen.getAllByRole('alert');
      expect(alerts.some((el) => el.textContent?.includes('تم تجاوز الحد الأقصى للطلبات'))).toBe(
        true
      );
    });
  });

  it('loads, displays, deletes, and resets persisted sessions for authenticated users', async () => {
    const user = userEvent.setup();
    useAppStore.setState({
      token: 'valid-jwt-token',
      user: makeUser(),
      compareItems: [],
      favoriteIds: [],
    });

    const sessions: ChatSessionOut[] = [
      {
        id: 'sess_saved_1',
        user_id: 'user-1',
        title: 'بحث شقق المعادي',
        created_at: '2026-02-01T10:00:00Z',
        updated_at: '2026-02-01T12:00:00Z',
        message_count: 2,
      },
      {
        id: 'sess_saved_2',
        user_id: 'user-1',
        title: 'مقارنة فيلات زايد',
        created_at: '2026-02-02T10:00:00Z',
        updated_at: '2026-02-02T12:00:00Z',
        message_count: 4,
      },
    ];

    const sessionDetail: ChatSessionDetailOut = {
      ...sessions[0],
      messages: [
        {
          id: 'm1',
          session_id: 'sess_saved_1',
          role: 'user',
          content: 'أبحث عن شقة في المعادي',
          properties: [],
          tool_calls: [],
          created_at: '2026-02-01T10:00:00Z',
        },
        {
          id: 'm2',
          session_id: 'sess_saved_1',
          role: 'assistant',
          content: 'هذه أفضل الشقق المتاحة في **المعادي**.',
          properties: [makeProperty({ property_id: 'maadi-1', title: 'شقة دجلة المعادي' })],
          tool_calls: [{ name: 'search_properties' }],
          created_at: '2026-02-01T10:01:00Z',
        },
      ],
    };

    const listSpy = vi.spyOn(api, 'listSessions').mockResolvedValue(sessions);
    const getSpy = vi.spyOn(api, 'getSession').mockResolvedValue(sessionDetail);
    const deleteSpy = vi.spyOn(api, 'deleteSession').mockResolvedValue(undefined);

    renderChatPage();

    await waitFor(() => {
      expect(screen.getByText('بحث شقق المعادي')).toBeInTheDocument();
    });
    expect(listSpy).toHaveBeenCalledTimes(1);
    expect(screen.getByText('مقارنة فيلات زايد')).toBeInTheDocument();

    // Load first session
    await user.click(screen.getByRole('button', { name: /^بحث شقق المعادي/ }));

    await waitFor(() => {
      expect(getSpy).toHaveBeenCalledWith('sess_saved_1');
    });
    expect(screen.getByText('أبحث عن شقة في المعادي')).toBeInTheDocument();
    expect(screen.getByText('شقة دجلة المعادي')).toBeInTheDocument();

    // Delete active session -> resets active chat
    await user.click(screen.getByRole('button', { name: 'حذف محادثة بحث شقق المعادي' }));

    await waitFor(() => {
      expect(deleteSpy).toHaveBeenCalledWith('sess_saved_1');
    });
    await waitFor(() => {
      expect(screen.getByText('مرحباً بك في مستشار عقار ذكي')).toBeInTheDocument();
    });

    // Click New Chat button
    await user.click(screen.getAllByRole('button', { name: /محادثة جديدة/ })[0]);
    expect(screen.getByText('مرحباً بك في مستشار عقار ذكي')).toBeInTheDocument();
  });
});
