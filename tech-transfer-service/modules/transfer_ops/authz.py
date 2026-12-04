"""技术转移业务资源级授权与一致性校验服务（Phase P5-P8-R1 Batch A）。"""

from __future__ import annotations

from typing import Any

from core.errors import bad_request, forbidden, not_found
from core.resource_scope import ResourceScope, resolve_resource_scope


def resolve_transfer_scope(actor: dict[str, Any] | None) -> ResourceScope:
    return resolve_resource_scope(actor)


def assert_org_writable(cur: Any, scope: ResourceScope, requested_org_id: Any) -> int | None:
    """解析并校验写入目标机构：严禁信任客户端声明的跨机构 orgId。"""
    req_org: int | None = int(requested_org_id) if requested_org_id is not None else None

    if scope.data_scope == "org":
        if not scope.organization_ids:
            raise forbidden("当前机构管理员未绑定有效机构")
        if req_org is None:
            req_org = scope.organization_ids[0]
        elif req_org not in scope.organization_ids:
            raise forbidden("无权操作其他机构资源")
    elif scope.data_scope == "self":
        if req_org is not None:
            cur.execute(
                """
                SELECT 1 FROM organization_membership
                 WHERE org_id = %s AND user_id = %s AND status = 'active'
                 LIMIT 1
                """,
                (req_org, scope.user_id),
            )
            if not cur.fetchone():
                raise forbidden("个人范围仅可关联本人活跃所属机构")

    if req_org is not None:
        cur.execute("SELECT id, status FROM institution WHERE id = %s FOR SHARE", (req_org,))
        inst = cur.fetchone()
        if not inst:
            raise not_found("指定机构不存在")
        if inst.get("status") != "active":
            raise bad_request("指定机构已停用或未启用")
    return req_org


def assert_manager_assignable(
    cur: Any,
    scope: ResourceScope,
    manager_user_id: int,
    target_org_id: int | None,
) -> int:
    """校验项目/线索负责人存在、启用且在当前管理员可分配范围内。"""
    uid = int(manager_user_id)
    cur.execute("SELECT id, status FROM app_user WHERE id = %s AND deleted_at IS NULL FOR SHARE", (uid,))
    user_row = cur.fetchone()
    if not user_row:
        raise not_found("指定的负责人不存在")
    if user_row.get("status") != "active":
        raise bad_request("指定的负责人账号已停用")

    if scope.is_platform_wide:
        return uid

    if scope.data_scope == "self":
        if uid != scope.user_id:
            raise forbidden("个人范围仅允许将负责人分配给本人")
        return uid

    # org scope: 允许本人或目标机构活跃成员
    if uid == scope.user_id:
        return uid

    allowed_orgs = [target_org_id] if target_org_id is not None else list(scope.organization_ids)
    if not allowed_orgs:
        raise forbidden("当前机构管理员未绑定有效机构")
    ph = ",".join(["%s"] * len(allowed_orgs))
    cur.execute(
        f"""
        SELECT 1 FROM organization_membership
         WHERE user_id = %s AND status = 'active' AND org_id IN ({ph})
         LIMIT 1
        """,
        [uid, *allowed_orgs],
    )
    if not cur.fetchone():
        raise forbidden("无权将负责人指定为非本机构活跃成员")
    return uid


def verify_linked_lead(
    cur: Any,
    scope: ResourceScope,
    lead_id: int,
    target_org_id: int | None,
) -> dict[str, Any]:
    """校验关联线索存在、未越权且与项目归属机构一致。"""
    cur.execute("SELECT * FROM transfer_lead WHERE id = %s FOR SHARE", (int(lead_id),))
    row = cur.fetchone()
    if not row:
        raise not_found("关联线索不存在")

    if not scope.is_platform_wide:
        if scope.data_scope == "org":
            if row.get("org_id") is None or int(row["org_id"]) not in scope.organization_ids:
                raise forbidden("无权关联其他机构的私有线索")
        elif row.get("manager_user_id") != scope.user_id:
            raise forbidden("无权关联他人负责的线索")

    if (
        not scope.is_platform_wide
        and target_org_id is not None
        and row.get("org_id") is not None
        and int(row["org_id"]) != int(target_org_id)
    ):
        raise forbidden("项目所属机构与关联线索机构不一致")
    return row


def verify_linked_cooperation(cur: Any, scope: ResourceScope, cooperation_intent_id: int) -> dict[str, Any]:
    """校验关联合作意向存在、状态合法且在当前授权范围内。"""
    cur.execute(
        """
        SELECT ci.*,
               COALESCE(ci.target_org_id, a.org_id, d.org_id) AS resolved_org_id
          FROM cooperation_intent ci
          LEFT JOIN achievement a ON ci.target_type = 'achievement' AND ci.target_id = a.id
          LEFT JOIN demand d ON ci.target_type = 'demand' AND ci.target_id = d.id
         WHERE ci.id = %s
         FOR SHARE OF ci
        """,
        (int(cooperation_intent_id),),
    )
    row = cur.fetchone()
    if not row:
        raise not_found("关联合作意向不存在")
    if row.get("status") in ("cancelled", "rejected"):
        raise bad_request("已取消或已拒绝的合作意向不可关联为转化项目")

    if scope.is_platform_wide:
        return row

    if scope.data_scope == "org":
        resolved_org = row.get("resolved_org_id")
        if resolved_org is not None and int(resolved_org) in scope.organization_ids:
            return row
        if row.get("initiator_user_id") is not None and scope.organization_ids:
            ph = ",".join(["%s"] * len(scope.organization_ids))
            cur.execute(
                f"""
                SELECT 1 FROM organization_membership
                 WHERE user_id = %s AND status = 'active' AND org_id IN ({ph})
                 LIMIT 1
                """,
                [row["initiator_user_id"], *scope.organization_ids],
            )
            if cur.fetchone():
                return row
        raise forbidden("无权关联其他机构的合作意向")

    if scope.user_id not in (
        row.get("initiator_user_id"),
        row.get("target_owner_user_id"),
        row.get("handled_by_user_id"),
    ):
        raise forbidden("无权关联非本人参与的合作意向")
    return row


def verify_linked_content(
    cur: Any,
    scope: ResourceScope,
    content_type: str,
    content_id: int,
    *,
    require_published: bool = False,
) -> dict[str, Any]:
    """校验关联成果或需求存在、未删除、状态有效且当前用户有权读取/关联。"""
    if content_type not in ("achievement", "demand"):
        raise bad_request("sourceType 必须为 achievement 或 demand")
    table = "achievement" if content_type == "achievement" else "demand"
    label = "成果" if content_type == "achievement" else "技术需求"

    cur.execute(
        f"SELECT id, title, status, org_id, owner_user_id, deleted_at FROM {table} WHERE id = %s FOR SHARE",
        (int(content_id),),
    )
    row = cur.fetchone()
    if not row or row.get("deleted_at") is not None:
        raise not_found(f"关联{label}不存在或已删除")

    status = str(row.get("status") or "")
    if status in ("offline", "closed", "rejected"):
        raise bad_request(f"已下架/关闭/驳回的{label}不可关联")
    if require_published and status != "published":
        raise bad_request(f"仅允许关联已发布的{label}")

    if status != "published" and not scope.is_platform_wide:
        if scope.data_scope == "org":
            if row.get("org_id") is None or int(row["org_id"]) not in scope.organization_ids:
                raise forbidden(f"无权访问其他机构未公开{label}")
        elif row.get("owner_user_id") != scope.user_id:
            raise forbidden(f"无权访问他人未公开{label}")
    return row


def assert_lead_access(
    cur: Any,
    scope: ResourceScope,
    lead_id: int,
    *,
    lock_for_update: bool = False,
) -> dict[str, Any]:
    lock_sql = " FOR UPDATE" if lock_for_update else " FOR SHARE"
    cur.execute(f"SELECT * FROM transfer_lead WHERE id = %s{lock_sql}", (int(lead_id),))
    row = cur.fetchone()
    if not row:
        raise not_found("线索不存在")
    if scope.is_platform_wide:
        return row
    if scope.data_scope == "org":
        if row.get("org_id") is None or int(row["org_id"]) not in scope.organization_ids:
            raise forbidden("无权访问或操作其他机构线索")
        return row
    if row.get("manager_user_id") != scope.user_id:
        raise forbidden("仅可访问或操作本人负责的线索")
    return row


def assert_project_access(
    cur: Any,
    scope: ResourceScope,
    project_id: int,
    *,
    lock_for_update: bool = False,
) -> dict[str, Any]:
    lock_sql = " FOR UPDATE" if lock_for_update else " FOR SHARE"
    cur.execute(f"SELECT * FROM transfer_project WHERE id = %s{lock_sql}", (int(project_id),))
    row = cur.fetchone()
    if not row:
        raise not_found("转化项目不存在")
    if scope.is_platform_wide:
        return row
    if scope.data_scope == "org":
        if row.get("org_id") is None or int(row["org_id"]) not in scope.organization_ids:
            raise forbidden("无权访问或操作其他机构转化项目")
        return row
    if row.get("manager_user_id") != scope.user_id:
        raise forbidden("仅可访问或操作本人负责的转化项目")
    return row


def assert_milestone_access(
    cur: Any,
    scope: ResourceScope,
    milestone_id: int,
    *,
    lock_for_update: bool = False,
) -> dict[str, Any]:
    lock_sql = " FOR UPDATE OF m" if lock_for_update else " FOR SHARE OF m"
    cur.execute(
        f"""
        SELECT m.*,
               p.org_id AS project_org_id,
               p.manager_user_id AS project_manager_user_id,
               p.status AS project_status
          FROM transfer_project_milestone m
          JOIN transfer_project p ON p.id = m.project_id
         WHERE m.id = %s{lock_sql}
        """,
        (int(milestone_id),),
    )
    row = cur.fetchone()
    if not row:
        raise not_found("项目里程碑不存在")
    if scope.is_platform_wide:
        return row
    if scope.data_scope == "org":
        if row.get("project_org_id") is None or int(row["project_org_id"]) not in scope.organization_ids:
            raise forbidden("无权操作其他机构项目的里程碑")
        return row
    if row.get("project_manager_user_id") != scope.user_id:
        raise forbidden("仅可操作本人负责项目的里程碑")
    return row
