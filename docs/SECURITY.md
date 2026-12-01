# Local evaluation security

Run the API on loopback with one worker. The Vite dev server defaults to loopback as well.

```sh
uvicorn factory.api.app:create_app --factory --host 127.0.0.1 --port 8000 --workers 1
```

Run submission defaults to disabled. To enable it, set
`CTF_ENABLE_RUN_SUBMISSION=1` and supply a private `CTF_RUN_TOKEN` to the API
process. The dashboard requests this token for new runs. The API permits one
active submission per process, returns 429 for a different job while busy,
and retains its existing duplicate submission behavior. Use one worker.
Read endpoints are local demo endpoints and have no authentication.

The ConTree adapter requests a disposable non-root instance with networking
disabled, CPU and memory limits, and a command timeout. The installed provider
resource model does not expose a process-count limit. Timeout cleanup and
termination of descendants have not been verified for this adapter. The Docker
adapter passes a process limit, but requires its own runtime qualification.
Use trusted fixtures until the runtime meets the isolation requirements in
[the PRD](PRD.MD#6-nonfunctional-requirements-and-security-gates). Keep evidence
bundles private and treat results from untrusted code as unverified until the
grader integrity checks are qualified.