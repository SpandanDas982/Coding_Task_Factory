# Add support for custom context storage in get_current_context function

Enhance the get_current_context function to support custom context storage mechanisms while maintaining backward compatibility with thread-local storage.

- **Base commit:** `c06d2d0a6aee6bcc50bd8257be2a4a592f4e75d0`
- **Repository license:** `BSD-3-Clause`

## Interface

- `src/click/globals.py`: `def get_current_context(silent: bool = False, storage: Callable[[], Context | None] | None = None) -> Context | None:`

## Requirements

- **R1**: Modify the get_current_context function in src/click/globals.py to accept an optional `storage` parameter of type `Callable[[], Context | None]` that allows users to provide a custom context retrieval mechanism.
- **R2**: Preserve the existing function signature and behavior when `storage` is not provided, ensuring backward compatibility with thread-local storage.
- **R3**: If `storage` is provided, use it to retrieve the current context instead of relying on the thread-local stack; otherwise, fall back to the original thread-local logic.
- **R4**: Ensure the `silent` parameter retains its original behavior: if `silent=True`, return `None` when no context is available; if `silent=False`, raise `RuntimeError`.
- **R5**: Do not modify or redefine any existing classes, attributes, or methods outside the target file, and do not introduce new dependencies or imports.
