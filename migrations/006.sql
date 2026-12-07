ALTER TABLE user_alerts ADD COLUMN referral_count integer CHECK (referral_count > 0);
