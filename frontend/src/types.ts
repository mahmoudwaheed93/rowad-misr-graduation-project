export type SourceType = 'csv' | 'website';
export type TransactionType = 'sale' | 'rent' | 'unknown';
export type PricePeriod = 'one_time' | 'monthly' | 'unknown';

export interface Property {
  property_id: string;
  title: string;
  transaction_type?: TransactionType;
  price_period?: PricePeriod;
  property_type?: string | null;
  location?: string | null;
  price?: number | null;
  area_sqm?: number | null;
  bedrooms?: number | null;
  bathrooms?: number | null;
  payment_method?: string | null;
  amenities: string[];
  description?: string | null;
  url?: string | null;
  source: string;
  source_type?: SourceType | null;
  source_file?: string | null;
  chunk_id?: string | null;
  chunk_text?: string | null;
  relevance_score?: number | null;
  scraped_at?: string | null;
  price_per_sqm?: number | null;
}

export interface SearchRequest {
  query: string;
  transaction_type?: 'sale' | 'rent' | null;
  min_price?: number | null;
  max_price?: number | null;
  min_bedrooms?: number | null;
  min_area?: number | null;
  location_keyword?: string | null;
  property_type?: string | null;
  sources?: string[] | null;
  include_live?: boolean;
  k?: number;
}

export interface SearchResponse {
  query: string;
  total: number;
  cached: boolean;
  properties: Property[];
}

export interface ChatRequest {
  message: string;
  session_id: string;
  session_token?: string;
}

export interface ChatToolEventData {
  name: string;
  status: 'started' | 'completed';
  summary?: string;
}

export interface ChatDoneEventData {
  session_id: string;
  message_id?: string;
}

export interface ChatErrorEventData {
  detail: string;
  code?: string;
}

export type ChatEvent =
  | { type: 'token'; data: string }
  | { type: 'tool'; data: ChatToolEventData }
  | { type: 'properties'; data: Property[] }
  | { type: 'done'; data: ChatDoneEventData }
  | { type: 'error'; data: ChatErrorEventData };

export interface ChatSyncResponse {
  session_id: string;
  answer: string;
  properties: Property[];
  tool_calls: Array<Record<string, unknown>>;
}

export type ChatRole = 'user' | 'assistant' | 'system' | 'tool';

export interface ChatMessageOut {
  id: string;
  session_id: string;
  role: ChatRole;
  content: string;
  properties: Property[];
  tool_calls: Array<Record<string, unknown>>;
  created_at: string;
}

export interface ChatSessionOut {
  id: string;
  user_id?: string | null;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface ChatSessionDetailOut extends ChatSessionOut {
  messages: ChatMessageOut[];
}

export interface InterestCreateRequest {
  property_id: string;
  transaction_type?: TransactionType;
  price_period?: PricePeriod;
  property_title?: string | null;
  location?: string | null;
  price_egp?: number | null;
  source?: string;
  source_type?: SourceType | null;
  listing_url?: string | null;
  source_file?: string | null;
  chunk_id?: string | null;
  session_id?: string | null;
  buyer_name: string;
  buyer_phone: string;
  buyer_email?: string | null;
  notes?: string | null;
  payment_plan?: string | null;
}

export type InterestStatus = 'pending' | 'contacted' | 'scheduled' | 'closed' | 'cancelled';

export interface InterestUpdateRequest {
  status?: InterestStatus | null;
  notes?: string | null;
}

export interface InterestOut {
  id: string;
  user_id?: string | null;
  session_id?: string | null;
  property_id: string;
  property_title: string;
  transaction_type?: TransactionType;
  price_period?: PricePeriod;
  location?: string | null;
  price_egp?: number | null;
  source: string;
  source_type?: SourceType | null;
  listing_url?: string | null;
  source_file?: string | null;
  chunk_id?: string | null;
  buyer_name: string;
  buyer_phone: string;
  buyer_email?: string | null;
  notes?: string | null;
  down_payment_egp?: number | null;
  estimated_monthly_egp?: number | null;
  payment_plan?: string | null;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface FavoriteCreateRequest {
  property_id: string;
  property_data?: Property | null;
}

export interface FavoriteOut {
  id: string;
  user_id: string;
  property_id: string;
  property_data: Property;
  created_at: string;
}

export interface UserRegisterRequest {
  email: string;
  password: string;
  full_name: string;
  phone?: string | null;
}

export interface UserLoginRequest {
  email: string;
  password: string;
}

export interface UserOut {
  id: string;
  email: string;
  full_name: string;
  phone?: string | null;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: UserOut;
}

export type ServiceDependencyStatus = 'connected' | 'unavailable';

export interface HealthResponse {
  status: 'ok' | 'degraded';
  service: string;
  version: string;
  env: string;
  database: ServiceDependencyStatus;
  qdrant: ServiceDependencyStatus;
  redis: ServiceDependencyStatus;
}

export interface ReadyResponse {
  status: 'ready' | 'empty_index' | 'degraded';
  points: number;
  database: ServiceDependencyStatus;
  redis: ServiceDependencyStatus;
  error?: string | null;
}

export interface LocationStatsSummary {
  location: string;
  count: number;
  avg_price?: number | null;
  median_price?: number | null;
  avg_price_per_sqm?: number | null;
  median_price_per_sqm?: number | null;
}

export interface MarketStatsOut {
  total_properties: number;
  transaction_type?: 'sale' | 'rent';
  price_period?: 'one_time' | 'monthly';
  latest_data_at?: string | null;
  sample_confidence?: 'insufficient' | 'low' | 'moderate' | 'high';
  avg_price?: number | null;
  median_price?: number | null;
  avg_price_per_sqm?: number | null;
  median_price_per_sqm?: number | null;
  sources: Record<string, number>;
  property_types: Record<string, number>;
  top_locations: LocationStatsSummary[];
}

export interface LocationPriceStatsOut {
  location: string;
  transaction_type?: 'sale' | 'rent';
  price_period?: 'one_time' | 'monthly';
  latest_data_at?: string | null;
  sample_confidence?: 'insufficient' | 'low' | 'moderate' | 'high';
  property_type?: string | null;
  count: number;
  min_price?: number | null;
  max_price?: number | null;
  avg_price?: number | null;
  median_price?: number | null;
  min_price_per_sqm?: number | null;
  max_price_per_sqm?: number | null;
  avg_price_per_sqm?: number | null;
  median_price_per_sqm?: number | null;
  p25_price_per_sqm?: number | null;
  p75_price_per_sqm?: number | null;
}

export interface EvaluatePropertyRequest {
  location: string;
  transaction_type?: 'sale' | 'rent';
  area_sqm: number;
  asking_price: number;
  property_type?: string | null;
  bedrooms?: number | null;
}

export type EvaluateVerdict = 'fair' | 'below_market' | 'above_market' | 'insufficient_data';

export interface EvaluatePropertyOut {
  location: string;
  transaction_type?: 'sale' | 'rent';
  price_period?: 'one_time' | 'monthly';
  latest_data_at?: string | null;
  sample_confidence?: 'insufficient' | 'low' | 'moderate' | 'high';
  area_sqm: number;
  asking_price: number;
  asking_price_per_sqm: number;
  comparable_count: number;
  market_median_price_per_sqm?: number | null;
  market_avg_price_per_sqm?: number | null;
  estimated_fair_price?: number | null;
  deviation_percent?: number | null;
  verdict: EvaluateVerdict;
  comparables: Property[];
}
