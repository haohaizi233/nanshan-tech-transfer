# P5-P8-R1 Batch C：技术经理人工作台与转化闭环（C03–C06）

## 1. 业务闭环链路

`双向匹配任务 / 合作意向 / 手动线索` → `线索分配与多阶段跟进（乐观锁）` → `一键转为转化项目` → `项目里程碑交付与状态流转` → `全链路漏斗真实统计`。

## 2. 后端补齐接口（`routes/transfer_ops.py` & `core/rbac_enforcer.py`）

- `GET /admin/transfer-ops/matches/tasks` & `GET /admin/transfer-ops/matches/tasks/{task_id}`：分页查询匹配任务与明细，按 `all`/`org`/`self` 数据范围隔离。
- `POST /admin/transfer-ops/matches/tasks/{task_id}/retry` & `POST /admin/transfer-ops/matches/tasks/{task_id}/cancel`：支持失败/取消任务重入队与运行/排队任务取消。
- `POST /admin/transfer-ops/leads/{lead_id}/assign`：校验目标负责人是否在可分配机构范围内，写入跟进日志并通过 `dispatch_transfer_notification` 发送站内通知。
- `POST /admin/transfer-ops/leads/{lead_id}/convert-project`：在单一事务内锁定线索并立项，自动同步线索阶段为 `project_converted`。
- `GET/PUT /admin/transfer-ops/notification-preferences`：读写技术经理人的匹配提醒、跟进提醒开关、每日上限与勿扰时段。
- `GET /admin/transfer-ops/funnel`：移除 `exposure: 0, click: 0` 硬编码占位，改为真实查询 `ai_recommendation_impression`、`product_event(event_name='ai_result_clicked')`、`transfer_lead`、`cooperation_intent` 与 `transfer_project`，并返回 `dataSources` 可用性标识。

## 3. 智能提醒门控真实接线（C05）

`dispatch_transfer_notification()` 读取 `notification_preference` 与当日 `notification_inbox` 计数及 `dedupe_key`，调用 `should_dispatch_notification()` 判定是否允许发送，通过后调用 `modules.notification.service.emit_notification()` 落库。

## 4. 前端工作台（C03）

新增 [TransferWorkbenchView.vue](../../../nanshan-frontend/src/views/admin/TransferWorkbenchView.vue)，并在 `router/index.js`、`adminPermissions.js` 与 `AdminSidebar.vue` 注册 `/admin/transfer-workbench`，提供：
1. 转化总览与漏斗（含逾期线索与提醒偏好配置）。
2. 智能双向匹配（任务创建、结果查看、重试/取消、结果一键转线索）。
3. 线索管理（新建、筛选、跟进流转、指派负责人、一键立项）。
4. 转化项目与里程碑（新建、状态推进、里程碑增删改）。
