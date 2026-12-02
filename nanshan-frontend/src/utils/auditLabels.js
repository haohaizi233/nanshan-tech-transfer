// 审计日志动作与对象类型中文映射，供 OverviewView / LogView 共用，避免多处重复维护。

export const ACTION_LABELS = {
  // 成果
  'achievement.create': '创建成果',
  'achievement.update': '更新成果',
  'achievement.submit': '提交成果审核',
  'achievement.approve': '通过成果审核',
  'achievement.reject': '驳回成果',
  'achievement.offline': '下架成果',
  'achievement.admin_create': '后台新增成果',
  'achievement.admin_update': '后台编辑成果',
  'achievement.admin_submit': '后台提交成果审核',
  'achievement.admin_delete': '后台删除成果',
  'achievement.organization_claim': '成果归属机构认领',
  'achievement_import.clear': '清空成果导入批次',

  // 需求
  'demand.create': '创建需求',
  'demand.update': '更新需求',
  'demand.submit': '提交需求审核',
  'demand.approve': '通过需求审核',
  'demand.reject': '驳回需求',
  'demand.cancel': '取消需求',
  'demand.close': '关闭需求',
  'demand.auto_matched': '需求自动转为对接中',
  'demand.admin_create': '后台新增需求',
  'demand.admin_update': '后台编辑需求',
  'demand.admin_submit': '后台提交需求审核',
  'demand.admin_delete': '后台删除需求',
  'demand.organization_claim': '需求归属机构认领',

  // 机构
  'institution.create': '新增机构',
  'institution.update': '更新机构',
  'institution.online': '上架机构',
  'institution.offline': '下架机构',
  'institution.import': '批量导入机构',
  'institution.delete': '删除机构',
  'institution_registration.submit': '提交机构入驻申请',

  // 合作对接
  'cooperation.create': '发起合作意向',
  'cooperation.accept': '接受合作意向',
  'cooperation.reject': '拒绝合作意向',
  'cooperation.confirm': '确认达成合作',
  'cooperation.cancel': '取消合作意向',
  'cooperation.complete': '完成合作对接',
  'cooperation.assist_status': '更新平台协助状态',
  'cooperation.admin_accept': '管理员代为接受合作',
  'cooperation.admin_reject': '管理员代为拒绝合作',
  'cooperation.admin_confirm': '管理员代为确认合作',
  'cooperation.admin_cancel': '管理员代为取消合作',
  'cooperation.admin_complete': '管理员代为完成合作',

  // 机构成员与认证
  'membership.apply': '申请加入机构',
  'membership.apply_org': '申请新建认证机构',
  'membership.apply_org_admin': '申请成为机构管理员',
  'organization_application.approve': '通过机构入驻审核',
  'organization_application.reject': '驳回机构入驻申请',
  'organization_membership_application.approve': '通过机构成员申请',
  'organization_membership_application.reject': '驳回机构成员申请',
  'organization_membership_application.cancel': '撤回机构成员申请',
  'organization_membership.revoke': '移除机构成员资格',
  'organization_admin_application.approve': '通过机构管理员申请',
  'organization_admin_application.reject': '驳回机构管理员申请',
  'organization_admin.grant': '授予机构管理员权限',
  'organization_admin.revoke': '撤销机构管理员权限',

  // 内容治理与举报
  'content.word.created': '新增过滤关键词',
  'content.word.updated': '更新过滤关键词',
  'content.word.deleted': '删除过滤关键词',
  'content.report.created': '提交内容举报',
  'content.report.accept': '举报复核成立',
  'content.report.reject': '举报复核不成立',

  // 用户、账号与安全
  'user.registration.submit': '提交用户注册',
  'user.change_password': '修改登录密码',
  'user.password_recovery': '发起密码找回/重置',
  'user.bind_phone': '绑定手机号',
  'user.rebind_phone': '换绑手机号',
  'user.bind_email': '绑定邮箱',
  'user.rebind_email': '换绑邮箱',
  'user.bind_wechat': '绑定小程序微信',
  'user.bind_wechat_web': '绑定 PC 端微信',
  'user.step_up_verified': '完成高敏操作二次验证',
  'user.revoke_all_sessions': '强制下线所有设备会话',

  // 短信验证码链路
  'sms.gateway': '短信风控网关校验',
  'sms.reserved': '短信验证码预留待发',
  'sms.sending': '短信验证码发送中',
  'sms.accepted': '短信服务商已接收',
  'sms.delivered': '短信验证码已送达',
  'sms.failed': '短信验证码发送失败',
  'sms.rejected': '短信发送被拒绝',
  'sms.unknown': '短信发送结果待确认',
  'sms.expired': '短信发送任务已过期',
  'sms.cancelled': '短信发送任务已取消',
  'sms.task_result': '短信异步发送任务回执',

  // 邮件验证码链路
  'email.gateway': '邮件风控网关校验',
  'email.reserved': '邮件验证码预留待发',
  'email.sending': '邮件验证码发送中',
  'email.accepted': '邮件服务商已接收',
  'email.delivered': '邮件验证码已送达',
  'email.failed': '邮件验证码发送失败',
  'email.rejected': '邮件发送被拒绝',
  'email.unknown': '邮件发送结果待确认',
  'email.expired': '邮件发送任务已过期',
  'email.cancelled': '邮件发送任务已取消',
  'email.task_result': '邮件异步发送任务回执',

  // AI、收藏、文件与通知
  'ai.task.create': '发起 AI 评估/匹配任务',
  'favorite.add': '添加收藏',
  'favorite.remove': '取消收藏',
  'file.upload': '上传文件',
  'file.delete': '删除文件',
  'notification.read': '已读站内通知'
}

export const RESOURCE_TYPE_LABELS = {
  achievement: '成果',
  achievement_import_batch: '成果导入批次',
  demand: '需求',
  institution: '机构',
  cooperation_intent: '合作意向',
  user: '用户',
  app_user: '用户账号',
  user_credential: '登录凭证',
  account_contact: '账号联系方式',
  auth_challenge: '安全验证挑战',
  security_delivery_request: '安全消息投递请求',
  step_up_grant: '高敏操作二次授权',
  membership_application: '机构成员申请',
  organization_membership: '机构成员关系',
  organization_application: '机构入驻申请',
  organization_admin_application: '机构管理员申请',
  content_sensitive_word: '过滤关键词',
  content_report: '举报单',
  ai_task: 'AI 任务',
  favorite: '收藏记录',
  file_object: '文件对象',
  notification: '站内通知'
}

export function actionLabel(action) {
  return ACTION_LABELS[action] || action || '-'
}

export function resourceTypeLabel(type) {
  return RESOURCE_TYPE_LABELS[type] || type || '-'
}
