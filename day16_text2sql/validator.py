from dataclasses import dataclass
import sqlglot
from sqlglot import exp

ALLOWED_TABLES: frozenset[str] = frozenset(
    {"departments", "equipment", "maintenance_tickets"}
)
MAX_LIMIT = 100

FORBIDDEN_NODE_NAMES = (
    "Insert",
    "Update",
    "Delete",
    "Drop",
    "Alter",
    "Create",
    "TruncateTable",
    "Grant",
    "Revoke",
    "Command",
    "Copy",
    "Merge",
    "Set",
    "Transaction",
)
FORBIDDEN_NODE_TYPES = tuple(
    getattr(exp, name) for name in FORBIDDEN_NODE_NAMES if hasattr(exp, name)
)

BLOCKED_FUNCTIONS: frozenset[str] = frozenset(
    {
        "pg_sleep",
        "pg_read_file",
        "pg_read_binary_file",
        "pg_ls_dir",
        "pg_terminate_backend",
        "pg_cancel_backend",
        "lo_import",
        "lo_export",
        "dblink",
    }
)


@dataclass
class ValidationResult:
    valid: bool
    sql: str
    reason: str


def validate_sql(
    raw_sql: str,
    allowed_tables: frozenset[str] = ALLOWED_TABLES,
    max_limit: int = MAX_LIMIT,
) -> ValidationResult:
    """Strictly validate generated PostgreSQL via sqlglot AST inspection."""
    sql = raw_sql.strip()
    if not sql:
        return ValidationResult(False, sql, "Empty SQL query.")

    # 1. Parse SQL into PostgreSQL AST
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except sqlglot.errors.ParseError as exc:
        return ValidationResult(False, sql, f"SQL parse error: {exc}")

    # 2. Reject stacked / multi-statement queries (e.g., SELECT 1; DROP TABLE ...)
    if len(statements) != 1:
        return ValidationResult(
            False, sql, f"Only 1 SQL statement is allowed; got {len(statements)}."
        )

    stmt = statements[0]

    # 3. Root statement must be SELECT
    if not isinstance(stmt, exp.Select):
        return ValidationResult(
            False, sql, f"Only SELECT queries are allowed; got {type(stmt).__name__}."
        )

    # 4. Walk entire AST to block any nested DML/DDL (e.g., inside CTEs or subqueries)
    for node in stmt.walk():
        if isinstance(node, FORBIDDEN_NODE_TYPES):
            return ValidationResult(
                False, sql, f"Forbidden SQL operation detected: {type(node).__name__}."
            )
        if isinstance(node, (exp.Anonymous, exp.Func)):
            func_name = (node.name or "").lower()
            if func_name in BLOCKED_FUNCTIONS:
                return ValidationResult(
                    False, sql, f"Blocked dangerous PostgreSQL function: {func_name}()."
                )

    # 5. Enforce table allow-list & block system schemas (pg_catalog, information_schema)
    cte_names = {
        cte.alias_or_name.lower()
        for cte in stmt.find_all(exp.CTE)
        if cte.alias_or_name
    }
    referenced_tables = list(stmt.find_all(exp.Table))
    if not referenced_tables:
        return ValidationResult(
            False, sql, "Query must reference at least one allow-listed table."
        )

    for tbl in referenced_tables:
        schema = (tbl.db or "").lower()
        table_name = (tbl.name or "").lower()
        if schema and schema != "public":
            return ValidationResult(
                False, sql, f"Access to schema '{schema}' is forbidden."
            )
        if table_name in cte_names:
            continue
        if table_name not in allowed_tables:
            return ValidationResult(
                False,
                sql,
                f"Table '{table_name}' is not in the allow-list ({sorted(allowed_tables)}).",
            )

    # 6. Enforce mandatory LIMIT <= max_limit
    limit_node = stmt.args.get("limit")
    if limit_node is None:
        return ValidationResult(
            False, sql, f"Missing required LIMIT clause (must include LIMIT <= {max_limit})."
        )

    limit_expr = limit_node.expression
    if not (isinstance(limit_expr, exp.Literal) and limit_expr.is_int):
        return ValidationResult(False, sql, "LIMIT must be a positive integer literal.")

    limit_val = int(limit_expr.this)
    if limit_val <= 0 or limit_val > max_limit:
        return ValidationResult(
            False, sql, f"LIMIT {limit_val} out of allowed bounds (1..{max_limit})."
        )

    return ValidationResult(True, stmt.sql(dialect="postgres"), "OK")
