-- Initial Database Schema for Phase 1
-- This file documents the database schema that will be created via Alembic migrations

-- Users table
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(255),
    name VARCHAR(255) NOT NULL,
    avatar_url VARCHAR(512),

    -- Email Verification (Gap #6)
    email_verified BOOLEAN DEFAULT FALSE NOT NULL,
    email_verified_at TIMESTAMP WITH TIME ZONE,
    verification_token VARCHAR(255),

    -- OAuth
    oauth_provider VARCHAR(50),
    oauth_provider_id VARCHAR(255),

    -- Account Status
    is_active BOOLEAN DEFAULT TRUE NOT NULL,
    is_superuser BOOLEAN DEFAULT FALSE NOT NULL,

    -- Progressive Account Lockout (Gap #7)
    failed_login_attempts INTEGER DEFAULT 0 NOT NULL,
    locked_until TIMESTAMP WITH TIME ZONE,
    last_failed_login TIMESTAMP WITH TIME ZONE,

    -- Password Reset
    reset_token VARCHAR(255),
    reset_token_expires TIMESTAMP WITH TIME ZONE,

    -- Activity Tracking
    last_login_at TIMESTAMP WITH TIME ZONE,

    -- Timestamps
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL
);

CREATE INDEX idx_users_email ON users(email);

-- Workspaces table
CREATE TABLE workspaces (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    slug VARCHAR(255) UNIQUE NOT NULL,

    -- Billing
    plan VARCHAR(50) DEFAULT 'free' NOT NULL,
    stripe_customer_id VARCHAR(255),
    stripe_subscription_id VARCHAR(255),

    -- Settings
    timezone VARCHAR(50) DEFAULT 'UTC' NOT NULL,
    monthly_budget INTEGER,

    -- Privacy Settings
    log_prompts BOOLEAN DEFAULT TRUE NOT NULL,
    log_completions BOOLEAN DEFAULT TRUE NOT NULL,

    -- Workspace Deletion (Gap #2)
    deletion_scheduled_at TIMESTAMP WITH TIME ZONE,
    deletion_requested_by INTEGER,
    deletion_reason TEXT,

    -- Shareable Invite Link (Gap #9)
    invite_link_token VARCHAR(255) UNIQUE,
    invite_link_expires_at TIMESTAMP WITH TIME ZONE,

    -- Status
    is_active BOOLEAN DEFAULT TRUE NOT NULL,

    -- Timestamps
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL
);

CREATE INDEX idx_workspaces_slug ON workspaces(slug);
CREATE INDEX idx_workspaces_invite_token ON workspaces(invite_link_token);

-- Workspace Members table
CREATE TABLE workspace_members (
    id SERIAL PRIMARY KEY,
    workspace_id INTEGER REFERENCES workspaces(id) ON DELETE CASCADE NOT NULL,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE NOT NULL,
    role VARCHAR(50) DEFAULT 'member' NOT NULL,

    -- Timestamps
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,

    UNIQUE(workspace_id, user_id)
);

CREATE INDEX idx_workspace_members_workspace_id ON workspace_members(workspace_id);
CREATE INDEX idx_workspace_members_user_id ON workspace_members(user_id);

-- Invites table
CREATE TABLE invites (
    id SERIAL PRIMARY KEY,
    workspace_id INTEGER REFERENCES workspaces(id) ON DELETE CASCADE NOT NULL,
    invited_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,

    -- Invite Details
    email VARCHAR(255) NOT NULL,
    role VARCHAR(50) DEFAULT 'member' NOT NULL,
    token VARCHAR(255) UNIQUE NOT NULL,

    -- Status
    status VARCHAR(50) DEFAULT 'pending' NOT NULL,

    -- Timestamps
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    accepted_at TIMESTAMP WITH TIME ZONE,
    accepted_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL
);

CREATE INDEX idx_invites_workspace_id ON invites(workspace_id);
CREATE INDEX idx_invites_email ON invites(email);
CREATE INDEX idx_invites_token ON invites(token);

-- Refresh Tokens table (Gap #8)
CREATE TABLE refresh_tokens (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE NOT NULL,

    -- Token Details
    token VARCHAR(512) UNIQUE NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,

    -- Remember Me (Gap #8)
    remember_me BOOLEAN DEFAULT FALSE NOT NULL,

    -- Security
    is_revoked BOOLEAN DEFAULT FALSE NOT NULL,
    device_info VARCHAR(512),
    ip_address VARCHAR(45),

    -- Activity
    last_used_at TIMESTAMP WITH TIME ZONE,

    -- Timestamps
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL
);

CREATE INDEX idx_refresh_tokens_user_id ON refresh_tokens(user_id);
CREATE INDEX idx_refresh_tokens_token ON refresh_tokens(token);

-- Preto API Keys table (Gap #11)
CREATE TABLE preto_api_keys (
    id SERIAL PRIMARY KEY,
    workspace_id INTEGER REFERENCES workspaces(id) ON DELETE CASCADE NOT NULL,
    created_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,

    -- Key Details
    name VARCHAR(255) NOT NULL,
    key_prefix VARCHAR(20) NOT NULL,
    key_hash VARCHAR(255) UNIQUE NOT NULL,
    hint VARCHAR(10) NOT NULL,

    -- Metadata
    description TEXT,

    -- Status
    is_active BOOLEAN DEFAULT TRUE NOT NULL,
    revoked_at TIMESTAMP WITH TIME ZONE,
    revoked_by_user_id INTEGER,

    -- Activity
    last_used_at TIMESTAMP WITH TIME ZONE,

    -- Timestamps
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL
);

CREATE INDEX idx_preto_api_keys_workspace_id ON preto_api_keys(workspace_id);
CREATE INDEX idx_preto_api_keys_key_prefix ON preto_api_keys(key_prefix);
CREATE INDEX idx_preto_api_keys_key_hash ON preto_api_keys(key_hash);
