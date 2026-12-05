# Add support for custom object storage in pass_obj decorator

Enhance the pass_obj decorator to allow users to specify a custom storage key for the object, enabling more flexible state management while maintaining backward compatibility.

- **Base commit:** `c06d2d0a6aee6bcc50bd8257be2a4a592f4e75d0`
- **Repository license:** `BSD-3-Clause`

## Interface

- `src/click/decorators.py`: `def pass_obj(f: t.Callable[te.Concatenate[T, P], R], *, storage_key: str = 'obj') -> t.Callable[P, R]:`

## Requirements

- **R1**: Modify the pass_obj decorator to accept an optional `storage_key` parameter of type `str` with a default value of 'obj'.
- **R2**: Update the decorator to retrieve the object from the context using the specified `storage_key` instead of hardcoding 'obj'.
- **R3**: Ensure backward compatibility by defaulting to the existing behavior of using 'obj' as the key when `storage_key` is not provided.
- **R4**: Preserve the exact existing function signature of `pass_obj` including return type and parameter annotations.
- **R5**: Do not modify any other functions or classes outside the `pass_obj` decorator in `src/click/decorators.py`.
