"""Admin dashboard summary, notifications, todos, and trend helpers (extracted from modules.admin.service)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from db import get_cursor
from modules.admin.scope import (
    _coop_org_visibility_sql,
    _sql_in,
    organization_content_scope,
    scope_org_ids,
)


def dashboard_summary(*, get_cursor_fn=get_cursor) -> dict:
    """GET /admin/dashboard/summary —— 单查询真实 COUNT，无假数据、无趋势。"""
    with get_cursor_fn() as cur:
        cur.execute(
            """
            SELECT
              (SELECT COUNT(*) FROM app_user
                WHERE status = 'active' AND deleted_at IS NULL)                 AS users,
              (SELECT COUNT(*) FROM achievement WHERE deleted_at IS NULL)       AS achievements,
              (SELECT COUNT(*) FROM demand WHERE deleted_at IS NULL)            AS demands,
              (SELECT COUNT(*) FROM cooperation_intent)                         AS cooperations,
              (SELECT COUNT(*) FROM achievement
                WHERE status = 'pending_review' AND deleted_at IS NULL)         AS pending_achievements,
              (SELECT COUNT(*) FROM demand
                WHERE status = 'pending_review' AND deleted_at IS NULL)         AS pending_demands,
              (SELECT COUNT(*) FROM organization_application
                WHERE status = 'pending')                                        AS pending_organization_applications,
              (SELECT COUNT(*) FROM organization_admin_application
                WHERE status = 'pending')                                        AS pending_organization_admin_applications,
              (SELECT COUNT(*) FROM organization_membership_application
                WHERE status = 'pending')                                        AS pending_membership_applications,
              (SELECT COUNT(*) FROM cooperation_intent
                WHERE status = 'pending')                                        AS pending_cooperations,
              (SELECT COUNT(*) FROM institution WHERE status = 'active')        AS institutions
            """
        )
        r = cur.fetchone()
        cur.execute("SELECT status, COUNT(*) AS c FROM achievement WHERE deleted_at IS NULL GROUP BY status")
        ach_status = {row["status"]: int(row["c"]) for row in (cur.fetchall() or [])}
        cur.execute("SELECT status, COUNT(*) AS c FROM demand WHERE deleted_at IS NULL GROUP BY status")
        dmd_status = {row["status"]: int(row["c"]) for row in (cur.fetchall() or [])}

    pending_total = sum(
        int(r[key])
        for key in (
            "pending_achievements",
            "pending_demands",
            "pending_organization_applications",
            "pending_organization_admin_applications",
            "pending_membership_applications",
            "pending_cooperations",
        )
    )
    return {
        "users": int(r["users"]),
        "achievements": int(r["achievements"]),
        "demands": int(r["demands"]),
        "cooperations": int(r["cooperations"]),
        "pendingAchievements": int(r["pending_achievements"]),
        "pendingDemands": int(r["pending_demands"]),
        "pendingOrganizationApplications": int(r["pending_organization_applications"]),
        "pendingOrganizationAdminApplications": int(r["pending_organization_admin_applications"]),
        "pendingMembershipApplications": int(r["pending_membership_applications"]),
        "pendingCooperations": int(r["pending_cooperations"]),
        "pendingTotal": pending_total,
        "institutions": int(r["institutions"]),
        "achievementStatusCounts": ach_status,
        "demandStatusCounts": dmd_status,
    }


def _notification_categories(
    *, achievements: int, demands: int, cooperation: int, organization: int, membership: int
) -> dict:
    review_breakdown = {"achievement": int(achievements), "demand": int(demands)}
    categories = {
        "review": sum(review_breakdown.values()),
        "cooperation": int(cooperation),
        "organization": int(organization),
        "membership": int(membership),
    }
    return {"total": sum(categories.values()), "categories": categories, "reviewBreakdown": review_breakdown}


def notification_summary(
    scope: dict | None = None,
    *,
    get_cursor_fn=get_cursor,
    dashboard_summary_fn=None,
) -> dict:
    """轻量后台角标：仅聚合待处理数量，不读取待办正文或列表。"""
    if not scope or scope.get("isPlatformAdmin"):
        if dashboard_summary_fn is not None:
            data = dashboard_summary_fn()
            return _notification_categories(
                achievements=data["pendingAchievements"],
                demands=data["pendingDemands"],
                cooperation=data["pendingCooperations"],
                organization=data["pendingOrganizationApplications"],
                membership=data["pendingOrganizationAdminApplications"] + data["pendingMembershipApplications"],
            )
        with get_cursor_fn() as cur:
            cur.execute(
                """
                SELECT
                  (SELECT COUNT(*) FROM achievement
                    WHERE status = 'pending_review' AND deleted_at IS NULL) AS pending_achievements,
                  (SELECT COUNT(*) FROM demand
                    WHERE status = 'pending_review' AND deleted_at IS NULL) AS pending_demands,
                  (SELECT COUNT(*) FROM organization_application
                    WHERE status = 'pending') AS pending_organization_applications,
                  (SELECT COUNT(*) FROM organization_admin_application
                    WHERE status = 'pending') AS pending_organization_admin_applications,
                  (SELECT COUNT(*) FROM organization_membership_application
                    WHERE status = 'pending') AS pending_membership_applications,
                  (SELECT COUNT(*) FROM cooperation_intent
                    WHERE status = 'pending') AS pending_cooperations
                """
            )
            row = cur.fetchone() or {}
        return _notification_categories(
            achievements=int(row.get("pending_achievements") or 0),
            demands=int(row.get("pending_demands") or 0),
            cooperation=int(row.get("pending_cooperations") or 0),
            organization=int(row.get("pending_organization_applications") or 0),
            membership=(
                int(row.get("pending_organization_admin_applications") or 0)
                + int(row.get("pending_membership_applications") or 0)
            ),
        )

    org_ids = scope_org_ids(scope)
    if not org_ids:
        return _notification_categories(achievements=0, demands=0, cooperation=0, organization=0, membership=0)

    ach_pred, ach_params = organization_content_scope(scope, "a")
    dmd_pred, dmd_params = organization_content_scope(scope, "d")
    coop_sql, coop_params = _coop_org_visibility_sql(scope)
    member_clause, member_params = _sql_in("org_id", org_ids)

    with get_cursor_fn() as cur:
        cur.execute(
            f"""
            SELECT
              (SELECT COUNT(*) FROM achievement a
                WHERE a.status = 'pending_review' AND a.deleted_at IS NULL
                  AND ({ach_pred})) AS pending_achievements,
              (SELECT COUNT(*) FROM demand d
                WHERE d.status = 'pending_review' AND d.deleted_at IS NULL
                  AND ({dmd_pred})) AS pending_demands,
              (SELECT COUNT(*) FROM cooperation_intent ci
                LEFT JOIN achievement a ON ci.target_type = 'achievement' AND ci.target_id = a.id
                LEFT JOIN demand d ON ci.target_type = 'demand' AND ci.target_id = d.id
                WHERE ci.status = 'pending' AND ({coop_sql})) AS pending_cooperations,
              (SELECT COUNT(*) FROM organization_membership_application
                WHERE status = 'pending' AND {member_clause}) AS pending_membership_applications
            """,
            ach_params + dmd_params + coop_params + member_params,
        )
        row = cur.fetchone() or {}

    return _notification_categories(
        achievements=int(row.get("pending_achievements") or 0),
        demands=int(row.get("pending_demands") or 0),
        cooperation=int(row.get("pending_cooperations") or 0),
        organization=0,
        membership=int(row.get("pending_membership_applications") or 0),
    )


def dashboard_todos(limit: int = 20, *, get_cursor_fn=get_cursor) -> dict:
    """Unified system-admin work queue; organization applications appear only once."""
    limit = max(1, min(int(limit or 20), 100))
    union_from = """
            FROM (
                SELECT 'achievement' AS kind, a.id, a.title,
                       COALESCE(a.updated_at, a.created_at) AS created_at
                FROM achievement a
                WHERE a.status = 'pending_review' AND a.deleted_at IS NULL
                UNION ALL
                SELECT 'demand' AS kind, d.id, d.title,
                       COALESCE(d.updated_at, d.created_at) AS created_at
                FROM demand d
                WHERE d.status = 'pending_review' AND d.deleted_at IS NULL
                UNION ALL
                SELECT 'organization_application' AS kind, a.id, a.requested_name AS title, a.created_at
                FROM organization_application a
                WHERE a.status = 'pending'
                UNION ALL
                SELECT 'organization_admin_application' AS kind, a.id,
                       CONCAT(COALESCE(u.user_no, '用户'), ' 申请成为 ', COALESCE(o.name, '机构'), ' 管理员') AS title,
                       a.created_at
                FROM organization_admin_application a
                JOIN app_user u ON u.id = a.user_id
                JOIN institution o ON o.id = a.org_id
                WHERE a.status = 'pending'
                UNION ALL
                SELECT 'membership_application' AS kind, a.id,
                       CONCAT(COALESCE(u.user_no, '用户'), ' 申请加入 ', COALESCE(o.name, '机构')) AS title,
                       a.created_at
                FROM organization_membership_application a
                JOIN app_user u ON u.id = a.user_id
                JOIN institution o ON o.id = a.org_id
                WHERE a.status = 'pending'
                UNION ALL
                SELECT 'cooperation' AS kind, c.id,
                       COALESCE(a.title, d.title, '待处理合作对接') AS title, c.created_at
                FROM cooperation_intent c
                LEFT JOIN achievement a ON c.target_type = 'achievement' AND c.target_id = a.id
                LEFT JOIN demand d ON c.target_type = 'demand' AND c.target_id = d.id
                WHERE c.status = 'pending'
            ) AS todo
    """
    with get_cursor_fn() as cur:
        cur.execute(f"SELECT COUNT(*) AS total {union_from}")
        total = int((cur.fetchone() or {}).get("total") or 0)
        cur.execute(
            f"""
            SELECT kind, id, title, created_at
            {union_from}
            ORDER BY created_at DESC, id DESC
            LIMIT %s
            """,
            (limit,),
        )
        rows = cur.fetchall() or []

    routes = {
        "achievement": "/admin/achievements",
        "demand": "/admin/requirements",
        "organization_application": "/admin/membership-review?tab=organization",
        "organization_admin_application": "/admin/membership-review?tab=org-admin",
        "membership_application": "/admin/membership-review?tab=member",
        "cooperation": "/admin/cooperation",
    }
    labels = {
        "achievement": "成果待审",
        "demand": "需求待审",
        "organization_application": "机构入驻审核",
        "organization_admin_application": "机构管理员审核",
        "membership_application": "成员认证审核",
        "cooperation": "待处理对接",
    }
    items = [
        {
            "id": f"{row['kind']}-{row['id']}",
            "kind": row["kind"],
            "title": row.get("title") or "待处理事项",
            "label": labels[row["kind"]],
            "route": routes[row["kind"]],
            "createdAt": row.get("created_at"),
        }
        for row in rows
    ]
    return {"total": total, "list": items}


def dashboard_trend(days, *, get_cursor_fn=get_cursor) -> dict:
    """GET /admin/dashboard/trend?days= —— 近 N 日每日新增（用户/成果/需求），按配置业务时区自然日聚合。"""
    from zoneinfo import ZoneInfo

    from config import settings

    try:
        days = int(days)
    except (ValueError, TypeError):
        days = 7
    days = max(1, min(90, days))

    try:
        tz = ZoneInfo(settings.BUSINESS_TIMEZONE)
    except Exception:
        tz = ZoneInfo("Asia/Shanghai")
    tz_name = getattr(tz, "key", None) or settings.BUSINESS_TIMEZONE

    today = datetime.now(UTC).astimezone(tz).date()
    start_date = today - timedelta(days=days - 1)
    window_start_utc = datetime.combine(start_date, datetime.min.time(), tzinfo=tz).astimezone(UTC)

    def _collect_counts(rows) -> dict[str, int]:
        counts: dict[str, int] = {}
        for row in rows or []:
            key = str(row.get("day") or "")
            if key:
                counts[key] = counts.get(key, 0) + int(row.get("c") or 0)
        return counts

    with get_cursor_fn() as cur:
        cur.execute(
            """
            SELECT to_char(created_at AT TIME ZONE %s, 'YYYY-MM-DD') AS day,
                   COUNT(*) AS c
            FROM app_user
            WHERE created_at >= %s
                  AND deleted_at IS NULL
            GROUP BY 1
            """,
            (tz_name, window_start_utc),
        )
        users = _collect_counts(cur.fetchall())
        cur.execute(
            """
            SELECT to_char(created_at AT TIME ZONE %s, 'YYYY-MM-DD') AS day,
                   COUNT(*) AS c
            FROM achievement
            WHERE created_at >= %s
                  AND deleted_at IS NULL
            GROUP BY 1
            """,
            (tz_name, window_start_utc),
        )
        achievements = _collect_counts(cur.fetchall())
        cur.execute(
            """
            SELECT to_char(created_at AT TIME ZONE %s, 'YYYY-MM-DD') AS day,
                   COUNT(*) AS c
            FROM demand
            WHERE created_at >= %s
                  AND deleted_at IS NULL
            GROUP BY 1
            """,
            (tz_name, window_start_utc),
        )
        demands = _collect_counts(cur.fetchall())

    labels, dates, users_seq, ach_seq, dmd_seq = [], [], [], [], []
    for i in range(days):
        day = start_date + timedelta(days=i)
        full_key = day.strftime("%Y-%m-%d")
        short_key = day.strftime("%m-%d")
        labels.append(short_key)
        dates.append(full_key)
        users_seq.append(users.get(full_key, users.get(short_key, 0)))
        ach_seq.append(achievements.get(full_key, achievements.get(short_key, 0)))
        dmd_seq.append(demands.get(full_key, demands.get(short_key, 0)))

    return {
        "days": days,
        "timezone": tz_name,
        "dateRange": {"start": dates[0], "end": dates[-1]} if dates else None,
        "labels": labels,
        "dates": dates,
        "users": users_seq,
        "achievements": ach_seq,
        "demands": dmd_seq,
    }
