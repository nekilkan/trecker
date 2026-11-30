-- Схема PostgreSQL для парного трекера «Плюсы · Минусы · Ссоры»
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

CREATE TABLE IF NOT EXISTS pairs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    invite_code VARCHAR(32) NOT NULL UNIQUE,
    app_title TEXT NOT NULL DEFAULT '💘 Плюсы · Минусы · Ссоры',
    app_subtitle TEXT NOT NULL DEFAULT 'парный трекер поступков · общая база',
    status_text TEXT NOT NULL DEFAULT 'в отношениях',
    partner_a_name TEXT NOT NULL DEFAULT 'Партнёр 1',
    partner_b_name TEXT NOT NULL DEFAULT 'Партнёр 2',
    label_plus TEXT NOT NULL DEFAULT 'Плюс',
    label_minus TEXT NOT NULL DEFAULT 'Минус',
    label_quarrel TEXT NOT NULL DEFAULT 'Ссора',
    label_quick TEXT NOT NULL DEFAULT 'Не ценили',
    quick_text TEXT NOT NULL DEFAULT 'не почувствовала себя ценной',
    quick_points INTEGER NOT NULL DEFAULT 5 CHECK (quick_points > 0),
    quarrel_points INTEGER NOT NULL DEFAULT 20 CHECK (quarrel_points > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS actions (
    id BIGSERIAL PRIMARY KEY,
    pair_id UUID NOT NULL REFERENCES pairs(id) ON DELETE CASCADE,
    author_side VARCHAR(1) NOT NULL CHECK (author_side IN ('A', 'B')),
    target_side VARCHAR(1) NOT NULL CHECK (target_side IN ('A', 'B')),
    kind VARCHAR(16) NOT NULL CHECK (kind IN ('plus', 'minus', 'quarrel')),
    text TEXT NOT NULL,
    unit_points INTEGER NOT NULL DEFAULT 1 CHECK (unit_points > 0),
    repeat_count INTEGER NOT NULL DEFAULT 1 CHECK (repeat_count > 0),
    total_points INTEGER GENERATED ALWAYS AS (unit_points * repeat_count) STORED,
    occurred_date DATE NOT NULL DEFAULT CURRENT_DATE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_actions_pair_date ON actions (pair_id, occurred_date DESC);
CREATE INDEX IF NOT EXISTS idx_actions_pair_target ON actions (pair_id, target_side);
