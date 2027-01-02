from contextlib import contextmanager
from pathlib import Path
import logging
import sqlite3


SCHEMA = """
CREATE TABLE IF NOT EXISTS collection_versions (
    collection_id TEXT NOT NULL,
    version TEXT NOT NULL,
    manifest_json TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    PRIMARY KEY (collection_id, version)
);
-- Creators (app/creators.py): who has a page, in row order. id = collection_id; version = the one on sale.
-- source 'file' = listed in collections.json, 'admin' = created or kept only in the admin portal.
CREATE TABLE IF NOT EXISTS creators (
    id TEXT PRIMARY KEY,
    version TEXT NOT NULL,
    slug TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL CHECK(status IN ('draft','active','removed')),
    position INTEGER NOT NULL,
    source TEXT NOT NULL CHECK(source IN ('file','admin')),
    created_at INTEGER NOT NULL,
    FOREIGN KEY(id, version) REFERENCES collection_versions(collection_id, version)
);
-- Every link a creator has ever had, so links already shared keep opening the right page.
CREATE TABLE IF NOT EXISTS creator_slugs (
    slug TEXT PRIMARY KEY,
    creator_id TEXT NOT NULL REFERENCES creators(id)
);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    csrf_token TEXT NOT NULL,
    expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    reference TEXT NOT NULL UNIQUE,
    session_id TEXT NOT NULL,
    collection_id TEXT NOT NULL,
    version TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
    currency TEXT NOT NULL,
    email TEXT,
    payment_method TEXT NOT NULL,
    mode TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    provider_trade_no TEXT UNIQUE,
    created_at INTEGER NOT NULL,
    paid_at INTEGER,
    checked_at INTEGER,
    FOREIGN KEY(collection_id, version) REFERENCES collection_versions(collection_id, version)
);
CREATE TABLE IF NOT EXISTS purchases (
    id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL UNIQUE REFERENCES orders(id),
    collection_id TEXT NOT NULL,
    version TEXT NOT NULL,
    verified_email TEXT,
    created_at INTEGER NOT NULL,
    revoked_at INTEGER
);
CREATE TABLE IF NOT EXISTS session_purchases (
    session_id TEXT NOT NULL REFERENCES sessions(id),
    purchase_id TEXT NOT NULL REFERENCES purchases(id),
    PRIMARY KEY(session_id, purchase_id)
);
-- Customer accounts (app/accounts.py). Names differ by more than capitals.
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    email TEXT,                 -- unverified; one account each (one_account_per_email)
    agreed_to TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    last_login_at INTEGER NOT NULL,
    disabled_at INTEGER
);
-- A purchase belongs to at most one account. What a browser bought without one stays in session_purchases as well.
CREATE TABLE IF NOT EXISTS user_purchases (
    purchase_id TEXT PRIMARY KEY REFERENCES purchases(id),
    user_id TEXT NOT NULL REFERENCES users(id)
);
-- The words of the account pages and the switch for registration (app/account_words.py): one row; none = as it starts, closed.
CREATE TABLE IF NOT EXISTS account_settings (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    content_json TEXT NOT NULL,
    is_open INTEGER NOT NULL DEFAULT 0,
    updated_at INTEGER NOT NULL
);
-- Every agreement someone accepted (users.agreed_to), word for word.
CREATE TABLE IF NOT EXISTS account_agreements (
    id TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
-- Which accounts are uploaders, of which pages, and the links that make them so (app/uploaders.py).
CREATE TABLE IF NOT EXISTS uploader_pages (
    user_id TEXT NOT NULL REFERENCES users(id),
    creator_id TEXT NOT NULL REFERENCES creators(id),
    created_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, creator_id)
);
CREATE TABLE IF NOT EXISTS uploader_invites (
    id TEXT PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    creator_id TEXT NOT NULL REFERENCES creators(id),
    created_by TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    used_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_user_purchases_user ON user_purchases(user_id);
CREATE TABLE IF NOT EXISTS recovery_tokens (
    token_hash TEXT PRIMARY KEY,
    mode TEXT NOT NULL,
    purpose TEXT NOT NULL,
    purchase_id TEXT REFERENCES purchases(id),
    email TEXT,
    expires_at INTEGER NOT NULL,
    used_at INTEGER
);
CREATE TABLE IF NOT EXISTS mail_jobs (
    id TEXT PRIMARY KEY,
    mode TEXT NOT NULL,
    recipient TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at INTEGER NOT NULL,
    sent_at INTEGER
);
CREATE TABLE IF NOT EXISTS rate_limits (
    bucket TEXT PRIMARY KEY,
    window_start INTEGER NOT NULL,
    hits INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event TEXT NOT NULL,
    reference TEXT,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS admins (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS admin_sessions (
    id TEXT PRIMARY KEY,
    admin_id TEXT NOT NULL REFERENCES admins(id),
    csrf_token TEXT NOT NULL,
    expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS pages (
    collection_id TEXT PRIMARY KEY,
    content_json TEXT NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS page_media (
    id TEXT PRIMARY KEY,
    collection_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('public','private')),
    mime TEXT NOT NULL,
    data BLOB NOT NULL,
    created_at INTEGER NOT NULL
);
-- Videos in posts (app/videos.py). The files are in <data>/videos, never in this database.
CREATE TABLE IF NOT EXISTS videos (
    id TEXT PRIMARY KEY,
    collection_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('public','private')),
    status TEXT NOT NULL CHECK(status IN ('processing','ready','failed')),
    seconds INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);
-- Page statistics (app/stats.py): one row per browser, page and day.
CREATE TABLE IF NOT EXISTS page_visits (
    day TEXT NOT NULL,
    mode TEXT NOT NULL,
    collection_id TEXT NOT NULL,
    visitor TEXT NOT NULL,
    views INTEGER NOT NULL DEFAULT 0,
    pay_taps INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, mode, collection_id, visitor)
);
-- The channel that first brought each browser to the site (app/sources.py). None for browsers seen before this existed.
CREATE TABLE IF NOT EXISTS visitor_sources (
    mode TEXT NOT NULL,
    visitor TEXT NOT NULL,
    source TEXT NOT NULL,
    PRIMARY KEY (mode, visitor)
);
-- What the admin wrote about a channel, such as what the link tag 01 stands for (app/sources.py).
CREATE TABLE IF NOT EXISTS source_notes (
    source TEXT PRIMARY KEY,
    note TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_page_visits_visitor ON page_visits(mode, visitor, day, collection_id);
-- What people did in the new app (app/social_stats.py). No page = the site's own; no post = a step that is about none.
CREATE TABLE IF NOT EXISTS social_steps (
    day TEXT NOT NULL,
    mode TEXT NOT NULL,
    step TEXT NOT NULL,
    collection_id TEXT NOT NULL,
    post TEXT NOT NULL,
    visitor TEXT NOT NULL,
    times INTEGER NOT NULL,
    PRIMARY KEY (day, mode, step, collection_id, post, visitor)
);
-- Payment trail (app/payment_log.py): notify / status-check outcomes for known orders.
CREATE TABLE IF NOT EXISTS payment_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reference TEXT NOT NULL,
    line TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
-- A/B test (app/experiments.py): one test per page and mode, and each browser's page.
CREATE TABLE IF NOT EXISTS experiments (
    mode TEXT NOT NULL,
    collection_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('off','running','paused')),
    b_percent INTEGER NOT NULL CHECK(b_percent BETWEEN 0 AND 100),
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (mode, collection_id)
);
CREATE TABLE IF NOT EXISTS experiment_assignments (
    mode TEXT NOT NULL,
    collection_id TEXT NOT NULL,
    visitor TEXT NOT NULL,
    variant TEXT NOT NULL CHECK(variant IN ('a','b')),
    assigned_at INTEGER NOT NULL,
    PRIMARY KEY (mode, collection_id, visitor)
);
-- Page B of each page's A/B test (app/bpage.py), price buttons included.
CREATE TABLE IF NOT EXISTS b_pages (
    collection_id TEXT PRIMARY KEY,
    content_json TEXT NOT NULL,
    updated_at INTEGER NOT NULL
);
-- Money the admin has paid a creator outside the site (app/earnings.py). A mistake is cancelled, never edited or deleted.
CREATE TABLE IF NOT EXISTS payouts (
    id TEXT PRIMARY KEY,
    mode TEXT NOT NULL,
    creator_id TEXT NOT NULL REFERENCES creators(id),
    amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
    note TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    cancelled_at INTEGER
);
-- The AI version of a creator (app/companion.py): how it talks and what it may know.
-- The version goes up when the text changes, so a rating says which persona it was for.
CREATE TABLE IF NOT EXISTS personas (
    creator_id TEXT PRIMARY KEY REFERENCES creators(id),
    content_json TEXT NOT NULL,
    updated_at INTEGER NOT NULL
);
-- The model provider behind the AI versions (app/companion_settings.py): one row. The key is encrypted; what opens it is
-- not in this database (app/secret_box.py).
CREATE TABLE IF NOT EXISTS companion_settings (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    key_locked TEXT NOT NULL,
    key_hint TEXT NOT NULL,
    updated_at INTEGER NOT NULL
);
-- The 18+ notice and the agreements of the AI chat (app/chat_terms.py): one row; none = the template, never confirmed.
CREATE TABLE IF NOT EXISTS chat_terms (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    content_json TEXT NOT NULL,
    updated_at INTEGER NOT NULL
);
-- Every version of what fans agreed to, by the number their consent is kept with (companion_visitors.agreed_to).
CREATE TABLE IF NOT EXISTS chat_terms_versions (
    version INTEGER PRIMARY KEY,
    content_json TEXT NOT NULL
);
-- The page where a fan chooses whom to talk to (app/companion_chooser.py): one row; none = as it starts.
CREATE TABLE IF NOT EXISTS companion_chooser (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    content_json TEXT NOT NULL,
    updated_at INTEGER NOT NULL
);
-- The people behind the phones that use the chat (app/companion_visitors.py), what they agreed to and when. Cookies and
-- links are kept only as hashes.
CREATE TABLE IF NOT EXISTS companion_visitors (
    id TEXT PRIMARY KEY,
    underage INTEGER NOT NULL DEFAULT 0,
    agreed_to INTEGER,
    agreed_at INTEGER,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS companion_browsers (
    token_hash TEXT PRIMARY KEY,
    visitor_id TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS companion_moves (
    token_hash TEXT PRIMARY KEY,
    visitor_id TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    used_at INTEGER
);
-- Who talks to an AI version (app/companion_fans.py): for now only pretend fans the admin names. Never keyed by the
-- browser session, which `redeem` in app/main.py replaces. Deleting a fan deletes everything below about them.
CREATE TABLE IF NOT EXISTS companion_fans (
    id TEXT PRIMARY KEY,
    creator_id TEXT NOT NULL REFERENCES creators(id),
    name TEXT NOT NULL,
    underage INTEGER NOT NULL DEFAULT 0,
    summary TEXT NOT NULL DEFAULT '',
    -- Messages up to these ids are no longer sent to the model / have been searched for facts.
    settled_to INTEGER NOT NULL DEFAULT 0,
    learned_to INTEGER NOT NULL DEFAULT 0,
    -- Greetings (app/companion_greeting.py): the off switch, the Beijing day of the latest, and how many went unanswered.
    greetings INTEGER NOT NULL DEFAULT 1,
    greeted_on TEXT,
    unanswered INTEGER NOT NULL DEFAULT 0,
    -- Goes up when anything is corrected or deleted: an answer based on the older memory is then thrown away.
    revision INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    UNIQUE (creator_id, name)
);
CREATE TABLE IF NOT EXISTS companion_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fan_id TEXT NOT NULL REFERENCES companion_fans(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK(role IN ('user','assistant')),
    content TEXT NOT NULL,
    model TEXT,
    persona_version INTEGER,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_companion_messages_fan ON companion_messages(fan_id, id);
-- What an AI version remembers about a fan: a fact, or a follow-up to ask about on or after a date (Beijing).
CREATE TABLE IF NOT EXISTS companion_memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fan_id TEXT NOT NULL REFERENCES companion_fans(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK(kind IN ('fact','followup')),
    text TEXT NOT NULL,
    due TEXT,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_companion_memories_fan ON companion_memories(fan_id, id);
-- A copy of the reply and what it answered: the message itself may be replaced by another reply.
CREATE TABLE IF NOT EXISTS companion_ratings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fan_id TEXT NOT NULL REFERENCES companion_fans(id) ON DELETE CASCADE,
    message_id INTEGER NOT NULL UNIQUE,
    vote TEXT NOT NULL CHECK(vote IN ('up','down')),
    said TEXT NOT NULL,
    reply TEXT NOT NULL,
    model TEXT,
    persona_version INTEGER,
    created_at INTEGER NOT NULL
);
-- Message packs added to a fan. Only simulated ones exist: no money, no order, and never a `purchases` row, which
-- access.py would read as something bought.
CREATE TABLE IF NOT EXISTS companion_packs (
    id TEXT PRIMARY KEY,
    fan_id TEXT NOT NULL REFERENCES companion_fans(id) ON DELETE CASCADE,
    replies INTEGER NOT NULL CHECK(replies > 0),
    price_cents INTEGER NOT NULL CHECK(price_cents > 0),
    created_at INTEGER NOT NULL
);
-- Orders of the AI chat: unlocking an uploader, or a message pack (app/pack_orders.py). Never in `orders`: settlement, buyer counts and access read that one.
-- fan_id is emptied when the fan is erased; the money stays on record.
CREATE TABLE IF NOT EXISTS pack_orders (
    id TEXT PRIMARY KEY,
    reference TEXT NOT NULL UNIQUE,
    fan_id TEXT,
    creator_id TEXT NOT NULL REFERENCES creators(id),
    audience TEXT NOT NULL CHECK(audience IN ('customer','test')),
    replies INTEGER NOT NULL CHECK(replies > 0),
    amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
    mode TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','paid')),
    provider_trade_no TEXT UNIQUE,
    created_at INTEGER NOT NULL,
    paid_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_pack_orders_fan ON pack_orders(fan_id, created_at);
-- Subscriptions (app/subscriptions.py). creator_id NULL = all uploaders.
CREATE TABLE IF NOT EXISTS plans (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    creator_id TEXT REFERENCES creators(id),
    days INTEGER NOT NULL CHECK(days > 0),
    price_cents INTEGER NOT NULL CHECK(price_cents > 0),
    original_cents INTEGER,
    features_json TEXT NOT NULL,
    daily_replies INTEGER NOT NULL,
    badge TEXT NOT NULL,
    note TEXT NOT NULL,
    button TEXT NOT NULL,
    position INTEGER NOT NULL,
    on_sale INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);
-- Orders for a plan, with the plan as it was bought. Never in `orders`: a paid row there is for good and counts as an uploader's sale.
CREATE TABLE IF NOT EXISTS subscriptions (
    id TEXT PRIMARY KEY,
    reference TEXT NOT NULL UNIQUE,
    user_id TEXT NOT NULL REFERENCES users(id),
    plan_id TEXT NOT NULL REFERENCES plans(id),
    name TEXT NOT NULL,
    creator_id TEXT REFERENCES creators(id),
    days INTEGER NOT NULL,
    amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
    features_json TEXT NOT NULL,
    daily_replies INTEGER NOT NULL,
    mode TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','paid')),
    provider_trade_no TEXT UNIQUE,
    created_at INTEGER NOT NULL,
    paid_at INTEGER,
    starts_at INTEGER,
    expires_at INTEGER,
    revoked_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_subscriptions_user ON subscriptions(user_id, expires_at);
-- Plans customer service opened without a payment, with the plan as it was then. Never in `subscriptions`: every row there is money.
CREATE TABLE IF NOT EXISTS given_plans (
    id TEXT PRIMARY KEY,
    mode TEXT NOT NULL,
    user_id TEXT NOT NULL REFERENCES users(id),
    plan_id TEXT NOT NULL REFERENCES plans(id),
    name TEXT NOT NULL,
    creator_id TEXT REFERENCES creators(id),
    days INTEGER NOT NULL,
    features_json TEXT NOT NULL,
    daily_replies INTEGER NOT NULL,
    reason TEXT NOT NULL,
    given_by TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    starts_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    revoked_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_given_plans_user ON given_plans(user_id, expires_at);
-- AI replies used of a subscription's daily ones, per Beijing day. scope = the uploader, or '' for a plan of all uploaders.
CREATE TABLE IF NOT EXISTS daily_replies (
    user_id TEXT NOT NULL REFERENCES users(id),
    scope TEXT NOT NULL,
    day TEXT NOT NULL,
    used INTEGER NOT NULL,
    PRIMARY KEY (user_id, scope, day)
);
-- What the AI provider counted, per day (app/model_usage.py), and what it charges.
CREATE TABLE IF NOT EXISTS model_usage (
    day TEXT NOT NULL,
    kind TEXT NOT NULL,
    calls INTEGER NOT NULL,
    hit INTEGER NOT NULL,
    miss INTEGER NOT NULL,
    output INTEGER NOT NULL,
    PRIMARY KEY (day, kind)
);
CREATE TABLE IF NOT EXISTS model_rates (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    hit REAL NOT NULL,
    miss REAL NOT NULL,
    output REAL NOT NULL
);
-- Who placed an order of either kind (app/order_clients.py). None for orders from before this existed.
CREATE TABLE IF NOT EXISTS order_clients (
    reference TEXT PRIMARY KEY,
    ip TEXT,
    user_agent TEXT,
    browser TEXT,
    source TEXT,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_order_clients_browser ON order_clients(browser);
-- What visitors of the AI chat did, per day (app/companion_stats.py). Counts only, never words.
CREATE TABLE IF NOT EXISTS companion_activity (
    day TEXT NOT NULL,
    mode TEXT NOT NULL,
    audience TEXT NOT NULL CHECK(audience IN ('customer','test')),
    creator_id TEXT NOT NULL,
    fan_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    n INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, mode, audience, creator_id, fan_id, kind)
);
-- The new app (app/social_words.py): its switch, and the texts that differ from the shared ones. One row.
CREATE TABLE IF NOT EXISTS social_settings (
    id INTEGER PRIMARY KEY CHECK(id=1),
    words_json TEXT NOT NULL DEFAULT '{}',
    stage TEXT NOT NULL DEFAULT 'off',
    preview_key TEXT,
    updated_at INTEGER NOT NULL
);
-- The chat with a person (docs/CHAT_SYSTEM.md). The AI chat has tables of its own, companion_*, and neither reads the other's.
CREATE TABLE IF NOT EXISTS direct_settings (
    id INTEGER PRIMARY KEY CHECK(id=1),
    stage TEXT NOT NULL,
    limits_json TEXT NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS direct_testers (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    added_at INTEGER NOT NULL
);
-- The notice before the first message (app/direct_terms.py), and every wording someone agreed to.
CREATE TABLE IF NOT EXISTS direct_terms (
    id INTEGER PRIMARY KEY CHECK(id=1),
    content_json TEXT NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS direct_agreements (
    id TEXT PRIMARY KEY,
    content_json TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
-- What the chat knows about a person, for all uploaders (app/direct_people.py).
CREATE TABLE IF NOT EXISTS direct_people (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    agreed_to TEXT,
    agreed_at INTEGER,
    underage_at INTEGER,
    muted_at INTEGER,
    muted_reason TEXT,
    muted_by TEXT
);
-- Which uploaders take part in the chat with a person (app/direct_settings.py).
CREATE TABLE IF NOT EXISTS direct_uploaders (
    creator_id TEXT PRIMARY KEY REFERENCES creators(id),
    is_on INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
-- One for each fan and uploader (app/direct_messages.py). read_to: the last message each side has seen. revision goes up when an older message is removed.
CREATE TABLE IF NOT EXISTS direct_conversations (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    creator_id TEXT NOT NULL REFERENCES creators(id),
    fan_read_to INTEGER NOT NULL DEFAULT 0,
    uploader_read_to INTEGER NOT NULL DEFAULT 0,
    revision INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    UNIQUE (user_id, creator_id)
);
-- AUTOINCREMENT: an id is never used twice, also after old messages were deleted. side: whose bubble it is; author_id: the account that typed it.
CREATE TABLE IF NOT EXISTS direct_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL REFERENCES direct_conversations(id) ON DELETE CASCADE,
    side TEXT NOT NULL CHECK(side IN ('fan','uploader')),
    author_id TEXT NOT NULL REFERENCES users(id),
    client_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('text','image','voice')),
    text TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    removed_at INTEGER,
    removed_by TEXT,
    UNIQUE (conversation_id, author_id, client_id)
);
CREATE INDEX IF NOT EXISTS idx_direct_messages_conversation ON direct_messages(conversation_id, id);
-- What customer service has to look at (app/direct_cases.py).
CREATE TABLE IF NOT EXISTS direct_cases (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK(kind IN ('report','crisis','minor')),
    conversation_id TEXT NOT NULL REFERENCES direct_conversations(id) ON DELETE CASCADE,
    message_id INTEGER NOT NULL REFERENCES direct_messages(id) ON DELETE CASCADE,
    by_side TEXT,
    by_user TEXT,
    reason TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    closed_at INTEGER,
    closed_by TEXT
);
CREATE INDEX IF NOT EXISTS idx_direct_cases_conversation ON direct_cases(conversation_id, closed_at);
-- Messages that were not sent because of what they said (app/direct_refusals.py): counted, without their words.
CREATE TABLE IF NOT EXISTS direct_refusals (
    day TEXT NOT NULL,
    user_id TEXT NOT NULL REFERENCES users(id),
    side TEXT NOT NULL CHECK(side IN ('fan','uploader')),
    creator_id TEXT NOT NULL,
    why TEXT NOT NULL,
    times INTEGER NOT NULL,
    last_at INTEGER NOT NULL,
    PRIMARY KEY (day, user_id, side, creator_id, why)
);
CREATE INDEX IF NOT EXISTS idx_direct_messages_author ON direct_messages(author_id, created_at);
-- The background of an uploader's page (app/backgrounds.py): on show, and waiting for the admin.
CREATE TABLE IF NOT EXISTS uploader_backgrounds (
    creator_id TEXT PRIMARY KEY,
    picture TEXT,
    waiting TEXT,
    sent_by TEXT,
    sent_at INTEGER
);
-- The China days on which each account used the site (app/user_stats.py).
CREATE TABLE IF NOT EXISTS user_days (
    day TEXT NOT NULL,
    user_id TEXT NOT NULL REFERENCES users(id),
    PRIMARY KEY (day, user_id)
);
CREATE INDEX IF NOT EXISTS idx_user_days_user ON user_days(user_id, day);
-- How far each browser came with registering (app/user_stats.py). user_id: the new account, at the step 'done'; otherwise ''.
CREATE TABLE IF NOT EXISTS register_steps (
    visitor TEXT NOT NULL,
    mode TEXT NOT NULL,
    step TEXT NOT NULL,
    user_id TEXT NOT NULL,
    day TEXT NOT NULL,
    PRIMARY KEY (visitor, mode, step, user_id, day)
);
CREATE INDEX IF NOT EXISTS idx_register_steps_day ON register_steps(mode, day);
CREATE INDEX IF NOT EXISTS idx_register_steps_user ON register_steps(user_id) WHERE user_id<>'';
-- The verified phone number of an account (app/phones.py): encrypted, a keyed hash to find it, and its end to show.
CREATE TABLE IF NOT EXISTS user_phones (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    phone_hash TEXT NOT NULL UNIQUE,
    phone_locked TEXT NOT NULL,
    last4 TEXT NOT NULL,
    verified_at INTEGER NOT NULL
);
-- Codes of the last 24 hours (app/phone_codes.py). sent 0: asked for a number that has no account, so nobody got it.
CREATE TABLE IF NOT EXISTS phone_codes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    phone_hash TEXT NOT NULL,
    purpose TEXT NOT NULL,
    code_hash TEXT NOT NULL,
    tries INTEGER NOT NULL DEFAULT 0,
    sent INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    used_at INTEGER,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_phone_codes_phone ON phone_codes(phone_hash, id);
-- Tencent Cloud's SMS (app/sms.py). keys_locked: SecretId and SecretKey, encrypted. hint: the end of the SecretId.
CREATE TABLE IF NOT EXISTS sms_settings (
    id INTEGER PRIMARY KEY CHECK(id=1),
    account_json TEXT NOT NULL,
    keys_locked TEXT NOT NULL,
    hint TEXT NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS phone_settings (
    id INTEGER PRIMARY KEY CHECK(id=1),
    stage TEXT NOT NULL,
    test_key TEXT,
    a_day INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
-- Posts without an uploader (app/gallery.py). Their pictures are in page_media with an empty collection_id.
CREATE TABLE IF NOT EXISTS gallery_posts (
    id TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    pictures_json TEXT NOT NULL,
    publish_at INTEGER NOT NULL
);
-- WeChat articles that became a post of an uploader (app/imports.py). The post itself is in her page; one no longer there frees its article.
CREATE TABLE IF NOT EXISTS imported_posts (
    source TEXT PRIMARY KEY,
    creator_id TEXT NOT NULL,
    post_id TEXT NOT NULL,
    account TEXT NOT NULL,
    rights TEXT NOT NULL
);
-- Size and main colour of a picture (app/picture_facts.py). Can be deleted at any time: it is worked out again.
CREATE TABLE IF NOT EXISTS picture_facts (
    key TEXT PRIMARY KEY,
    width INTEGER,
    height INTEGER,
    tone TEXT
);
CREATE INDEX IF NOT EXISTS idx_payouts_creator ON payouts(creator_id, created_at);
CREATE INDEX IF NOT EXISTS idx_payment_events_reference ON payment_events(reference, id);
CREATE INDEX IF NOT EXISTS idx_orders_session ON orders(session_id, collection_id, created_at);
CREATE INDEX IF NOT EXISTS idx_purchase_email ON purchases(verified_email);
CREATE INDEX IF NOT EXISTS idx_sessions_expiry ON sessions(expires_at);
"""


# Columns added after a table first shipped: CREATE TABLE IF NOT EXISTS leaves an
# existing table as it was, so each is added here when missing.
ADDED_COLUMNS = (
    # A/B test: the page whose test the buyer was in, their page (a/b), and the B button used.
    ("orders", "ab_page", "TEXT"),
    ("orders", "variant", "TEXT"),
    ("orders", "offer_id", "TEXT"),
    # Price level bought: 'content' (paid posts), 'wechat' (posts + contact card) or 'contact' (the card alone); NULL = before levels = 'wechat'.
    ("orders", "tier", "TEXT"),
    # How often the admin replaced a video's cover: part of its address, because covers are cached for a year.
    ("videos", "cover", "INTEGER NOT NULL DEFAULT 0"),
    # The admin's thumbnail switch. NULL = never touched: only a cover the admin chose is shown.
    ("videos", "show_cover", "INTEGER"),
    # Seconds the page was in use on this visit. NULL = visited before this was measured.
    ("page_visits", "seconds", "INTEGER"),
    ("personas", "version", "INTEGER NOT NULL DEFAULT 1"),
    # The switch of each uploader's AI version: 'off' or 'preview' (app/companion.py STAGES).
    ("personas", "stage", "TEXT NOT NULL DEFAULT 'off'"),
    # What the admin tunes per uploader (app/companion.py TUNING); a missing setting has its usual value.
    ("personas", "tuning_json", "TEXT NOT NULL DEFAULT '{}'"),
    # Her chat's background and texts, and the small box on her page (app/companion_look.py).
    ("personas", "look_json", "TEXT NOT NULL DEFAULT '{}'"),
    # How she is introduced before a fan unlocks her (app/companion_intro.py).
    ("personas", "intro_json", "TEXT NOT NULL DEFAULT '{}'"),
    # 'unlock' opens her chat and brings its replies; 'pack' only adds replies.
    ("pack_orders", "kind", "TEXT NOT NULL DEFAULT 'pack'"),
    # The real person (companion_visitors); NULL = one of the admin's test fans.
    ("companion_fans", "visitor", "TEXT"),
    ("companion_fans", "unlocked", "INTEGER NOT NULL DEFAULT 0"),
    # Who it was, across uploaders: a visitor is a separate fan of each one they talk to. NULL = before this was kept.
    ("companion_activity", "visitor", "TEXT"),
    # Left by the buyer so customer service can find the order again; goes when the fan is erased.
    ("pack_orders", "email", "TEXT"),
    # Free trial: whether this fan is limited to it, and the replies they have had. Clearing the chat gives none back.
    ("companion_fans", "on_trial", "INTEGER NOT NULL DEFAULT 0"),
    ("companion_fans", "rounds", "INTEGER NOT NULL DEFAULT 0"),
    # Replies bought and not used yet. Apart from the free ones, so changing the trial never takes a paid reply.
    ("companion_fans", "paid_left", "INTEGER NOT NULL DEFAULT 0"),
    # The account this browser is logged in to, and the chat visitor it was before, who comes back after logging out.
    ("sessions", "user_id", "TEXT"),
    ("sessions", "guest_visitor", "TEXT"),
    # The account an order was placed with. NULL = none: it belongs to the browser.
    ("orders", "user_id", "TEXT"),
    ("companion_visitors", "user_id", "TEXT"),
    # The name others see (app/nicknames.py), and how often it was changed on the last day it was. NULL = a made-up one.
    ("users", "nickname", "TEXT"),
    ("users", "nickname_day", "TEXT"),
    ("users", "nickname_changes", "INTEGER NOT NULL DEFAULT 0"),
    # Her page sells by subscription (app/subscriptions.py `subscribing`), and WeChat by itself.
    ("creators", "subscribing", "INTEGER NOT NULL DEFAULT 0"),
    ("creators", "wechat_alone", "INTEGER NOT NULL DEFAULT 1"),
    # Whether she has any chat, with her AI or with a person (app/creators.py `chat_on`). Above the switches of both.
    ("creators", "chat_on", "INTEGER NOT NULL DEFAULT 1"),
    # 动态: whose latest posts come first (app/social_top.py).
    ("social_settings", "top_json", "TEXT NOT NULL DEFAULT '{}'"),
    # The key an agent adds posts with (app/imports.py), as a hash, and when it was made. NULL = none.
    ("social_settings", "import_key", "TEXT"),
    ("social_settings", "import_key_at", "INTEGER"),
    # The WeChat article a post without an uploader was made from, its account, and who said it may be used. NULL = made by the admin.
    ("gallery_posts", "source", "TEXT"),
    ("gallery_posts", "account", "TEXT"),
    ("gallery_posts", "rights", "TEXT"),
    # Only the admin sees it until it is shown again. For posts of an uploader it is kept in her page.
    ("gallery_posts", "hidden", "INTEGER NOT NULL DEFAULT 0"),
    # The uploader's page it was bought on, also for a plan of all uploaders, and that page's A/B test, as in orders.
    ("subscriptions", "bought_on", "TEXT"),
    ("subscriptions", "ab_page", "TEXT"),
    ("subscriptions", "variant", "TEXT"),
    # Words nobody may send in the chat with a person, one on each line.
    ("direct_settings", "banned", "TEXT NOT NULL DEFAULT ''"),
)


def add_missing_columns(con):
    for table, column, kind in ADDED_COLUMNS:
        existing = {row["name"] for row in con.execute(f"PRAGMA table_info({table})")}
        if column not in existing:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
    con.execute("CREATE INDEX IF NOT EXISTS idx_companion_fans_visitor ON companion_fans(visitor,creator_id)")   # needs an added column
    con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_companion_visitors_user ON companion_visitors(user_id) WHERE user_id IS NOT NULL")
    con.execute("CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id) WHERE user_id IS NOT NULL")
    con.execute("CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id) WHERE user_id IS NOT NULL")
    con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_gallery_posts_source ON gallery_posts(source) WHERE source IS NOT NULL")
    one_account_per_email(con)


def one_account_per_email(con):
    """Accounts from before the rule may share an email. Nobody's is taken away and the site still starts: the index waits
    until the admin has removed the extra ones in the portal's 「用户」 tab."""
    shared = con.execute("SELECT COUNT(*) FROM (SELECT 1 FROM users WHERE email IS NOT NULL GROUP BY email HAVING COUNT(*)>1)").fetchone()[0]
    if shared:
        logging.getLogger("paiddrive.accounts").warning("%d emails are shared by several accounts; remove the extra ones in the portal, then restart", shared)
        return
    con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email ON users(email) WHERE email IS NOT NULL")


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript(SCHEMA)
            add_missing_columns(con)
        try:
            self.path.chmod(0o600)
        except OSError:
            pass

    @contextmanager
    def connection(self):
        con = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA busy_timeout=10000")
        try:
            yield con
        finally:
            con.close()

    @contextmanager
    def transaction(self):
        with self.connection() as con:
            con.execute("BEGIN IMMEDIATE")
            try:
                yield con
                con.commit()
            except BaseException:
                con.rollback()
                raise
