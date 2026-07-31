# Contributing

## Adding a new email-verification provider

Email verification is pluggable (`backend/app/verifiers/`). To add a provider:

1. Create `backend/app/verifiers/<yourprovider>.py` with a class implementing
   `EmailVerifier` (`backend/app/verifiers/base.py`):
   - `async def verify(self, email: str) -> dict` — returns
     `{"email", "result", "quality", "sendable_mv"}`. Fail closed: a transport/HTTP
     error should map to a non-sendable result, never a false "ok".
   - `async def verify_many(self, emails: list[str]) -> dict[str, dict]` — per-email
     results keyed by email.
2. Register it in `backend/app/verifiers/__init__.py`'s `_REGISTRY` dict under a short
   lowercase key (e.g. `"yourprovider"`).
3. Set `EMAIL_VERIFIER_PROVIDER=yourprovider` (and any provider-specific API key/env
   vars your class reads via `app.config.get_settings()`) to select it.

With no provider configured (`MV_API_KEY` unset and `EMAIL_VERIFIER_PROVIDER` unset),
`get_verifier()` returns a `NoopVerifier` — every email comes back `result: "unknown"`,
`sendable_mv: False`, and no outbound HTTP request is made.
