"""Shared JSON, path, and error helpers."""

from __future__ import annotations

import json
import math
import os
import stat
import tempfile
from pathlib import Path
from typing import Any, BinaryIO, TextIO

MAX_JSON_INPUT_BYTES = 1_000_000
MAX_JSON_NESTING = 32
MAX_JSON_NODES = 100_000

# Inputs are UTF-8 without a byte order mark. Windows PowerShell 5.1 `Out-File`
# and `>` write UTF-16 with a BOM, which must not look like a missing file.
ENCODING_MESSAGE = "The requested input is not UTF-8 JSON without a byte order mark."
# UTF-8, UTF-16LE (also the start of UTF-32LE) and UTF-16BE marks. A UTF-32BE
# mark is not valid UTF-8 and fails decoding with the same message.
_BYTE_ORDER_MARKS = (b"\xef\xbb\xbf", b"\xff\xfe", b"\xfe\xff")


class TestbenchError(Exception):
    """Base class for controlled public errors."""

    code = "TESTBENCH_ERROR"

    def public_error(self) -> dict[str, Any]:
        """Return the stable public JSON error object body."""

        return {"code": self.code, "message": str(self)}


class JsonInputError(TestbenchError):
    """Raised when an input file cannot be decoded as strict JSON."""

    code = "INVALID_JSON_INPUT"

    #: Where parsing stopped, when the parser reports a position. Line and column
    #: are one-based and never include input content.
    line: int | None = None
    column: int | None = None
    #: The path or ``-`` the caller asked for. Kept off the public error; the
    #: command line maps it back to an argument name.
    source: str | None = None

    def public_error(self) -> dict[str, Any]:
        error = super().public_error()
        if self.line is not None:
            error["line"] = self.line
            error["column"] = self.column
        return error


class JsonOutputError(TestbenchError):
    """Raised when an output file cannot be written."""

    code = "JSON_OUTPUT_ERROR"


def _reject_non_finite(_token: str) -> None:
    raise ValueError("Non-finite JSON number is not supported.")


def _reject_duplicate_members(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object members are not supported.")
        result[key] = value
    return result


def load_json_stream(input_file: BinaryIO | TextIO) -> Any:
    """Load bounded strict JSON from a binary or text input stream."""

    return parse_json_text(read_text_stream(input_file))


def read_text_stream(input_file: BinaryIO | TextIO) -> str:
    """Read bounded UTF-8 text from a binary or text input stream."""

    data = bytearray()
    stream_is_binary = None
    while True:
        try:
            chunk = input_file.read(MAX_JSON_INPUT_BYTES + 1 - len(data))
        except UnicodeError as exc:
            raise JsonInputError(ENCODING_MESSAGE) from exc
        except OSError as exc:
            raise JsonInputError("Unable to read the requested JSON input.") from exc

        binary = isinstance(chunk, bytes)
        if not binary and not isinstance(chunk, str):
            raise JsonInputError("Unable to read the requested JSON input.")
        if stream_is_binary is not None and binary != stream_is_binary:
            raise JsonInputError("Unable to read the requested JSON input.")
        stream_is_binary = binary
        if not chunk:
            break
        try:
            raw = chunk if isinstance(chunk, bytes) else chunk.encode("utf-8")
        except UnicodeError as exc:
            raise JsonInputError("Unable to read the requested JSON input.") from exc
        # A short read is not EOF. Keep a cumulative byte budget and decode only
        # the complete snapshot, since a chunk can split a UTF-8 character.
        if len(data) + len(raw) > MAX_JSON_INPUT_BYTES:
            raise JsonInputError(
                "The requested input exceeds the 1,000,000-byte file-size limit."
            )
        data.extend(raw)

    if data.startswith(_BYTE_ORDER_MARKS):
        raise JsonInputError(ENCODING_MESSAGE)
    try:
        text = data.decode("utf-8")
    except UnicodeError as exc:
        raise JsonInputError(ENCODING_MESSAGE) from exc
    return text


def load_json(path: str | Path) -> Any:
    """Load strict UTF-8 JSON without echoing paths or input content in errors."""

    return parse_json_text(read_text(path))


def read_text(path: str | Path) -> str:
    """Read bounded UTF-8 text from a regular file without echoing its path."""

    descriptor = None
    try:
        # Open nonblocking before inspecting the descriptor: checking the path
        # first would leave a replacement race and opening a FIFO could hang.
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode):
            raise JsonInputError("The requested JSON input must be a regular file.")
        if metadata.st_size > MAX_JSON_INPUT_BYTES:
            raise JsonInputError(
                "The requested input exceeds the 1,000,000-byte file-size limit."
            )
        with os.fdopen(descriptor, "rb") as input_file:
            descriptor = None  # The stream now owns the descriptor.
            return read_text_stream(input_file)
    except OSError as exc:
        raise JsonInputError("Unable to read the requested JSON input.") from exc
    finally:
        if descriptor is not None:
            os.close(descriptor)


def parse_json_text(text: str) -> Any:
    """Parse bounded strict JSON supplied directly by a local editor."""

    try:
        size = len(text.encode("utf-8"))
    except (AttributeError, UnicodeError) as exc:
        raise JsonInputError("The requested input is not valid UTF-8 text.") from exc
    if size > MAX_JSON_INPUT_BYTES:
        raise JsonInputError(
            "The requested input exceeds the 1,000,000-byte file-size limit."
        )
    if text.startswith("\ufeff"):
        raise JsonInputError(ENCODING_MESSAGE)
    try:
        value = json.loads(
            text,
            object_pairs_hook=_reject_duplicate_members,
            parse_constant=_reject_non_finite,
        )
    except (json.JSONDecodeError, RecursionError, ValueError) as exc:
        error = JsonInputError("The requested input is not valid strict JSON.")
        if isinstance(exc, json.JSONDecodeError):
            error.line, error.column = exc.lineno, exc.colno
        raise error from exc

    try:
        ensure_json_value(value, label="JSON input")
    except UnicodeError as exc:
        raise JsonInputError("The requested input is not valid strict JSON.") from exc
    except ValueError as exc:
        # A numeric literal such as 1e309 becomes Infinity after parsing, so it
        # never reaches parse_constant. That is invalid JSON, not an oversized
        # document. Nesting and node limits stay structural errors.
        if "non-finite" in str(exc).lower():
            raise JsonInputError("The requested input is not valid strict JSON.") from exc
        raise JsonInputError(
            "The requested input exceeds supported JSON structural limits."
        ) from exc
    return value


def stable_json(value: Any) -> str:
    """Serialize a JSON-compatible value in one stable public format."""

    return json.dumps(
        value,
        allow_nan=False,
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    ) + "\n"


def write_json(path: str | Path, value: Any) -> None:
    """Write stable UTF-8 JSON to an explicitly requested destination."""

    try:
        serialized = stable_json(value)
    except (OverflowError, RecursionError, TypeError, ValueError) as exc:
        raise JsonOutputError("Unable to write the requested JSON output.") from exc
    write_text(path, serialized)


def write_text(path: str | Path, serialized: str) -> None:
    """Atomically write UTF-8 text to an explicitly requested destination."""

    temporary = None
    try:
        destination = Path(path)
        permissions = 0o600
        try:
            existing = destination.lstat()
        except FileNotFoundError:
            pass
        else:
            if stat.S_ISREG(existing.st_mode):
                permissions = existing.st_mode & 0o777
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                         dir=destination.parent, prefix=".cat-", delete=False) as output:
            temporary = Path(output.name)
            output.write(serialized)
            output.flush()
            if hasattr(os, "fchmod"):
                os.fchmod(output.fileno(), permissions)
            os.fsync(output.fileno())
        os.replace(temporary, destination)
        temporary = None
    except (OSError, OverflowError, RecursionError, TypeError, ValueError) as exc:
        raise JsonOutputError("Unable to write the requested JSON output.") from exc
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def ensure_json_value(value: Any, *, label: str) -> None:
    """Reject non-portable or structurally unbounded JSON values."""

    stack: list[tuple[Any, int]] = [(value, 0)]
    nodes = 0
    while stack:
        current, container_depth = stack.pop()
        nodes += 1
        if nodes > MAX_JSON_NODES:
            raise ValueError(f"{label} exceeds the {MAX_JSON_NODES}-node limit.")

        if isinstance(current, str):
            try:
                current.encode("utf-8")
            except UnicodeEncodeError as exc:
                raise UnicodeError(f"{label} contains invalid Unicode.") from exc
            continue
        if current is None or isinstance(current, bool):
            continue
        if isinstance(current, int) and not isinstance(current, bool):
            continue
        if isinstance(current, float):
            if math.isfinite(current):
                continue
            raise ValueError(f"{label} contains a non-finite number.")

        next_depth = container_depth + 1
        if next_depth > MAX_JSON_NESTING:
            raise ValueError(
                f"{label} exceeds the {MAX_JSON_NESTING}-level nesting limit."
            )
        if isinstance(current, list):
            stack.extend((item, next_depth) for item in current)
            continue
        if isinstance(current, dict):
            for key, item in current.items():
                if not isinstance(key, str):
                    raise TypeError(
                        f"{label} contains a non-string object key."
                    )
                try:
                    key.encode("utf-8")
                except UnicodeEncodeError as exc:
                    raise UnicodeError(
                        f"{label} contains invalid Unicode."
                    ) from exc
                stack.append((item, next_depth))
            continue
        raise ValueError(f"{label} contains a value that JSON cannot represent.")


def canonical_json(value: Any) -> str:
    """Return a compact canonical form used for strict JSON equality."""

    return json.dumps(
        value,
        allow_nan=False,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )


def bounded_canonical_json_size(value: Any, *, label: str, limit: int) -> int:
    """Measure canonical UTF-8 JSON incrementally and fail above ``limit``.

    ``JSONEncoder.iterencode`` avoids constructing one complete serialized copy
    merely to enforce an in-memory boundary. Structural validation remains the
    caller's responsibility.
    """

    encoder = json.JSONEncoder(
        allow_nan=False,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )
    total = 0
    try:
        for chunk in encoder.iterencode(value):
            total += len(chunk.encode("utf-8"))
            if total > limit:
                raise ValueError(f"{label} exceeds the {limit}-byte limit.")
    except (OverflowError, RecursionError, TypeError) as exc:
        raise ValueError(f"{label} is not strict JSON.") from exc
    return total


def copy_json_tree(value: Any) -> Any:
    """Copy a JSON tree without preserving shared object identity.

    ``deepcopy`` memos a repeated object, so one nested value stored under two
    keys stays shared. JSON has no identity; each occurrence is its own copy.
    """

    if isinstance(value, dict):
        return {key: copy_json_tree(item) for key, item in value.items()}
    if isinstance(value, list):
        return [copy_json_tree(item) for item in value]
    return value


def json_values_equal(left: Any, right: Any) -> bool:
    """Compare JSON values without Python's bool and integer equivalence."""

    try:
        return canonical_json(left) == canonical_json(right)
    except (OverflowError, RecursionError, TypeError, ValueError):
        return False


def json_type_name(value: Any) -> str:
    """Name a JSON value's type; ``integer`` is an integer literal, never a bool.

    A fraction or exponent literal such as ``1.0`` or ``1e2`` is a ``number``,
    matching the literal-form rule that ``equals`` and ``one_of`` already apply.
    """

    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    return "object"


def get_field(document: dict[str, Any], path: str) -> tuple[bool, Any]:
    """Resolve a validated dot-separated path through JSON objects."""

    current: Any = document
    for segment in path.split("."):
        if not isinstance(current, dict) or segment not in current:
            return False, None
        current = current[segment]
    return True, current
