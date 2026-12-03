-- Relay: a synthetic helpdesk SaaS company. All objects live in schema app.
DROP SCHEMA IF EXISTS app CASCADE;
CREATE SCHEMA app;
SET search_path = app;

CREATE TABLE plans (
    plan_id             integer PRIMARY KEY,
    name                text NOT NULL UNIQUE,
    tier                integer NOT NULL,
    price_per_seat_cents integer NOT NULL,
    seat_limit          integer
);
CREATE TABLE customers (
    customer_id   integer PRIMARY KEY,
    name          text NOT NULL,
    country       text NOT NULL,
    industry      text NOT NULL,
    company_size  text NOT NULL,
    signup_date   date NOT NULL
);
CREATE TABLE users (
    user_id      integer PRIMARY KEY,
    customer_id  integer NOT NULL REFERENCES customers,
    email        text NOT NULL,
    full_name    text NOT NULL,
    role         text NOT NULL,
    created_at   timestamptz NOT NULL,
    is_active    boolean NOT NULL
);
CREATE TABLE subscriptions (
    subscription_id integer PRIMARY KEY,
    customer_id     integer NOT NULL REFERENCES customers,
    plan_id         integer NOT NULL REFERENCES plans,
    status          text NOT NULL,
    start_date      date NOT NULL,
    end_date        date,
    seats           integer NOT NULL,
    mrr_cents       integer NOT NULL,
    cancel_reason   text
);
CREATE TABLE invoices (
    invoice_id      integer PRIMARY KEY,
    customer_id     integer NOT NULL REFERENCES customers,
    subscription_id integer NOT NULL REFERENCES subscriptions,
    issued_date     date NOT NULL,
    due_date        date NOT NULL,
    amount_cents    integer NOT NULL,
    status          text NOT NULL
);
CREATE TABLE payments (
    payment_id   integer PRIMARY KEY,
    invoice_id   integer NOT NULL REFERENCES invoices,
    paid_at      timestamptz NOT NULL,
    amount_cents integer NOT NULL,
    method       text NOT NULL,
    status       text NOT NULL
);
CREATE TABLE refunds (
    refund_id    integer PRIMARY KEY,
    payment_id   integer NOT NULL REFERENCES payments,
    refunded_at  timestamptz NOT NULL,
    amount_cents integer NOT NULL,
    reason       text NOT NULL
);
CREATE TABLE support_agents (
    agent_id   integer PRIMARY KEY,
    full_name  text NOT NULL,
    team       text NOT NULL,
    hired_date date NOT NULL,
    is_active  boolean NOT NULL
);
CREATE TABLE tickets (
    ticket_id         integer PRIMARY KEY,
    customer_id       integer NOT NULL REFERENCES customers,
    agent_id          integer NOT NULL REFERENCES support_agents,
    channel           text NOT NULL,
    category          text NOT NULL,
    priority          text NOT NULL,
    status            text NOT NULL,
    created_at        timestamptz NOT NULL,
    first_response_at timestamptz,
    resolved_at       timestamptz,
    csat              smallint CHECK (csat BETWEEN 1 AND 5)
);
CREATE TABLE ticket_messages (
    message_id  integer PRIMARY KEY,
    ticket_id   integer NOT NULL REFERENCES tickets,
    sender_type text NOT NULL,
    sent_at     timestamptz NOT NULL,
    word_count  integer NOT NULL
);
CREATE TABLE product_events (
    event_id    integer PRIMARY KEY,
    customer_id integer NOT NULL REFERENCES customers,
    user_id     integer NOT NULL REFERENCES users,
    feature     text NOT NULL,
    event_type  text NOT NULL,
    occurred_at timestamptz NOT NULL
);

CREATE INDEX ON users (customer_id);
CREATE INDEX ON subscriptions (customer_id);
CREATE INDEX ON invoices (customer_id);
CREATE INDEX ON payments (invoice_id);
CREATE INDEX ON refunds (payment_id);
CREATE INDEX ON tickets (customer_id);
CREATE INDEX ON tickets (agent_id);
CREATE INDEX ON tickets (created_at);
CREATE INDEX ON ticket_messages (ticket_id);
CREATE INDEX ON product_events (customer_id);
CREATE INDEX ON product_events (occurred_at);

-- Schema documentation (read by the agent as the catalog).
COMMENT ON SCHEMA app IS 'Relay, a helpdesk software company: customers, billing and support data, 2025-01-01 to 2026-11-30.';

COMMENT ON TABLE plans IS 'Product plans Relay sells. Price is per seat per month.';
COMMENT ON COLUMN plans.plan_id IS 'Primary key.';
COMMENT ON COLUMN plans.name IS 'Plan name: Free, Starter, Growth, Business, Enterprise.';
COMMENT ON COLUMN plans.tier IS 'Plan level from 1 (Free) to 5 (Enterprise); higher is more expensive.';
COMMENT ON COLUMN plans.price_per_seat_cents IS 'List price per seat per month in US cents.';
COMMENT ON COLUMN plans.seat_limit IS 'Maximum seats allowed on the plan; NULL means unlimited.';

COMMENT ON TABLE customers IS 'Company accounts that buy Relay. One row per company.';
COMMENT ON COLUMN customers.customer_id IS 'Primary key.';
COMMENT ON COLUMN customers.name IS 'Company name.';
COMMENT ON COLUMN customers.country IS 'Country of the company (full English name, e.g. United States).';
COMMENT ON COLUMN customers.industry IS 'Industry: SaaS, E-commerce, Healthcare, Finance, Education, Retail, Logistics, Media, Manufacturing, Travel.';
COMMENT ON COLUMN customers.company_size IS 'Employee band: 1-10, 11-50, 51-200, 201-1000, 1000+.';
COMMENT ON COLUMN customers.signup_date IS 'Date the company first signed up.';

COMMENT ON TABLE users IS 'People at a customer company who use Relay (one row per seat user).';
COMMENT ON COLUMN users.user_id IS 'Primary key.';
COMMENT ON COLUMN users.customer_id IS 'Company the user belongs to (customers.customer_id).';
COMMENT ON COLUMN users.email IS 'Work email address.';
COMMENT ON COLUMN users.full_name IS 'Full name of the user.';
COMMENT ON COLUMN users.role IS 'Role in the product: admin, member, viewer.';
COMMENT ON COLUMN users.created_at IS 'When the user account was created (UTC).';
COMMENT ON COLUMN users.is_active IS 'False if the user was deactivated.';

COMMENT ON TABLE subscriptions IS 'A customer''s subscription to a plan. A customer who changes plan gets a new row; the old one is canceled with a cancel_reason of upgrade or downgrade. Current MRR is the sum of mrr_cents where status is active or past_due.';
COMMENT ON COLUMN subscriptions.subscription_id IS 'Primary key.';
COMMENT ON COLUMN subscriptions.customer_id IS 'Subscribing company (customers.customer_id).';
COMMENT ON COLUMN subscriptions.plan_id IS 'Plan subscribed to (plans.plan_id).';
COMMENT ON COLUMN subscriptions.status IS 'active, trialing, past_due (payment problems) or canceled.';
COMMENT ON COLUMN subscriptions.start_date IS 'Date the subscription began.';
COMMENT ON COLUMN subscriptions.end_date IS 'Date it ended; NULL while still running.';
COMMENT ON COLUMN subscriptions.seats IS 'Number of paid seats.';
COMMENT ON COLUMN subscriptions.mrr_cents IS 'Monthly recurring revenue in US cents (seats times plan price).';
COMMENT ON COLUMN subscriptions.cancel_reason IS 'For canceled subscriptions: churn (customer left), upgrade, or downgrade (plan change). NULL otherwise.';

COMMENT ON TABLE invoices IS 'Monthly invoices issued for non-free subscriptions.';
COMMENT ON COLUMN invoices.invoice_id IS 'Primary key.';
COMMENT ON COLUMN invoices.customer_id IS 'Billed company (customers.customer_id).';
COMMENT ON COLUMN invoices.subscription_id IS 'Subscription billed (subscriptions.subscription_id).';
COMMENT ON COLUMN invoices.issued_date IS 'Date the invoice was issued.';
COMMENT ON COLUMN invoices.due_date IS 'Payment due date (14 days after issue).';
COMMENT ON COLUMN invoices.amount_cents IS 'Invoice total in US cents.';
COMMENT ON COLUMN invoices.status IS 'paid, open (awaiting payment), void, or uncollectible.';

COMMENT ON TABLE payments IS 'Payment attempts against invoices, successful or failed.';
COMMENT ON COLUMN payments.payment_id IS 'Primary key.';
COMMENT ON COLUMN payments.invoice_id IS 'Invoice being paid (invoices.invoice_id).';
COMMENT ON COLUMN payments.paid_at IS 'When the payment was attempted (UTC).';
COMMENT ON COLUMN payments.amount_cents IS 'Amount in US cents.';
COMMENT ON COLUMN payments.method IS 'card, ach or wire.';
COMMENT ON COLUMN payments.status IS 'succeeded or failed. Revenue collected means succeeded payments.';

COMMENT ON TABLE refunds IS 'Refunds issued against successful payments.';
COMMENT ON COLUMN refunds.refund_id IS 'Primary key.';
COMMENT ON COLUMN refunds.payment_id IS 'Payment refunded (payments.payment_id).';
COMMENT ON COLUMN refunds.refunded_at IS 'When the refund was issued (UTC).';
COMMENT ON COLUMN refunds.amount_cents IS 'Refunded amount in US cents.';
COMMENT ON COLUMN refunds.reason IS 'duplicate_charge, service_issue, customer_request, fraud or other.';

COMMENT ON TABLE support_agents IS 'Relay''s own customer support staff.';
COMMENT ON COLUMN support_agents.agent_id IS 'Primary key.';
COMMENT ON COLUMN support_agents.full_name IS 'Agent full name.';
COMMENT ON COLUMN support_agents.team IS 'Support team: Tier1, Tier2 or Billing.';
COMMENT ON COLUMN support_agents.hired_date IS 'Date the agent was hired.';
COMMENT ON COLUMN support_agents.is_active IS 'False if the agent left the company.';

COMMENT ON TABLE tickets IS 'Support tickets opened by customers.';
COMMENT ON COLUMN tickets.ticket_id IS 'Primary key.';
COMMENT ON COLUMN tickets.customer_id IS 'Company that opened the ticket (customers.customer_id).';
COMMENT ON COLUMN tickets.agent_id IS 'Assigned support agent (support_agents.agent_id).';
COMMENT ON COLUMN tickets.channel IS 'How the ticket came in: email, chat, phone or web.';
COMMENT ON COLUMN tickets.category IS 'billing, bug, how_to, feature_request or account.';
COMMENT ON COLUMN tickets.priority IS 'low, normal, high or urgent.';
COMMENT ON COLUMN tickets.status IS 'open, pending, solved or closed.';
COMMENT ON COLUMN tickets.created_at IS 'When the ticket was opened (UTC).';
COMMENT ON COLUMN tickets.first_response_at IS 'When an agent first replied (UTC); NULL if no reply yet.';
COMMENT ON COLUMN tickets.resolved_at IS 'When the ticket was resolved (UTC); NULL if not resolved.';
COMMENT ON COLUMN tickets.csat IS 'Customer satisfaction score 1 (worst) to 5 (best); NULL if the customer did not rate.';

COMMENT ON TABLE ticket_messages IS 'Messages exchanged inside a ticket.';
COMMENT ON COLUMN ticket_messages.message_id IS 'Primary key.';
COMMENT ON COLUMN ticket_messages.ticket_id IS 'Ticket the message belongs to (tickets.ticket_id).';
COMMENT ON COLUMN ticket_messages.sender_type IS 'customer or agent.';
COMMENT ON COLUMN ticket_messages.sent_at IS 'When the message was sent (UTC).';
COMMENT ON COLUMN ticket_messages.word_count IS 'Length of the message in words.';

COMMENT ON TABLE product_events IS 'Product usage events: which features users touch.';
COMMENT ON COLUMN product_events.event_id IS 'Primary key.';
COMMENT ON COLUMN product_events.customer_id IS 'Company of the user (customers.customer_id).';
COMMENT ON COLUMN product_events.user_id IS 'User who triggered the event (users.user_id).';
COMMENT ON COLUMN product_events.feature IS 'dashboard, reports, automations, integrations, api, mobile_app or knowledge_base.';
COMMENT ON COLUMN product_events.event_type IS 'view, create, export or share.';
COMMENT ON COLUMN product_events.occurred_at IS 'When the event happened (UTC).';

-- Read-only role used by the agent for everything it executes.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'copilot_ro') THEN
        CREATE ROLE copilot_ro LOGIN PASSWORD 'copilot_ro';
    END IF;
END $$;
ALTER ROLE copilot_ro SET default_transaction_read_only = on;
ALTER ROLE copilot_ro SET statement_timeout = '5s';
ALTER ROLE copilot_ro SET search_path = app;
ALTER ROLE copilot_ro SET timezone = 'UTC';
REVOKE ALL ON SCHEMA public FROM copilot_ro;
GRANT USAGE ON SCHEMA app TO copilot_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA app TO copilot_ro;
