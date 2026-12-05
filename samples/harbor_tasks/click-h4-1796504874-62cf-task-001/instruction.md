# Add support for custom context storage in pass_context decorator

Extend the pass_context decorator to allow users to specify a custom context storage mechanism, enabling advanced use cases such as thread-local storage or integration with external state management systems without modifying the core Click library.

- **Base commit:** `c06d2d0a6aee6bcc50bd8257be2a4a592f4e75d0`
- **Repository license:** `BSD-3-Clause`

## Interface

- `src/click/decorators.py`: `def pass_context(f: t.Callable[te.Concatenate[Context, P], R], context_storage: t.Callable[[], Context] = get_current_context) -> t.Callable[P, R]:`

## Requirements

- **R1**: Modify the `pass_context` decorator to accept an optional `context_storage` parameter that specifies a callable to retrieve the current context, defaulting to `get_current_context`.
- **R2**: Ensure the `pass_context` decorator signature includes `context_storage: t.Callable[[], Context] = get_current_context` as a default parameter.
- **R3**: Update the inner `new_func` to use the provided `context_storage` callable instead of directly calling `get_current_context`.
- **R4**: Preserve backward compatibility by ensuring that when `context_storage` is not provided, the behavior defaults to using `get_current_context`.
- **R5**: Do not modify any other functions or classes outside of the `pass_context` decorator in `src/click/decorators.py`.
