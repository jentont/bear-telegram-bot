ALTER TABLE payments ADD COLUMN kind text NOT NULL DEFAULT 'theme'
    CHECK (kind IN ('theme', 'spin'));
