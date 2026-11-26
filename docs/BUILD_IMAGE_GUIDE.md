# Build and verify the Redactor image

From the PII-Redactor repository root, build the image with the repository Dockerfile.

```bash
docker build -t pii-redactor:local .
```

Start a disposable local smoke test with persistence disabled and the port bound
to loopback.

```bash
docker run --rm --name pii-redactor-local -p 127.0.0.1:8081:8081 \
  -e PII_REDACTOR_REQUIRE_API_KEY=false \
  -e PII_REDACTOR_PERSISTENCE_MODE=none \
  pii-redactor:local
```

From another shell, check health and submit a synthetic contact message.

```bash
curl -fsS http://127.0.0.1:8081/health
curl -fsS http://127.0.0.1:8081/redact \
  -H 'Content-Type: application/json' \
  -d '{"thread_id":"thread_smoke","session_id":"smoke","visitor_id":"smoke","client_id":"1","assistant_id":"smoke","message":"My name is Avery Doyon and my email is avery@example.com."}'
```

Health should report `status=ok`, `name_detection_mode=heuristic`, and
`persistence_status=disabled`. The redaction response should contain
`<fn_1> <ln_1>` and `<em_1>`. Stop the disposable container with Ctrl-C.

Managed DEV and PROD deployment belongs to BuilderChat-Infra. Follow its Redactor
deployment and rollback procedures.
