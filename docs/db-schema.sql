-- Aqar-AI Canonical PostgreSQL Schema
-- Mirrors SQLAlchemy models in backend/app/db/models.py
-- and Alembic migration backend/alembic/versions/0001_init_tables.py

CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY,
    email VARCHAR(255) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    full_name VARCHAR(120) NOT NULL,
    phone VARCHAR(40),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_users_email UNIQUE (email)
);

CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users (email);

CREATE TABLE IF NOT EXISTS chat_sessions (
    id VARCHAR(64) PRIMARY KEY,
    checkpoint_id VARCHAR(64) NOT NULL UNIQUE,
    session_secret_hash VARCHAR(64),
    user_id UUID REFERENCES users (id) ON DELETE SET NULL,
    title VARCHAR(200) NOT NULL DEFAULT 'New Conversation',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_chat_sessions_user_id ON chat_sessions (user_id);
CREATE INDEX IF NOT EXISTS ix_chat_sessions_user_updated ON chat_sessions (user_id, updated_at);

CREATE TABLE IF NOT EXISTS chat_messages (
    id UUID PRIMARY KEY,
    session_id VARCHAR(64) NOT NULL REFERENCES chat_sessions (id) ON DELETE CASCADE,
    role VARCHAR(20) NOT NULL,
    content TEXT NOT NULL,
    properties_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    tool_calls_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_chat_messages_session_id ON chat_messages (session_id);
CREATE INDEX IF NOT EXISTS ix_chat_messages_created_at ON chat_messages (created_at);
CREATE INDEX IF NOT EXISTS ix_chat_messages_session_created ON chat_messages (session_id, created_at);

CREATE TABLE IF NOT EXISTS favorites (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    property_id VARCHAR(128) NOT NULL,
    property_data JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_favorites_user_property UNIQUE (user_id, property_id)
);

CREATE INDEX IF NOT EXISTS ix_favorites_user_id ON favorites (user_id);
CREATE INDEX IF NOT EXISTS ix_favorites_property_id ON favorites (property_id);

CREATE TABLE IF NOT EXISTS interests (
    id UUID PRIMARY KEY,
    user_id UUID REFERENCES users (id) ON DELETE SET NULL,
    session_id VARCHAR(64),
    property_id VARCHAR(128) NOT NULL,
    property_title VARCHAR(300) NOT NULL,
    transaction_type VARCHAR(16) NOT NULL DEFAULT 'unknown',
    price_period VARCHAR(16) NOT NULL DEFAULT 'unknown',
    location VARCHAR(255),
    price_egp DOUBLE PRECISION,
    source VARCHAR(64) NOT NULL DEFAULT 'Unknown',
    source_type VARCHAR(16),
    listing_url TEXT,
    source_file VARCHAR(512),
    chunk_id VARCHAR(128),
    buyer_name VARCHAR(120) NOT NULL,
    buyer_phone VARCHAR(40) NOT NULL,
    buyer_email VARCHAR(255),
    notes TEXT,
    down_payment_egp DOUBLE PRECISION,
    estimated_monthly_egp DOUBLE PRECISION,
    payment_plan VARCHAR(120),
    status VARCHAR(32) NOT NULL DEFAULT 'pending',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_interests_user_id ON interests (user_id);
CREATE INDEX IF NOT EXISTS ix_interests_session_id ON interests (session_id);
CREATE INDEX IF NOT EXISTS ix_interests_property_id ON interests (property_id);
CREATE INDEX IF NOT EXISTS ix_interests_status ON interests (status);
CREATE INDEX IF NOT EXISTS ix_interests_user_created ON interests (user_id, created_at);
