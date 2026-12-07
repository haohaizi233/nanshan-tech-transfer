"""
需求模块服务层 —— 列表、详情、创建、编辑、状态机（submit/cancel/close）

Architecture source: 04-backend-domain-design.md §4.6, 05-data-model-design.md §5,
                     06-api-design.md §8（需求组）、§5.2/§5.5（状态机与权限矩阵）
状态机（后端强校验，前端按钮仅引导）:
  draft / rejected → pending_review   (submit)
  published        → cancelled        (cancel)
  published / matched → closed        (close)
"""

import json
import re

from core.contact_validation import validate_email, validate_phone
from core.cooperation_capacity import normalize_cooperation_capacity
from core.errors import (
    bad_request,
    conflict,
    demand_conflict,
    demand_forbidden,
    demand_not_found,
)
from core.masking import mask_contact
from db import get_cursor
from modules.audit.service import record as audit_record
from modules.cooperation.service import can_access_target, has_accepted_intent, is_accepted_dock_party
from modules.membership.service import assert_active_membership, resolve_content_organization
from modules.moderation.service import assert_allowed, moderate_fields

# 状态流转表（06 §5.5 权限矩阵）
TRANSITIONS = {
    "submit": {"from": ("draft", "rejected"), "to": "pending_review", "action": "demand.submit"},
    "cancel": {"from": ("published",), "to": "cancelled", "action": "demand.cancel"},
    "close": {"from": ("published", "matched"), "to": "closed", "action": "demand.close"},
}

EDITABLE_STATUSES = ("draft", "rejected")

SORT_WHITELIST = {
    "published_at.desc": "d.published_at DESC, d.id DESC",
    "created_at.desc": "d.created_at DESC, d.id DESC",
}

_UPSERT_FIELDS = (
    "title",
    "categoryId",
    "orgId",
    "description",
    "region",
    "coopMode",
    "budgetMinWan",
    "budgetMaxWan",
    "budgetNegotiable",
    "expectDeadline",
    "deadlineDesc",
    "contactName",
    "contactTitle",
    "contactPhone",
    "contactEmail",
    "contactWechat",
)


def _parse_cooperation_capacity(body, fields, partial=False):
    """公开内容默认可并行且不限量；有限名额由 accept 事务原子扣减。"""
    if "cooperationPolicy" in body:
        policy = body["cooperationPolicy"]
        if policy not in ("parallel", "exclusive"):
            raise bad_request("cooperationPolicy 必须是 parallel 或 exclusive")
        fields["cooperation_policy"] = policy
    if "cooperationCapacity" in body:
        capacity = normalize_cooperation_capacity(body["cooperationCapacity"])
        if capacity is None or capacity == "":
            fields["cooperation_capacity"] = None
            fields["cooperation_remaining"] = None
        else:
            if fields.get("cooperation_policy") == "exclusive" and capacity != 1:
                raise bad_request("exclusive 仅允许 1 个对接名额")
            fields["cooperation_capacity"] = capacity
            # 创建时直接置满；编辑时由 update_demand 按 delta 调整 remaining
            if not partial:
                fields["cooperation_remaining"] = capacity


# ── 参数解析与校验 ───────────────────────────────────────────


def _parse_page_args(args):
    try:
        page = max(1, int(args.get("page") or 1))
    except (ValueError, TypeError):
        page = 1
    try:
        page_size = max(1, min(50, int(args.get("pageSize") or 10)))
    except (ValueError, TypeError):
        page_size = 10
    keyword = (args.get("keyword") or "").strip()
    return page, page_size, keyword


def _parse_upsert_body(body: dict, partial: bool):
    """校验 DemandUpsertRequest，返回 (db_fields, tags)

    partial=True（PATCH）：只取传入字段；False（POST）：title/description 必填。
    """
    if not isinstance(body, dict):
        raise bad_request("请求体必须是 JSON 对象")

    fields = {}
    if "title" in body and body["title"] is not None:
        title = str(body["title"]).strip()
        if not title:
            raise bad_request("title 不能为空")
        if len(title) > 200:
            raise bad_request("title 长度不能超过 200")
        fields["title"] = title
    elif not partial:
        raise bad_request("title 必填")

    if "description" in body and body["description"] is not None:
        description = str(body["description"]).strip()
        if not description:
            raise bad_request("description 不能为空")
        fields["description"] = description
    elif not partial:
        raise bad_request("description 必填")

    for key, column, max_len in (
        ("region", "region", 64),
        ("deadlineDesc", "deadline_desc", 128),
        ("contactName", "contact_name", 64),
        ("contactTitle", "contact_title", 64),
        ("contactPhone", "contact_phone", 32),
        ("contactEmail", "contact_email", 128),
        ("contactWechat", "contact_wechat", 64),
    ):
        if key in body and body[key] is not None:
            val = str(body[key]).strip()
            if len(val) > max_len:
                raise bad_request(f"{key} 长度不能超过 {max_len}")
            fields[column] = val or None
    if fields.get("contact_phone"):
        fields["contact_phone"] = validate_phone(fields["contact_phone"], field_name="联系电话")
    if fields.get("contact_email"):
        fields["contact_email"] = validate_email(fields["contact_email"], field_name="联系邮箱")

    if "coopMode" in body and body["coopMode"] is not None:
        modes = body["coopMode"]
        if not isinstance(modes, list) or any(not isinstance(m, str) for m in modes):
            raise bad_request("coopMode 必须是字符串数组")
        fields["coop_mode"] = json.dumps([m.strip() for m in modes if m.strip()], ensure_ascii=False)

    for key in ("budgetMinWan", "budgetMaxWan"):
        if key in body and body[key] is not None:
            try:
                val = float(body[key])
            except (ValueError, TypeError):
                raise bad_request(f"{key} 必须是数字")
            if val < 0:
                raise bad_request(f"{key} 不能为负数")
            fields["budget_min_wan" if key == "budgetMinWan" else "budget_max_wan"] = val

    if "budgetNegotiable" in body and body["budgetNegotiable"] is not None:
        if not isinstance(body["budgetNegotiable"], bool):
            raise bad_request("budgetNegotiable 必须是布尔值")
        fields["budget_negotiable"] = bool(body["budgetNegotiable"])

    if "expectDeadline" in body and body["expectDeadline"] is not None:
        val = str(body["expectDeadline"]).strip()
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", val):
            raise bad_request("expectDeadline 格式必须是 YYYY-MM-DD")
        fields["expect_deadline"] = val

    if "categoryId" in body and body["categoryId"] is not None:
        try:
            fields["category_id"] = int(body["categoryId"])
        except (ValueError, TypeError):
            raise bad_request("categoryId 必须是整数")

    if "orgId" in body and body["orgId"] is not None:
        try:
            fields["org_id"] = int(body["orgId"])
        except (ValueError, TypeError):
            raise bad_request("orgId 必须是整数")

    _parse_cooperation_capacity(body, fields, partial=partial)

    # Legacy organization names are display snapshots, never canonical identities.
    if "orgName" in body and body["orgName"] is not None:
        org_name = str(body["orgName"]).strip()
        if len(org_name) > 128:
            raise bad_request("orgName 长度不能超过 128")
        fields["org_name_snapshot"] = org_name or None

    if "orgIntro" in body and body["orgIntro"] is not None:
        org_intro = str(body["orgIntro"]).strip()
        if len(org_intro) > 2000:
            raise bad_request("orgIntro 长度不能超过 2000")
        fields["org_intro"] = org_intro or None

    if "categoryName" in body and body["categoryName"] is not None:
        category_name = str(body["categoryName"]).strip()
        if len(category_name) > 64:
            raise bad_request("categoryName 长度不能超过 64")
        fields["category_name"] = category_name or None

    tags = body.get("tags")
    if tags is not None:
        if not isinstance(tags, list) or any(not isinstance(t, str) for t in tags):
            raise bad_request("tags 必须是字符串数组")

    attachments = body.get("attachments")
    if attachments is not None:
        if not isinstance(attachments, list) or len(attachments) > 20:
            raise bad_request("attachments 必须是最多 20 项的数组")
        cleaned = []
        for index, item in enumerate(attachments):
            if not isinstance(item, dict):
                raise bad_request(f"attachments[{index}] 必须是对象")
            try:
                file_id = int(item.get("fileId"))
            except (ValueError, TypeError):
                raise bad_request(f"attachments[{index}].fileId 无效")
            role = item.get("role", "attachment")
            if role not in ("attachment", "image", "specification"):
                raise bad_request(f"attachments[{index}].role 无效")
            cleaned.append(
                {
                    "fileId": file_id,
                    "role": role,
                    "caption": str(item.get("caption") or "").strip()[:500] or None,
                    "sort": index,
                }
            )
        attachments = cleaned

    return fields, tags, attachments


def _validate_refs(cur, fields):
    """Validate foreign keys; user publication also requires active membership."""
    if "category_id" in fields:
        cur.execute("SELECT id FROM demand_category WHERE id=%s", (fields["category_id"],))
        if not cur.fetchone():
            raise bad_request("categoryId 不存在")
    if "org_id" in fields:
        cur.execute("SELECT id FROM institution WHERE id=%s", (fields["org_id"],))
        if not cur.fetchone():
            raise bad_request("orgId 不存在")


def _resolve_name_refs(cur, fields, *, allow_org_mutate=True):
    """Legacy administrative entry only; never used by user create/update paths.

    Institution administrators must not resolve orgName into a different org_id.
    """
    if not allow_org_mutate:
        fields.pop("org_name_snapshot", None)
        fields.pop("org_intro", None)
        _resolve_category_name(cur, fields)
        return
    org_name = fields.pop("org_name_snapshot", None)
    org_intro = fields.pop("org_intro", None)
    if org_intro and not org_name:
        raise bad_request("orgIntro 需与 orgName 一起提供")
    if org_name:
        # 统一机构目录 institution：按名称 get-or-create
        # （source_site='organization' 标记来自表单/旧组织表路径，source_pk 留空不参与唯一溯源）
        cur.execute("SELECT id FROM institution WHERE name=%s", (org_name,))
        row = cur.fetchone()
        if row:
            org_id = row["id"]
            if org_intro:
                cur.execute(
                    "UPDATE institution SET intro=%s WHERE id=%s AND (intro IS NULL OR intro='')",
                    (org_intro, org_id),
                )
        else:
            cur.execute(
                """
                INSERT INTO institution (kind, name, intro, user_type, source_site)
                VALUES ('enterprise', %s, %s, 'enterprise', 'organization')
                RETURNING id
                """,
                (org_name, org_intro),
            )
            org_id = cur.fetchone()["id"]
        fields["org_id"] = org_id
        # Explicit admin correction must also supersede any old user snapshot.
        fields["org_name_snapshot"] = None
    _resolve_category_name(cur, fields)


def _resolve_category_name(cur, fields):
    """Preserve legacy category resolution; organization text cannot mutate organizations."""
    org_intro = fields.pop("org_intro", None)
    category_name = fields.pop("category_name", None)

    if org_intro and not fields.get("org_name_snapshot"):
        raise bad_request("orgIntro 需与 orgName 一起提供")

    if category_name:
        cur.execute(
            "SELECT id FROM demand_category WHERE code=%s OR name=%s",
            (category_name, category_name),
        )
        row = cur.fetchone()
        if row:
            fields["category_id"] = row["id"]
        else:
            cur.execute(
                "INSERT INTO demand_category (code, name) VALUES (%s, %s) RETURNING id",
                (category_name, category_name),
            )
            fields["category_id"] = cur.fetchone()["id"]


# ── 标签 ─────────────────────────────────────────────────────


def _load_tags(cur, demand_ids):
    if not demand_ids:
        return {}
    placeholders = ",".join(["%s"] * len(demand_ids))
    cur.execute(
        f"""
        SELECT r.demand_id, t.name
        FROM demand_tag_relation r
        JOIN demand_tag t ON r.tag_id = t.id
        WHERE r.demand_id IN ({placeholders})
        ORDER BY t.id
        """,
        tuple(demand_ids),
    )
    result = {}
    for row in cur.fetchall() or []:
        result.setdefault(row["demand_id"], []).append(row["name"])
    return result


def _sync_tags(cur, demand_id: int, tag_names):
    if tag_names is None:
        return
    names = [n.strip()[:64] for n in tag_names if n and n.strip()]
    cur.execute("DELETE FROM demand_tag_relation WHERE demand_id=%s", (demand_id,))
    for name in dict.fromkeys(names):
        cur.execute("SELECT id FROM demand_tag WHERE code=%s", (name,))
        row = cur.fetchone()
        if row:
            tag_id = row["id"]
        else:
            cur.execute(
                "INSERT INTO demand_tag (code, name) VALUES (%s, %s) RETURNING id",
                (name, name),
            )
            tag_id = cur.fetchone()["id"]
        cur.execute(
            "INSERT INTO demand_tag_relation (demand_id, tag_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (demand_id, tag_id),
        )


def _org_cert_payload(row):
    org_id = row.get("org_id")
    return {"orgId": org_id, "orgCertified": org_id is not None}


# ── 行转 DTO ─────────────────────────────────────────────────


def _parse_json(raw):
    if raw and isinstance(raw, str):
        try:
            return json.loads(raw)
        except (ValueError, TypeError):
            return []
    return raw or []


def _row_to_summary(row, tags, user_id):
    is_owner = row["owner_user_id"] == user_id
    return {
        "id": row["id"],
        "title": row["title"],
        "orgName": row.get("org_name"),
        "orgId": row.get("org_id"),
        "orgCertified": row.get("org_id") is not None,
        "region": row.get("region"),
        "coopMode": _parse_json(row.get("coop_mode")),
        "budgetMinWan": float(row["budget_min_wan"]) if row.get("budget_min_wan") is not None else None,
        "budgetMaxWan": float(row["budget_max_wan"]) if row.get("budget_max_wan") is not None else None,
        "budgetNegotiable": bool(row.get("budget_negotiable")),
        "deadlineDesc": row.get("deadline_desc"),
        "categoryName": row.get("category_name"),
        "tags": tags.get(row["id"], []),
        "status": row["status"],
        "isMine": is_owner,
        "platformAssisted": row["owner_user_id"] is None,
        "version": row.get("version"),
        # 审核反馈仅返回给本人，公开列表与其他用户不暴露原因。
        "rejectReason": row.get("reject_reason") if is_owner else None,
        "viewCount": int(row.get("view_count") or 0),
        "publishedAt": row["published_at"].strftime("%Y-%m-%d %H:%M") if row.get("published_at") else None,
    }


def _row_to_detail(row, tags, user_id, contact_visible=False, attachments=None):
    is_owner = row["owner_user_id"] == user_id
    detail = _row_to_summary(row, tags, user_id)
    # 联系方式：仅发布方本人或已被接受的对接（accepted/confirmed/completed）可见明文，
    # 其余查看者（含未登录游客）一律脱敏 —— 防止绕过平台私下联系。
    if contact_visible:
        contact = {
            "contactName": row.get("contact_name"),
            "contactTitle": row.get("contact_title"),
            "contactPhone": row.get("contact_phone"),
            "contactEmail": row.get("contact_email"),
            "contactWechat": row.get("contact_wechat"),
        }
    else:
        contact = mask_contact(
            {
                "contactName": row.get("contact_name"),
                "contactTitle": row.get("contact_title"),
                "contactPhone": row.get("contact_phone"),
                "contactEmail": row.get("contact_email"),
                "contactWechat": row.get("contact_wechat"),
            }
        )
    detail.update(
        {
            "version": row["version"],
            "rejectReason": row.get("reject_reason") if is_owner else None,
            "description": row["description"],
            "expectDeadline": str(row["expect_deadline"]) if row.get("expect_deadline") else None,
            "orgIntro": row.get("org_intro"),
            "attachments": attachments or [],
            **contact,
        }
    )
    return detail


# ── 查询 ─────────────────────────────────────────────────────

_BASE_SELECT = """
    SELECT d.*, CASE
               WHEN d.org_id IS NOT NULL THEN COALESCE(o.name, d.org_name_snapshot)
               ELSE d.org_name_snapshot
           END AS org_name,
           o.intro AS org_intro,
           c.name AS category_name, c.code AS category_code
    FROM demand d
    LEFT JOIN institution o ON d.org_id = o.id
    LEFT JOIN demand_category c ON d.category_id = c.id
"""


def list_demands(args, user_id: int):
    page, page_size, keyword = _parse_page_args(args)
    category_code = (args.get("categoryCode") or "").strip()
    include_mine = str(args.get("includeMine") or "").lower() in ("1", "true", "yes")
    sort = SORT_WHITELIST.get(args.get("sort") or "published_at.desc", SORT_WHITELIST["published_at.desc"])

    where = " WHERE d.deleted_at IS NULL AND d.status='published'"
    if include_mine:
        where = " WHERE d.deleted_at IS NULL AND (d.status='published' OR d.owner_user_id=%s)"
    params = [user_id] if include_mine else []

    if keyword:
        where += " AND (d.title LIKE %s OR d.description LIKE %s OR CASE WHEN d.org_id IS NOT NULL THEN COALESCE(o.name, d.org_name_snapshot) ELSE d.org_name_snapshot END LIKE %s)"
        like = f"%{keyword}%"
        params.extend([like, like, like])

    if category_code:
        where += " AND c.code=%s"
        params.append(category_code)

    with get_cursor() as cur:
        cur.execute(
            f"SELECT COUNT(*) AS c FROM demand d LEFT JOIN institution o ON d.org_id=o.id LEFT JOIN demand_category c ON d.category_id=c.id{where}",
            params,
        )
        total = int((cur.fetchone() or {}).get("c") or 0)

        offset = (page - 1) * page_size
        cur.execute(f"{_BASE_SELECT}{where} ORDER BY {sort} LIMIT %s OFFSET %s", params + [page_size, offset])
        rows = cur.fetchall() or []
        tags = _load_tags(cur, [r["id"] for r in rows])

    return {
        "total": total,
        "page": page,
        "pageSize": page_size,
        "totalPages": (total + page_size - 1) // page_size if total else 0,
        "list": [_row_to_summary(r, tags, user_id) for r in rows],
    }


def list_my_demands(user_id: int, args):
    page, page_size, _ = _parse_page_args(args)
    status = (args.get("status") or "").strip()

    where = " WHERE d.deleted_at IS NULL AND d.owner_user_id=%s"
    params = [user_id]
    if status:
        where += " AND d.status=%s"
        params.append(status)

    with get_cursor() as cur:
        cur.execute(f"SELECT COUNT(*) AS c FROM demand d{where}", params)
        total = int((cur.fetchone() or {}).get("c") or 0)

        offset = (page - 1) * page_size
        cur.execute(
            f"{_BASE_SELECT}{where} ORDER BY d.created_at DESC, d.id DESC LIMIT %s OFFSET %s",
            params + [page_size, offset],
        )
        rows = cur.fetchall() or []
        tags = _load_tags(cur, [r["id"] for r in rows])

    return {
        "total": total,
        "page": page,
        "pageSize": page_size,
        "totalPages": (total + page_size - 1) // page_size if total else 0,
        "list": [_row_to_summary(r, tags, user_id) for r in rows],
    }


def _get_demand_row(cur, demand_id: int):
    cur.execute(f"{_BASE_SELECT} WHERE d.id=%s AND d.deleted_at IS NULL", (demand_id,))
    return cur.fetchone()


def get_demand_detail(demand_id: int, user_id: int):
    with get_cursor(commit=True) as cur:
        row = _get_demand_row(cur, demand_id)
        if not row:
            raise demand_not_found()
        dock_party = False
        if row["status"] != "published" and row["owner_user_id"] != user_id:
            dock_party = is_accepted_dock_party(cur, "demand", demand_id, user_id)
        if not can_access_target(
            user_id,
            owner_user_id=row["owner_user_id"],
            status=row["status"],
            is_dock_party=dock_party,
        ):
            # 防探测：非公开需求仅 owner 或已接受对接的双方可见。
            raise demand_not_found()

        # 草稿/驳回等非公开内容不计入浏览量；已发布内容在同一事务中原子累加。
        if row["status"] == "published":
            cur.execute(
                """
                UPDATE demand
                SET view_count = view_count + 1
                WHERE id=%s AND status='published' AND deleted_at IS NULL
                RETURNING view_count
                """,
                (demand_id,),
            )
            row["view_count"] = (cur.fetchone() or {}).get("view_count", 0)
            # R9.1 真实业务事件：需求浏览（统计事件 Savepoint 隔离，失败不影响浏览）
            from modules.analytics.service import record_product_event

            record_product_event(
                "demand_viewed",
                actor_user_id=user_id,
                target_type="demand",
                target_id=demand_id,
                metadata={"source": "api", "targetType": "demand"},
                cur=cur,
            )

        tags = _load_tags(cur, [demand_id])
        contact_visible = row["owner_user_id"] == user_id or has_accepted_intent(cur, "demand", demand_id, user_id)
        attachments = _load_attachments(cur, demand_id)
    return _row_to_detail(row, tags, user_id, contact_visible, attachments)


# ── 写操作 ───────────────────────────────────────────────────


def create_demand(user_id: int, user_no: str, body: dict, request_id=None):
    fields, tags, attachments = _parse_upsert_body(body, partial=False)
    if "ownerUserId" in body:
        print(f"[demand] WARNING: request body contains ownerUserId (ignored), user={user_no}")
    if fields.get("budget_min_wan") is not None and fields.get("budget_max_wan") is not None:
        if fields["budget_min_wan"] > fields["budget_max_wan"]:
            raise bad_request("budgetMinWan 不能大于 budgetMaxWan")

    with get_cursor(commit=True) as cur:
        # 用户填写的机构名称只保留为展示快照；canonical 归属必须来自 orgId。
        _resolve_category_name(cur, fields)
        selected_org_id = resolve_content_organization(cur, user_id, fields.get("org_id"))
        if selected_org_id is not None:
            fields["org_id"] = selected_org_id
        _validate_refs(cur, fields)
        cur.execute(
            """
            INSERT INTO demand
                (owner_user_id, created_by_user_id, title, category_id, org_id, org_name_snapshot, description, region,
                 coop_mode, budget_min_wan, budget_max_wan, budget_negotiable,
                 expect_deadline, deadline_desc, contact_name, contact_title,
                 contact_phone, contact_email, contact_wechat, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'draft')
            RETURNING id
            """,
            (
                user_id,
                user_id,
                fields.get("title"),
                fields.get("category_id"),
                fields.get("org_id"),
                fields.get("org_name_snapshot"),
                fields.get("description"),
                fields.get("region"),
                fields.get("coop_mode"),
                fields.get("budget_min_wan"),
                fields.get("budget_max_wan"),
                fields.get("budget_negotiable", False),
                fields.get("expect_deadline"),
                fields.get("deadline_desc"),
                fields.get("contact_name"),
                fields.get("contact_title"),
                fields.get("contact_phone"),
                fields.get("contact_email"),
                fields.get("contact_wechat"),
            ),
        )
        demand_id = cur.fetchone()["id"]
        if tags is not None:
            _sync_tags(cur, demand_id, tags)
        _sync_attachments(cur, demand_id, user_id, attachments)

        assert_allowed(
            moderate_fields(
                fields,
                "demand",
                target_id=demand_id,
                user_id=user_id,
                request_id=request_id,
                source="demand_create",
                cur=cur,
            ),
            source="需求内容",
        )

        audit_record(
            "demand.create",
            "demand",
            resource_id=demand_id,
            actor_user_id=user_id,
            actor_user_no=user_no,
            details={"title": fields.get("title")},
            request_id=request_id,
            cur=cur,
        )

    return get_demand_detail(demand_id, user_id)


def update_demand(user_id: int, user_no: str, demand_id: int, body: dict, request_id=None):
    fields, tags, attachments = _parse_upsert_body(body, partial=True)
    if fields.get("budget_min_wan") is not None and fields.get("budget_max_wan") is not None:
        if fields["budget_min_wan"] > fields["budget_max_wan"]:
            raise bad_request("budgetMinWan 不能大于 budgetMaxWan")

    version = body.get("version")
    if version is None:
        raise bad_request("编辑需求必须携带 version（乐观锁）")

    with get_cursor(commit=True) as cur:
        row = _get_demand_row(cur, demand_id)
        if not row:
            raise demand_not_found()
        if row["owner_user_id"] != user_id:
            raise demand_forbidden()
        if row["status"] not in EDITABLE_STATUSES:
            raise demand_conflict(f"当前状态 {row['status']} 不允许编辑（仅 draft/rejected 可编辑）")

        # 编辑 cooperationCapacity 时按 delta 调整 remaining，保留已消耗名额
        if "cooperation_capacity" in fields:
            new_cap = fields["cooperation_capacity"]
            old_cap = row.get("cooperation_capacity")
            old_rem = row.get("cooperation_remaining")
            if new_cap is None:
                fields["cooperation_remaining"] = None
            elif old_cap is None or old_rem is None:
                fields["cooperation_remaining"] = new_cap
            else:
                fields["cooperation_remaining"] = max(0, min(new_cap, old_rem + (new_cap - old_cap)))

        if "org_id" in fields:
            assert_active_membership(cur, user_id, fields["org_id"])
        _resolve_category_name(cur, fields)
        _validate_refs(cur, fields)
        has_child_mutation = tags is not None or attachments is not None
        if fields:
            set_clause = ", ".join(f"{k}=%s" for k in fields)
            cur.execute(
                f"UPDATE demand SET {set_clause}, version=version+1 WHERE id=%s AND version=%s",
                list(fields.values()) + [demand_id, version],
            )
            if cur.rowcount == 0:
                raise conflict("version 不匹配，请刷新后重试（乐观锁）")
        elif has_child_mutation:
            # 内容型 PATCH（仅改 tags/attachments）也必须校验乐观锁并 bump version，
            # 否则并发写可双成功、子表后写覆盖先写。
            cur.execute(
                "UPDATE demand SET version=version+1 WHERE id=%s AND version=%s",
                (demand_id, version),
            )
            if cur.rowcount == 0:
                raise conflict("version 不匹配，请刷新后重试（乐观锁）")
        if tags is not None:
            _sync_tags(cur, demand_id, tags)
        _sync_attachments(cur, demand_id, user_id, attachments)

        assert_allowed(
            moderate_fields(
                fields,
                "demand",
                target_id=demand_id,
                user_id=user_id,
                request_id=request_id,
                source="demand_update",
                cur=cur,
            ),
            source="需求内容",
        )

        audit_record(
            "demand.update",
            "demand",
            resource_id=demand_id,
            actor_user_id=user_id,
            actor_user_no=user_no,
            request_id=request_id,
            cur=cur,
        )
        from modules.knowledge_graph.service import sync_entity_kg_edges

        sync_entity_kg_edges(cur, "demand", demand_id)

    return get_demand_detail(demand_id, user_id)


def _transition(
    user_id: int, user_no: str, demand_id: int, version, op: str, reason_code=None, reason_note=None, request_id=None
):
    rule = TRANSITIONS[op]
    if version is None:
        raise bad_request(f"{op} 必须携带 version（乐观锁）")

    with get_cursor(commit=True) as cur:
        row = _get_demand_row(cur, demand_id)
        if not row:
            raise demand_not_found()
        if row["owner_user_id"] != user_id:
            raise demand_forbidden()
        if row["status"] not in rule["from"]:
            raise demand_conflict(f"当前状态 {row['status']} 不允许 {op}（要求 {('/'.join(rule['from']))}）")
        if op in ("cancel", "close") and reason_code:
            if reason_code not in (
                "fulfilled",
                "budget_changed",
                "timeline_changed",
                "duplicate",
                "no_longer_needed",
                "other",
            ):
                raise bad_request("reasonCode 不合法")
            reason_note = str(reason_note or "").strip()[:500] or None
        else:
            reason_code, reason_note = None, None
        cur.execute(
            "UPDATE demand SET status=%s, version=version+1, closure_reason_code=COALESCE(%s, closure_reason_code), closure_reason_note=COALESCE(%s, closure_reason_note) WHERE id=%s AND version=%s",
            (rule["to"], reason_code, reason_note, demand_id, version),
        )
        if cur.rowcount == 0:
            raise conflict("version 不匹配，请刷新后重试（乐观锁）")

        if op == "submit":
            assert_allowed(
                moderate_fields(
                    row,
                    "demand",
                    target_id=demand_id,
                    user_id=user_id,
                    request_id=request_id,
                    source="demand_submit",
                    cur=cur,
                ),
                source="需求内容",
            )

        audit_record(
            rule["action"],
            "demand",
            resource_id=demand_id,
            actor_user_id=user_id,
            actor_user_no=user_no,
            details={"from": row["status"], "to": rule["to"], "reasonCode": reason_code, "reasonNote": reason_note},
            request_id=request_id,
            cur=cur,
        )
        from modules.knowledge_graph.service import sync_entity_kg_edges

        sync_entity_kg_edges(cur, "demand", demand_id)

    return {"status": rule["to"]}


def _sync_attachments(cur, demand_id: int, user_id: int, attachments):
    if attachments is None:
        return
    ids = [item["fileId"] for item in attachments]
    if ids:
        cur.execute(
            "SELECT id FROM file_object WHERE created_by=%s AND status='active' AND id = ANY(%s)", (user_id, ids)
        )
        if {int(r["id"]) for r in cur.fetchall()} != set(ids):
            raise bad_request("附件文件不存在、已删除或不属于当前用户")
    cur.execute("DELETE FROM demand_attachment WHERE demand_id=%s", (demand_id,))
    for item in attachments:
        cur.execute(
            "INSERT INTO demand_attachment (demand_id,file_id,attachment_role,sort_order,caption) VALUES (%s,%s,%s,%s,%s)",
            (demand_id, item["fileId"], item["role"], item["sort"], item["caption"]),
        )


def _load_attachments(cur, demand_id: int):
    cur.execute(
        "SELECT da.file_id,da.attachment_role,da.sort_order,da.caption,fo.original_name,fo.mime_type,fo.size_bytes FROM demand_attachment da JOIN file_object fo ON fo.id=da.file_id AND fo.status='active' WHERE da.demand_id=%s ORDER BY da.sort_order,da.id",
        (demand_id,),
    )
    base = __import__("config").settings.MEDIA_BASE_URL.rstrip("/")
    return [
        {
            "fileId": r["file_id"],
            "role": r["attachment_role"],
            "sortOrder": r["sort_order"],
            "caption": r["caption"],
            "name": r["original_name"],
            "mimeType": r["mime_type"],
            "sizeBytes": r["size_bytes"],
            "url": f"{base}/{r['file_id']}",
        }
        for r in cur.fetchall()
    ]


def submit_demand(user_id: int, user_no: str, demand_id: int, version, request_id=None):
    return _transition(user_id, user_no, demand_id, version, "submit", request_id=request_id)


def cancel_demand(
    user_id: int, user_no: str, demand_id: int, version, reason_code=None, reason_note=None, request_id=None
):
    return _transition(user_id, user_no, demand_id, version, "cancel", reason_code, reason_note, request_id)


def close_demand(
    user_id: int, user_no: str, demand_id: int, version, reason_code=None, reason_note=None, request_id=None
):
    return _transition(user_id, user_no, demand_id, version, "close", reason_code, reason_note, request_id)
