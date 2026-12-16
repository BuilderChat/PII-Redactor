# PII-Redactor Codebase Map

Verified from local repo: 2026-09-01
Repo path: `/Users/laptop1/Documents/Business/BuilderChatDocuments/Coding/Dash/CentralApp+Redactor/PII-Redactor`
Status: Current source map for the PII-Redactor repo. Runtime deployment details are tracked separately in `../BuilderChat_Documentation/SERVER_RUNTIME_MAP.md` and `../BuilderChat_Documentation/AUDIT_RECONCILIATION_BACKLOG.md`.

Audit note as of 2026-09-01: the earlier mismatch where prod Redactor health reported healthy persistence while inspected PROD lacked `public.pii_vault_snapshots` was traced to server-side `.env.prod` pointing `PII_REDACTOR_SUPABASE_URL` and service-role credentials at the DEV Supabase project. The operator corrected `.env.prod` to target PROD and redeployed prod Redactor through the deploy script; health now reports commit `65cbe19`, `persistence_mode=internal:supabase`, `persistence_status=healthy`, and first post-correction persistence success at `2026-09-01T13:55:05.918370Z`. PROD table-row evidence from real 2026-09-01 activity confirmed encrypted `pii_vault_snapshots` rows with `key_version=v1`, future `expires_at` timestamps, and AES-GCM payload fields rather than plaintext replacements. Code confirms that internal Supabase persistence expects the configured table, uses Supabase REST/service-role credentials, stores encrypted scoped payloads, surfaces persistence health/errors, and treats TTL as logical expiry rather than physical row deletion. Remaining work is to move the table SQL from README-only setup into a formal migration/source-of-truth process.

## System Purpose

SMS contact replies (2026-10-23 source): the canonical engine handles a capitalized
single name following a leading email/phone when an actual name request applies,
using the existing prompted parser/allowlist guards. Unspaced hyphenated names
remain one value, while spaced/explicit aliases retain their behavior. Cancellation/
control words and question starters are excluded from the affected inferred-name
paths. API shape, persistence and failure policy are unchanged. CentralApp's live
SMS context reader is a separate companion change; see
[`docs/SMS_CONTACT_REPLY_CONTEXT.md`](docs/SMS_CONTACT_REPLY_CONTEXT.md) for limits,
offline evidence and ordered DEV rollout. No server acceptance is implied.

Supabase grant review (2026-10-20 source): `src/persistence.py` uses the Data API
with `service_role` for vault save/upsert, load and delete. Existing table grants
survive the October 30, 2026 default-grant change, but newly created/recreated
tables need explicit service-role CRUD privileges. The [README setup](README.md#supabase-persistence-guidance)
now includes that grant and links DEV/PROD checks. Formal Redactor-owned schema
migrations remain outstanding; this source review does not verify live grants
or change RLS, project settings or deployed persistence.

Business collection update (2026-10-15 source): `src/business_reply_context.py`
recognizes the current company, website, role, or assessment-subject question and
returns narrow business-value ranges. The engine removes only new inferred name
spans contained by those ranges, retaining scoped replacements, personal-name
corrections, explicit pending-name metadata, and email/phone protection. Contracted
introductions such as `name’s Avery` identify the value instead of tokenizing the
label. Live redaction and transcript replay share this behavior without an API or
CentralApp change. See `docs/BUSINESS_REPLY_CONTEXT.md` for limits, regression
coverage, and DEV acceptance steps; this does not establish server deployment.

Name parsing update (2026-11-25 source): explicit first-name, surname, and
full-name questions in Portuguese, French, Spanish, German, Italian, and Dutch
reuse the prompted reply parser. Canonical pending name fields can supply the
type for a standalone reply. Localized refusals and exact scoped allowlist
replies stay visible. The English parser also handles three bounded reply
continuations and standalone introductions in the form `Hi, Avery here`.
A bare possible surname correction following the matching name confirmation
and optional phone prompt uses a new surname token for an unrelated value,
so the original binding remains available. Live redaction and transcript
replay share these rules.

Bound name replies: after an explicit name prompt, a short answer can supply
the requested component alongside the other component already in the same
vault. After a surname or phone prompt, a short apology and correction with a
bound surname can supply an additional surname component. The existing binding
keeps its original value. A delayed standalone surname after a phone prompt can
use an existing pending surname field. The phone prompt alone adds no evidence.

Prompted given-name choices can use `and`, `or`, `&`, `+`, or `/`, with an
optional shared surname. A direct first-name clarification can supersede a
surname token for the same value on the current reply while preserving the
prior vault binding. Scoped non-name terms still apply.

Prompted full-name replies support a short `I go by` suffix. Explicit middle
name clauses support a following `Call me` preference. A preferred name that
matches the middle name reuses the middle-name binding, and a distinct alias
uses the existing first-name token convention. These rules do not infer a
preferred name from generic callback prose.

Short Portuguese channel choices such as `Por WhatsApp` stay visible after a
contact-channel question, including when a prior turn incorrectly registered
one of the words as a name. Contact values still use the usual detectors.

Community manager contact offers can supply context for a corroborated
three-part name when the job title is the only location cue. The existing
name parser still validates the reply. Location and plan questions, scoped
non-name matches, and plan codes retain their existing protections.

A standalone multi-word region followed by `Beyond` or `and Beyond` stays
visible without a scoped allowlist. Direct name prompts and explicit
self-identification still use the name parser.

The name parser applies the same checks to ambiguous introductions such as
`I am` and `this is` after punctuation with or without a following space.
Without a name request, a short introduction can use known given-name evidence
when capitalization is absent. Ordinary buying statements and complaints in
these forms stay visible and do not create vault bindings.

At the start of a visitor message, straight and curly `I'm`, `Hey, it's
... here`, and `Hi, ... here` openers can identify a capitalized name at a sentence boundary.
These weaker cues require name-gazetteer evidence and honor scoped non-name
terms. `My name is` continues through the explicit introduction parser.

Name suffixes (2026-11-26 source): the two-person reply parser includes a
recognized suffix in the surname token. A scoped non-name entry such as a
registered floor plan stays visible when the whole label matches or its base
has a single typo with the suffix intact. In a coordinated reply to a first-name
prompt, the parser can preserve that label and still redact a corroborated name.

Contact-signature update (2026-11-26 source): after a phone prompt the Redactor
supports bounded phone-label, ellipsis, and text-preference signatures. A
mailing line followed by a phone, a closing sign-off with an email, or a
professional affiliation followed by a property question can also supply a
name boundary. These rules require corroborating name evidence and honor
scoped non-name terms. Their contact anchors accept a raw contact value or
an existing token bound in the same vault. Mailing lines supply context
only, and the detector preserves the address and affiliation text.

A follow-up offer by text, phone, or email can anchor a compact reply with a
corroborated name and contact details. The reply can start with a short courtesy
phrase. A contact placeholder normally needs a binding in the same conversation
vault. After the offer, a courtesy-prefixed name followed by a single unbound
phone placeholder can still supply the corroborated name. The placeholder stays
as written without a new phone binding. Scoped non-name terms stay visible.

After a direct first-name question, a short apology or correction can pair a
recognized phone number or email with a corroborated single first name. A
contact placeholder in that reply must already resolve in the same vault.
The same question can receive a corroborated full name followed by a short
`my email is` clause. The Redactor captures the surname and keeps the email
clause intact, using normal email detection or an existing vault binding.

The general phone scan treats explicit dollar amounts and comma-grouped amounts
after a budget label as boundaries. It also recognizes space-grouped amounts
when a phone follows a currency marker or budget amount. It scans both sides
so digits from the price cannot become part of a neighboring phone token.
It recognizes `+52` with ten national digits, including Mexican 2-4-4 and 3-3-4
groupings. Bare compact `52`-prefixed numbers need a phone label, a direct phone
question, or an existing vault binding. The scan preserves compact 12-digit
values following a property ID, listing ID, or MLS label.

Prompted name reply update (2026-11-25 source): the Redactor handles a surname
introduced after a thank-you, a corroborated first name before or after a short
thank-you in response to a first-name question,
and a two-part name followed by a bounded lot-inventory request. A first
name before a spaced email uses the email span already accepted by the
contact detector. These rules preserve the follow-up text and existing
scoped non-name terms.

First- and full-name questions preserve an exact scoped property reply. Short
scheduling replies such as `Tomorrow, please` stay visible after surname
questions. Prompted personal suffixes stay with the surname. Explicit client
names use third-party tokens. Compact contact replies can include a short phone
label, and a courtesy prefix can support a known lowercase given name.

Email detection update (2026-11-25 source): after an assistant email request
or acknowledgement, the Redactor accepts a bounded email reply with
horizontal whitespace after `@`. It masks the full submitted span and
removes only the gap from the stored email value. A domain typo keeps its
original spelling. The existing email detector still handles compact
addresses and the separate prompted local-part recovery rules.

Third-party name detection update (2026-11-25 source): bounded clauses naming
an appraiser's clients, former owners, a buyer, or a visitor's realtor use
`<pn_#>` tokens. Third-person name questions and registration requests can
disambiguate a bounded reply. A coordinated pair uses one token for each
written component, including a shared surname written once. In mixed-role
messages, a separate brokerage signature may supply the chatting realtor's
`<fn_#>` and `<ln_#>`. Known place and business terms remain visible. The
third-party bindings are available to rehydration and transcript audit.

Signature detection update (2026-11-25 source): the packaged
`name_gazetteer.json` corroborates a two-part name in a bounded brokerage
sign-off, a phone reply following a phone prompt, or an email followed by a
name and a personal clause. The email shape requires a preceding email
prompt or a matching email local part. A match in either name list can
corroborate the pair. An exact city, community, or business match in the
client and assistant allowlist excludes the pair from this rule. Explicit
introductions use their existing detection path. The gazetteer is loaded
locally and cached per process. Live redaction and transcript audit use the
same rules and scoped allowlist.

Phone detection update (2026-11-25 source): standalone three-three-four replies
with an en dash are recognized after a phone prompt. The international rule
recognizes a Brazilian `+55` mobile number in the grouped `+55 AA 9NNNN-NNNN`
form next to a WhatsApp label. It tokenizes the entire number, including the
country code, and recognizes exact repeats within the same vault. Both rules
apply to live redaction and transcript replay. The general phone pattern keeps
its existing behavior.

Name parsing update (2026-11-18 source): prompted first-name/surname assertions
accept a whitespace-only connector, e.g. `Avery last name is shareef`. The older
name-before-label parser defers when the label continues with `is`, preventing
an incorrect surname binding on the leading first name. Bare reversed shorthand
remains supported. See `docs/PROMPTED_NAME_SURNAME_ASSERTIONS.md` for tests,
limits and DEV checks. No deployment has been verified.

Name parsing update (2026-11-17 source): the directive-recipient pattern now
accepts bare team/salesperson/representative and related recipient forms without
an article, preventing `Yes, Have Team email : ...` from issuing false fn/ln
bindings. The acknowledgment and channel-wrapper parsers share this guard;
actual personal introductions and contact channels stay protected. See
`docs/AFFIRMATIVE_CONTACT_DIRECTIVES.md` for coverage and DEV checks. No
response-side monitoring or deployment was performed.

Name parsing update (2026-11-12 source): a standalone direction word after a
last-name request receives ln before generic word/geography exclusions. This
disambiguates surnames such as West and North, including exact-word allowlist
collisions, without changing multiword location replies or first-name parsing.
See `docs/DIRECTIONAL_SURNAMES.md` for validation, limits and DEV acceptance.
Deployment has not been verified.

Name parsing update (2026-11-11 source): a bounded email-confirmation plus
surname-label reply such as `correct email last name doyon` now captures the
surname without requiring `is`. The whole reply must match the confirmation,
label and single surname shape; existing surname filters/allowlists remain active.
See `docs/CONFIRMED_EMAIL_SURNAME.md` for limits, regression coverage and DEV
acceptance. Deployment has not been verified.

Name parsing update (2026-11-04 source): channel-labelled replies such as
`phone- Avery Doyon- [number]` capture the intervening two-part name only with
a matching real contact value and separators, reusing name/contact filters.
Prompted short apology answers such as `Sorry. Avery` preserve the prefix and
capture the answer; punctuation-only surname endings retain ln instead of
falling through to generic fn detection. Live and audit replay share the rules.
See `docs/CHANNEL_NAMES_AND_APOLOGY_REPLIES.md` for limits and DEV verification;
deployment has not been verified.

Name parsing update (2026-10-29 source): the acknowledgment-plus-contact name
detector rejects leading directives such as `sure have her text me`, using a
bounded verb/recipient pattern rather than global name exclusions or whole-turn
suppression. Phone/email detection, explicit introductions and existing scoped
names remain active. See `docs/AFFIRMATIVE_CONTACT_DIRECTIVES.md` for coverage,
limits and DEV checks. No deployment has been verified.

Name parsing update (2026-10-28 source): first/full-name replies can include a
narrow immediate callback request after a leading two-part name, with optional
punctuation. Only the name is tokenized; existing scoped community allowlists,
location filters, known business titles and housing phrases remain protected.
The full-name tail uses prefix-adjusted offsets. See
`docs/PROMPTED_NAME_CALLBACK_TAIL.md` for limits, allowlist wiring and DEV checks.
Deployment is unverified.

Name parsing update (2026-10-27 source): a prompted single-word surname followed
by sentence punctuation and `with thanks`, `thanks`, or `thank you` is captured
before multiword guards reject the courtesy text. Lowercase, Unicode and joined
surname values retain existing blocked-word/allowlist checks. Only the surname
is captured; contact detection and follow-up prose remain active. Live detection
and audit replay share this rule. See `docs/PROMPTED_SURNAME_COURTESY_TAIL.md` for
validation and DEV acceptance; deployment has not been verified.

Name parsing update (2026-10-21 source): first/full/last-name replies such as
`Victor and last name is Doyon` capture the leading first name when an immediate
connector precedes a validated surname assertion. This runs before last-name
courtesy/fallback parsing to avoid assigning ln to the leading first name;
repeated identical surname values stay ln without inventing fn evidence.
Keyed name values stop before
another name label, keeping `First name is Victor and last name is Doyon` as
separate fn/ln evidence. Live detection and transcript replay share the fix;
see `docs/PROMPTED_NAME_SURNAME_ASSERTIONS.md` for limits and DEV verification.
Local validation does not establish deployment or repair existing records.

Name parsing update (2026-10-09 source): prompted last-name replies with a courtesy
prefix followed by the already captured first name now continue to surname parsing.
An anchored, capitalized shared-surname reply to a first/full-name request supports
`<fn_1> and <fn_2> <ln_1>` with a clean punctuation-only tail, existing non-name
filters, and runtime allowlists. This protects both first names without asserting
a surname for the first person. Transcript replay regressions include courtesy
prose, property phrases, household association, and allowlisted-place controls.
The audit invalid-input response retains HTTP 422 using the dependency-compatible
status constant. Deployment acceptance and ordered probes are tracked in
`../BuilderChat_Documentation/LAST_NAME_PROPAGATION_ROLLOUT.md`.

PII-Redactor is a middleware-first FastAPI service that redacts sensitive user-provided values before conversational text reaches an LLM, then rehydrates scoped placeholder tokens in model output before text is shown to end users.

Confirmed current scope from repo docs and code:

- Mandatory entity families: names, email, phone.
- Token format: `<fn_#>`, `<mn1_#>`, `<mn2_#>`, `<ln_#>`, `<em_#>`, `<ph_#>`, `<pn_#>`.
- Isolation key: `thread_id + session_id + visitor_id + client_id + assistant_id`.
- API surface: REST only.
- Detection mode: built-in deterministic rules.
- Default failure policy: fail closed, with per-request `failure_mode` override.

## Runtime Entry Point

Confirmed from repo:

- `src/server.py` constructs `FastAPI(title="PII Redactor", version="0.1.0")`.
- Settings are loaded at import/startup through `src/config.py`.
- Logging is configured at startup through `src/logging_config.py`.
- Persistence backend is selected at startup through `build_vault_store(settings)`.
- `LocalAllowlistCache` is initialized at startup when enabled.
- `PIIMiddleware` is the central runtime orchestrator.
- Startup fails closed when required persistence or required detector configuration is invalid.

Confirmed Docker entry point:

```text
uvicorn src.server:app --host 0.0.0.0 --port 8081 --workers 1
```

Confirmed local development entry point:

```text
uvicorn src.server:app --host 0.0.0.0 --port 8000 --reload
```

## HTTP API

Confirmed from `src/server.py`:

- `POST /redact`
  - Requires API key unless disabled by configuration.
  - Accepts scoped raw user message plus optional canonical pending-name field identifiers for narrow one-word replies during active contact collection.
  - Calls `PIIMiddleware.process_inbound`.
  - Returns redacted text, active user index, and optionally raw replacements only when both request and server config allow it.
  - Returns `503` when saturated or unexpectedly unavailable.

- `POST /rehydrate`
  - Requires API key unless disabled by configuration.
  - Accepts scoped LLM response text.
  - Calls `PIIMiddleware.process_outbound`.
  - Returns clean text plus placeholder repair diagnostics.
  - Returns `503` when saturated or unexpectedly unavailable.

- `POST /session/end`
  - Requires API key unless disabled by configuration.
  - Ends/removes a scoped vault.
  - Returns `vault_destroyed` or `session_not_found`.

- `POST /allowlist/refresh`
  - Requires API key unless disabled by configuration.
  - Requires local allowlist cache to be enabled.
  - Accepts direct terms and/or selector-based extraction from JSON payloads.
  - Refreshes a per-client/per-assistant non-name allowlist cache.
  - Returns cache metadata including changed status, content hash, source version, and cache file.

- `POST /audit/transcript`
  - Requires API key unless disabled by configuration.
  - Sequentially replays bounded assistant/user turns, including optional per-user-turn pending-name field identifiers, through the canonical engine in a fresh, non-persisted vault.
  - Merges request and cached per-client/per-assistant non-name allowlists.
  - Returns tokenized user turns and per-turn replacement evidence for trusted provenance checks.
  - Returns `422` for invalid/over-limit input, `503` when saturated, and `504` on timeout.

- `GET /health`
  - Does not require API key in current code.
  - Returns detector, concurrency, persistence, queue, cache, scope, and performance health metadata.
  - Includes `REDACTOR_COMMIT` from environment when present.

## Runtime Modules

- `src/server.py`
  - FastAPI app, API key guard, endpoint definitions, startup validation, health response assembly, and endpoint-level exception handling.

- `src/config.py`
  - Environment-backed settings loader.
  - Loads `.env` from repo root by default outside pytest unless `PII_REDACTOR_LOAD_DOTENV=false`.
  - Owns API key, failure policy, concurrency limits, persistence settings, Supabase settings, logging settings, vault limits, and allowlist cache settings.

- `src/middleware.py`
  - Central request orchestration.
  - Owns inbound redaction, outbound rehydration, vault lifecycle, active scope cache, endpoint concurrency limits, persistence queueing, persistence degraded policy, fail-open/fail-closed behavior, recovery cooldowns, and runtime health counters.

- `src/pii_engine.py`
  - Detection, redaction, token assignment support, rehydration support, placeholder repair, deterministic name/email/phone heuristics.

- `src/pii_vault.py`
  - Scoped token/value storage and snapshot serialization.

- `src/transcript_replay.py`
  - Bounded sequential replay using the actual preceding assistant turn and one fresh vault per transcript.

- `src/transcript_audit.py`
  - Isolated audit executor with dedicated concurrency, acquisition timeout, execution timeout, and health counters.
  - Does not create, persist, mutate, or clean up live middleware scopes.

- `src/persistence.py`
  - Persistence selector and store implementations.
  - Supported modes: `none`, `internal`, `external`.
  - Internal implementation supports Supabase-backed encrypted vault snapshots.
  - External implementation loads an injected/factory-backed store.

- `src/allowlist_cache.py`
  - Local per-assistant non-name allowlist cache.
  - Supports selector-based term extraction from JSON payloads.
  - Uses atomic snapshot writes and content hashes to avoid unnecessary rewrites.

- `src/logging_config.py`
  - Shared logging setup for JSON/text formats, environment/app role fields, request/client/assistant context, and Uvicorn access-log suppression.

- `src/schemas.py`
  - Pydantic request/response contracts for all endpoints, including health payload and request failure-mode resolution.

- `src/types.py`
  - Shared scope model used to isolate vaults and request state.

## Runtime Configuration

Confirmed from `src/config.py` and README:

- API key:
  - `PII_REDACTOR_API_KEY`
  - `PII_REDACTOR_API_KEY_SHA256`
  - `PII_REDACTOR_REQUIRE_API_KEY` defaults true.

- Failure policy:
  - `PII_REDACTOR_FAIL_CLOSED_DEFAULT` defaults true.
  - Request-level `failure_mode` can choose `closed` or `open`.
  - `PII_REDACTOR_ALLOW_RAW_REPLACEMENTS` defaults false.

- Scope/vault limits:
  - `PII_REDACTOR_VAULT_TTL_SECONDS` defaults `3600`.
  - `PII_REDACTOR_MAX_ACTIVE_SCOPES` defaults `15`.

- Endpoint concurrency:
  - `PII_REDACTOR_REDACT_MAX_CONCURRENCY` defaults `24`.
  - `PII_REDACTOR_REHYDRATE_MAX_CONCURRENCY` defaults `24`.
  - `PII_REDACTOR_CONCURRENCY_ACQUIRE_TIMEOUT_SECONDS` defaults `0.5`.

- Transcript audit:
  - `PII_REDACTOR_AUDIT_MAX_TURNS` defaults `200`.
  - `PII_REDACTOR_AUDIT_MAX_CHARACTERS` defaults `100000`.
  - Turn and character settings can lower but not exceed those hard request caps.
  - `PII_REDACTOR_AUDIT_TIMEOUT_SECONDS` defaults `2.0`.
  - `PII_REDACTOR_AUDIT_MAX_CONCURRENCY` defaults `2`.
  - `PII_REDACTOR_AUDIT_ACQUIRE_TIMEOUT_SECONDS` defaults `0.1`.

- Persistence:
  - `PII_REDACTOR_PERSISTENCE_MODE` defaults `none`.
  - `PII_REDACTOR_REQUIRE_PERSISTENCE` defaults false.
  - `PII_REDACTOR_PERSISTENCE_BLOCK_ON_ERROR` defaults true.
  - `PII_REDACTOR_PERSISTENCE_QUEUE_MAX` defaults `1024`.
  - `PII_REDACTOR_PERSISTENCE_RECOVERY_COOLDOWN_SECONDS` defaults `30`.
  - `PII_REDACTOR_INTERNAL_STORE_IMPL` defaults `supabase`.
  - `PII_REDACTOR_SUPABASE_TABLE` defaults `pii_vault_snapshots`.
  - `PII_REDACTOR_SUPABASE_REQUEST_TIMEOUT_SECONDS` defaults `15`.

- Allowlist cache:
  - `PII_REDACTOR_ALLOWLIST_CACHE_ENABLED` defaults true.
  - `PII_REDACTOR_ALLOWLIST_CACHE_DIR` defaults `.cache/non_name_allowlists`.
  - `PII_REDACTOR_ALLOWLIST_CACHE_MAX_TERMS` defaults `50000`.

- Logging:
  - `PII_REDACTOR_LOG_LEVEL` falls back to `LOG_LEVEL`, then `INFO`.
  - `PII_REDACTOR_LOG_FORMAT` falls back to `LOG_FORMAT`, then `text`.
  - `PII_REDACTOR_ACCESS_LOGS` defaults false.

Do not document secret values from `.env`.

## Data and State Boundaries

Confirmed from repo:

- Request scope is derived from `thread_id`, `session_id`, `visitor_id`, `client_id`, and `assistant_id`.
- Persisted vault `scope_key` is `client_id:assistant_id:visitor_id:session_id:thread_id`.
- Supabase persistence saves encrypted payload, key version, expiry, and the scope columns through the Supabase REST API.
- Expired persisted snapshots are ignored on load but are not deleted by expiry alone.
- `/session/end` deletes persisted state only when the scope is present in the process-local in-memory vault map; unknown/not-loaded scopes return `session_not_found` without deleting a persisted row.
- In-memory TTL/capacity eviction enqueues persisted deletes for evicted active scopes.
- In-memory vault state is bounded by TTL and max active scopes.
- Optional persistence can store encrypted vault snapshots.
- Local allowlist cache stores non-name terms by `client_id + assistant_id`.
- Raw replacements are not returned unless `include_replacements=true` and `PII_REDACTOR_ALLOW_RAW_REPLACEMENTS=true`.

Requires runtime verification:

- Production/development persistence mode.
- Production/development fail-open/fail-closed defaults.
- Actual allowlist cache directory mounts.
- Whether persistence snapshots are stored in Supabase or only in process memory.
- Current Redactor API key separation between dev and prod.

## Request Flow

Confirmed from repo:

1. Caller sends a scoped request with API key when API-key enforcement is enabled.
2. `src/server.py` validates API key using raw key or SHA-256 comparison.
3. Pydantic schema validates request shape and converts it to a `ScopeContext`.
4. `PIIMiddleware` enforces endpoint concurrency limits.
5. Middleware resolves or creates the scoped vault.
6. `/redact` detects PII and replaces values with scoped tokens.
7. `/rehydrate` replaces known scoped tokens with original values and reports placeholder repair diagnostics.
8. Middleware queues persistence writes/deletes when persistence is enabled.
9. Endpoint returns redacted or clean text, or a `503` on saturation/unavailability.

`/audit/transcript` is deliberately separate from this live flow: it creates an ephemeral vault inside a bounded worker, returns evidence to the authenticated caller, and never reads or writes middleware vault persistence.

## Packaging

Confirmed from repo:

- `Dockerfile`
  - Base image: `python:3.11-slim-bookworm`.
  - Installs `curl`.
  - Installs `requirements.txt`.
  - Copies `src` into `/app/src` and the name gazetteer into `/app`.
  - Exposes `8081`.

- `requirements.txt`
  - Runtime dependency set.

- `requirements-dev.txt`
  - Local development/test dependency set.

- `Makefile`
  - `venv`, `install`, `run`, `test`, and `lint` helper targets.
  - `lint` currently runs `python -m compileall src tests`.

## Deployment

Confirmed from repo:

- `scripts/deploy_redactor_with_commit.sh` builds and recreates a configured Redactor service through the shared compose directory.
- Defaults:
  - `REPO_DIR=$HOME/apps/PII-Redactor`
  - `COMPOSE_DIR=$HOME/apps/builderchat`
  - `REDACTOR_SERVICE=pii-redactor-prod`
  - `HEALTH_CHECK_CONTAINER=centralapp-chat`
  - `HEALTH_URL=http://pii-redactor-prod:8081/health`
- The script exports `REDACTOR_COMMIT` from the repo's current short git SHA.
- After recreate, it checks `/health` from the CentralApp chat container and requires the returned commit to match.

Requires runtime verification:

- Whether this script is the current production deploy path or a reference/helper.
- Whether dev deploy uses this script with overrides or a separate server script.
- Whether deployed compose files exactly match local repo compose files.

## Offline Tools

Confirmed from repo:

- `scripts/redact_transcript_fixture.py`
  - Redacts transcript fixtures for review/testing.

- `scripts/clean_transcripts.py`
  - Batch transcript cleaner that writes sibling `_cleaned` files.
  - Redacts user-provided PII across user messages and assistant messages that repeat user-provided PII.

- `scripts/clean_shadow_live_transcripts.py`
  - Extracts `[LIVE TRANSCRIPT]` sections from shadow exports and writes sibling `_live_cleaned` files.

## Documentation

Confirmed from repo:

- `README.md`
  - Main setup, API usage, token policy, failure policy, logging, memory/persistence behavior, allowlist cache behavior, deployment patterns, and integration guidance.

- `docs/BUILD_IMAGE_GUIDE.md`
  - Docker build/run instructions for strict offline packaging and embedding in another app image.

- `docs/IMPLEMENTATION_PLAN.md`
  - Historical/current implementation planning reference; current status should be verified before treating it as source of truth.

- `PII-redactor-integration-checklist.md`
  - Integration checklist; current status should be verified during CentralApp flow audit.

- `PII-redactor-plan.md` and `PII-redactor-plan.v2.md`
  - Planning documents; likely historical unless verified otherwise.

- `SHADOW_RUN_README.md`
  - Shadow-run workflow/reference; current operational status requires verification.

- `deferred_list.md`, `notes.txt`, `PII_scorecard.json`, `system_prompt.txt`, `name_gazetteer.json`
  - Supporting notes/data/artifacts. Current active use requires verification before cleanup or reliance.

## Tests

Confirmed from repo:

- `tests/test_allowlist_cache.py`
- `tests/test_config_defaults.py`
- `tests/test_engine_airgap.py`
- `tests/test_engine_roundtrip.py`
- `tests/test_engine_runtime_info.py`
- `tests/test_logging_config.py`
- `tests/test_middleware_isolation.py`
- `tests/test_middleware_runtime_policies.py`
- `tests/test_name_false_positive_filters.py`
- `tests/test_persistence_selector.py`
- `tests/test_pii_vault.py`
- `tests/test_placeholder_repair.py`
- `tests/test_schemas_contract.py`
- `tests/test_server_auth.py`
- `tests/test_server_detector_requirements.py`
- `tests/test_shadow_live_transcript_cleaner.py`
- `tests/test_transcript_cleaner.py`
- `tests/test_transcript_replay.py`
- `tests/test_transcript_audit.py`

Coverage themes:

- API auth and schema contracts.
- Config defaults.
- Detector startup requirements and air-gap behavior.
- Engine roundtrip and placeholder repair.
- Middleware isolation and runtime policies.
- Persistence selector behavior.
- Vault behavior.
- Logging format/context behavior.
- Allowlist cache behavior.
- Name false-positive regression coverage.
- Offline transcript cleaning behavior.

## Known Audit Targets

- Verify CentralApp's live Redactor call path and whether it always sends redacted text to LLM providers.
- Verify CentralApp behavior when Redactor fails open or fails closed.
- Verify whether contact-capture confirmation text uses tokens safely before rehydration.
- Verify production/development Redactor persistence mode.
- Verify Redactor health checks in Docker/Caddy/deploy scripts.
- Verify whether `/health` should remain unauthenticated and whether exposed network paths are internal-only.
- Verify whether root planning files are historical, active, or cleanup candidates.
- Verify whether private transcript fixtures are intentionally tracked and protected from accidental publication.
