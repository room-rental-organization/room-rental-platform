# Security controls and remaining risks

## Controls in place

- Passwords use the application's recommended password hashing implementation.
- Access tokens are signed with HS256, expire after the configured short lifetime,
  and require a configured secret. Authentication failures use a generic response.
- Backend dependencies enforce account state, role membership, administrator
  permissions, and resource ownership; frontend role checks are only navigation
  aids.
- Verification evidence is size-limited, signature-checked, encrypted before
  storage, restricted to authorized reviewers, and subject to the configured
  evidence retention period. Successful reviewer access is recorded.
- Listing-photo uploads enforce a 10 MB limit, an image MIME allowlist, and a
  matching JPEG, PNG, or WebP file signature.
- Reporting, rental-interest, and verification submissions have per-user limits.
- Responses include a generated or validated request ID and standard
  content-sniffing, frame, referrer, and permissions-policy headers. CORS exposes
  the request ID for configured origins.
- `security_audit_events` records actor, role, action, resource, outcome, reason,
  timestamp, and request ID. Domain changes and their audit records are written
  in the same database transaction. Reasons are normalized and common token,
  email, and phone/number patterns are redacted.
- Audit reads require the backend `audit.read` permission. ORM update/delete
  operations are blocked, and PostgreSQL has a trigger that rejects row updates
  and deletes. The application exposes no audit mutation endpoint.

## Access and retention policy

Only administrators with `audit.read` may query the audit log. Grant that
permission only to staff who need it for operations, security, or compliance.
Audit queries are filtered and paginated; do not export the log to ordinary
user-facing APIs or include credentials, document contents, private message
content, or unnecessary personal information in reasons.

Proposed retention is 24 months from event time, extended only for documented
legal holds or active investigations. This duration needs compliance approval
before production adoption. The current schema is append-only and has no
automated retention purge; records are currently retained indefinitely. Any
future retention job must use a reviewed privileged database procedure, preserve
legal holds, and itself produce an independently retained record of the purge.

## Remaining risks and deployment work

- There is no global API, login, or IP-based rate limiter. Existing limits apply
  to selected authenticated submission workflows only. Configure shared
  rate-limiting at the deployment edge or use a shared durable store for login,
  OTP, and unauthenticated endpoints. Do not rely on process-local counters in
  a multi-worker deployment.
- Access tokens cannot currently be revoked before expiry. Keep their lifetime
  short and ensure secret rotation is operationally supported; add revocation
  or refresh-token handling only with a defined session lifecycle.
- `users.phone_no` remains plaintext. Restrict database and administrative
  access, and plan a dedicated encrypted-storage plus keyed-lookup migration
  before claiming encryption at rest for this field.
- Audit immutability is enforced by the application and PostgreSQL trigger, but
  a database owner can alter schema or disable the trigger. Restrict production
  database-owner credentials and use separately controlled backups.
- Security audit events are operational records, not tamper-proof external
  attestations. Protect database credentials and monitor privileged database
  changes through the deployment provider.
- The repository does not define the production proxy, worker count, or shared
  cache. Validate TLS termination, request-size limits, edge throttling, secret
  rotation, backup access, and retention enforcement in the actual deployment.
