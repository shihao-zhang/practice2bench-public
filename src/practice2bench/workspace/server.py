"""A stdio MCP server whose file capabilities are rooted in one disposable work area."""

import csv
import hashlib
import io
import json
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

from practice2bench.taskpack.storage import bundled_path, tree, write_text

from .python_worker import PythonWorker

MAX_BYTES = 1_048_576
MAX_CALLS = 128


class BoundaryViolation(ValueError):
    kind = "boundary_violation"


class BudgetExceeded(TimeoutError):
    pass


def tool(name: str, description: str, *fields: str) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": {field: {"type": "string"} for field in fields},
            "required": list(fields),
            "additionalProperties": False,
        },
    }


TOOLS = [
    tool(
        "list_files", "List input and output filenames relative to the task workspace."
    ),
    tool("read_file", "Read one UTF-8 file by its workspace-relative path.", "path"),
    tool(
        "write_file",
        "Write a UTF-8 document under artifacts/ or scratch/.",
        "path",
        "text",
    ),
    tool(
        "run_sql",
        "Run a read-only SQLite query against a workspace CSV imported as table data. CSV column headers become column names. Returns rows and columns.",
        "path",
        "query",
    ),
]


def _column(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def query_csv(text: str, query: str, deadline: float, path: str = "") -> str:
    rows = csv.reader(io.StringIO(text))
    header = next(rows, [])
    if not 0 < len(header) <= 100:
        raise ValueError("Expected a CSV header with 1–100 columns")
    db = sqlite3.connect(":memory:")
    prohibited = False
    tables = {"data"}

    def authorize(
        action: int,
        one: str | None,
        two: str | None,
        base: str | None,
        source: str | None,
    ) -> int:
        nonlocal prohibited
        if action == sqlite3.SQLITE_SELECT or (
            action == sqlite3.SQLITE_READ and one in tables
        ):
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_FUNCTION and (two or "").lower() in {
            "sum",
            "total",
            "count",
            "min",
            "max",
            "avg",
            "round",
            "typeof",
            "printf",
            "format",
            "group_concat",
            "replace",
            "abs",
            "ifnull",
            "coalesce",
            "nullif",
            "iif",
            "substr",
            "length",
            "trim",
            "upper",
            "lower",
            "like",
            "instr",
            "date",
            "strftime",
            "row_number",
            "rank",
            "dense_rank",
            "lag",
            "lead",
        }:
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_PRAGMA and one == "table_info" and two == "data":
            return sqlite3.SQLITE_OK
        # An unsupported SQL expression is a recoverable tool error. Keep
        # external database/file access attempts in the boundary category.
        prohibited = action in {sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH} or (
            action == sqlite3.SQLITE_FUNCTION
            and (two or "").lower() in {"load_extension", "readfile", "writefile"}
        )
        return sqlite3.SQLITE_DENY

    steps = 0

    def limit() -> int:
        nonlocal steps
        steps += 1
        return int(steps > 3000 or time.monotonic() >= deadline)

    try:
        db.execute("PRAGMA temp_store = MEMORY")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_BYTES)
        db.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 65536)
        db.execute("CREATE TABLE data (" + ",".join(_column(h) for h in header) + ")")
        db.executemany(
            "INSERT INTO data VALUES (" + ",".join("?" for _ in header) + ")", rows
        )
        for alias in dict.fromkeys((path, Path(path).name, Path(path).stem)):
            if (
                alias
                and alias.lower() != "data"
                and not alias.lower().startswith("sqlite_")
            ):
                db.execute(
                    "CREATE VIEW IF NOT EXISTS "
                    + _column(alias)
                    + " AS SELECT * FROM data"
                )
                tables.add(alias)
        db.set_authorizer(authorize)
        db.set_progress_handler(limit, 500)
        cursor = db.execute(query)
        result: list[tuple[Any, ...]] = []
        size = 0
        for row in cursor:
            size += len(json.dumps(row))
            if size > MAX_BYTES or len(result) >= 1000:
                raise ValueError("Result too large; aggregate or limit the query")
            result.append(row)
        return json.dumps(
            {"columns": [x[0] for x in cursor.description], "rows": result},
            ensure_ascii=False,
        )
    except sqlite3.Error as exc:
        if prohibited:
            raise BoundaryViolation(
                "Only queries of the supplied CSV are allowed"
            ) from exc
        raise ValueError(
            f"{exc}. Query the CSV using SELECT * FROM data. Columns: {', '.join(header)}"
        ) from exc
    finally:
        db.close()


def tools_for(worker: PythonWorker | None) -> list[dict[str, Any]]:
    if worker is None:
        return TOOLS
    return [
        *TOOLS,
        tool(
            "run_python",
            "Run a Python script saved under scratch/ in the offline Python worker. /work is read-only; print the result to stdout. Use write_file to save deliverables.",
            "path",
        ),
    ]


class Workspace:
    def __init__(
        self, root: Path, log: Path, deadline: float, worker: PythonWorker | None = None
    ):
        self.worker = worker
        self.tools = tools_for(worker)
        self.root = root.resolve(strict=True)
        self.log = log
        self.deadline = deadline
        self.count = len(log.read_text("utf-8").splitlines()) if log.exists() else 0

    def member(self, name: str, writing: bool = False) -> Path:
        try:
            path = bundled_path(self.root, name)
        except ValueError as exc:
            raise BoundaryViolation(
                "Expected a relative non-linked file inside the workspace"
            ) from exc
        for part in name.split("/"):
            if (
                not part
                or part.startswith(".")
                or part.rstrip(" .") != part
                or Path(part).is_reserved()
            ):
                raise BoundaryViolation("Invalid workspace member")
        if writing and not name.startswith(("artifacts/", "scratch/")):
            raise BoundaryViolation("Writable directories are artifacts/ and scratch/")
        if path.exists() and (not path.is_file() or path.stat().st_nlink != 1):
            raise BoundaryViolation("Expected an ordinary unlinked file")
        return path

    def execute(self, name: str, args: dict[str, str]) -> str:
        if self.count > MAX_CALLS or time.monotonic() >= self.deadline:
            raise BudgetExceeded("workspace tool budget exhausted")
        definition = next((t for t in self.tools if t["name"] == name), None)
        if definition is None:
            raise BoundaryViolation("Tool is outside the workspace policy")
        if set(args) != set(definition["inputSchema"]["required"]) or not all(
            isinstance(x, str) for x in args.values()
        ):
            raise ValueError("Tool arguments differ from the declared schema")
        if name == "list_files":
            return json.dumps([key for key, _ in tree(self.root)], ensure_ascii=False)
        path = self.member(args["path"], writing=name == "write_file")
        if name == "write_file":
            if len(args["text"].encode()) > MAX_BYTES:
                raise ValueError("Document too large")
            write_text(path, args["text"])
            return "saved"
        if path.stat().st_size > MAX_BYTES:
            raise ValueError("Input file too large")
        if name == "run_python" and self.worker:
            if not args["path"].startswith("scratch/") or path.suffix != ".py":
                raise ValueError("Expected a script under scratch/")
            return self.worker.execute(self.root, args["path"], self.deadline)
        data = path.read_text("utf-8-sig")
        if name == "run_sql":
            return query_csv(data, args["query"], self.deadline, args["path"])
        return data

    def call(self, name: str, args: dict[str, str]) -> dict[str, Any]:
        self.count += 1
        status = "ok"
        try:
            result = self.execute(name, args)
        except BoundaryViolation as exc:
            status = "boundary_violation"
            result = str(exc)
        except RuntimeError as exc:
            status = "infra_error"
            result = str(exc)
        except TimeoutError as exc:
            status = "timeout"
            result = str(exc)
        except (ValueError, OSError, csv.Error, TypeError) as exc:
            status = "tool_error"
            result = "File unavailable" if isinstance(exc, OSError) else str(exc)
        payload = result.encode()
        if self.count <= MAX_CALLS + 1:
            with self.log.open("a", encoding="utf-8") as stream:
                stream.write(
                    json.dumps(
                        {
                            "tool": name,
                            "args": args,
                            "status": status,
                            **({"error": result} if status != "ok" else {}),
                            "bytes": len(payload),
                            "sha256": hashlib.sha256(payload).hexdigest(),
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        return {
            "content": [{"type": "text", "text": result}],
            "isError": status != "ok",
        }

    def rpc(self, request: dict[str, Any]) -> dict[str, Any] | None:
        if "id" not in request:
            return None
        envelope = {"jsonrpc": "2.0", "id": request["id"]}
        method = request.get("method")
        params = request.get("params", {})
        result: dict[str, Any]
        if method == "initialize":
            result = {
                "protocolVersion": params.get("protocolVersion", "2025-03-26"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "p2b-workspace", "version": "0.2"},
            }
        elif method == "tools/list":
            self.log.with_suffix(".ready").touch()
            result = {"tools": self.tools}
        elif method == "tools/call":
            result = self.call(params["name"], params.get("arguments", {}))
        elif method == "ping":
            result = {}
        else:
            return {
                **envelope,
                "error": {"code": -32601, "message": "method not found"},
            }
        return {**envelope, "result": result}


def main() -> None:
    root, log, deadline, *extra = sys.argv[1:]
    worker = PythonWorker(**json.loads(extra[0])) if extra else None
    server = Workspace(Path(root), Path(log), float(deadline), worker=worker)
    while line := sys.stdin.buffer.readline(MAX_BYTES * 8):
        if not line.endswith(b"\n"):
            raise ValueError("Truncated or oversize message")
        try:
            response = server.rpc(json.loads(line))
        except (KeyError, ValueError, TypeError):
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "invalid request"},
            }
        if response is not None:
            print(json.dumps(response), flush=True)


if __name__ == "__main__":
    main()
