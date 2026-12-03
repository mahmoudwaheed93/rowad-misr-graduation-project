import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertCircle,
  Bot,
  Calculator,
  CheckCircle2,
  History,
  Loader2,
  MessageSquareText,
  Plus,
  Scale,
  Search,
  Send,
  Sparkles,
  Square,
  Trash2,
  User,
  Wrench,
} from 'lucide-react';
import { ApiError, api } from '../api/client';
import { CompareBar } from '../components/CompareBar';
import { MarkdownText } from '../components/MarkdownText';
import { PropertyCard } from '../components/PropertyCard';
import { PropertyModal } from '../components/PropertyModal';
import { formatDate } from '../lib/format';
import { useAppStore } from '../store/useAppStore';
import type { ChatEvent, ChatMessageOut, Property } from '../types';

interface ToolBadgeState {
  name: string;
  status: 'started' | 'completed';
  summary?: string;
}

interface UiChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  properties: Property[];
  tools: ToolBadgeState[];
  isStreaming?: boolean;
  error?: string | null;
  createdAt: string;
}

interface QuickPrompt {
  id: string;
  label: string;
  description: string;
  prompt: string;
  icon: typeof Search;
}

const TOOL_LABELS: Record<string, string> = {
  search_properties: 'البحث في العقارات المتاحة',
  search_egypt_properties: 'البحث في العقارات المتاحة',
  compare_properties: 'مقارنة الوحدات',
  get_price_stats: 'تحليل متوسط أسعار المنطقة',
  calculate_installment: 'حساب خطة الأقساط',
  calculate_mortgage_installment: 'حساب خطة الأقساط',
  register_interest: 'تسجيل طلب اهتمام',
  register_property_interest: 'تسجيل طلب اهتمام',
};

const QUICK_PROMPTS: QuickPrompt[] = [
  {
    id: 'search',
    label: 'بحث عن شقة بالتجمع',
    description: '3 غرف في التجمع الخامس بميزانية حتى 7 مليون',
    prompt: 'ابحث عن شقة 3 غرف في التجمع الخامس بميزانية حتى 7 مليون جنيه',
    icon: Search,
  },
  {
    id: 'compare',
    label: 'مقارنة وحدات',
    description: 'قارن أفضل 3 شقق في الشيخ زايد بالمساحة وسعر المتر',
    prompt: 'قارن لي بين أفضل 3 شقق متاحة في الشيخ زايد من حيث المساحة وسعر المتر',
    icon: Sparkles,
  },
  {
    id: 'evaluate',
    label: 'تقييم سعر السوق',
    description: 'متوسط سعر المتر في المعادي وتقييم عدالة السعر',
    prompt: 'ما متوسط سعر المتر للشقق في المعادي وهل 50,000 ج.م للمتر سعر عادل؟',
    icon: Scale,
  },
  {
    id: 'installment',
    label: 'حساب خطة أقساط',
    description: 'عقار 6 مليون بمقدم 10% وتقسيط على 8 سنوات',
    prompt: 'احسب خطة أقساط لعقار بقيمة 6,000,000 ج.م بمقدم 10% على 8 سنوات',
    icon: Calculator,
  },
];

function generateSecureHex(byteLength: number): string {
  if (typeof crypto === 'undefined' || typeof crypto.getRandomValues !== 'function') {
    throw new Error('Secure browser randomness is required for chat sessions.');
  }
  const bytes = crypto.getRandomValues(new Uint8Array(byteLength));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
}

function generateSessionId(): string {
  return `sess_${generateSecureHex(16)}`;
}

function generateSessionToken(): string {
  return generateSecureHex(32);
}

function createLocalMessageId(prefix: string): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `${prefix}_${crypto.randomUUID().slice(0, 8)}`;
  }
  return `${prefix}_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
}

function finalizeTools(tools: ToolBadgeState[]): ToolBadgeState[] {
  return tools.map((t) =>
    t.status === 'started' ? { ...t, status: 'completed' } : t
  );
}

function getToolLabel(toolName: string): string {
  return TOOL_LABELS[toolName] ?? toolName;
}

function dedupeProperties(existing: Property[], incoming: Property[]): Property[] {
  const seen = new Set(existing.map((p) => p.property_id));
  const merged = [...existing];
  for (const prop of incoming) {
    if (!seen.has(prop.property_id)) {
      seen.add(prop.property_id);
      merged.push(prop);
    }
  }
  return merged;
}

function mapPersistedMessages(records: ChatMessageOut[]): UiChatMessage[] {
  return records
    .filter((m): m is ChatMessageOut & { role: 'user' | 'assistant' } =>
      m.role === 'user' || m.role === 'assistant'
    )
    .map((m) => {
      const tools: ToolBadgeState[] = (m.tool_calls ?? []).reduce<ToolBadgeState[]>((acc, tc) => {
        const rawName = typeof tc.name === 'string' ? tc.name.trim() : '';
        if (rawName) {
          acc.push({ name: rawName, status: 'completed' });
        }
        return acc;
      }, []);

      return {
        id: m.id,
        role: m.role,
        content: m.content,
        properties: Array.isArray(m.properties) ? m.properties : [],
        tools,
        isStreaming: false,
        createdAt: m.created_at,
      };
    });
}

export function ChatPage() {
  const queryClient = useQueryClient();
  const [searchParams] = useSearchParams();
  const token = useAppStore((s) => s.token);
  const user = useAppStore((s) => s.user);
  const compareCount = useAppStore((s) => s.compareItems.length);
  const isAuthenticated = Boolean(token && user);

  const [sessionId, setSessionId] = useState<string>(() => generateSessionId());
  const [sessionToken, setSessionToken] = useState<string>(() => generateSessionToken());
  const [messages, setMessages] = useState<UiChatMessage[]>([]);
  const [completedResponseCount, setCompletedResponseCount] = useState(0);
  const [input, setInput] = useState<string>(() => {
    const initial = searchParams.get('prompt') ?? searchParams.get('q') ?? '';
    return initial.trim();
  });
  const [isStreaming, setIsStreaming] = useState(false);
  const [loadingSessionId, setLoadingSessionId] = useState<string | null>(null);
  const [globalError, setGlobalError] = useState<string | null>(null);
  const [selectedProperty, setSelectedProperty] = useState<Property | null>(null);
  const [mobileSessionsOpen, setMobileSessionsOpen] = useState(false);

  const abortControllerRef = useRef<AbortController | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  const sessionsQuery = useQuery({
    queryKey: ['chat-sessions'],
    queryFn: () => api.listSessions(),
    enabled: isAuthenticated,
    staleTime: 30_000,
    retry: 1,
  });

  const deleteSessionMutation = useMutation({
    mutationFn: (id: string) => api.deleteSession(id),
    onSuccess: (_data, deletedId) => {
      void queryClient.invalidateQueries({ queryKey: ['chat-sessions'] });
      if (deletedId === sessionId) {
        abortControllerRef.current?.abort();
        abortControllerRef.current = null;
        setIsStreaming(false);
        setSessionId(generateSessionId());
        setSessionToken(generateSessionToken());
        setMessages([]);
        setGlobalError(null);
      }
    },
    onError: (err) => {
      setGlobalError(
        err instanceof ApiError ? err.detail : 'تعذر حذف المحادثة حالياً.'
      );
    },
  });

  useEffect(() => {
    const el = messagesEndRef.current;
    if (el && typeof el.scrollIntoView === 'function') {
      el.scrollIntoView({ behavior: 'smooth', block: 'end' });
    }
  }, [messages.length, isStreaming]);

  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort();
    };
  }, []);

  const handleNewChat = () => {
    abortControllerRef.current?.abort();
    abortControllerRef.current = null;
    setIsStreaming(false);
    setSessionId(generateSessionId());
    setSessionToken(generateSessionToken());
    setMessages([]);
    setGlobalError(null);
    setMobileSessionsOpen(false);
    textareaRef.current?.focus();
  };

  const handleLoadSession = async (targetId: string) => {
    if (loadingSessionId === targetId) return;
    abortControllerRef.current?.abort();
    abortControllerRef.current = null;
    setIsStreaming(false);
    setGlobalError(null);
    setLoadingSessionId(targetId);

    try {
      const detail = await api.getSession(targetId);
      setSessionId(detail.id);
      setSessionToken('');
      setMessages(mapPersistedMessages(detail.messages));
      setMobileSessionsOpen(false);
    } catch (err) {
      setGlobalError(
        err instanceof ApiError
          ? err.detail
          : 'تعذر تحميل سجل المحادثة المحددة.'
      );
    } finally {
      setLoadingSessionId(null);
    }
  };

  const handleStopStreaming = () => {
    abortControllerRef.current?.abort();
    abortControllerRef.current = null;
    setIsStreaming(false);
    setMessages((prev) =>
      prev.map((msg) =>
        msg.isStreaming
          ? {
              ...msg,
              isStreaming: false,
              tools: finalizeTools(msg.tools),
              content: msg.content || 'تم إيقاف الاستجابة بناءً على طلبك.',
            }
          : msg
      )
    );
  };

  const sendMessage = async (rawText: string) => {
    const trimmed = rawText.trim();
    if (!trimmed || isStreaming) {
      return;
    }

    if (trimmed.length > 1500) {
      setGlobalError('الحد الأقصى للرسالة هو 1500 حرف.');
      return;
    }

    setGlobalError(null);
    setInput('');

    const nowIso = new Date().toISOString();
    const userMsgId = createLocalMessageId('usr');
    const assistantMsgId = createLocalMessageId('ast');

    const userMsg: UiChatMessage = {
      id: userMsgId,
      role: 'user',
      content: trimmed,
      properties: [],
      tools: [],
      createdAt: nowIso,
    };

    const assistantMsg: UiChatMessage = {
      id: assistantMsgId,
      role: 'assistant',
      content: '',
      properties: [],
      tools: [],
      isStreaming: true,
      error: null,
      createdAt: nowIso,
    };

    setMessages((prev) => [...prev, userMsg, assistantMsg]);
    setIsStreaming(true);

    const controller = new AbortController();
    abortControllerRef.current = controller;
    let receivedDoneEvent = false;
    let receivedErrorEvent = false;

    const updateAssistant = (updater: (msg: UiChatMessage) => UiChatMessage) => {
      setMessages((prev) =>
        prev.map((msg) => (msg.id === assistantMsgId ? updater(msg) : msg))
      );
    };

    const handleStreamEvent = (event: ChatEvent) => {
      switch (event.type) {
        case 'tool': {
          const toolData = event.data;
          updateAssistant((msg) => {
            const nextTools = [...msg.tools];
            if (toolData.status === 'completed') {
              const startedIndex = [...nextTools]
                .reverse()
                .findIndex(
                  (t) => t.name === toolData.name && t.status === 'started'
                );
              if (startedIndex !== -1) {
                const actualIndex = nextTools.length - 1 - startedIndex;
                nextTools[actualIndex] = {
                  name: toolData.name,
                  status: 'completed',
                  summary: toolData.summary,
                };
              } else {
                nextTools.push({
                  name: toolData.name,
                  status: 'completed',
                  summary: toolData.summary,
                });
              }
            } else {
              nextTools.push({
                name: toolData.name,
                status: 'started',
                summary: toolData.summary,
              });
            }
            return { ...msg, tools: nextTools };
          });
          break;
        }
        case 'token': {
          const chunk = typeof event.data === 'string' ? event.data : '';
          if (chunk) {
            updateAssistant((msg) => ({
              ...msg,
              content: msg.content + chunk,
            }));
          }
          break;
        }
        case 'properties': {
          const incomingProps = Array.isArray(event.data) ? event.data : [];
          if (incomingProps.length > 0) {
            updateAssistant((msg) => ({
              ...msg,
              properties: dedupeProperties(msg.properties, incomingProps),
            }));
          }
          break;
        }
        case 'done': {
          receivedDoneEvent = true;
          setCompletedResponseCount((count) => count + 1);
          updateAssistant((msg) => ({
            ...msg,
            isStreaming: false,
            tools: finalizeTools(msg.tools),
          }));
          break;
        }
        case 'error': {
          receivedErrorEvent = true;
          const detail =
            event.data?.detail || 'حدث خطأ أثناء معالجة الطلب من المساعد الذكي.';
          updateAssistant((msg) => ({
            ...msg,
            isStreaming: false,
            error: detail,
            tools: finalizeTools(msg.tools),
          }));
          break;
        }
      }
    };

    try {
      await api.streamChat(
        {
          message: trimmed,
          session_id: sessionId,
          session_token: sessionToken || undefined,
        },
        handleStreamEvent,
        controller.signal
      );

      updateAssistant((msg) => ({
        ...msg,
        isStreaming: false,
        tools: finalizeTools(msg.tools),
      }));
      if (!receivedDoneEvent && !receivedErrorEvent) {
        setCompletedResponseCount((count) => count + 1);
      }

      if (isAuthenticated) {
        void queryClient.invalidateQueries({ queryKey: ['chat-sessions'] });
      }
    } catch (err) {
      if ((err instanceof DOMException || err instanceof Error) && err.name === 'AbortError') {
        updateAssistant((msg) => ({
          ...msg,
          isStreaming: false,
          tools: finalizeTools(msg.tools),
        }));
        return;
      }

      const detail =
        err instanceof ApiError
          ? err.detail
          : 'تعذر الاتصال بالمساعد العقاري. يرجى المحاولة مرة أخرى.';
      updateAssistant((msg) => ({
        ...msg,
        isStreaming: false,
        error: detail,
        tools: finalizeTools(msg.tools),
      }));
    } finally {
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null;
        setIsStreaming(false);
      }
    }
  };

  const handleSubmit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    void sendMessage(input);
  };

  const handleTextareaKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      void sendMessage(input);
    }
  };

  const sessions = sessionsQuery.data ?? [];

  return (
    <div className={`space-y-4 ${compareCount > 0 ? 'pb-24' : ''}`}>
      {/* Header Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <div className="inline-flex items-center gap-2 text-xs font-semibold text-[#143F3B] bg-[#E9F0EE] border border-[#143F3B]/15 px-3 py-1 rounded-full mb-2">
            <Sparkles className="w-3.5 h-3.5" strokeWidth={1.85} />
            <span>المستشار العقاري الذكي (بث مباشر)</span>
          </div>
          <h1 className="font-display text-2xl sm:text-3xl font-bold text-[#1C1917]">
            المساعد العقاري الحواري
          </h1>
          <p className="text-sm text-[#57534E] mt-1">
            ابحث عن العقارات، قارن الوحدات، قيّم أسعار المناطق، واحسب خطط الأقساط استناداً إلى بيانات السوق المفهرسة.
          </p>
        </div>

        <div className="flex items-center gap-2 self-start sm:self-auto">
          <button
            type="button"
            onClick={() => setMobileSessionsOpen((prev) => !prev)}
            className="lg:hidden aqar-btn-secondary px-3.5 py-2 text-xs"
          >
            <History className="w-4 h-4 text-[#143F3B]" strokeWidth={1.85} />
            <span>المحادثات السابقة</span>
          </button>

          <button
            type="button"
            onClick={handleNewChat}
            className="aqar-btn-primary px-4 py-2 text-xs sm:text-sm"
          >
            <Plus className="w-4 h-4" strokeWidth={2} />
            <span>محادثة جديدة</span>
          </button>
        </div>
      </div>

      {globalError && (
        <div
          role="alert"
          className="flex items-center justify-between gap-3 px-4 py-3 rounded-xl bg-[#FBEEEC] border border-[#9E3B33]/25 text-[#9E3B33] text-sm"
        >
          <span className="inline-flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" strokeWidth={1.85} />
            <span>{globalError}</span>
          </span>
          <button
            type="button"
            onClick={() => setGlobalError(null)}
            className="text-xs font-semibold underline hover:opacity-80"
          >
            إغلاق
          </button>
        </div>
      )}

      {/* Main Split Workspace: Right-side History Panel (first in RTL) + Left Chat Canvas */}
      <div className="grid grid-cols-1 lg:grid-cols-[300px_minmax(0,1fr)] gap-5 items-start">
        {/* Right-side Session Manager Panel */}
        <aside
          aria-label="المحادثات السابقة"
          className={`${
            mobileSessionsOpen ? 'block' : 'hidden'
          } lg:block aqar-card p-4 lg:sticky lg:top-24`}
        >
          <div className="flex items-center justify-between gap-2 pb-3 border-b border-[#E5DFD3]">
            <div className="flex items-center gap-2">
              <History className="w-4 h-4 text-[#143F3B]" strokeWidth={1.85} />
              <h2 className="font-display text-sm font-bold text-[#1C1917]">
                المحادثات السابقة
              </h2>
            </div>
            <button
              type="button"
              onClick={handleNewChat}
              title="محادثة جديدة"
              className="text-xs font-semibold text-[#143F3B] hover:text-[#B46440] transition-colors inline-flex items-center gap-1"
            >
              <Plus className="w-3.5 h-3.5" strokeWidth={2} />
              <span>جديدة</span>
            </button>
          </div>

          <div className="mt-3 mb-3 px-3 py-2 rounded-xl bg-[#F7F5F0] border border-[#E5DFD3] flex items-center justify-between gap-2 text-[11px] text-[#57534E]">
            <span>الجلسة الحالية:</span>
            <code dir="ltr" className="font-mono text-[#143F3B] font-medium truncate">
              {sessionId}
            </code>
          </div>

          {!isAuthenticated ? (
            <div className="p-4 rounded-xl bg-[#EFECE4]/70 border border-[#E5DFD3] text-center space-y-2.5">
              <MessageSquareText
                className="w-7 h-7 text-[#143F3B] mx-auto"
                strokeWidth={1.6}
              />
              <p className="text-xs text-[#57534E] leading-relaxed">
                سجّل الدخول لحفظ محادثاتك العقارية والرجوع إليها في أي وقت.
              </p>
              <Link
                to="/auth"
                className="aqar-btn-primary w-full py-2 px-3 text-xs"
              >
                تسجيل الدخول
              </Link>
            </div>
          ) : sessionsQuery.isLoading ? (
            <div className="py-8 flex flex-col items-center justify-center gap-2 text-xs text-[#78716C]">
              <Loader2 className="w-5 h-5 animate-spin text-[#143F3B]" />
              <span>جارٍ تحميل المحادثات...</span>
            </div>
          ) : sessionsQuery.isError ? (
            <div className="p-3 rounded-xl bg-[#FBEEEC] border border-[#9E3B33]/20 text-xs text-[#9E3B33] space-y-2">
              <p>تعذر جلب سجل المحادثات.</p>
              <button
                type="button"
                onClick={() => void sessionsQuery.refetch()}
                className="font-semibold underline"
              >
                إعادة المحاولة
              </button>
            </div>
          ) : sessions.length === 0 ? (
            <div className="py-8 px-3 text-center text-xs text-[#78716C] space-y-1.5">
              <p className="font-medium text-[#57534E]">لا توجد محادثات محفوظة بعد</p>
              <p>ابدأ محادثتك الأولى وسيتم حفظها تلقائياً هنا.</p>
            </div>
          ) : (
            <ul className="space-y-2 max-h-[520px] overflow-y-auto pe-1">
              {sessions.map((sess) => {
                const isActive = sess.id === sessionId;
                const isLoadingThis = loadingSessionId === sess.id;
                const isDeletingThis =
                  deleteSessionMutation.isPending &&
                  deleteSessionMutation.variables === sess.id;

                return (
                  <li
                    key={sess.id}
                    className={`group rounded-xl border transition-colors ${
                      isActive
                        ? 'bg-[#E9F0EE]/80 border-[#143F3B]/30'
                        : 'bg-[#FFFFFF] border-[#E5DFD3] hover:bg-[#EFECE4]/60'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2 p-2.5">
                      <button
                        type="button"
                        onClick={() => void handleLoadSession(sess.id)}
                        disabled={isLoadingThis}
                        className="flex-1 text-start min-w-0"
                      >
                        <div className="flex items-center gap-1.5">
                          {isLoadingThis && (
                            <Loader2 className="w-3.5 h-3.5 animate-spin text-[#143F3B] shrink-0" />
                          )}
                          <span className="text-xs font-semibold text-[#1C1917] line-clamp-1">
                            {sess.title || 'محادثة عقارية'}
                          </span>
                        </div>
                        <div className="mt-1 flex items-center gap-2 text-[11px] text-[#78716C] tabular-nums">
                          <span>{sess.message_count} رسائل</span>
                          <span>•</span>
                          <span>{formatDate(sess.updated_at)}</span>
                        </div>
                      </button>

                      <button
                        type="button"
                        onClick={() => deleteSessionMutation.mutate(sess.id)}
                        disabled={isDeletingThis}
                        title="حذف المحادثة"
                        aria-label={`حذف محادثة ${sess.title}`}
                        className="p-1.5 rounded-lg text-[#78716C] hover:text-[#9E3B33] hover:bg-[#FBEEEC] transition-colors shrink-0"
                      >
                        {isDeletingThis ? (
                          <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        ) : (
                          <Trash2 className="w-3.5 h-3.5" strokeWidth={1.85} />
                        )}
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </aside>

        {/* Main Chat Thread Workspace */}
        <section
          aria-label="مساحة المحادثة"
          className="aqar-card flex flex-col min-h-[620px] lg:h-[calc(100vh-220px)] overflow-hidden"
        >
          <div className="sr-only" role="status" aria-live="polite" aria-atomic="true">
            {completedResponseCount > 0
              ? `اكتمل رد المستشار العقاري رقم ${completedResponseCount}.`
              : ''}
          </div>
          {/* Thread Body */}
          <div className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-5 bg-[#FAF8F4]/60">
            {messages.length === 0 ? (
              <div className="h-full flex flex-col justify-center items-center text-center max-w-2xl mx-auto py-6 space-y-6">
                <div className="w-14 h-14 rounded-2xl bg-[#143F3B] text-[#F7F5F0] flex items-center justify-center shadow-sm">
                  <Bot className="w-7 h-7" strokeWidth={1.75} />
                </div>

                <div className="space-y-2">
                  <h2 className="font-display text-xl font-bold text-[#1C1917]">
                    مرحباً بك في مستشار عقار ذكي
                  </h2>
                  <p className="text-sm text-[#57534E] leading-relaxed">
                    اسألني بالعربية أو الإنجليزية عن العقارات المتاحة في مصر، مقارنة الوحدات، تحليل متوسط أسعار المناطق، حساب خطط الأقساط، أو تسجيل طلب اهتمام مبدئي.
                  </p>
                </div>

                {/* 4 Helpful Quick-Prompt Pills */}
                <div className="w-full grid grid-cols-1 sm:grid-cols-2 gap-3 text-start">
                  {QUICK_PROMPTS.map((item) => {
                    const Icon = item.icon;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => void sendMessage(item.prompt)}
                        className="aqar-card-interactive p-3.5 text-start flex items-start gap-3 group"
                      >
                        <span className="w-9 h-9 rounded-xl bg-[#E9F0EE] text-[#143F3B] flex items-center justify-center shrink-0 group-hover:bg-[#143F3B] group-hover:text-white transition-colors">
                          <Icon className="w-4 h-4" strokeWidth={1.85} />
                        </span>
                        <span className="min-w-0 space-y-0.5">
                          <span className="block font-display text-xs font-bold text-[#1C1917]">
                            {item.label}
                          </span>
                          <span className="block text-[11px] text-[#57534E] leading-relaxed">
                            {item.description}
                          </span>
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            ) : (
              messages.map((msg) => {
                const isUser = msg.role === 'user';

                if (isUser) {
                  return (
                    <div key={msg.id} className="flex justify-start">
                      <div className="max-w-[85%] sm:max-w-[75%] flex items-start gap-2.5">
                        <div className="w-8 h-8 rounded-xl bg-[#B46440]/15 text-[#B46440] border border-[#B46440]/25 flex items-center justify-center shrink-0 mt-0.5">
                          <User className="w-4 h-4" strokeWidth={1.85} />
                        </div>
                        <div className="rounded-2xl rounded-tr-sm bg-[#143F3B] text-[#FFFFFF] px-4 py-3 text-sm leading-relaxed shadow-xs">
                          <p dir="auto" className="whitespace-pre-wrap break-words">
                            {msg.content}
                          </p>
                        </div>
                      </div>
                    </div>
                  );
                }

                return (
                  <div key={msg.id} className="space-y-3">
                    <div className="flex items-start gap-2.5">
                      <div className="w-8 h-8 rounded-xl bg-[#E9F0EE] text-[#143F3B] border border-[#143F3B]/15 flex items-center justify-center shrink-0 mt-0.5">
                        <Bot className="w-4 h-4" strokeWidth={1.85} />
                      </div>

                      <div className="flex-1 min-w-0 space-y-2.5">
                        {/* Tool Invocation Badges */}
                        {msg.tools.length > 0 && (
                          <div className="flex flex-wrap gap-1.5">
                            {msg.tools.map((tool, tIdx) => {
                              const active = tool.status === 'started';
                              return (
                                <span
                                  key={`${msg.id}-tool-${tIdx}-${tool.name}`}
                                  title={tool.summary}
                                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-[11px] font-medium ${
                                    active
                                      ? 'bg-[#FDF6E7] text-[#9A6700] border-[#9A6700]/25'
                                      : 'bg-[#EDF5F0] text-[#2D6A4F] border-[#2D6A4F]/20'
                                  }`}
                                >
                                  {active ? (
                                    <Loader2 className="w-3 h-3 animate-spin shrink-0" />
                                  ) : (
                                    <CheckCircle2 className="w-3 h-3 shrink-0" />
                                  )}
                                  <Wrench className="w-3 h-3 opacity-70 shrink-0" />
                                  <span>{getToolLabel(tool.name)}</span>
                                  {tool.summary && (
                                    <span className="text-[10px] opacity-80 hidden sm:inline">
                                      — {tool.summary}
                                    </span>
                                  )}
                                </span>
                              );
                            })}
                          </div>
                        )}

                        {/* Assistant Markdown Bubble */}
                        <div className="rounded-2xl rounded-tr-sm bg-[#FFFFFF] border border-[#E5DFD3] px-4 py-3.5 shadow-xs">
                          {msg.content.trim() ? (
                            <MarkdownText text={msg.content} />
                          ) : msg.isStreaming ? (
                            <div className="inline-flex items-center gap-2 text-xs text-[#57534E]">
                              <Loader2 className="w-4 h-4 animate-spin text-[#143F3B]" />
                              <span>جارٍ البحث وتحليل البيانات العقارية...</span>
                            </div>
                          ) : null}

                          {msg.isStreaming && msg.content.trim() && (
                            <span
                              aria-hidden="true"
                              className="inline-block w-1.5 h-4 ms-1 align-middle bg-[#B46440] animate-pulse rounded-xs"
                            />
                          )}

                          {msg.error && (
                            <div
                              role="alert"
                              className="mt-3 flex items-start gap-2 p-2.5 rounded-xl bg-[#FBEEEC] border border-[#9E3B33]/25 text-xs text-[#9E3B33]"
                            >
                              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                              <span>{msg.error}</span>
                            </div>
                          )}
                        </div>

                        {/* Attached Real Property Cards */}
                        {msg.properties.length > 0 && (
                          <div className="pt-1 space-y-2.5">
                            <div className="flex items-center justify-between text-xs text-[#57534E]">
                              <span className="font-display font-semibold text-[#143F3B]">
                                العقارات المرتبطة بهذه الإجابة ({msg.properties.length})
                              </span>
                              <span className="text-[11px] text-[#78716C]">
                                اضغط على أي بطاقة لعرض التفاصيل أو تسجيل الاهتمام
                              </span>
                            </div>
                            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                              {msg.properties.map((prop) => (
                                <PropertyCard
                                  key={`${msg.id}-${prop.property_id}`}
                                  property={prop}
                                  onOpen={setSelectedProperty}
                                />
                              ))}
                            </div>
                          </div>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })
            )}
            <div ref={messagesEndRef} />
          </div>

          {/* Composer Footer */}
          <form
            onSubmit={handleSubmit}
            className="border-t border-[#E5DFD3] bg-[#FFFFFF] p-3 sm:p-4"
          >
            <div className="flex items-end gap-2.5">
              <textarea
                ref={textareaRef}
                dir="auto"
                aria-label="اكتب رسالتك للمستشار العقاري"
                rows={2}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={handleTextareaKeyDown}
                maxLength={1500}
                disabled={isStreaming}
                placeholder="اكتب سؤالك العقاري هنا (مثال: فيلا في الشيخ زايد أو قارن شقق التجمع أو احسب القسط)..."
                className="aqar-input resize-none min-h-[52px] max-h-[140px]"
              />

              {isStreaming ? (
                <button
                  type="button"
                  onClick={handleStopStreaming}
                  className="aqar-btn-accent px-4 py-3 text-xs sm:text-sm shrink-0"
                >
                  <Square className="w-4 h-4 fill-current" />
                  <span>إيقاف</span>
                </button>
              ) : (
                <button
                  type="submit"
                  disabled={!input.trim()}
                  className="aqar-btn-primary px-4 py-3 text-xs sm:text-sm shrink-0"
                >
                  <Send className="w-4 h-4" strokeWidth={1.85} />
                  <span>إرسال</span>
                </button>
              )}
            </div>

            <div className="mt-2 flex items-center justify-between text-[11px] text-[#78716C]">
              <span>
                Enter للإرسال • Shift + Enter لسطر جديد
              </span>
              <span className="tabular-nums">{input.length} / 1500</span>
            </div>
          </form>
        </section>
      </div>

      {/* Quick Property Inspection Modal */}
      <PropertyModal
        property={selectedProperty}
        onClose={() => setSelectedProperty(null)}
        sessionId={sessionId}
      />

      <CompareBar />
    </div>
  );
}

export default ChatPage;
