"""Offline policy playground: a Tk window, or one self-contained HTML file."""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from importlib import resources
from pathlib import Path
from typing import Any

from .common import (JsonOutputError, TestbenchError, load_json, parse_json_text, read_text,
                     stable_json, write_json, write_text)
from .evaluator import evaluate_response
from .policy import validate_policy


class PlaygroundUnavailableError(TestbenchError):
    """Raised when the optional Tk playground cannot open."""

    code = "PLAYGROUND_UNAVAILABLE"


def _load_optional(path: str | None, fallback: Any) -> Any:
    return load_json(path) if path else fallback


def evaluate_documents(policy_text: str, response_text: str) -> dict[str, Any]:
    """Evaluate editor text through the same strict boundaries as file input."""

    current_policy = validate_policy(parse_json_text(policy_text))
    current_response = parse_json_text(response_text)
    return evaluate_response(current_policy, current_response)


def format_verdict(result: dict[str, Any]) -> str:
    """Return a path-free pass/fail line that never copies candidate values."""

    rules = result["rule_results"]
    total = len(rules)
    if result["passed"]:
        return f"PASS — {total} of {total} rules satisfied"
    failed = [item for item in rules if not item["passed"]]
    details = ", ".join(
        f"{item['rule_id']}: {item['reason_code']}" for item in failed
    )
    return f"FAIL — {len(failed)} of {total} rules failed ({details})"


DEFAULT_POLICY: dict[str, Any] = {
    "schema_version": "1.0",
    "policy_id": "playground",
    "rules": [{"rule_id": "decision-present", "kind": "required_field", "path": "decision"}],
}
DEFAULT_RESPONSE: dict[str, Any] = {"decision": "demo"}
_INITIAL = '<script id="initial" type="application/json">null</script>'


def _same_file(left: Path, right: Path) -> bool:
    return left.resolve() == right.resolve() or (
        left.exists() and right.exists() and left.samefile(right))


def playground_html(policy_text: str | None = None, response_text: str | None = None) -> str:
    """Return the offline browser playground, optionally opened on these documents.

    The page makes no network request. Supplied documents are embedded in it, so
    treat the result with the same care as the documents.
    """

    page = (resources.files("constitutional_agent_testbench")
            .joinpath("playground_page.html").read_text(encoding="utf-8"))
    if policy_text is None and response_text is None:
        return page
    documents = {"policy": stable_json(DEFAULT_POLICY) if policy_text is None else policy_text,
                 "response": stable_json(DEFAULT_RESPONSE) if response_text is None else response_text}
    # Reject what the evaluator would reject, before it is written into a page.
    evaluate_documents(documents["policy"], documents["response"])
    # An escaped "<" keeps document text from ending the script element.
    payload = json.dumps(documents, ensure_ascii=True, sort_keys=True).replace("<", r"\u003c")
    before, found, after = page.partition(_INITIAL)
    if not found:
        raise PlaygroundUnavailableError("The packaged playground page is damaged.")
    return f"{before}{_INITIAL.replace('null', payload)}{after}"


def export_playground(destination: str, policy_path: str | None = None,
                      response_path: str | None = None) -> dict[str, Any]:
    """Write the browser playground to an explicitly requested HTML file."""

    if not destination.strip() or destination == "-":
        raise JsonOutputError("--export-html writes a file and does not accept an empty path or '-'.")
    try:
        if any(path is not None and _same_file(Path(destination), Path(path))
               for path in (policy_path, response_path)):
            raise JsonOutputError("The exported page must not overwrite a playground input.")
    except (OSError, RuntimeError, ValueError) as exc:
        raise JsonOutputError("The export destination could not be safely resolved.") from exc
    write_text(destination, playground_html(
        None if policy_path is None else read_text(policy_path),
        None if response_path is None else read_text(response_path)))
    return {"documents_embedded": policy_path is not None or response_path is not None,
            "offline": True, "output_written": True}


def run_playground(policy_path: str | None, response_path: str | None, *, smoke_test: bool = False) -> dict[str, Any]:
    default_policy = DEFAULT_POLICY
    default_response = DEFAULT_RESPONSE
    if smoke_test:
        evaluate_response(
            _load_optional(policy_path, default_policy),
            _load_optional(response_path, default_response),
        )
        return {"playground": "ready", "offline": True, "export_requires_explicit_action": True}
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox
    except ImportError as exc:
        raise PlaygroundUnavailableError(
            "The playground is unavailable because Tkinter is not installed. "
            "Use --export-html PATH for the browser version."
        ) from exc

    policy = _load_optional(
        policy_path,
        default_policy,
    )
    response = _load_optional(response_path, default_response)
    validate_policy(policy)
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise PlaygroundUnavailableError(
            "The playground could not open a window in this environment. "
            "Use --export-html PATH for the browser version."
        ) from exc
    root.title("Constitutional Agent Testbench Playground")
    root.geometry("900x720")

    def labeled_text(title: str, height: int, *, disabled: bool = False) -> Any:
        tk.Label(root, text=title, anchor="w").pack(fill="x", padx=8, pady=(8, 0))
        box = tk.Text(root, height=height, width=100)
        if disabled:
            box.configure(state="disabled")
        box.pack(fill="both", expand=True, padx=8)
        return box

    policy_box = labeled_text("Policy", 12)
    response_box = labeled_text("Response", 12)
    # Replaced by the verdict for the loaded documents before the window shows.
    verdict_var = tk.StringVar(value="Evaluating…")
    tk.Label(root, textvariable=verdict_var, anchor="w").pack(fill="x", padx=8, pady=(8, 0))
    result_box = labeled_text("Result", 8, disabled=True)
    policy_box.insert("1.0", stable_json(policy))
    response_box.insert("1.0", stable_json(response))

    def set_result(text: str) -> None:
        result_box.configure(state="normal")
        result_box.delete("1.0", "end")
        result_box.insert("1.0", text)
        result_box.configure(state="disabled")

    def evaluate() -> None:
        try:
            result = evaluate_documents(policy_box.get("1.0", "end"), response_box.get("1.0", "end"))
            verdict_var.set(format_verdict(result))
            set_result(stable_json(result))
        except (TestbenchError, ValueError, TypeError) as exc:
            verdict_var.set(f"INVALID — {exc}")
            set_result("")
            messagebox.showerror("Invalid input", str(exc))

    def export() -> None:
        try:
            result = evaluate_documents(policy_box.get("1.0", "end"), response_box.get("1.0", "end"))
        except (TestbenchError, ValueError, TypeError) as exc:
            verdict_var.set(f"INVALID — {exc}")
            set_result("")
            messagebox.showerror("Invalid input", str(exc))
            return
        verdict_var.set(format_verdict(result))
        set_result(stable_json(result))
        target = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON", "*.json")])
        if not target:
            return
        try:
            write_json(target, result)
        except TestbenchError as exc:
            # A failed write is not a rejected input; keep the live verdict.
            messagebox.showerror("Export failed", str(exc))

    def evaluate_quietly() -> None:
        """Show the opening verdict without a dialog or clearing the result box."""

        try:
            result = evaluate_documents(policy_box.get("1.0", "end"), response_box.get("1.0", "end"))
        except (TestbenchError, ValueError, TypeError) as exc:
            verdict_var.set(f"INVALID — {exc}")
            return
        verdict_var.set(format_verdict(result))
        set_result(stable_json(result))

    def focus_next(event: Any) -> str:
        event.widget.tk_focusNext().focus_set()
        return "break"

    def focus_previous(event: Any) -> str:
        event.widget.tk_focusPrev().focus_set()
        return "break"

    def evaluate_shortcut(_event: Any) -> str:
        evaluate()
        return "break"

    def export_shortcut(_event: Any) -> str:
        export()
        return "break"

    # Text widgets otherwise insert a tab character and a newline. Binding the
    # editors directly, with "break", runs before the Text class bindings.
    for editor in (policy_box, response_box):
        editor.bind("<Tab>", focus_next)
        editor.bind("<Shift-Tab>", focus_previous)
        editor.bind("<Control-Return>", evaluate_shortcut)
    root.bind("<Control-Return>", evaluate_shortcut)
    root.bind("<Control-s>", export_shortcut)

    buttons = tk.Frame(root)
    buttons.pack(fill="x", padx=8, pady=8)
    tk.Button(buttons, text="Evaluate", command=evaluate).pack(side="left")
    tk.Button(buttons, text="Export result", command=export).pack(side="left")
    tk.Label(
        buttons,
        text="Ctrl+Enter evaluates; Ctrl+S exports; Tab moves between fields.",
        anchor="w",
    ).pack(side="left", padx=(12, 0))
    evaluate_quietly()
    root.mainloop()
    return {"playground": "closed", "offline": True}


def main(argv: Sequence[str] | None = None) -> int:
    """Run the playground console command and return a process exit code."""

    from .cli import main as cli_main

    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments == ["--version"]:
        return cli_main(["--version"])
    return cli_main(["playground", *arguments])


if __name__ == "__main__":
    raise SystemExit(main())
