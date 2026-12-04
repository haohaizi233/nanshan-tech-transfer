"""Admin scope, visibility, and pagination helpers (extracted from modules.admin.service)."""

from __future__ import annotations

from core.errors import forbidden


def _page_args(args) -> tuple[int, int]:
    try:
        page = max(1, int(args.get("page") or 1))
    except (ValueError, TypeError):
        page = 1
    try:
        page_size = max(1, min(50, int(args.get("pageSize") or 10)))
    except (ValueError, TypeError):
        page_size = 10
    return page, page_size


def _page_of(rows, page, page_size, total, fn):
    total_pages = (total + page_size - 1) // page_size if total else 0
    return {
        "total": total,
        "page": page,
        "pageSize": page_size,
        "totalPages": total_pages,
        "list": [fn(r) for r in rows],
    }


def scope_org_ids(scope: dict) -> list[int]:
    """Canonical institutions an org-admin may manage; empty for platform admins."""
    if scope.get("isPlatformAdmin"):
        return []
    raw = scope.get("orgIds")
    if raw:
        return [int(item) for item in raw]
    if scope.get("orgId") is not None:
        return [int(scope["orgId"])]
    return []


def _sql_in(column: str, values: list) -> tuple[str, list]:
    placeholders = ",".join(["%s"] * len(values))
    return f"{column} IN ({placeholders})", list(values)


def _coop_org_visibility_sql(scope: dict) -> tuple[str, list]:
    org_ids = scope_org_ids(scope)
    if not org_ids:
        raise forbidden("机构管理员未绑定有效机构")
    placeholders = ",".join(["%s"] * len(org_ids))
    sql = (
        f"(COALESCE(ci.target_org_id, d.org_id, a.org_id) IN ({placeholders})"
        f" OR EXISTS (SELECT 1 FROM organization_membership m"
        f" WHERE m.user_id = ci.initiator_user_id AND m.status = 'active'"
        f" AND m.org_id IN ({placeholders})))"
    )
    return sql, list(org_ids) + list(org_ids)


def _user_membership_scope_sql(scope: dict) -> tuple[str, list]:
    org_ids = scope_org_ids(scope)
    if not org_ids:
        raise forbidden("机构管理员未绑定有效机构")
    placeholders = ",".join(["%s"] * len(org_ids))
    sql = (
        "EXISTS (SELECT 1 FROM organization_membership om"
        " WHERE om.user_id = u.id AND om.status = 'active'"
        f" AND om.org_id IN ({placeholders}))"
    )
    return sql, list(org_ids)


def organization_content_scope(scope: dict, alias: str) -> tuple[str | None, list]:
    """Return the content visibility predicate for a platform/org administrator."""
    if scope.get("isPlatformAdmin"):
        return None, []
    org_ids = scope_org_ids(scope)
    if not org_ids and scope.get("orgId") is not None:
        org_ids = [int(scope["orgId"])]
    if not org_ids:
        return (
            f"({alias}.org_id = %s OR ({alias}.org_id IS NULL AND {alias}.owner_user_id = %s))",
            [scope.get("orgId"), scope["userId"]],
        )
    org_clause, org_params = _sql_in(f"{alias}.org_id", org_ids)
    member_clause, member_params = _sql_in("m.org_id", org_ids)
    return (
        f"({org_clause} OR ({alias}.org_id IS NULL AND {alias}.owner_user_id IN ("
        f"SELECT m.user_id FROM organization_membership m "
        f"WHERE {member_clause} AND m.status='active')))",
        org_params + member_params,
    )


def append_org_row_filter(where: list, params: list, scope: dict, column: str = "org_id") -> None:
    org_ids = scope_org_ids(scope)
    if not org_ids:
        return
    clause, values = _sql_in(column, org_ids)
    where.append(clause)
    params.extend(values)


def append_content_scope(where: list, params: list, scope: dict, alias: str) -> None:
    """Filter writes with the same visibility as list/detail, including unassigned legacy rows."""
    predicate, values = organization_content_scope(scope, alias)
    if predicate:
        where.append(predicate)
        params.extend(values)


def _restrict_org_admin_fields(scope: dict, fields: dict, *, is_create: bool, kind: str) -> None:
    if scope.get("isPlatformAdmin"):
        return
    fields.pop("org_name", None)
    fields.pop("org_intro", None)
    fields.pop("org_name_snapshot", None)
    if kind == "achievement":
        fields.pop("source_org_name", None)
    if not is_create:
        fields.pop("org_id", None)
        return
    requested = fields.get("org_id")
    org_ids = scope_org_ids(scope)
    if requested is not None and org_ids and int(requested) not in org_ids:
        fields.pop("org_id", None)


def can_claim_unassigned_content(scope: dict, row: dict) -> bool:
    if scope.get("isPlatformAdmin") or not (scope.get("orgId") or scope_org_ids(scope)):
        return False
    if row.get("org_id") is not None or not row.get("owner_user_id"):
        return False
    if row.get("owner_in_org") is False:
        return False
    if row.get("owner_in_org") is True:
        return True
    return row.get("owner_user_id") == scope.get("userId")
