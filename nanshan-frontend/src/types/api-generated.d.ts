/* eslint-disable */
// Auto-generated from FastAPI OpenAPI schema by tech-transfer-service/tools/export_openapi.py

export interface AchievementCreateRequest {
  achievementKind?: string | null;
  applicationFields?: Array<string> | null;
  categoryId?: number | null;
  contactEmail?: string | null;
  contactName?: string | null;
  contactPhone?: string | null;
  contactTitle?: string | null;
  contactWechat?: string | null;
  industryIds?: Array<number> | null;
  innovationPoints?: Array<string> | null;
  inventorRefs?: Array<InventorRef> | null;
  links?: Array<Record<string, unknown>> | null;
  maturityDesc?: string | null;
  maturityLevel?: string | null;
  media?: Array<MediaItem> | null;
  orgId?: number | null;
  ownerUserId?: number | null;
  patents?: Array<Record<string, unknown>> | null;
  priceMaxWan?: number | null;
  priceMinWan?: number | null;
  pricingMode?: string | null;
  saveAction?: string | null;
  sections?: Array<Record<string, unknown>> | null;
  sourceOrgName?: string | null;
  techIntro?: string | null;
  techRoute?: string | null;
  title: string;
  titleEn?: string | null;
  version?: number | null;
}

export interface AchievementOfflineRequest {
  reason?: string | null;
  reasonCode?: string | null;
  version: number;
}

export interface AchievementUpdateRequest {
  achievementKind?: string | null;
  applicationFields?: Array<string> | null;
  categoryId?: number | null;
  contactEmail?: string | null;
  contactName?: string | null;
  contactPhone?: string | null;
  contactTitle?: string | null;
  contactWechat?: string | null;
  industryIds?: Array<number> | null;
  innovationPoints?: Array<string> | null;
  inventorRefs?: Array<InventorRef> | null;
  links?: Array<Record<string, unknown>> | null;
  maturityDesc?: string | null;
  maturityLevel?: string | null;
  media?: Array<MediaItem> | null;
  orgId?: number | null;
  ownerUserId?: number | null;
  patents?: Array<Record<string, unknown>> | null;
  priceMaxWan?: number | null;
  priceMinWan?: number | null;
  pricingMode?: string | null;
  saveAction?: string | null;
  sections?: Array<Record<string, unknown>> | null;
  sourceOrgName?: string | null;
  techIntro?: string | null;
  techRoute?: string | null;
  title?: string | null;
  titleEn?: string | null;
  version: number;
}

export interface AchievementWriteRequest {
  achievementKind?: string | null;
  applicationFields?: Array<string> | null;
  categoryId?: number | null;
  contactEmail?: string | null;
  contactName?: string | null;
  contactPhone?: string | null;
  contactTitle?: string | null;
  contactWechat?: string | null;
  industryIds?: Array<number> | null;
  innovationPoints?: Array<string> | null;
  inventorRefs?: Array<InventorRef> | null;
  links?: Array<Record<string, unknown>> | null;
  maturityDesc?: string | null;
  maturityLevel?: string | null;
  media?: Array<MediaItem> | null;
  orgId?: number | null;
  ownerUserId?: number | null;
  patents?: Array<Record<string, unknown>> | null;
  priceMaxWan?: number | null;
  priceMinWan?: number | null;
  pricingMode?: string | null;
  saveAction?: string | null;
  sections?: Array<Record<string, unknown>> | null;
  sourceOrgName?: string | null;
  techIntro?: string | null;
  techRoute?: string | null;
  title?: string | null;
  titleEn?: string | null;
  version?: number | null;
}

export interface AdminStepUpPrepareRequest {
  operation?: Record<string, unknown>;
  purpose: "bind_email" | "rebind_email" | "bind_phone" | "rebind_phone" | "admin_grant" | "admin_update" | "admin_disable" | "admin_enable" | "admin_revoke_sessions" | "admin_role_update" | "admin_config_publish" | "admin_config_rollback" | "admin_ai_strategy_publish" | "admin_ai_strategy_rollback" | "admin_ai_taxonomy_publish" | "admin_ai_taxonomy_rollback" | "admin_ai_runtime_publish" | "admin_ai_runtime_rollback" | "admin_ai_runtime_credential";
  targetResource: string;
}

export interface AiCardClickRequest {
  position?: number | null;
  recommendationId?: string | null;
  targetId: number;
  targetType: "achievement" | "demand";
  turnId?: string | null;
}

export interface AiCardImpressionRequest {
  clientSource?: string | null;
  position?: number | null;
  recommendationId?: string | null;
  scene?: string | null;
  targetId: number;
  targetType: "achievement" | "demand";
  turnId?: string | null;
}

export interface AiCardTarget {
  card_type: "achievement" | "demand";
  id: number;
}

export interface AiCardViewCountsRequest {
  cards: Array<AiCardTarget>;
}

export interface AiChatReference {
  cardId: number;
  cardType: "achievement" | "demand";
  messageId: number;
}

export interface AiChatRequest {
  message: string;
  reference?: AiChatReference | null;
  turnId?: string | null;
}

export interface AiMatchRequest {
  demandId: number;
}

export interface AssistStatusRequest {
  assistStatus: string;
  nextFollowupAt?: string | null;
  note?: string | null;
}

export interface AssistTransitionRequest {
  action: string;
  confirmationNote?: string | null;
  outcome?: string | null;
  reason?: string | null;
  remark?: string | null;
  version: number;
}

export interface Body_admin_achievement_import_upload_api_tech_transfer_v1_admin_achievement_imports_post {
  files: Array<string>;
  sourceOrg?: string;
}

export interface Body_upload_file_api_tech_transfer_v1_files_post {
  file: string;
}

export interface BootstrapRequest {
  hostCredential: string;
}

export interface ChangePasswordRequest {
  currentPassword?: string;
  newPassword: string;
}

export interface Configuration {
  models?: Array<Model>;
  providers?: Array<Provider>;
  routes?: Array<SceneRoute>;
}

export interface ContactChallengeRequest {
  contactType: "phone" | "email";
  contactValue: string;
  stepUpGrant?: string | null;
}

export interface ContactVerifyRequest {
  challengeId: string;
  code: string;
  contactValue: string;
  stepUpGrant?: string | null;
}

export interface ContentReportRequest {
  detail: string;
  reason: "spam" | "illegal" | "infringement" | "false_info" | "harassment" | "other";
  targetId: number;
  targetType: "achievement" | "demand";
}

export interface CooperationCompleteRequest {
  outcome?: string | null;
  remark?: string | null;
  version: number;
}

export interface CooperationCreateRequest {
  contactShareConsent: boolean;
  intentType?: string | null;
  message?: string | null;
  recommendationId?: string | null;
  targetId: number;
  targetType: string;
}

export interface CredentialWrite {
  id: string;
  previousId?: string | null;
  providerId: string;
  revision: number;
  secret: string;
}

export interface DemandCreateRequest {
  attachments?: Array<MediaItem> | null;
  budgetMaxWan?: number | null;
  budgetMinWan?: number | null;
  budgetNegotiable?: boolean | null;
  categoryId?: number | null;
  categoryName?: string | null;
  contactEmail?: string | null;
  contactName?: string | null;
  contactPhone?: string | null;
  contactTitle?: string | null;
  contactWechat?: string | null;
  coopMode?: Array<string> | null;
  deadlineDesc?: string | null;
  description: string;
  expectDeadline?: string | null;
  orgId?: number | null;
  orgIntro?: string | null;
  orgName?: string | null;
  ownerUserId?: number | null;
  region?: string | null;
  saveAction?: string | null;
  tags?: Array<string> | null;
  title: string;
  version?: number | null;
}

export interface DemandUpdateRequest {
  attachments?: Array<MediaItem> | null;
  budgetMaxWan?: number | null;
  budgetMinWan?: number | null;
  budgetNegotiable?: boolean | null;
  categoryId?: number | null;
  categoryName?: string | null;
  contactEmail?: string | null;
  contactName?: string | null;
  contactPhone?: string | null;
  contactTitle?: string | null;
  contactWechat?: string | null;
  coopMode?: Array<string> | null;
  deadlineDesc?: string | null;
  description?: string | null;
  expectDeadline?: string | null;
  orgId?: number | null;
  orgIntro?: string | null;
  orgName?: string | null;
  ownerUserId?: number | null;
  region?: string | null;
  saveAction?: string | null;
  tags?: Array<string> | null;
  title?: string | null;
  version: number;
}

export interface Discover {
  credentialId: string;
  revision: number;
}

export interface DraftWrite {
  configuration: Configuration;
  revision: number;
}

export interface EvaluationTaskRequest {
  achievementId: number;
}

export interface Generate {
  execution_id?: string | null;
  max_tokens: number;
  messages: Array<Message>;
  scene: "intent_routing" | "recommendation_rerank" | "achievement_evaluation" | "graph_analysis";
  temperature: number;
  timeout: number;
  version: number;
}

export interface GraphAiAnalyzeRequest {
  entityId?: number | null;
  entityType?: string | null;
  hops?: number;
  query: string;
  targetEntityId?: number | null;
  targetEntityType?: string | null;
}

export interface GraphPathRequest {
  dstId: number;
  dstType: string;
  includeUnapproved?: boolean;
  maxHops?: number;
  mode?: string;
  srcId: number;
  srcType: string;
}

export interface HTTPValidationError {
  detail?: Array<ValidationError>;
}

export interface InstanceReport {
  error?: string | null;
  id: string;
  pid: number;
  version?: number | null;
}

export interface InstitutionCreateRequest {
  contact?: string | null;
  detailActivityId?: number | null;
  detailInfo?: string | null;
  functionText?: string | null;
  intro?: string | null;
  kind: string;
  label?: string | null;
  logoFileId?: string | null;
  name: string;
  orderNum?: number | null;
  phone?: string | null;
  platformType?: string | null;
  platformTypeKey?: string | null;
  region?: string | null;
  serialNo?: number | null;
  sortOrder?: number;
  sourceStatus?: number | null;
  unit?: string | null;
  userType?: string | null;
}

export interface InstitutionImportRequest {
  items: Array<Record<string, unknown>>;
}

export interface InstitutionRegistrationRequest {
  challengeId: string;
  code: string;
  contactName: string;
  contactPhone: string;
  creditCode?: string | null;
  email?: string | null;
  intro?: string | null;
  kind: string;
  name: string;
  password: string;
  region?: string | null;
  username: string;
}

export interface InstitutionRejectRequest {
  reason?: string | null;
}

export interface InstitutionUpdateRequest {
  contact?: string | null;
  detailActivityId?: number | null;
  detailInfo?: string | null;
  functionText?: string | null;
  intro?: string | null;
  label?: string | null;
  logoFileId?: string | null;
  name?: string | null;
  orderNum?: number | null;
  phone?: string | null;
  platformType?: string | null;
  platformTypeKey?: string | null;
  region?: string | null;
  serialNo?: number | null;
  sortOrder?: number | null;
  sourceStatus?: number | null;
  unit?: string | null;
  userType?: string | null;
}

export interface InternalEvaluationCreateBody {
  achievementId?: unknown;
  userId?: unknown;
}

export interface InventorRef {
  avatarFileId?: number | null;
  bio?: string | null;
  department?: string | null;
  email?: string | null;
  homepageUrl?: string | null;
  name: string;
  orgName?: string | null;
  personType?: string | null;
  phone?: string | null;
  sortOrder?: number | null;
  title?: string | null;
}

export interface LoginRequest {
  password?: string | null;
  phone?: string | null;
  username?: string | null;
}

export interface MediaItem {
  caption?: string | null;
  fileId: number;
  role?: string | null;
  sortOrder?: number | null;
}

export interface MembershipApplicationRequest {
  applyNote?: string | null;
  department?: string | null;
  orgId: number;
  proofMaterial?: string | null;
  realName?: string | null;
  title?: string | null;
  workEmail?: string | null;
}

export interface MembershipRejectionRequest {
  reason: string;
  version: number;
}

export interface MembershipReviewRequest {
  version: number;
}

export interface MembershipRevocationRequest {
  reason: string;
  version: number;
}

export interface Message {
  content: string;
  role: string;
}

export interface Model {
  capabilities?: Array<"text" | "json" | "stream" | "reasoning" | "tools" | "vision" | "embedding">;
  context_window?: number | null;
  credential_ids?: Array<string>;
  enabled?: boolean;
  id: string;
  kind?: "generation" | "embedding";
  name: string;
  output_limit?: number | null;
  parameters?: Parameters;
  provider_id: string;
  upstream_id: string;
}

export interface ModelProbe {
  modelId: string;
  revision: number;
}

export interface NotificationReadRequest {
  category?: string | null;
}

export interface OrganizationAdminApplicationRequest {
  department?: string | null;
  orgId: number;
  proofMaterial?: string | null;
  realName?: string | null;
  reason?: string | null;
  title?: string | null;
  workEmail?: string | null;
}

export interface OrganizationAdminGrantRequest {
  version: number;
}

export interface OrganizationAdminRejectionRequest {
  reason: string;
  version: number;
}

export interface OrganizationAdminReviewRequest {
  version: number;
}

export interface OrganizationAdminRevocationRequest {
  reason: string;
  version: number;
}

export interface OrganizationApplicationRejectionRequest {
  reason: string;
  version: number;
}

export interface OrganizationApplicationRequest {
  address?: string | null;
  contactEmail?: string | null;
  contactName?: string | null;
  contactPhone?: string | null;
  creditCode?: string | null;
  proofMaterial?: string | null;
  region?: string | null;
  requestedName: string;
  requestedType?: string | null;
  website?: string | null;
}

export interface OrganizationApplicationReviewRequest {
  version: number;
}

export interface Parameters {
  frequency_penalty?: number | null;
  max_concurrency?: number | null;
  max_output_tokens?: number | null;
  presence_penalty?: number | null;
  reasoning_effort?: "low" | "medium" | "high" | null;
  temperature?: number | null;
  thinking_enabled?: boolean | null;
  timeout_seconds?: number | null;
  top_p?: number | null;
}

export interface PatentSearchHistoryRequest {
  keyword: string;
  mode: string;
}

export interface ProfileUpdateRequest {
  avatarFileId?: number | null;
  businessCapabilities?: Array<string> | null;
  companyText?: string | null;
  displayName?: string | null;
  email?: string | null;
  orgTitle?: string | null;
  phone?: string | null;
  subjectType?: string | null;
  userType?: string | null;
  version: number;
  wechat?: string | null;
}

export interface Provider {
  adapter?: "openai" | "hermes" | "qwen_compatible";
  boundary?: "internal" | "approved_external";
  enabled?: boolean;
  id: string;
  name: string;
  url: string;
}

export interface PublishWrite {
  expectedActiveVersion: number | null;
  revision: number;
}

export interface ReasonVersionBody {
  reason?: string | null;
  reasonCode?: string | null;
  reasonNote?: string | null;
  version: number;
}

export interface RecoveryCompleteRequest {
  newPassword: string;
  recoveryGrant: string;
}

export interface RecoveryStartRequest {
  account: string;
  channel?: "sms" | "email_otp" | "email_link";
}

export interface RecoveryVerifyRequest {
  challengeId: string;
  code: string;
}

export interface RefreshTokenRequest {
  refreshToken: string;
}

export interface RegisterRequest {
  challengeId: string;
  code: string;
  displayName?: string | null;
  email?: string | null;
  password: string;
  phone: string;
  username?: string | null;
}

export interface RegistrationChallengeRequest {
  phone: string;
}

export interface ReportHandleRequest {
  action: "accept" | "reject";
  note: string;
}

export interface ReviewRejectRequest {
  reason: string;
  version: number;
}

export interface SceneRoute {
  automatic_failover?: boolean;
  cooldown_seconds?: number;
  failure_rate_threshold?: number;
  failure_threshold?: number;
  failure_window?: number;
  minimum_samples?: number;
  parameters?: Parameters;
  recovery_successes?: number;
  scene: "intent_routing" | "recommendation_rerank" | "achievement_evaluation" | "graph_analysis";
  targets: Array<string>;
}

export interface SensitiveWordCreateRequest {
  category?: string | null;
  level?: "BLOCK" | "REVIEW";
  word: string;
}

export interface SensitiveWordUpdateRequest {
  category?: string | null;
  enabled?: boolean | null;
  level?: "BLOCK" | "REVIEW" | null;
  word?: string | null;
}

export interface StepUpChallengeRequest {
  method: "old_email_otp" | "old_phone_otp";
  operation?: Record<string, unknown> | null;
  purpose?: "bind_email" | "rebind_email" | "bind_phone" | "rebind_phone" | "admin_grant" | "admin_update" | "admin_disable" | "admin_enable" | "admin_revoke_sessions" | "admin_role_update" | "admin_config_publish" | "admin_config_rollback" | "admin_ai_strategy_publish" | "admin_ai_strategy_rollback" | "admin_ai_taxonomy_publish" | "admin_ai_taxonomy_rollback" | "admin_ai_runtime_publish" | "admin_ai_runtime_rollback" | "admin_ai_runtime_credential";
  requestDigest?: string | null;
  targetContact?: string | null;
  targetResource?: string | null;
}

export interface StepUpVerifyRequest {
  challengeId?: string | null;
  code?: string | null;
  currentPassword?: string | null;
  method: "password" | "old_email_otp" | "old_phone_otp" | "recent_auth";
  operation?: Record<string, unknown> | null;
  purpose?: "bind_email" | "rebind_email" | "bind_phone" | "rebind_phone" | "admin_grant" | "admin_update" | "admin_disable" | "admin_enable" | "admin_revoke_sessions" | "admin_role_update" | "admin_config_publish" | "admin_config_rollback" | "admin_ai_strategy_publish" | "admin_ai_strategy_rollback" | "admin_ai_taxonomy_publish" | "admin_ai_taxonomy_rollback" | "admin_ai_runtime_publish" | "admin_ai_runtime_rollback" | "admin_ai_runtime_credential";
  requestDigest?: string | null;
  targetContact?: string | null;
  targetResource?: string | null;
}

export interface TextModerationRequest {
  text: string;
}

export interface ValidationError {
  ctx?: Record<string, unknown>;
  input?: unknown;
  loc: Array<string | number>;
  msg: string;
  type: string;
}

export interface VersionBody {
  version: number;
}

export interface VersionRequest {
  version: number;
}

export interface WechatBindRequest {
  loginCode: string;
  phoneCode: string;
}

export interface WechatLoginRequest {
  loginCode: string;
  phoneCode?: string | null;
}

export interface WechatWebBindRequest {
  bindingTicket: string;
}

export interface WechatWebCallbackRequest {
  code: string;
  state: string;
}

export interface Write {
  revision: number;
}

export interface ApiEndpoints {
  "/api/file/{file_id}": "GET";
  "/api/health": "GET";
  "/api/health/ai-chat": "GET";
  "/api/health/deps": "GET";
  "/api/health/live": "GET";
  "/api/health/ready": "GET";
  "/api/health/version": "GET";
  "/api/invest-orgs": "GET";
  "/api/platform-base": "GET";
  "/api/service-orgs": "GET";
  "/api/tech-transfer/v1/achievements": "GET" | "POST";
  "/api/tech-transfer/v1/achievements/categories": "GET";
  "/api/tech-transfer/v1/achievements/industries": "GET";
  "/api/tech-transfer/v1/achievements/{ach_id}": "GET" | "PATCH";
  "/api/tech-transfer/v1/achievements/{ach_id}/admin-changes": "GET";
  "/api/tech-transfer/v1/achievements/{ach_id}/admin-changes/read": "POST";
  "/api/tech-transfer/v1/achievements/{ach_id}/offline": "POST";
  "/api/tech-transfer/v1/achievements/{ach_id}/submit": "POST";
  "/api/tech-transfer/v1/admin/achievement-imports": "GET" | "POST";
  "/api/tech-transfer/v1/admin/achievement-imports/clear": "POST";
  "/api/tech-transfer/v1/admin/achievement-imports/{batch_id}": "GET";
  "/api/tech-transfer/v1/admin/achievement-imports/{batch_id}/items/{item_id}/confirm": "POST";
  "/api/tech-transfer/v1/admin/achievement-imports/{batch_id}/items/{item_id}/publish": "POST";
  "/api/tech-transfer/v1/admin/achievements": "GET" | "POST";
  "/api/tech-transfer/v1/admin/achievements/review-queue": "GET";
  "/api/tech-transfer/v1/admin/achievements/{ach_id}": "DELETE" | "GET" | "PATCH";
  "/api/tech-transfer/v1/admin/achievements/{ach_id}/approve": "POST";
  "/api/tech-transfer/v1/admin/achievements/{ach_id}/claim-organization": "POST";
  "/api/tech-transfer/v1/admin/achievements/{ach_id}/offline": "POST";
  "/api/tech-transfer/v1/admin/achievements/{ach_id}/reject": "POST";
  "/api/tech-transfer/v1/admin/achievements/{ach_id}/submit": "POST";
  "/api/tech-transfer/v1/admin/ai/feedback": "GET";
  "/api/tech-transfer/v1/admin/ai/feedback/{fb_id}/create-sample": "POST";
  "/api/tech-transfer/v1/admin/ai/feedback/{fb_id}/handle": "POST";
  "/api/tech-transfer/v1/admin/ai/funnel": "GET";
  "/api/tech-transfer/v1/admin/ai/lab/comparisons": "POST";
  "/api/tech-transfer/v1/admin/ai/lab/runs": "GET" | "POST";
  "/api/tech-transfer/v1/admin/ai/overview": "GET";
  "/api/tech-transfer/v1/admin/ai/recommendations": "GET";
  "/api/tech-transfer/v1/admin/ai/recommendations/{turn_id}": "GET";
  "/api/tech-transfer/v1/admin/ai/runtime/config": "GET";
  "/api/tech-transfer/v1/admin/ai/runtime/credentials": "GET" | "POST";
  "/api/tech-transfer/v1/admin/ai/runtime/credentials/{credential_id}/revoke": "POST";
  "/api/tech-transfer/v1/admin/ai/runtime/draft": "PUT";
  "/api/tech-transfer/v1/admin/ai/runtime/draft/publish": "POST";
  "/api/tech-transfer/v1/admin/ai/runtime/draft/validate": "POST";
  "/api/tech-transfer/v1/admin/ai/runtime/events": "GET";
  "/api/tech-transfer/v1/admin/ai/runtime/health": "GET";
  "/api/tech-transfer/v1/admin/ai/runtime/health/realtime": "GET";
  "/api/tech-transfer/v1/admin/ai/runtime/instances": "GET";
  "/api/tech-transfer/v1/admin/ai/runtime/models/test": "POST";
  "/api/tech-transfer/v1/admin/ai/runtime/providers/{provider_id}/discover-models": "POST";
  "/api/tech-transfer/v1/admin/ai/runtime/usage": "GET";
  "/api/tech-transfer/v1/admin/ai/runtime/versions": "GET";
  "/api/tech-transfer/v1/admin/ai/runtime/versions/{version_id}/rollback": "POST";
  "/api/tech-transfer/v1/admin/ai/samples": "GET";
  "/api/tech-transfer/v1/admin/ai/strategies": "GET" | "POST";
  "/api/tech-transfer/v1/admin/ai/strategies/{strategy_id}": "PATCH";
  "/api/tech-transfer/v1/admin/ai/strategies/{strategy_id}/publish": "POST";
  "/api/tech-transfer/v1/admin/ai/strategies/{strategy_id}/rollback": "POST";
  "/api/tech-transfer/v1/admin/ai/strategies/{strategy_id}/validate": "POST";
  "/api/tech-transfer/v1/admin/ai/taxonomy": "GET" | "POST";
  "/api/tech-transfer/v1/admin/ai/taxonomy/diff": "GET";
  "/api/tech-transfer/v1/admin/ai/taxonomy/publish": "POST";
  "/api/tech-transfer/v1/admin/ai/taxonomy/test": "POST";
  "/api/tech-transfer/v1/admin/ai/taxonomy/versions": "GET";
  "/api/tech-transfer/v1/admin/ai/taxonomy/versions/{version_id}/rollback": "POST";
  "/api/tech-transfer/v1/admin/ai/taxonomy/{term_id}": "DELETE" | "PATCH";
  "/api/tech-transfer/v1/admin/ai/usage": "GET";
  "/api/tech-transfer/v1/admin/analytics/metrics": "GET";
  "/api/tech-transfer/v1/admin/audit-logs": "GET";
  "/api/tech-transfer/v1/admin/certification-applications": "GET";
  "/api/tech-transfer/v1/admin/content-organizations": "GET";
  "/api/tech-transfer/v1/admin/cooperations": "GET";
  "/api/tech-transfer/v1/admin/cooperations/{intent_id}": "GET";
  "/api/tech-transfer/v1/admin/cooperations/{intent_id}/accept": "POST";
  "/api/tech-transfer/v1/admin/cooperations/{intent_id}/assist-status": "POST";
  "/api/tech-transfer/v1/admin/cooperations/{intent_id}/assist-transition": "POST";
  "/api/tech-transfer/v1/admin/cooperations/{intent_id}/reject": "POST";
  "/api/tech-transfer/v1/admin/dashboard/summary": "GET";
  "/api/tech-transfer/v1/admin/dashboard/todos": "GET";
  "/api/tech-transfer/v1/admin/dashboard/trend": "GET";
  "/api/tech-transfer/v1/admin/demand-categories": "GET";
  "/api/tech-transfer/v1/admin/demands": "GET" | "POST";
  "/api/tech-transfer/v1/admin/demands/review-queue": "GET";
  "/api/tech-transfer/v1/admin/demands/{demand_id}": "DELETE" | "GET" | "PATCH";
  "/api/tech-transfer/v1/admin/demands/{demand_id}/approve": "POST";
  "/api/tech-transfer/v1/admin/demands/{demand_id}/claim-organization": "POST";
  "/api/tech-transfer/v1/admin/demands/{demand_id}/close": "POST";
  "/api/tech-transfer/v1/admin/demands/{demand_id}/reject": "POST";
  "/api/tech-transfer/v1/admin/demands/{demand_id}/submit": "POST";
  "/api/tech-transfer/v1/admin/institution-registrations": "GET";
  "/api/tech-transfer/v1/admin/institution-registrations/{institution_id}/approve": "POST";
  "/api/tech-transfer/v1/admin/institution-registrations/{institution_id}/reject": "POST";
  "/api/tech-transfer/v1/admin/institutions": "GET" | "POST";
  "/api/tech-transfer/v1/admin/institutions/import": "POST";
  "/api/tech-transfer/v1/admin/institutions/{institution_id}": "DELETE" | "GET" | "PATCH";
  "/api/tech-transfer/v1/admin/institutions/{institution_id}/offline": "POST";
  "/api/tech-transfer/v1/admin/institutions/{institution_id}/online": "POST";
  "/api/tech-transfer/v1/admin/knowledge-graph/ai/analyze": "POST";
  "/api/tech-transfer/v1/admin/knowledge-graph/aliases": "POST";
  "/api/tech-transfer/v1/admin/knowledge-graph/build": "POST";
  "/api/tech-transfer/v1/admin/knowledge-graph/edges": "GET" | "POST";
  "/api/tech-transfer/v1/admin/knowledge-graph/edges/{edge_id}/review": "POST";
  "/api/tech-transfer/v1/admin/knowledge-graph/edges/{edge_id}/revoke": "POST";
  "/api/tech-transfer/v1/admin/knowledge-graph/entities/search": "GET";
  "/api/tech-transfer/v1/admin/knowledge-graph/entities/{entity_type}/{entity_id}": "GET";
  "/api/tech-transfer/v1/admin/knowledge-graph/industry-intelligence": "GET";
  "/api/tech-transfer/v1/admin/knowledge-graph/neighbors": "GET";
  "/api/tech-transfer/v1/admin/knowledge-graph/paths": "POST";
  "/api/tech-transfer/v1/admin/knowledge-graph/stats": "GET";
  "/api/tech-transfer/v1/admin/knowledge-graph/subgraph": "GET";
  "/api/tech-transfer/v1/admin/me/permissions": "GET";
  "/api/tech-transfer/v1/admin/moderation/check": "POST";
  "/api/tech-transfer/v1/admin/moderation/records": "GET";
  "/api/tech-transfer/v1/admin/moderation/sensitive-words": "GET" | "POST";
  "/api/tech-transfer/v1/admin/moderation/sensitive-words/{word_id}": "DELETE" | "PATCH";
  "/api/tech-transfer/v1/admin/moderation/summary": "GET";
  "/api/tech-transfer/v1/admin/notifications/summary": "GET";
  "/api/tech-transfer/v1/admin/organization-admin-applications": "GET";
  "/api/tech-transfer/v1/admin/organization-admin-applications/{application_id}/approve": "POST";
  "/api/tech-transfer/v1/admin/organization-admin-applications/{application_id}/reject": "POST";
  "/api/tech-transfer/v1/admin/organization-applications": "GET";
  "/api/tech-transfer/v1/admin/organization-applications/{application_id}/approve": "POST";
  "/api/tech-transfer/v1/admin/organization-applications/{application_id}/reject": "POST";
  "/api/tech-transfer/v1/admin/organization-membership-applications": "GET";
  "/api/tech-transfer/v1/admin/organization-membership-applications/{application_id}/approve": "POST";
  "/api/tech-transfer/v1/admin/organization-membership-applications/{application_id}/reject": "POST";
  "/api/tech-transfer/v1/admin/organization-memberships/{membership_id}/grant-admin": "POST";
  "/api/tech-transfer/v1/admin/organization-memberships/{membership_id}/revoke-admin": "POST";
  "/api/tech-transfer/v1/admin/reports": "GET";
  "/api/tech-transfer/v1/admin/reports/{report_id}/handle": "POST";
  "/api/tech-transfer/v1/admin/system/administrators": "GET" | "POST";
  "/api/tech-transfer/v1/admin/system/administrators/{user_id}": "GET" | "PATCH";
  "/api/tech-transfer/v1/admin/system/administrators/{user_id}/disable": "POST";
  "/api/tech-transfer/v1/admin/system/administrators/{user_id}/enable": "POST";
  "/api/tech-transfer/v1/admin/system/administrators/{user_id}/revoke-sessions": "POST";
  "/api/tech-transfer/v1/admin/system/config": "GET";
  "/api/tech-transfer/v1/admin/system/config/drafts": "POST";
  "/api/tech-transfer/v1/admin/system/config/drafts/{draft_id}": "PATCH";
  "/api/tech-transfer/v1/admin/system/config/drafts/{draft_id}/publish": "POST";
  "/api/tech-transfer/v1/admin/system/config/versions/{version_id}/rollback": "POST";
  "/api/tech-transfer/v1/admin/system/integrations": "GET";
  "/api/tech-transfer/v1/admin/system/integrations/{integration_id}/check": "POST";
  "/api/tech-transfer/v1/admin/system/maintenance": "GET" | "POST";
  "/api/tech-transfer/v1/admin/system/maintenance/{notice_id}": "PATCH";
  "/api/tech-transfer/v1/admin/system/migrations": "GET";
  "/api/tech-transfer/v1/admin/system/overview": "GET";
  "/api/tech-transfer/v1/admin/system/permissions": "GET";
  "/api/tech-transfer/v1/admin/system/roles": "GET" | "POST";
  "/api/tech-transfer/v1/admin/system/roles/{role_code}": "PATCH";
  "/api/tech-transfer/v1/admin/system/services": "GET";
  "/api/tech-transfer/v1/admin/system/services/{service_id}": "GET";
  "/api/tech-transfer/v1/admin/system/versions": "GET";
  "/api/tech-transfer/v1/admin/transfer-ops/funnel": "GET";
  "/api/tech-transfer/v1/admin/transfer-ops/leads": "GET" | "POST";
  "/api/tech-transfer/v1/admin/transfer-ops/leads/overdue": "GET";
  "/api/tech-transfer/v1/admin/transfer-ops/leads/{lead_id}": "GET";
  "/api/tech-transfer/v1/admin/transfer-ops/leads/{lead_id}/assign": "POST";
  "/api/tech-transfer/v1/admin/transfer-ops/leads/{lead_id}/convert-project": "POST";
  "/api/tech-transfer/v1/admin/transfer-ops/leads/{lead_id}/followups": "GET";
  "/api/tech-transfer/v1/admin/transfer-ops/leads/{lead_id}/transition": "POST";
  "/api/tech-transfer/v1/admin/transfer-ops/matches/tasks": "GET" | "POST";
  "/api/tech-transfer/v1/admin/transfer-ops/matches/tasks/{task_id}": "GET";
  "/api/tech-transfer/v1/admin/transfer-ops/matches/tasks/{task_id}/cancel": "POST";
  "/api/tech-transfer/v1/admin/transfer-ops/matches/tasks/{task_id}/retry": "POST";
  "/api/tech-transfer/v1/admin/transfer-ops/milestones/{milestone_id}": "DELETE" | "PATCH";
  "/api/tech-transfer/v1/admin/transfer-ops/notification-preferences": "GET" | "PUT";
  "/api/tech-transfer/v1/admin/transfer-ops/projects": "GET" | "POST";
  "/api/tech-transfer/v1/admin/transfer-ops/projects/{project_id}": "GET";
  "/api/tech-transfer/v1/admin/transfer-ops/projects/{project_id}/manager": "POST";
  "/api/tech-transfer/v1/admin/transfer-ops/projects/{project_id}/milestones": "GET" | "POST";
  "/api/tech-transfer/v1/admin/transfer-ops/projects/{project_id}/status": "POST";
  "/api/tech-transfer/v1/admin/users": "GET";
  "/api/tech-transfer/v1/admin/users/{user_id}": "GET";
  "/api/tech-transfer/v1/ai/cards/click": "POST";
  "/api/tech-transfer/v1/ai/cards/impression": "POST";
  "/api/tech-transfer/v1/ai/cards/view-counts": "POST";
  "/api/tech-transfer/v1/ai/chat": "POST";
  "/api/tech-transfer/v1/ai/chat/messages": "DELETE" | "GET";
  "/api/tech-transfer/v1/ai/chat/turns/{turn_id}": "GET";
  "/api/tech-transfer/v1/ai/evaluation-tasks": "POST";
  "/api/tech-transfer/v1/ai/evaluation-tasks/{task_id}": "GET";
  "/api/tech-transfer/v1/ai/evaluation-tasks/{task_id}/stream": "GET";
  "/api/tech-transfer/v1/ai/evaluations": "GET";
  "/api/tech-transfer/v1/ai/match": "POST";
  "/api/tech-transfer/v1/ai/recommendations/{turn_id}/feedback": "POST";
  "/api/tech-transfer/v1/ai/recommendations/{turn_id}/impressions": "POST";
  "/api/tech-transfer/v1/auth/bootstrap": "POST";
  "/api/tech-transfer/v1/auth/login": "POST";
  "/api/tech-transfer/v1/auth/logout": "POST";
  "/api/tech-transfer/v1/auth/recovery/capabilities": "GET";
  "/api/tech-transfer/v1/auth/recovery/complete": "POST";
  "/api/tech-transfer/v1/auth/recovery/start": "POST";
  "/api/tech-transfer/v1/auth/recovery/verify": "POST";
  "/api/tech-transfer/v1/auth/refresh": "POST";
  "/api/tech-transfer/v1/auth/register": "POST";
  "/api/tech-transfer/v1/auth/register/challenge": "POST";
  "/api/tech-transfer/v1/auth/wechat/bind": "POST";
  "/api/tech-transfer/v1/auth/wechat/config": "GET";
  "/api/tech-transfer/v1/auth/wechat/login": "POST";
  "/api/tech-transfer/v1/auth/wechat/web/authorize": "GET";
  "/api/tech-transfer/v1/auth/wechat/web/bind": "POST";
  "/api/tech-transfer/v1/auth/wechat/web/callback": "POST";
  "/api/tech-transfer/v1/auth/wechat/web/config": "GET";
  "/api/tech-transfer/v1/capital-icons/{module_key}.png": "GET";
  "/api/tech-transfer/v1/cooperations": "POST";
  "/api/tech-transfer/v1/cooperations/{intent_id}": "GET";
  "/api/tech-transfer/v1/cooperations/{intent_id}/accept": "POST";
  "/api/tech-transfer/v1/cooperations/{intent_id}/cancel": "POST";
  "/api/tech-transfer/v1/cooperations/{intent_id}/complete": "POST";
  "/api/tech-transfer/v1/cooperations/{intent_id}/confirm": "POST";
  "/api/tech-transfer/v1/cooperations/{intent_id}/events": "GET";
  "/api/tech-transfer/v1/cooperations/{intent_id}/reject": "POST";
  "/api/tech-transfer/v1/demands": "GET" | "POST";
  "/api/tech-transfer/v1/demands/{demand_id}": "GET" | "PATCH";
  "/api/tech-transfer/v1/demands/{demand_id}/admin-changes": "GET";
  "/api/tech-transfer/v1/demands/{demand_id}/admin-changes/read": "POST";
  "/api/tech-transfer/v1/demands/{demand_id}/cancel": "POST";
  "/api/tech-transfer/v1/demands/{demand_id}/close": "POST";
  "/api/tech-transfer/v1/demands/{demand_id}/submit": "POST";
  "/api/tech-transfer/v1/favorites/{target_type}/{target_id}": "DELETE" | "PUT";
  "/api/tech-transfer/v1/files": "POST";
  "/api/tech-transfer/v1/files/{file_id}": "DELETE" | "GET";
  "/api/tech-transfer/v1/files/{file_id}/token": "POST";
  "/api/tech-transfer/v1/institution-registrations": "POST";
  "/api/tech-transfer/v1/institutions": "GET";
  "/api/tech-transfer/v1/institutions/{inst_id}": "GET";
  "/api/tech-transfer/v1/institutions/{inst_id}/icon.png": "GET";
  "/api/tech-transfer/v1/me": "GET";
  "/api/tech-transfer/v1/me/achievements": "GET";
  "/api/tech-transfer/v1/me/cooperations": "GET";
  "/api/tech-transfer/v1/me/demands": "GET";
  "/api/tech-transfer/v1/me/favorites": "GET";
  "/api/tech-transfer/v1/me/notifications": "GET";
  "/api/tech-transfer/v1/me/notifications/read": "POST";
  "/api/tech-transfer/v1/me/notifications/read-all": "POST";
  "/api/tech-transfer/v1/me/notifications/summary": "GET";
  "/api/tech-transfer/v1/me/notifications/{notification_id}/read": "POST";
  "/api/tech-transfer/v1/me/organization-admin-applications": "POST";
  "/api/tech-transfer/v1/me/organization-applications": "POST";
  "/api/tech-transfer/v1/me/organization-certification": "GET";
  "/api/tech-transfer/v1/me/organization-membership-applications": "GET" | "POST";
  "/api/tech-transfer/v1/me/organization-membership-applications/{application_id}/cancel": "POST";
  "/api/tech-transfer/v1/me/organization-memberships": "GET";
  "/api/tech-transfer/v1/me/password": "POST";
  "/api/tech-transfer/v1/me/profile": "PATCH";
  "/api/tech-transfer/v1/me/reports": "GET";
  "/api/tech-transfer/v1/me/security": "GET";
  "/api/tech-transfer/v1/me/security/contact/challenge": "POST";
  "/api/tech-transfer/v1/me/security/contact/verify": "POST";
  "/api/tech-transfer/v1/me/security/revoke-sessions": "POST";
  "/api/tech-transfer/v1/me/security/step-up/challenge": "POST";
  "/api/tech-transfer/v1/me/security/step-up/prepare": "POST";
  "/api/tech-transfer/v1/me/security/step-up/verify": "POST";
  "/api/tech-transfer/v1/org-admin/members": "GET";
  "/api/tech-transfer/v1/org-admin/members/{membership_id}/revoke": "POST";
  "/api/tech-transfer/v1/org-admin/membership-applications": "GET";
  "/api/tech-transfer/v1/org-admin/membership-applications/{application_id}/approve": "POST";
  "/api/tech-transfer/v1/org-admin/membership-applications/{application_id}/reject": "POST";
  "/api/tech-transfer/v1/patents": "GET";
  "/api/tech-transfer/v1/patents/search-history": "DELETE" | "GET" | "POST";
  "/api/tech-transfer/v1/patents/{publication_no}": "GET";
  "/api/tech-transfer/v1/patents/{publication_no}/pdf": "GET";
  "/api/tech-transfer/v1/patents/{publication_no}/pdf/pages": "GET";
  "/api/tech-transfer/v1/patents/{publication_no}/pdf/pages/{page}": "GET";
  "/api/tech-transfer/v1/perf/connections": "GET";
  "/api/tech-transfer/v1/perf/response-stats": "GET";
  "/api/tech-transfer/v1/perf/slow-sql": "GET";
  "/api/tech-transfer/v1/platform/config": "GET";
  "/api/tech-transfer/v1/reports": "POST";
  "/api/tech-transfer/v1/search": "GET";
  "/health": "GET";
  "/health/ai-chat": "GET";
  "/health/deps": "GET";
  "/health/live": "GET";
  "/health/ready": "GET";
  "/health/version": "GET";
  "/internal/ai/evaluation-tasks": "POST";
  "/internal/ai/evaluation-tasks/{task_id}": "GET";
  "/internal/ai/evaluations": "GET";
  "/internal/ai/runtime/complete": "POST";
  "/internal/ai/runtime/instances": "POST";
  "/internal/ai/runtime/version": "GET";
  "/metrics": "GET";
}
