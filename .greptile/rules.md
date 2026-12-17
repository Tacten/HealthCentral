# Review conventions — Frappe Healthcare

This app is a Frappe/ERPNext app. Review against how the framework actually works,
not against generic Python/JS advice.

## The rule corpus is in this repo — use it

The specification you review against lives in `.agents/skills/`. Do not review from
memory of "Frappe best practice"; these files are the spec.

| Skill | Read it for |
|---|---|
| `.agents/skills/frappe-code-review/SKILL.md` | the PR review checklist — correctness, security, performance, API design, testing |
| `.agents/skills/code-style/SKILL.md` | readability, function and file size, helper ordering, comments |
| `.agents/skills/frappe-app-dev/SKILL.md` | the correct way to build a DocType, controller, whitelisted API, job, patch |
| `.agents/skills/technical-writing/SKILL.md` | commit titles, PR descriptions, release notes |
| `.agents/skills/deep-app-audit/` | 144 numbered defect rules, catalogued below |

### How to use a numbered rule

Each rule in the catalogue below has an id and lives at
`.agents/skills/deep-app-audit/<track>/<category>/<id>-*.md`, where `S-` ids are under
`security/` and `Q-` ids are under `quality/`. For example `S-A02` is
`.agents/skills/deep-app-audit/security/A-authorization/A02-*.md`.

Before you raise a finding against one of these rules:

1. **Open the rule file.** Every file has a `## Bad`, a `## Good`, and a `## Confirm`
   section. `## Confirm` lists the conditions that make the pattern *not* a finding —
   an existing lock, a unique index, a framework guard. Check them against the diff.
2. **Cite the id** in the comment, e.g. "`Q-B05` — check-then-insert is a race".
3. **Say what the fix is**, taking it from the rule's `## Good` block.

Do not raise a finding you cannot tie to a rule file or to the checklist skills, unless
it is a plain bug in the diff.

Background in `.agents/skills/deep-app-audit/quality/mechanisms/` (`M01`–`M58`) explains
how a framework mechanism works. It is reference, not a rule — never cite it as a finding.

## Scope: what is worth a comment

Review the diff. Pre-existing problems in untouched lines are out of scope unless the
diff makes them reachable or worse. Prefer a few findings that would fail a careful
reviewer over a long list of style notes.

## Healthcare-specific rules not in the corpus

- Never commit real patient data: no patient names, MRNs, phone numbers, diagnoses, or
  document contents in fixtures, tests, demo data, comments, or log messages. This
  includes `frappe.log_error`, `print`, and user-facing error strings. `S-I04` covers
  PII generically; in this app treat every patient-linked field as PHI.
- Use `frappe._("...")` for every user-facing string. Never concatenate translated
  strings; use placeholders inside the translated text.
- No business logic in client scripts. Client code may improve UX (filters, defaults,
  visibility); any rule that affects stored data must also exist server-side.
- New non-trivial server logic needs a test in the DocType's `test_*.py`. Tests must
  build their own fixtures and must not depend on site data.

## Rule catalogue

### security — `.agents/skills/deep-app-audit/security/`


**A-authorization/**

- `S-A01` Whitelisted method authorization
- `S-A02` IDOR / BOLA: object identity from the request
- `S-A03` Client-settable permission-bypass parameters
- `S-A04` Guest endpoint surface and rate limiting
- `S-A05` Role and permission model drift
- `S-A06` Permission query conditions and `has_permission` hooks
- `S-A07` Child table and linked-doctype permission
- `S-A08` Privilege escalation paths
- `S-A09` REST API vs Desk parity
- `S-A10` Realtime / SocketIO authorization
- `S-A11` Sharing, assignment, follow, and notification side-channels
- `S-A12` Web Form, portal, and web view authorization
- `S-A13` Report and query-report authorization
- `S-A14` Controller methods that write behind a read check

**B-injection/**

- `S-B01` SQL injection: string-built queries, unparameterisable components, second order
- `S-B02` Injection via untyped parameters into the ORM
- `S-B03` Query Builder misuse
- `S-B04` Multi-statement execution and SQL file primitives
- `S-B05` Server-Side Template Injection
- `S-B06` Jinja sandbox escape and dangerous template globals
- `S-B07` `safe_exec` / `safe_eval` / Server Script sandbox
- `S-B08` Command and shell injection
- `S-B09` Dynamic dispatch: arbitrary callable from the request
- `S-B10` Header, log, LDAP, Redis injection and unsafe deserialization

**C-xss-client/**

- `S-C01` Stored XSS via document fields
- `S-C02` Unsafe HTML sinks and Desk DOM XSS
- `S-C03` Sanitizer bypasses
- `S-C04` Untrusted iframes, SVG, and served HTML
- `S-C05` CSRF and unsafe-method semantics

**D-auth-identity/**

- `S-D01` Login and session handling
- `S-D02` Password reset flow
- `S-D03` Two-factor authentication
- `S-D04` OAuth 2.0 / OIDC / SSO
- `S-D05` User enumeration and side-channel oracles
- `S-D06` HMAC, signed URLs, and verified commands
- `S-D07` API key and token handling
- `S-D08` Impersonation and `set_user`

**E-files-paths/**

- `S-E01` Path traversal on read and write
- `S-E02` File upload validation
- `S-E03` File privacy defaults and access control
- `S-E04` Static file serving

**F-ssrf-outbound/**

- `S-F01` Server-Side Request Forgery and outbound TLS
- `S-F02` Trusting client-supplied headers
- `S-F03` Open redirect

**G-crypto-secrets/**

- `S-G01` Secret storage
- `S-G02` Secrets in logs, errors, and responses
- `S-G03` Weak randomness and secret generation
- `S-G04` Roll-your-own crypto and weak primitives

**H-business-logic/**

- `S-H01` Mass assignment / over-posting
- `S-H02` Workflow and document-state bypass
- `S-H03` Financial and quantity validation
- `S-H04` Race conditions and idempotency
- `S-H05` Multi-tenancy, company, and team scoping

**I-info-disclosure/**

- `S-I01` Over-fetching helper endpoints
- `S-I02` Metadata, system-information, and error leaks
- `S-I03` Search and link-field leaks
- `S-I04` PII exposure

**J-email-messaging/**

- `S-J01` Recipient control and outbound spoofing
- `S-J02` Inbound email trust
- `S-J03` Communication and comment permission

**K-dos-abuse/**

- `S-K01` Resource exhaustion
- `S-K02` Background job and scheduler abuse

**L-supply-chain/**

- `S-L01` Python dependency CVEs
- `S-L02` JavaScript dependency CVEs

**checks/**

- `S-P01` Endpoint hardening coverage
- `S-P02` Invariant diffs: guest endpoints, sandbox globals, DocType permissions
- `S-P03` Clickjacking, CSP, and security headers
- `S-P04` Version pinning and integrity
- `S-P05` CI/CD and repository hygiene

### quality — `.agents/skills/deep-app-audit/quality/`


**A-customization/**

- `Q-A01` Do not replace a framework or app function at import time
- `Q-A02` An overriding controller subclasses the original and calls `super()`
- `Q-A03` Use `extend_doctype_class` when the app only adds behaviour
- `Q-A04` Use `regional_overrides` before a controller override
- `Q-A05` An overridden whitelisted method keeps the signature and only changes RPC callers
- `Q-A06` Attach business logic to the transaction, not to the ledger entry it creates
- `Q-A07` Reuse the DocType the stack already models
- `Q-A08` Create the Custom Fields the app's logic reads in code, not as fixtures
- `Q-A09` A fixture is force-imported on every migrate. Export only records the app owns
- `Q-A10` Remove the app's Custom Fields and Property Setters on uninstall
- `Q-A11` Declare hard dependencies in `required_apps`. Guard optional ones
- `Q-A12` Pin nothing the framework owns. Branch per framework major
- `Q-A13` Every module the app imports at load must be declared and present
- `Q-A14` Every dotted path in `hooks.py` and `patches.txt` must resolve
- `Q-A15` A `scheduler_events` method path is stored state, not only code
- `Q-A16` Give every Custom Field a name that no other app can choose
- `Q-A17` Do not unset `reqd` or `read_only` on a standard field
- `Q-A18` Before you make a standard field mandatory or hidden, find every writer
- `Q-A19` Keep the added columns inside the database row size limit
- `Q-A20` A rule that must always hold does not live in a Client Script
- `Q-A22` Ship an app's logic as app code, not as a Server Script record
- `Q-A24` A `hooks.py` value is static data, computed once per process
- `Q-A25` A hook handler accepts every argument the call site passes
- `Q-A26` A hook handler returns what the call site expects
- `Q-A27` A handler for a last-wins hook must yield to the apps it does not own
- `Q-A28` A permission hook can only narrow a result, and only where the framework reads it
- `Q-A29` A Virtual DocType controller implements every method the framework calls
- `Q-A30` Do not ship code for a DocType created with `custom=1`
- `Q-A31` Set the app's print format as the default with a Property Setter on install
- `Q-A32` A template reads data. Logic belongs in a `jinja` hook method
- `Q-A33` Register per-company setup DocTypes in `company_data_to_be_ignored`
- `Q-A34` A DocType that posts GL entries carries the accounting dimensions
- `Q-A35` `ignore_links_on_delete` and `auto_cancel_exempted_doctypes` are for log-like DocTypes
- `Q-A38` Every `frappe.call` target resolves to a whitelisted method that still exists
- `Q-A39` A `before_install` hook must not return a value
- `Q-A40` Ship a report, print format, or web form as a standard file in the app
- `Q-A41` Never write a ledger row directly. Write the transaction that owns it

**B-correctness/**

- `Q-B01` Do not commit or roll back inside document lifecycle code
- `Q-B02` Own the rollback when you catch an exception
- `Q-B03` Keep schema statements out of a transaction that holds writes
- `Q-B04` Enqueue a job after commit when it reads what the request wrote
- `Q-B05` Check then insert is a race. Enforce uniqueness in the database
- `Q-B06` Lock the rows you are about to change, and lock the children with the parent
- `Q-B07` Take locks in the same order in every transaction
- `Q-B08` Give a repeatable endpoint or job a deduplication key
- `Q-B09` A computed field must be a function of stored input, not of itself
- `Q-B10` Rebuild a generated child table instead of appending to it
- `Q-B11` A patch must produce the same result when it runs twice
- `Q-B12` Reload the DocType before a patch reads a field the same release adds
- `Q-B13` Ship a data patch with a schema change that existing rows cannot satisfy
- `Q-B16` Treat every database read as possibly empty
- `Q-B17` Coerce a value where it enters the system
- `Q-B18` Compare money and quantity at the precision of the field
- `Q-B19` Compare dates as dates, and derive a period from the document date
- `Q-B20` Read and write a Single DocType with the single-value API
- `Q-B21` A destructive database call must carry a filter that cannot be empty
- `Q-B25` One owner writes a status field
- `Q-B26` Update every dependent record on rename, cancel and delete
- `Q-B27` Change a child row through its parent
- `Q-B28` A write that bypasses the ORM runs no validation and no event
- `Q-B29` A change made after the write step needs `db_set`
- `Q-B31` Lifecycle code must not read request state
- `Q-B32` A handler must not depend on the run order of another handler
- `Q-B33` Use a lifecycle method name the framework calls
- `Q-B34` Validate an update after submit, and do not allow one on a field with ledger meaning
- `Q-B35` A validation must run in every path that can change the data it protects
- `Q-B36` Filter a submittable doctype by docstatus
- `Q-B37` Give every ordered query a tie-breaker, and state the order you depend on
- `Q-B40` An optional step must not fail the main flow, and a swallowed failure must be logged
- `Q-B42` A template must render when a value is missing
- `Q-B43` Clear the document cache after a write that bypasses the ORM
- `Q-B44` Do not keep site or request state at module or class scope
- `Q-B45` Refresh the field after code changes `frm.doc`

**checks/**

- `Q-K01` Override methods that duplicate the core method
- `Q-K02` Framework surface breakage
