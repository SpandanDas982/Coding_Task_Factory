# add support for custom context storage in make_pass_decorator function

Enhance the make_pass_decorator function to accept a custom context storage mechanism, allowing users to define how context objects are retrieved and managed beyond the default behavior.

- **Base commit:** `c06d2d0a6aee6bcc50bd8257be2a4a592f4e75d0`
- **Repository license:** `BSD-3-Clause`

## Interface

- `src/click/decorators.py`: `def make_pass_decorator(object_type: type[T], ensure: bool = False, context_storage: t.Callable[[Context], T] | None = None) -> t.Callable[[t.Callable[te.Concatenate[T, P], R]], t.Callable[P, R]]:`

## Requirements

- **R1**: Modify the make_pass_decorator function signature to accept an optional `context_storage` parameter of type `t.Callable[[Context], T]` with a default value of `None`, which allows users to provide a custom function for retrieving the object from the context.
- **R2**: If `context_storage` is provided, use it to retrieve the object from the context instead of calling `ctx.find_object(object_type)` or `ctx.ensure_object(object_type)`.
- **R3**: If `context_storage` is `None`, maintain the existing behavior of using `ctx.find_object(object_type)` when `ensure=False` and `ctx.ensure_object(object_type)` when `ensure=True`.
- **R4**: Preserve the exact existing function signature of `make_pass_decorator` except for the addition of the `context_storage` parameter, including return type and parameter types.
- **R5**: Ensure that the `context_storage` function is called with the current context (`ctx`) as its sole argument and must return an instance of `object_type` or `None`.
