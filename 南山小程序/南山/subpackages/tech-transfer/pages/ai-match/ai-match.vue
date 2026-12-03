<template>
	<view class="page">
		<view v-if="!aiEnabled" class="coming-soon-page">
			<view class="coming-soon">
				<text class="coming-soon__title">功能即将开放</text>
				<text class="coming-soon__desc">智能匹配正在建设中，敬请期待。</text>
			</view>
			<AppTabbar active="home" />
		</view>
		<block v-else>
		<view class="header">
			<view class="header__top">
				<view class="header__intro">
					<text class="header__title">AI 智能匹配</text>
					<text class="header__desc">对话描述需求，或输入 / 调用技能</text>
				</view>
				<button class="header__clear" hover-class="header__clear--pressed" @click="clearConversation">
					<view class="header__clear-icon" aria-hidden="true" />
					<text>清空对话</text>
				</button>
			</view>
			<AiGeneratedMark class="header__mark" />
			<text class="header__scope">检索提示：匹配结果不包含您自己发布的需求和成果。</text>
		</view>

		<scroll-view
			class="chat-scroll"
			scroll-y
			:scroll-into-view="scrollIntoView"
			:scroll-top="scrollTopValue"
			:scroll-with-animation="scrollAnimation"
		>
			<view v-if="chatPreview.collapsed" class="history-fold" @click="historyExpanded = true">
				<text class="history-fold__text">更早的 {{ chatPreview.hiddenCount }} 条对话已折叠，点击展开</text>
			</view>
			<view
				v-else-if="chatPreview.canCollapse"
				class="history-fold history-fold--open"
				@click="historyExpanded = false"
			>
				<text class="history-fold__text">收起较早对话</text>
			</view>
			<view
				v-for="msg in renderMessages"
				:id="'msg-' + msg.id"
				:key="msg.id"
			>
				<view v-if="msg.type === 'text'" :class="msg.role === 'user' ? 'msg msg--user' : 'msg msg--bot'">
					<AiGeneratedMark v-if="msg.role !== 'user'" mode="badge" />
					<view :class="bubbleClass(msg)">
						<text v-if="isCommandMessage(msg)" class="bubble__command-tag">⚡ 命令</text>
						<text v-if="msg.role === 'user'" class="bubble__text">{{ displayText(msg) }}</text>
						<rich-text v-else class="reply-rich-text" :nodes="formatReplyNodes(displayText(msg))" :selectable="true" />
					</view>
				</view>

				<view v-else class="msg msg--bot msg--block">
					<AiGeneratedMark mode="badge" />
					<view class="panel">
						<rich-text v-if="msg.content && msg.type !== 'help-commands'" class="reply-rich-text panel__reply" :nodes="formatReplyNodes(msg.content)" :selectable="true" />

						<view v-if="msg.type === 'demand-empty'" class="panel__actions">
							<button class="primary-btn" size="mini" @click="goPostDemand">去发布需求</button>
						</view>

						<view v-else-if="msg.type === 'demand-picker'">
							<view
								v-for="d in (msg.payload && msg.payload.demands) || []"
								:key="d.id"
								class="pick-item"
								@click="onPickDemand(d)"
							>
								<text class="pick-item__title">{{ d.title }}</text>
								<text class="pick-item__meta">{{ d.statusLabel }} · {{ d.demandDesc || '无需求说明' }}</text>
							</view>
						</view>

						<view v-else-if="msg.type === 'help-commands'" class="help-commands">
							<text class="help-commands__title">当前可用命令</text>
							<view
								v-for="cmd in (msg.payload && msg.payload.commands) || []"
								:key="cmd.id"
								class="help-cmd-card"
								@click="onHelpCommand(cmd)"
							>
								<view class="help-cmd-card__row">
									<text class="help-cmd-card__icon">{{ cmd.icon }}</text>
									<text class="help-cmd-card__label">{{ cmd.label }}</text>
									<text class="help-cmd-card__try">点击填入</text>
								</view>
								<text class="help-cmd-card__desc">{{ cmd.desc }}</text>
								<text class="help-cmd-card__sample">{{ cmd.usage }}</text>
							</view>
							<text class="help-commands__hint">点击命令卡片填入输入框，补充参数后发送</text>
						</view>

						<view v-else-if="msg.type === 'agent-cards'" class="agent-cards-scroll">
							<view
								v-for="(card, i) in (msg.payload && msg.payload.cards) || []"
								:key="i"
								class="agent-card"
								:class="{ 'tracked-recommendation-card': msg.recommendationId }"
								:data-recommendation-id="msg.recommendationId"
								:data-target-type="card.card_type"
								:data-target-id="card.id"
								:data-position="i + 1"
								@click="openCard(msg, card, i + 1)"
							>
								<view class="agent-card__head">
									<text :class="'agent-card__tag agent-card__tag--' + (card.card_type || '')">{{ card.card_type === 'demand' ? '技术需求' : '科技成果' }}</text>
									<text class="agent-card__title">{{ card.title }}</text>
								</view>
								<text v-if="card.organization" class="agent-card__org">{{ card.organization }}</text>
								<view v-if="card.advisorSummary" class="agent-card__advice">
									<text class="agent-card__advice-label">发布资料摘要</text>
									<text class="agent-card__advice-text">{{ card.advisorSummary }}</text>
								</view>
								<text v-else-if="card.description" class="agent-card__desc">{{ card.description }}</text>
								<view v-if="card.advisorInsight" class="agent-card__advice">
									<text class="agent-card__advice-label">AI适配解读（供参考）</text>
									<text class="agent-card__advice-text">{{ card.advisorInsight }}</text>
								</view>
								<view v-if="card.card_type === 'achievement'" class="agent-card__meta">
									<text v-if="card.maturity && card.maturity.label" class="meta-chip">成熟度：{{ card.maturity.label }}</text>
									<text v-if="card.price && card.price.text" class="meta-chip">价格：{{ card.price.text }}</text>
								</view>

								<view v-else-if="card.card_type === 'demand'" class="agent-card__meta">
									<text v-if="card.region" class="meta-chip">地域：{{ card.region }}</text>
									<text v-if="card.budget && card.budget.text" class="meta-chip">预算：{{ card.budget.text }}</text>
								</view>

								<view v-if="card.application_fields && card.application_fields.length" class="agent-card__fields">
									<text v-for="(f, k) in card.application_fields" :key="k" class="field-chip">{{ f }}</text>
								</view>
								<view v-else-if="card.coop_mode && card.coop_mode.length" class="agent-card__fields">
									<text v-for="(c, k) in card.coop_mode" :key="k" class="field-chip">{{ c }}</text>
								</view>

								<view v-if="card.matchReason && card.matchReason.length" class="agent-card__reasons">
									<text v-for="(reason, k) in card.matchReason" :key="k" class="reason-chip">{{ reason }}</text>
								</view>
								<view v-if="card.advisorCautions && card.advisorCautions.length" class="agent-card__advice agent-card__advice--caution">
									<text class="agent-card__advice-label">待确认</text>
									<text v-for="(concern, index) in card.advisorCautions" :key="index" class="agent-card__advice-text">{{ concern }}</text>
								</view>

								<view v-if="card.evaluationView" class="chat-evaluation" @click.stop>
									<text class="chat-evaluation__status">{{ card.evaluationView.label }}</text>
									<text v-if="card.evaluationView.totalScore != null" class="chat-evaluation__score">综合评分：{{ card.evaluationView.totalScore }} 分</text>
									<view v-if="card.evaluationView.dimensions.length" class="agent-card__meta">
										<text v-for="dimension in card.evaluationView.dimensions" :key="dimension.key" class="meta-chip">{{ dimension.label || dimensionLabel(dimension.key) }}：{{ dimension.score }}</text>
									</view>
									<text v-if="card.evaluationView.conclusion" class="chat-evaluation__text">{{ card.evaluationView.conclusion }}</text>
									<text v-for="(highlight, index) in card.evaluationView.highlights" :key="'highlight-' + index" class="chat-evaluation__text">· {{ highlight }}</text>
									<view v-for="(section, index) in card.evaluationView.sections" :key="'section-' + index" class="chat-evaluation__section">
										<text class="chat-evaluation__heading">{{ section.heading }}</text>
										<text class="chat-evaluation__text">{{ section.content }}</text>
									</view>
									<button class="chat-evaluation__btn" size="mini" @click.stop="openCard(msg, card, i + 1)">查看完整评估</button>
								</view>

								<view class="agent-card__foot" @click.stop>
									<text class="agent-card__views">浏览 {{ cardViewCount(card) }} 次</text>
									<view v-if="referenceForCard(msg, card) || (card.pickAction === 'evaluate' || card.pickAction === 'view-evaluation')" class="agent-card__actions">
										<button
											v-if="referenceForCard(msg, card)"
											class="agent-card__btn agent-card__btn--intro"
											size="mini"
											:disabled="typing"
											@click.stop="introduceCard(msg, card)"
										>介绍这项</button>
										<button
											v-if="card.pickAction === 'evaluate' || card.pickAction === 'view-evaluation'"
											class="agent-card__btn agent-card__btn--primary"
											size="mini"
											:disabled="typing"
											@click.stop="pickEvaluate(card)"
										>{{ card.pickAction === 'view-evaluation' ? '查看评估' : '评估这个' }}</button>
									</view>
								</view>
							</view>
						</view>
					</view>
				</view>
			</view>

			<view v-if="typing" class="msg msg--bot">
				<AiGeneratedMark mode="badge" />
				<view class="bubble bubble--bot bubble--typing">
					<text class="bubble__text">{{ progressText }}</text>
				</view>
			</view>

			<view v-if="showSuggestions" class="suggest-wrap">
				<text class="suggest-label">可以这样问</text>
				<view
					v-for="(item, index) in suggestions"
					:key="index"
					class="suggest-item"
					@click="onSuggest(item)"
				>
					<text class="suggest-text">{{ item }}</text>
				</view>
			</view>

			<view id="msg-bottom" class="scroll-pad"></view>
		</scroll-view>

		<view v-if="skillOptions.length" class="skill-sheet">
			<view class="skill-sheet__head">
				<text class="skill-sheet__label">斜杠命令</text>
				<!-- #ifdef H5 -->
				<text class="skill-sheet__hint">↑↓ 选择 · 回车确认 · Esc 清空</text>
				<!-- #endif -->
			</view>
			<view
				v-for="(skill, index) in skillOptions"
				:key="skill.id"
				:class="['skill-item', index === skillCursor ? 'skill-item--active' : '']"
				@click="onPickSkill(skill)"
				@mouseenter="skillCursor = index"
			>
				<text class="skill-item__icon">{{ skill.icon }}</text>
				<view class="skill-item__meta">
					<view class="skill-item__row">
						<text class="skill-item__cmd">{{ skill.cmd }}</text>
						<text class="skill-item__label">{{ skill.label }}</text>
					</view>
					<text class="skill-item__desc">{{ skill.desc }}</text>
				</view>
				<text v-if="skillArgHint(skill)" class="skill-item__usage">{{ skillArgHint(skill) }}</text>
			</view>
		</view>

		<view v-if="pendingQueue.length" class="queue-dock">
			<view class="queue-dock__head">
				<text class="queue-dock__title">排队 {{ pendingQueue.length }} 条，生成结束后自动发送</text>
				<text
					v-if="queuePreview.collapsed"
					class="queue-dock__toggle"
					@click="queueExpanded = true"
				>展开</text>
				<text
					v-else-if="pendingQueue.length > queuePreviewCount"
					class="queue-dock__toggle"
					@click="queueExpanded = false"
				>收起</text>
			</view>
			<view
				v-for="item in queuePreview.visible"
				:key="item.id"
				class="queue-item"
			>
				<text class="queue-item__text">{{ item.text }}</text>
				<text class="queue-item__remove" @click.stop="removeQueued(item.id)">取消</text>
			</view>
			<view
				v-if="queuePreview.collapsed"
				class="queue-item queue-item--more"
				@click="queueExpanded = true"
			>
				<text class="queue-item__text">还有 {{ queuePreview.hiddenCount }} 条已折叠</text>
			</view>
		</view>

		<view class="composer">
			<text class="composer__hint">{{ composerHint }}</text>
			<view class="composer__row">
			<!-- 输入框容器：命令标签放在输入框内部上方；input 本身正常显示文字，保证光标位置正确 -->
			<view class="composer__input-wrap">
				<!-- 命令高亮标签：仅命令完全匹配时显示蓝色命令名，参数仍在输入框内以黑字显示 -->
				<view v-if="commandHighlightSkill" class="composer__command-tag">
					<text class="composer__command-icon">⚡</text>
					<text class="composer__command-cmd">{{ commandHighlightSkill.cmd }}</text>
					<text class="composer__command-text">{{ commandHighlightSkill.label }}</text>
				</view>
				<input
					class="composer__input"
					type="text"
					:value="inputText"
					:placeholder="composerPlaceholder"
					:focus="inputFocus"
					confirm-type="send"
					@input="onInput"
					@blur="inputFocus = false"
					@confirm="onSend"
				/>
			</view>
			<button class="composer__btn" size="mini" :disabled="!canSend" @click="onSend">{{ sendLabel }}</button>
			</view>
			<view class="composer__disclosure">
				<text class="composer__disclosure-tag">AI生成</text>
				<text class="composer__disclosure-text">{{ footerDisclosure }}</text>
			</view>
		</view>

		<AppTabbar active="ai" />
		</block>
	</view>
</template>

<script>
	import AppTabbar from '../../components/app-tabbar.vue'
	import AiGeneratedMark from '../../components/ai-generated-mark.vue'
	import { AI_FOOTER_NOTICE } from '../../api/ai-disclosure.mjs'
	import { getMyDemands, toDemandCard } from '../../api/demand.js'
	import {
		chatWithAgent,
		matchDemand,
		getChatHistory,
		getCardViewCounts,
		reportCardClick,
		reportCardImpression,
		getEvaluationTask,
		getChatTurn,
		clearChatHistory
	} from '../../api/ai.js'
	import {
		createWelcomeMessage,
		getChatSuggestions,
		createMessage,
		isSlashDraft,
		SKILLS,
		filterSkills,
		resolveSkillCommand,
		buildSkillMessage,
		buildHelpText,
		buildHelpCommands,
		formatAgentReply,
		formatReplyNodes,
		cardNavigateTarget
	} from '../../api/ai-chat.mjs'
	import {
		CHAT_COLLAPSE_THRESHOLD,
		INFLIGHT_POLL_MS,
		INFLIGHT_WAIT_MS,
		MAX_QUEUE_SIZE,
		QUEUE_PREVIEW_COUNT,
		dequeueMessage,
		enqueueMessage,
		findInflightStatus,
		loadQueueState,
		previewChatMessages,
		previewQueue,
		removeQueueItem,
		saveQueueState
	} from '../../api/ai-chat-queue.mjs'
	import {
		POLL_MAX_CONSECUTIVE_ERRORS,
		classifyPollError,
		nextPollDelay
	} from '../../api/ai-chat-poll.mjs'
	import {
		acknowledgeTurn,
		beginTurn,
		clearTurns,
		loadActiveTurn,
		saveTurnResult,
		saveTurnProgress
	} from '../../api/ai-chat-wal.mjs'
	import { createImpressionTracker, recommendationCardPayload } from '../../api/ai-impression.mjs'
	import { createChatProgress, mergeChatProgress, chatProgressText, cardReference } from '../../api/ai-chat-progress.mjs'
	import { createChatEvaluationMonitor, readChatEvaluationTask } from '../../api/ai-chat-evaluations.mjs'
	import { openEvalTaskStream, extractStreamData } from '../../api/ai-eval-stream.mjs'
	import { getPageStateScope, createPageStateMixin } from '../../api/page-state-cache.mjs'

// P0-A: 模块级内存缓存（跨页面切换保持数据）
const _chatMemoryCache = new Map()  // scope -> { messages, pendingQueue, inputText, scrollPos }
	import { isLoggedIn } from '../../api/user.js'
	import HostBridge from '../../../../host/host-bridge.js'
	import { AI_FEATURE_ENABLED } from '../../../../config/feature-flags.js'
	import { safeNavigateTo } from '../../utils/nav.mjs'

	const SUBPACKAGE_ROOT = '/subpackages/tech-transfer/'

	const ACTIVE_STATUSES = ['published', 'matched']
	// pending 轮次恢复的连续追问上限：每轮都会真查一次服务端（约 2 分钟），
	// 超过上限仍无终态就本地判失败并清理 WAL，避免永远卡在"生成中/结果未知"
	const MAX_TURN_RECOVERY_ROUNDS = 3

	function createTurnId() {
		return 'ai_' + Date.now().toString(36) + '_' + Math.random().toString(36).slice(2, 12)
	}

	export default {
		mixins: [createPageStateMixin({
			route: 'pages/ai-match/ai-match',
			groups: [{ name: 'chat', dataClass: 'draft', fields: ['messages', 'pendingQueue', 'inputText'] }]
		})],
		components: {
			AppTabbar,
			AiGeneratedMark
		},
	data() {
		return {
			aiEnabled: AI_FEATURE_ENABLED,
			footerDisclosure: AI_FOOTER_NOTICE,
			messages: [createWelcomeMessage()],
			suggestions: getChatSuggestions(),
			cardViewCounts: {},
			evaluationUpdates: {},
			inputText: '',
			typing: false,
			scrollIntoView: '',
			scrollAnimation: false,
			scrollTopValue: 0,
			pendingQueue: [],
			inflightText: '',
			inflightTurnId: '',
			recoveringTurn: false,
			chatGeneration: null,
			referenceSupported: false,
			chatProgress: null,
			waitNotice: '',
			queueExpanded: false,
			historyExpanded: false,
			waitingDemandPick: false,
			queuePreviewCount: QUEUE_PREVIEW_COUNT,
			inputFocus: false,
			skillCursor: 0,
		}
	},
	computed: {
		progressText() {
			return this.waitNotice || chatProgressText(this.chatProgress)
		},
		showSuggestions() {
			return !this.typing && this.messages.length <= 1 && !this.pendingQueue.length
		},
		// 命令完全匹配时返回对应技能（用于输入框内的蓝色命令标签）：
		// "/评估 成果3" → 命令部分高亮；"/评" 等部分匹配返回 null，文字保持黑色。
		commandHighlightSkill() {
			const text = String(this.inputText || '').trim()
			return text ? resolveSkillCommand(text) : null
		},
		commandPrefix() {
			const text = String(this.inputText || '').trim()
			const spaceIdx = text.indexOf(' ')
			return spaceIdx > 0 ? text.slice(0, spaceIdx) : text
		},
		commandArgs() {
			const text = String(this.inputText || '')
			const spaceIdx = text.trim().indexOf(' ')
			return spaceIdx > 0 ? text.slice(text.indexOf(' ')) : ''
		},
		skillOptions() {
			const raw = String(this.inputText || '')
			if (!raw.startsWith('/')) return []
			// 命令后已开始输入参数（出现空白）时收起菜单
			if (/\s/.test(raw.slice(1))) return []
			// 模糊匹配（子串 + 拼音首字母，如 /pg → /评估），匹配逻辑统一在 filterSkills
			return filterSkills(raw)
		},
		composerPlaceholder() {
			const raw = String(this.inputText || '').trim()
			const skill = raw ? resolveSkillCommand(raw) : null
			if (skill && skill.usage) return '用法：' + skill.usage
			return '输入问题，或 / 调用命令'
		},
		canSend() {
			return !!(this.inputText || '').trim()
		},
		sendLabel() {
			return this.typing ? '排队' : '发送'
		},
		composerHint() {
			if (this.recoveringTurn) return '正在确认上一条问答结果；后续消息会排队，不会重复发送'
			if (this.typing) return '正在生成中，发送后会排队，结束后自动发出'
			if (this.pendingQueue.length) return '还有排队消息，当前回复结束后会自动发送'
			return '本内容由人工智能生成，仅供参考'
		},
		chatPreview() {
			const preview = previewChatMessages(this.messages, this.historyExpanded)
			return {
				...preview,
				canCollapse: this.historyExpanded && this.messages.length > CHAT_COLLAPSE_THRESHOLD
			}
		},
		visibleMessages() {
			return this.chatPreview.visible
		},
		renderMessages() {
			return this.visibleMessages.map(message => {
				if (message.type !== 'agent-cards') return message
				const cards = (message.payload?.cards || []).map(card => ({ ...card, evaluationView: this.evaluationForCard(card) }))
				const evaluations = cards.map(card => card.evaluationView).filter(Boolean)
				let content = message.content
				if (/^评估任务进行中/.test(content || '') && evaluations.length && evaluations.every(item => item.terminal)) {
					content = evaluations.every(item => item.status === 'succeeded') ? '评估已完成，结果如下。' : '评估任务已结束，请查看下方任务状态。'
				}
				return { ...message, content, payload: { ...message.payload, cards } }
			})
		},
		queuePreview() {
			return previewQueue(this.pendingQueue, this.queueExpanded)
		}
	},
	watch: {
		visibleMessages() {
			this.refreshRecommendationObserver()
			this.refreshCardViewCounts()
			this.syncEvaluationTasks()
		}
	},
	onLoad() {
		this._alive = true
		this._visible = true
		this._scope = getPageStateScope(uni)
		this._sessionReady = false
		this._requestInFlight = false
		this._recovering = false
		this._recoveryTimer = null
		this.bindSlashMenuKeys()
		if (!this.aiEnabled) {
			uni.setNavigationBarTitle({ title: '南山科转通' })
			return
		}
		this.resumeSession()
	},
	onReady() {
		this._impressionTracker = createImpressionTracker(reportCardImpression)
		// #ifdef H5
		this._onDocumentVisibility = () => this.refreshRecommendationObserver()
		document.addEventListener('visibilitychange', this._onDocumentVisibility)
		// #endif
		this.refreshRecommendationObserver()
	},
	onShow() {
		if (!this.aiEnabled || !this._alive) return
		this._visible = true
		this.refreshRecommendationObserver()
		const currentScope = getPageStateScope(uni)
		this.startCardStatsRefresh()
		if (currentScope !== this._scope) {
			this.stopEvaluationTasks(true)
			this.stopTurnPolling()
			this._scope = currentScope
			this.chatGeneration = null
			this.referenceSupported = false
			this.chatProgress = null
			this.cardViewCounts = {}
			this._sessionReady = false
			this.messages = [createWelcomeMessage()]
			this.pendingQueue = []
			this.inflightText = ''
			this.inflightTurnId = ''
			this.inputText = ''
			this.typing = false
			this.recoveringTurn = false
			this.waitingDemandPick = false
			this.resumeSession()
			return
		}
		this.syncEvaluationTasks()
		if (this._clearingHistory || this._recovering) return
		if (this._requestInFlight) this.stopTurnPolling()
		if (!this._sessionReady) {
			this.resumeSession()
			return
		}
		const activeTurn = loadActiveTurn(uni, this._scope)
		if (activeTurn) {
			this.recoverActiveTurn(activeTurn)
		} else {
			this.restoreScrollPosition()
		}
	},
	onHide() {
		this._visible = false
		this.stopRecommendationObserver()
		this.stopEvaluationTasks()
		this.stopTurnPolling(false)
		this.stopCardStatsRefresh()
		if (!this.aiEnabled) return
		this.persistQueue()
	},
	onUnload() {
		this.stopRecommendationObserver()
		// #ifdef H5
		if (this._onDocumentVisibility) document.removeEventListener('visibilitychange', this._onDocumentVisibility)
		// #endif
		this._alive = false
		this._visible = false
		this.stopEvaluationTasks(true)
		this.unbindSlashMenuKeys()
		this.stopTurnPolling()
		this.stopCardStatsRefresh()
		if (this._recoveryTimer) clearTimeout(this._recoveryTimer)
		if (!this.aiEnabled) return
		this.persistQueue()
	},
	methods: {
		formatReplyNodes,
		isAiAuthError(e) {
			return e && (e.code === 401 || /^TT_(?:COMMON|AUTH)_401/.test(String(e.code || '')) || /未登录|请先登录|登录已过期/.test(e.message || ''))
		},
		ensureAiLogin(force = false) {
			if (!force && isLoggedIn()) return true
			if (!this._loginRedirecting) {
				this._loginRedirecting = true
				uni.showToast({ title: '请先登录后使用AI助手', icon: 'none', duration: 2000 })
				setTimeout(() => {
					this._loginRedirecting = false
					HostBridge.navigate('pages/mine/mine')
				}, 400)
			}
			return false
		},
		stopEvaluationTasks(clear = false) {
			this._evaluationMonitor?.dispose()
			this._evaluationMonitor = null
			if (clear) this.evaluationUpdates = {}
		},
		syncEvaluationTasks() {
			const scope = this._scope
			const generation = this.chatGeneration
			if (!this.aiEnabled || !this._alive || !this._visible || this._clearingHistory || scope !== getPageStateScope(uni)) {
				this.stopEvaluationTasks()
				return
			}
			if (this._evaluationScope !== scope || this._evaluationGeneration !== generation) this.stopEvaluationTasks(true)
			if (!this._evaluationMonitor) {
				this._evaluationScope = scope
				this._evaluationGeneration = generation
				const isCurrent = () => this._alive && this._visible && this._scope === scope && getPageStateScope(uni) === scope && this.chatGeneration === generation && this._evaluationMonitor === monitor
				const monitor = createChatEvaluationMonitor({
					openStream: openEvalTaskStream,
					getTask: taskId => readChatEvaluationTask(() => {
						if (!isCurrent()) throw new Error('Conversation changed')
						return getEvaluationTask(taskId)
					}),
					parsePreview: extractStreamData,
					onUpdate: (taskId, state) => {
						if (isCurrent()) this.evaluationUpdates = { ...this.evaluationUpdates, [taskId]: state }
					},
				})
				this._evaluationMonitor = monitor
			}
			const ids = []
			for (const message of this.visibleMessages) {
				if (message.serverGeneration != null && generation != null && message.serverGeneration !== generation) continue
				for (const card of message.payload?.cards || []) {
					if (card.evaluationTask?.taskId) ids.push(card.evaluationTask.taskId)
				}
			}
			const visibleIds = new Set(ids.map(Number))
			this.evaluationUpdates = Object.fromEntries(Object.entries(this.evaluationUpdates).filter(([id]) => visibleIds.has(Number(id))))
			this._evaluationMonitor.sync(ids.filter(id => !['succeeded', 'failed', 'stale'].includes(this.evaluationUpdates[id]?.status)))
		},
		evaluationForCard(card) {
			if (!card.evaluationTask?.taskId) return null
			const task = card.evaluationTask
			const update = this.evaluationUpdates[task.taskId] || {}
			const status = update.status && update.status !== 'pending' ? update.status : task.status
			const terminal = ['succeeded', 'failed', 'stale'].includes(status)
			const evaluation = update.evaluation || (status === 'succeeded' ? card.evaluation : null) || {}
			const preview = terminal ? {} : update.preview || {}
			let label = update.progressStage || task.progressStage || '评估进行中'
			if (update.syncError && !terminal) label = '连接恢复中，正在查询任务状态'
			if (status === 'succeeded') label = '评估已完成'
			if (status === 'failed' || status === 'stale') label = update.failReason || (status === 'stale' ? '评估排队超时' : '评估失败，请查看详情')
			return {
				status, terminal, label,
				totalScore: evaluation.totalScore ?? null,
				conclusion: evaluation.conclusion || preview.conclusion || '',
				dimensions: evaluation.dimensions || preview.dimensions || [],
				highlights: evaluation.highlights || preview.highlights || [],
				sections: evaluation.report || preview.sections || [],
			}
		},
		dimensionLabel(key) {
			return { innovation: '创新性', techMaturity: '技术成熟度', marketProspect: '市场前景', teamStrength: '团队实力', cooperation: '合作可行性', riskAssessment: '风险评估' }[key] || key
		},
		stopTurnPolling(invalidate = true) {
			if (invalidate) this._chatRequestVersion = (this._chatRequestVersion || 0) + 1
			if (this._recoveryTimer) clearTimeout(this._recoveryTimer)
			this._recoveryTimer = null
			if (this._pollTimer) clearTimeout(this._pollTimer)
			this._pollTimer = null
			if (this._pollWake) this._pollWake()
			this._pollWake = null
			this._requestInFlight = false
			this._recovering = false
		},
		isCurrentChatRequest(version, scope) {
			return this._alive && (this._chatRequestVersion || 0) === version && this._scope === scope && scope === getPageStateScope(uni)
		},
		acceptChatProgress(response, turnId) {
			if (Number.isSafeInteger(response.generation) && Number.isSafeInteger(this.chatGeneration) && response.generation < this.chatGeneration) return false
			if (!this.chatProgress || this.chatProgress.turnId !== turnId) {
				const active = loadActiveTurn(uni, this._scope)
				this.chatProgress = createChatProgress({ ...active, scope: this._scope, turnId, generation: active?.generation ?? this.chatGeneration, generationConfirmed: active?.generationConfirmed === true || active?.stageSeq >= 0 })
			}
			const next = mergeChatProgress(this.chatProgress, response, getPageStateScope(uni))
			if (next === this.chatProgress) return false
			this.chatProgress = next
			this.referenceSupported = response.referenceSupported === true
			const generationChanged = this.chatGeneration !== next.generation
			this.chatGeneration = next.generation
			if (generationChanged) this.syncEvaluationTasks()
			saveTurnProgress(turnId, next, uni, this._scope)
			return true
		},
		referenceForCard(message, card) {
			if (!this.referenceSupported || message.serverGeneration !== this.chatGeneration) return null
			return cardReference(message, card)
		},
		introduceCard(message, card) {
			const reference = this.referenceForCard(message, card)
			if (!reference || this.typing) return
			this.runAgentChat('介绍这项：' + card.title, reference)
		},
		async clearConversation() {
			if (!this.ensureAiLogin()) return
			if (this._clearingHistory) return
			this.stopEvaluationTasks(true)
			this.stopTurnPolling()
			this._clearingHistory = true
			this._sessionReady = false
			this.typing = true
			const scope = this._scope
			const version = this._chatRequestVersion || 0
			try {
				const result = await clearChatHistory()
				if (!this.isCurrentChatRequest(version, scope)) return
				this.chatGeneration = result.generation ?? null
				this._sessionReady = true
				this.chatProgress = null
				this.waitNotice = ''
				this.messages = [createWelcomeMessage()]
				this.pendingQueue = []
				this.inputText = ''
				this.finishTurn()
			} catch (error) {
				if (this.isCurrentChatRequest(version, scope)) {
					this._sessionReady = true
					uni.showToast({ title: error.message || '清空失败，请稍后重试', icon: 'none' })
					this.typing = !!loadActiveTurn(uni, scope)
					this.scheduleTurnRecovery()
				}
			} finally {
				this._clearingHistory = false
				this.syncEvaluationTasks()
			}
		},
		stopRecommendationObserver() {
			this._recommendationObserverVersion = (this._recommendationObserverVersion || 0) + 1
			this._recommendationObserver?.disconnect()
			this._recommendationObserver = null
			this._impressionTracker?.pause()
		},
		refreshRecommendationObserver() {
			this.stopRecommendationObserver()
			if (!this._visible || !this._alive || !this._impressionTracker || !this.aiEnabled) return
			const version = this._recommendationObserverVersion
			this.$nextTick(() => {
				if (version !== this._recommendationObserverVersion) return
				const update = (dataset, ratio, node) => {
					if (!dataset || version !== this._recommendationObserverVersion || this._scope !== getPageStateScope(uni)) return
					const payload = recommendationCardPayload(
						dataset,
						{ card_type: dataset.targetType, id: Number(dataset.targetId) },
						Number(dataset.position)
					)
					if (payload) this._impressionTracker.observe(node, payload, ratio)
				}
				// #ifdef H5
				if (document.hidden || typeof IntersectionObserver !== 'function') return
				this._recommendationObserver = new IntersectionObserver((entries) => {
					for (const entry of entries) update(entry.target.dataset, entry.intersectionRatio, entry.target)
				}, { threshold: [0.5] })
				this.$el.querySelectorAll('.tracked-recommendation-card').forEach(node => this._recommendationObserver.observe(node))
				// #endif
				// #ifdef MP-WEIXIN
				this._recommendationObserver = uni.createIntersectionObserver(this, { observeAll: true, thresholds: [0.5] })
				this._recommendationObserver.relativeTo('.chat-scroll').relativeToViewport()
					.observe('.tracked-recommendation-card', result => {
						const data = result.dataset
						if (data) update(data, result.intersectionRatio, JSON.stringify(data))
					})
				// #endif
			})
		},
		cardViewCount(card) {
			const value = this.cardViewCounts[card.card_type + ':' + card.id] ?? card.viewCount
			return Number.isSafeInteger(value) && value >= 0 ? value : '—'
		},
		startCardStatsRefresh() {
			this.refreshCardViewCounts()
			if (!this._cardStatsTimer) {
				this._cardStatsTimer = setInterval(() => this.refreshCardViewCounts(), 15000)
			}
		},
		stopCardStatsRefresh() {
			if (this._cardStatsTimer) clearInterval(this._cardStatsTimer)
			this._cardStatsTimer = null
		},
		async refreshCardViewCounts() {
			const scope = this._scope
			if (!this._alive || !this._visible || scope !== getPageStateScope(uni)) return
			const targets = new Map()
			for (const message of this.visibleMessages) {
				for (const card of Array.isArray(message.payload?.cards) ? message.payload.cards : []) {
					if (!card || typeof card !== 'object') continue
					const id = Number(card.id)
					if (!['achievement', 'demand'].includes(card.card_type) || !Number.isSafeInteger(id) || id <= 0) continue
					const key = card.card_type + ':' + id
					targets.set(key, { card_type: card.card_type, id })
				}
			}
			if (!targets.size) return
			const requestId = (this._cardStatsRequestId || 0) + 1
			this._cardStatsRequestId = requestId
			try {
				const counts = {}
				const cards = [...targets.values()]
				for (let offset = 0; offset < cards.length; offset += 50) {
					const batch = cards.slice(offset, offset + 50)
					const batchKeys = new Set(batch.map(card => card.card_type + ':' + card.id))
					const data = await getCardViewCounts(batch)
					if (!this._alive || !this._visible || this._cardStatsRequestId !== requestId || scope !== this._scope || scope !== getPageStateScope(uni)) return
					for (const item of data.list || []) {
						const key = item.card_type + ':' + item.id
						if (batchKeys.has(key) && Number.isSafeInteger(item.viewCount) && item.viewCount >= 0) counts[key] = item.viewCount
					}
				}
				this.cardViewCounts = counts
			} catch {
			}
		},
		persistQueue() {
			if (this._scope !== getPageStateScope(uni)) return
			saveQueueState({
				queue: this.pendingQueue,
				inflight: this.inflightText,
				inflightTurnId: this.inflightTurnId,
				draft: this.inputText,
			}, uni, this._scope)
		},
		async loadHistory() {
			// 从后端回放历史聊天（切页/重登后不丢）。欢迎语前置，历史卡片快照复用
			// 现有 agent-cards 模板渲染，openCard 仍按 card.id 跳最新详情页。
			const requestScope = this._scope
			const requestVersion = this._chatRequestVersion || 0
			try {
				const data = await getChatHistory()
				if (requestScope !== this._scope || requestScope !== getPageStateScope(uni)) return false
				if (requestVersion !== (this._chatRequestVersion || 0)) return false
				if (Number.isSafeInteger(data.generation)) this.chatGeneration = data.generation
				this.referenceSupported = data.referenceSupported === true
				const msgs = (data && data.messages) || []
				const restored = msgs.map((m) => {
					const cards = Array.isArray(m.cards) ? m.cards : null
					return createMessage(m.role === 'user' ? 'user' : 'assistant', m.content || '', {
						id: 'm_' + m.id,
						serverMessageId: m.id,
						serverTurnId: m.turnId,
						recommendationId: m.recommendationId,
						serverGeneration: m.generation,
						type: cards && cards.length ? 'agent-cards' : 'text',
						payload: cards && cards.length ? { cards } : null,
					})
				})
				this.messages = [createWelcomeMessage(), ...restored]
				this.syncEvaluationTasks()
				if (restored.length) this.scrollToBottom()
				return true
			} catch (e) {
				// 历史拉取失败时保留页面与 WAL 中已有内容，不覆盖当前会话。
				return false
			}
		},
		ensureLocalUserMessage(text, extra) {
			const last = this.messages[this.messages.length - 1]
			if (last && last.role === 'user' && last.content === text) return
			this.messages.push(createMessage('user', text, extra))
			this.scrollToBottom()
		},
		async presentSavedTurn(turn) {
			if (!turn || !['succeeded', 'failed'].includes(turn.status)) return false
			if (!this._alive || this._scope !== getPageStateScope(uni)) return false
			this.inflightText = turn.message
			this.inflightTurnId = turn.turnId
			const scope = this._scope
			const version = this._chatRequestVersion || 0
			const historyLoaded = await this.loadHistory()
			if (!this.isCurrentChatRequest(version, scope)) return false
			const result = turn.result || {}
			const alreadyShown = result.serverMessageId
				? this.messages.some(message => String(message.serverMessageId) === String(result.serverMessageId))
				: historyLoaded && findInflightStatus(this.messages, turn.message) === 'done'
			if (!alreadyShown) {
				this.ensureLocalUserMessage(turn.message)
				this.pushMessage('assistant', result.content || 'AI 助手暂时不可用，请稍后重试。', {
					type: result.type || 'text',
					payload: result.payload || null,
					serverMessageId: result.serverMessageId,
					serverTurnId: result.serverTurnId,
					recommendationId: result.recommendationId,
					serverGeneration: result.serverGeneration,
				})
			}
			acknowledgeTurn(turn.turnId, uni, this._scope)
			this.finishTurn()
			return true
		},
		async saveServerTurn(turn) {
			if (!turn || !['succeeded', 'failed'].includes(turn.status)) return false
			let result
			if (turn.status === 'succeeded') {
				result = formatAgentReply({
					success: true,
					message: turn.reply || '',
					data: Array.isArray(turn.cards) ? turn.cards : [],
				})
				result.serverMessageId = turn.messageId || null
				result.serverTurnId = turn.turnId || null
				result.recommendationId = turn.recommendationId || null
				result.serverGeneration = turn.generation ?? null
			} else {
				result = {
					content: String(turn.errorMessage || turn.reply || 'AI 助手暂时不可用，请稍后重试。'),
					type: 'text',
					payload: null,
				}
			}
			const saved = saveTurnResult(turn.turnId, result, turn.status, uni, this._scope)
			if (!saved) return false
			return this.presentSavedTurn(loadActiveTurn(uni, this._scope))
		},
		presentOrphanTurn(turn, message) {
			// WAL 丢失（本地暂存失败/被清理）时的兜底展示：终态结果不能丢，也不能卡住后续提问
			if (!this._alive || this._scope !== getPageStateScope(uni)) return
			const alreadyShown = turn && turn.messageId
				? this.messages.some(m => String(m.serverMessageId) === String(turn.messageId))
				: false
			if (!alreadyShown) {
				this.ensureLocalUserMessage(message)
				const result = turn && turn.status === 'failed'
					? { content: String(turn.errorMessage || turn.reply || 'AI 助手暂时不可用，请稍后重试。'), type: 'text', payload: null }
					: formatAgentReply({ success: true, message: (turn && turn.reply) || '', data: Array.isArray(turn && turn.cards) ? turn.cards : [] })
				this.pushMessage('assistant', result.content, {
					type: result.type,
					payload: result.payload,
					serverMessageId: (turn && turn.messageId) || null,
					serverTurnId: (turn && turn.turnId) || null,
					recommendationId: turn?.recommendationId,
					serverGeneration: turn ? (turn.generation ?? null) : null,
				})
			}
			if (turn && turn.turnId) acknowledgeTurn(turn.turnId, uni, this._scope)
			this.finishTurn()
		},
		async waitForTurnStatus(turnId, message) {
			const scope = this._scope
			const version = this._chatRequestVersion || 0
			const deadline = Date.now() + INFLIGHT_WAIT_MS
			let nextPollAt = Date.now()
			let pollErrors = 0
			while (this.isCurrentChatRequest(version, scope) && Date.now() < deadline) {
				if (!this._visible) return 'paused'
				const delay = nextPollAt - Date.now()
				if (delay > 0) await new Promise(resolve => {
					this._pollWake = resolve
					this._pollTimer = setTimeout(() => {
						this._pollTimer = null
						this._pollWake = null
						resolve()
					}, delay)
				})
				if (!this.isCurrentChatRequest(version, scope)) return 'left'
				if (!this._visible) return 'paused'
				try {
					const turn = await getChatTurn(turnId)
					pollErrors = 0
					if (!this.isCurrentChatRequest(version, scope) || !this._visible) return 'left'
					this.acceptChatProgress(turn, turnId)
					if (['succeeded', 'failed'].includes(turn.status)) {
						this.inflightText = message
						this.inflightTurnId = turnId
						this.ensureLocalUserMessage(message)
						if (await this.saveServerTurn(turn)) return 'done'
						// 终态结果写不进 WAL（本地暂存丢失）时的兜底：直接展示并收尾，
						// 不能因为落盘失败就继续空转轮询、让用户一直等
						this.presentOrphanTurn(turn, message)
						return 'done'
					}
				} catch (e) {
					if (!this.isCurrentChatRequest(version, scope)) return 'left'
					// R3：轮询错误分类——终止类立即收尾，重试类有界退避（禁止无限轮询/请求风暴）
					const classified = classifyPollError(e)
					if (classified.kind === 'history_cleared') {
						acknowledgeTurn(turnId, uni, scope)
						this.pendingQueue = []
						this.finishTurn()
						await this.loadHistory()
						return 'done'
					}
					if (classified.kind === 'auth') {
						// 登录失效：停止空转轮询；重新登录后由恢复机制继续确认本轮
						this.waitNotice = '登录已过期，请重新登录后查看本轮结果。'
						return 'paused'
					}
					if (classified.kind === 'not_found' || classified.kind === 'conflict') {
						// 轮次已不可用（被清理/账号变化）：终态收尾，不再空等
						this.inflightText = message
						this.inflightTurnId = turnId
						this.ensureLocalUserMessage(message)
						const saved = saveTurnResult(turnId, { content: '本轮已不可用，请重新发起提问。', type: 'text', payload: null }, 'failed', uni, this._scope)
						if (saved) {
							await this.presentSavedTurn(loadActiveTurn(uni, this._scope))
						} else {
							this.presentOrphanTurn({ status: 'failed', turnId, errorMessage: '本轮已不可用，请重新发起提问。' }, message)
						}
						return 'done'
					}
					// rate_limit / transient / network / protocol：有界退避后重试
					pollErrors += 1
					if (pollErrors >= POLL_MAX_CONSECUTIVE_ERRORS) {
						// 连续失败达上限：让位恢复机制，禁止无限轮询
						this.waitNotice = '网络异常，稍后将自动确认本轮状态；请检查网络后稍候。'
						return 'pending'
					}
					nextPollAt = Date.now() + nextPollDelay(pollErrors, { retryAfterMs: (Number(e.retryAfter) || 0) * 1000 })
					continue
				}
				nextPollAt = Date.now() + INFLIGHT_POLL_MS
			}
			if (!this.isCurrentChatRequest(version, scope)) return 'left'
			this.waitNotice = '等待时间较长，请稍后回来查看；本轮仍会继续确认。'
			return 'pending'
		},
		scheduleTurnRecovery() {
			if (this._recoveryTimer) clearTimeout(this._recoveryTimer)
			if (!this._alive || !this._visible) return
			this._recoveryTimer = setTimeout(() => {
				this._recoveryTimer = null
				if (!this._alive || !this._visible || this._requestInFlight || this._recovering) return
				const active = loadActiveTurn(uni, this._scope)
				if (active) this.recoverActiveTurn(active)
			}, Math.min(30000, INFLIGHT_POLL_MS * 2 ** Math.min(this._recoverAttempts || 0, 4)))
		},
		async recoverActiveTurn(turn) {
			if (!turn || !this._alive || !this._visible || this._recovering || this._requestInFlight) return
			const scope = this._scope
			const version = this._chatRequestVersion || 0
			if (turn.status !== 'pending') {
				await this.presentSavedTurn(turn)
				return
			}
			if (this._recoveryTurnId !== turn.turnId) this._recoverAttempts = 0
			this._recoveryTurnId = turn.turnId
			this._recoverAttempts = (this._recoverAttempts || 0) + 1
			this._recovering = true
			this.waitNotice = '正在确认原任务状态，不会重复提交。'
			this.recoveringTurn = true
			this.typing = true
			this.inflightText = turn.message
			this.inflightTurnId = turn.turnId
			this.ensureLocalUserMessage(turn.message)
			this.persistQueue()
			try {
				const result = await this.waitForTurnStatus(turn.turnId, turn.message)
				if (result === 'done') this._recoverAttempts = 0
				if (result === 'pending' && this._alive) this.scheduleTurnRecovery()
			} finally {
				if (!this.isCurrentChatRequest(version, scope)) return
				this._recovering = false
				const active = loadActiveTurn(uni, this._scope)
				if (this._alive && active && active.turnId === turn.turnId && active.status === 'pending') {
					this.typing = true
					this.recoveringTurn = true
				} else if (this._alive && !this.inflightTurnId) {
					this.pumpQueue()
				}
			}
		},
		async resumeSession() {
			if (!isLoggedIn()) return
			const scope = this._scope
			const version = this._chatRequestVersion || 0
			const saved = loadQueueState(uni, this._scope)
			this.pendingQueue = saved.queue
			if (saved.draft) this.inputText = saved.draft
			this.inflightText = saved.inflight
			this.inflightTurnId = saved.inflightTurnId
			await this.loadHistory()
			if (!this.isCurrentChatRequest(version, scope)) return
			this._sessionReady = true
			const activeTurn = loadActiveTurn(uni, this._scope)
			if (activeTurn) {
					this.inflightText = activeTurn.message
					this.inflightTurnId = activeTurn.turnId
					this.ensureLocalUserMessage(activeTurn.message)
					if (activeTurn.status === 'pending') await this.recoverActiveTurn(activeTurn)
					else await this.presentSavedTurn(activeTurn)
					return
			}
			this.typing = false
			this.recoveringTurn = false
			this.chatProgress = null
			const status = findInflightStatus(this.messages, this.inflightText)
			if (!this.inflightText || status === 'done') {
				this.inflightText = ''
				this.inflightTurnId = ''
				this.typing = false
				this.recoveringTurn = false
				this.chatProgress = null
				this.persistQueue()
				this.pumpQueue()
				return
			}
			const interruptedText = this.inflightText
			if (resolveSkillCommand(interruptedText)) {
				this.inflightText = ''
				this.persistQueue()
				this.dispatchUserText(interruptedText)
				return
			}
			this.ensureLocalUserMessage(interruptedText)
			this.pushMessage('assistant', '上一版本中断的问答没有可恢复的轮次记录。为避免重复请求，我没有自动重发；如需继续，请手动重新发送。')
			this.inflightText = ''
			this.inflightTurnId = ''
			this.persistQueue()
			this.pumpQueue()
		},
		pumpQueue() {
			if (!this._alive || !this._visible || this.typing || this.waitingDemandPick || this._clearingHistory || this._loginRedirecting) return
			const { queue, item } = dequeueMessage(this.pendingQueue)
			if (!item) {
				this.persistQueue()
				return
			}
			this.pendingQueue = queue
			this.persistQueue()
			this.dispatchUserText(item.text)
		},
		finishTurn() {
			this.chatProgress = null
			this.waitNotice = ''
			this.typing = false
			this.recoveringTurn = false
			this.inflightText = ''
			this.inflightTurnId = ''
			this.persistQueue()
			this.scrollToBottom()
			if (this._alive && !this._requestInFlight && !this._recovering) this.pumpQueue()
		},
		removeQueued(id) {
			this.pendingQueue = removeQueueItem(this.pendingQueue, id)
			this.persistQueue()
		},
		onInput(e) {
			this.inputText = e.detail.value
			this.skillCursor = 0
			// 命令菜单由 skillOptions 计算属性实时模糊过滤（支持手机输入法逐字输入）
		},
			onSuggest(text) {
				this.inputText = text
				this.onSend()
			},
			onHelpCommand(cmd) {
			if (!cmd) return
			// 只填充命令前缀+空格并聚焦（绝不直接发送），让用户追加参数后手动发送
			this.inputText = cmd.cmd + ' '
			this.skillCursor = 0
			this.focusComposer()
		},
		onPickSkill(skill) {
			if (!skill) return
			this.skillCursor = 0
			// 点击命令选项只填充到输入框并聚焦，绝不直接发送（用户可能还要追加参数）：
			// 带参数命令补一个空格，方便追加参数后手动发送
			this.inputText = skill.takesArgs ? skill.cmd + ' ' : skill.cmd
			this.focusComposer()
		},
		focusComposer() {
			this.inputFocus = false
			this.$nextTick(() => {
				this.inputFocus = true
			})
		},
		moveSkillCursor(delta) {
			const count = this.skillOptions.length
			if (!count) return
			this.skillCursor = (this.skillCursor + delta + count) % count
		},
		skillArgHint(skill) {
			if (!skill || !skill.usage) return ''
			return skill.usage.slice(skill.cmd.length).trim()
		},
		bindSlashMenuKeys() {
			// #ifdef H5
			if (this._slashKeyHandler || typeof document === 'undefined') return
			this._slashKeyHandler = (e) => {
				if (!this.skillOptions.length) return
				if (e.key === 'ArrowDown') {
					e.preventDefault()
					this.moveSkillCursor(1)
				} else if (e.key === 'ArrowUp') {
					e.preventDefault()
					this.moveSkillCursor(-1)
				} else if (e.key === 'Enter') {
					const skill = this.skillOptions[this.skillCursor]
					if (skill) {
						e.preventDefault()
						this.onPickSkill(skill)
					}
				} else if (e.key === 'Escape') {
					e.preventDefault()
					this.skillCursor = 0
					this.inputText = ''
				}
			}
			document.addEventListener('keydown', this._slashKeyHandler, true)
			// #endif
		},
		unbindSlashMenuKeys() {
			// #ifdef H5
			if (this._slashKeyHandler && typeof document !== 'undefined') {
				document.removeEventListener('keydown', this._slashKeyHandler, true)
			}
			this._slashKeyHandler = null
			// #endif
		},
			restoreScrollPosition() {
			// P0-B: 精确恢复滚动位置（无动画，瞬时定位）
			this.scrollAnimation = false
			// 优先从内存缓存恢复
			const memCache = _chatMemoryCache.get(this._scope)
			const cached = memCache?.scrollPos || uni.getStorageSync('tt_ai_match_scroll') || 0
			if (cached > 0) {
				this.scrollTopValue = cached
				// 强制Vue更新scroll-view的scrollTop
				this.$nextTick(() => {
					this.scrollIntoView = ''
				})
			} else {
				this.$nextTick(() => {
					this.scrollIntoView = 'msg-bottom'
				})
			}
			// 恢复后重新启用动画
			setTimeout(() => { this.scrollAnimation = true }, 100)
		},
		saveScrollPosition() {
			try {
				const query = uni.createSelectorQuery().in(this)
				query.select('.chat-scroll').scrollOffset()
				query.exec((res) => {
					if (res && res[0]) {
						uni.setStorageSync('tt_ai_match_scroll', res[0].scrollTop || 0)
					}
				})
			} catch (e) {}
		},
		scrollToBottom() {
				this.scrollIntoView = ''
				this.$nextTick(() => {
					this.scrollIntoView = 'msg-bottom'
				})
			},
			pushMessage(role, content, extra) {
				this.messages.push(createMessage(role, content, extra))
				this.syncEvaluationTasks()
				this.scrollToBottom()
			},
			isCommandMessage(msg) {
				// 斜杠命令（/评估、/搜索…）消息：气泡加 ⚡ 命令标签与特殊样式
				return !!msg.isCommand || String(msg.content || '').trim().startsWith('/')
			},
			displayText(msg) {
				// 命令消息回显用户输入的原始命令（改写后的自然语言只发给 agent）
				if (msg.role === 'user' && this.isCommandMessage(msg)) return msg.commandText || msg.content
				return msg.content
			},
			bubbleClass(msg) {
				const base = msg.role === 'user' ? 'bubble bubble--user' : 'bubble bubble--bot'
				return this.isCommandMessage(msg) ? base + ' bubble--command' : base
			},
			pickEvaluate(card) {
				// 评估成果选择列表：点击卡片按钮后走斜杠命令通道发起/查看评估
				if (!card || !card.id || this.typing) return
				if (card.pickAction === 'view-evaluation') {
					this.dispatchUserText('查看成果' + card.id + '的评估结果')
				} else {
					this.dispatchUserText('/评估 ' + card.id)
				}
			},
			onSend() {
				if (!this.aiEnabled) return
				const text = (this.inputText || '').trim()
				if (!text) return
				if (!this.ensureAiLogin()) return
				if (this.typing) {
					const { queue, item, overflow } = enqueueMessage(this.pendingQueue, text, MAX_QUEUE_SIZE)
					if (overflow) {
						uni.showToast({ title: '排队已满，请等待当前回复', icon: 'none' })
						return
					}
					this.inputText = ''
					this.pendingQueue = queue
					if (item && this.pendingQueue.length > QUEUE_PREVIEW_COUNT) this.queueExpanded = false
					this.persistQueue()
					return
				}
				this.inputText = ''
				this.persistQueue()
				this.dispatchUserText(text)
			},
			dispatchUserText(text) {
				if (!this.ensureAiLogin()) return
				this.waitingDemandPick = false
				const skill = resolveSkillCommand(text)
				if (skill && skill.id === 'match') {
					this.ensureLocalUserMessage(text)
					this.inflightText = text
					this.persistQueue()
					this.runMatchSkill()
					return
				}
				if (skill && skill.id === 'help') {
					// 本地即时回复，不请求后端；命令卡片点击只填充输入框（onHelpCommand）
					this.ensureLocalUserMessage(text)
					this.inflightText = text
					this.pushMessage('assistant', buildHelpText(), { type: 'help-commands', payload: { commands: buildHelpCommands() } })
					this.finishTurn()
					return
				}
				if (skill) {
					// /评估、/搜索：改写为自然语言后交给 agent 意图路由执行；
					// 原始命令经 _commandEcho 随消息标记保留，气泡按 ⚡ 命令样式回显。
					this._commandEcho = text
					this.runAgentChat(skill.id === 'evaluate' ? text : buildSkillMessage(skill, text), null)
					return
				}
				if (text.startsWith('/')) {
					this.ensureLocalUserMessage(text)
					this.inflightText = text
					this.pushMessage('assistant', '未识别的命令。输入 / 查看可用命令：/评估、/搜索、/匹配、/帮助。')
					this.finishTurn()
					return
				}
				this.runAgentChat(text)
			},
			async runAgentChat(text, reference) {
				if (!this.ensureAiLogin()) return
				// _commandEcho：斜杠命令的原始输入（如 /评估 3），仅用于气泡回显；
				// text 是改写后发给 agent 的自然语言
				const command = this._commandEcho || ''
				this._commandEcho = ''
				const turnId = createTurnId()
				const scope = this._scope
				const version = this._chatRequestVersion || 0
				if (this._scope !== getPageStateScope(uni)) return
				if (!beginTurn({ turnId, message: text, reference, generation: this.chatGeneration }, uni, this._scope)) {
					// WAL 中有未确认的 pending 轮次阻塞新提问：清理旧占位后重试一次
					// （此前误用 acknowledgeTurn(uni, scope) 传参，清理无效导致消息发不出去）
					clearTurns(uni, this._scope)
					if (!beginTurn({ turnId, message: text, reference, generation: this.chatGeneration }, uni, this._scope)) {
						// 失败时把用户原话（命令原文）放回输入框，避免丢失
						this.inputText = command || text
						uni.showToast({ title: '本地暂存失败，请稍后重试', icon: 'none' })
						return
					}
				}
				this.inflightText = text
				this.inflightTurnId = turnId
				this.ensureLocalUserMessage(text, command ? { isCommand: true, commandText: command } : undefined)
				this.persistQueue()
				this.typing = true
				this.waitNotice = ''
				this.chatProgress = createChatProgress({ scope, turnId, generation: this.chatGeneration, generationConfirmed: false })
				this.recoveringTurn = false
				this._requestInFlight = true
				try {
					const res = await chatWithAgent(text, turnId, reference)
					if (!this.isCurrentChatRequest(version, scope)) return
					if (res && res.status === 'running') {
						this.acceptChatProgress(res, turnId)
						const pollResult = await this.waitForTurnStatus(turnId, text)
						if ((pollResult === 'pending' || pollResult === 'paused') && this._alive) this.scheduleTurnRecovery()
						return
					}
					if (res && (res.status === 'succeeded' || res.status === 'failed')) {
						this.acceptChatProgress(res, turnId)
						if (await this.saveServerTurn(res)) return
						// 终态结果写不进 WAL 时的兜底：直接展示并收尾，不能一直卡在"生成中"
						this.presentOrphanTurn(res, text)
						return
					}
					if (!this.acceptChatProgress(res, turnId)) {
						// 进度被判为过期/无变化时也不能干等：转入轮询确认终态
						const pollResult = await this.waitForTurnStatus(turnId, text)
						if ((pollResult === 'pending' || pollResult === 'paused') && this._alive) this.scheduleTurnRecovery()
						return
					}
					const reply = formatAgentReply(res)
					reply.serverMessageId = res.messageId || null
					reply.serverTurnId = res.turnId || null
					reply.recommendationId = res.recommendationId || null
					reply.serverGeneration = res.generation ?? null
					if (saveTurnResult(turnId, reply, res.success === false ? 'failed' : 'succeeded', uni, this._scope)) {
						await this.presentSavedTurn(loadActiveTurn(uni, this._scope))
					} else {
						const pollResult = await this.waitForTurnStatus(turnId, text)
						if ((pollResult === 'pending' || pollResult === 'paused') && this._alive) this.scheduleTurnRecovery()
					}
				} catch (e) {
					// Login may already have been cleared by the API client. Still handle
                    // this request's auth failure, without redirecting a newly switched account.
                    if (this.isAiAuthError(e) && this._alive && (this._chatRequestVersion || 0) === version
                        && this._scope === scope && (!isLoggedIn() || getPageStateScope(uni) === scope)) {
						acknowledgeTurn(turnId, uni, scope)
						this.stopTurnPolling()
						this.typing = false
						this.recoveringTurn = false
						this.chatProgress = null
						this.inflightText = ''
						this.inflightTurnId = ''
						this.inputText = command || text
						this.persistQueue()
						this.ensureAiLogin(true)
						return
					}
					if (!this.isCurrentChatRequest(version, scope)) return
					if (e.details?.reason === 'chat_history_cleared') {
						acknowledgeTurn(turnId, uni, this._scope)
						this.pendingQueue = []
						this.finishTurn()
						await this.loadHistory()
						return
					}
					if (e.details?.accepted === false) {
						if (saveTurnResult(turnId, { content: e.message || '本轮未受理，请稍后重试。', type: 'text', payload: null }, 'failed', uni, this._scope)) {
							await this.presentSavedTurn(loadActiveTurn(uni, this._scope))
						}
						return
					}
					const pollResult = await this.waitForTurnStatus(turnId, text)
					if ((pollResult === 'pending' || pollResult === 'paused') && this._alive) this.scheduleTurnRecovery()
				} finally {
					if (!this.isCurrentChatRequest(version, scope)) return
					this._requestInFlight = false
					if (this._alive && this.inflightTurnId === turnId) {
						this.typing = true
						this.recoveringTurn = true
					} else if (this._alive && !this.inflightTurnId) {
						this.pumpQueue()
					}
				}
			},
			openCard(message, card, position) {
				const target = cardNavigateTarget(card)
				if (!target) {
					uni.showToast({ title: '暂不支持查看该卡片详情', icon: 'none' })
					return
				}
				const attribution = recommendationCardPayload(message, card, position)
				if (attribution) reportCardClick({ ...attribution, turnId: message.serverTurnId })
				const query = attribution ? { ...target.query, recommendationId: attribution.recommendationId } : target.query
				safeNavigateTo(SUBPACKAGE_ROOT + target.path, query)
			},
			goPostDemand() {
				HostBridge.navigate('pages/post-demand/post-demand')
			},
			async runMatchSkill() {
				if (!this.aiEnabled) return
				if (!this.ensureAiLogin()) {
					this.finishTurn()
					return
				}
				this.typing = true
				try {
					const data = await getMyDemands({ page: 1, pageSize: 50 })
					if (!this._alive) return
					const demands = (data.list || [])
						.map(toDemandCard)
						.filter((d) => ACTIVE_STATUSES.indexOf(d.status) >= 0)
					if (!demands.length) {
						this.pushMessage(
							'assistant',
							'暂无进行中的需求。发布需求并通过审核后，即可在这里发起 AI 匹配。',
							{ type: 'demand-empty' }
						)
						return
					}
					this.waitingDemandPick = true
					this.pushMessage('assistant', '请选择一条已发布需求，我将为它推荐合适的技术成果：', {
						type: 'demand-picker',
						payload: { demands }
					})
				} catch (e) {
					if (!this._alive) return
					if (this.isAiAuthError(e)) {
						this.inputText = '/匹配'
						this.ensureAiLogin(true)
						return
					}
					this.pushMessage('assistant', (e && e.message) || '需求加载失败，请稍后重试。')
				} finally {
					if (!this._alive) return
					this.typing = false
					this.inflightText = ''
					this.persistQueue()
					this.scrollToBottom()
					if (!this.waitingDemandPick) this.pumpQueue()
				}
			},
			async onPickDemand(demand) {
				if (!this.aiEnabled || this.typing) return
				if (!this.ensureAiLogin()) return
				this.waitingDemandPick = false
				this.typing = true
				this.pushMessage('user', '匹配需求：' + demand.title)
				this.inflightText = '匹配需求：' + demand.title
				this.persistQueue()
				try {
					const res = await matchDemand(demand.id)
					if (!this._alive) return
					const cards = (res && res.cards) || []
					const agentMsg = (res && res.agentMessage) || ''
					if (!cards.length) {
						this.pushMessage('assistant', agentMsg || '暂未找到匹配的科技成果。')
						return
					}
					this.pushMessage(
						'assistant',
						agentMsg || ('找到 ' + cards.length + ' 条相关科技成果，点击卡片可查看详情。'),
						{ type: 'agent-cards', payload: { cards }, recommendationId: res.recommendationId, serverTurnId: res.turnId }
					)
					await this.loadHistory()
				} catch (e) {
					if (!this._alive) return
					if (this.isAiAuthError(e)) {
						this.inputText = '/匹配'
						this.ensureAiLogin(true)
						return
					}
					const code = e && e.code
					let msg = (e && e.message) || '匹配失败，请稍后重试。'
					if (code === 'AI_DISABLED') msg = '该功能即将开放'
					this.pushMessage('assistant', msg)
				} finally {
					if (this._alive) this.finishTurn()
				}
			}
		}
	}
</script>

<style>
	.agent-card__advice { margin-top: 14rpx; }
	.agent-card__advice-label { display: block; font-size: 23rpx; color: #51627a; font-weight: 600; margin-bottom: 6rpx; }
	.agent-card__advice-text { display: block; font-size: 24rpx; line-height: 1.65; color: #40516b; white-space: pre-wrap; overflow-wrap: anywhere; }
	.agent-card__advice--caution { padding: 12rpx; background: #fff8ed; border-radius: 10rpx; }
	.agent-card__foot {
		margin-top: 20rpx;
		padding-top: 16rpx;
		border-top: 1rpx solid #eef2f8;
		display: flex;
		flex-direction: row;
		align-items: center;
		justify-content: space-between;
		box-sizing: border-box;
	}

	.agent-card__views {
		font-size: 22rpx;
		color: #888888;
		line-height: 1.4;
	}

	.agent-card__actions {
		display: flex;
		flex-direction: row;
		align-items: center;
	}

	.agent-card__btn,
	.chat-evaluation__btn {
		margin: 0 !important;
		padding: 0 20rpx !important;
		height: 52rpx !important;
		line-height: 50rpx !important;
		font-size: 24rpx !important;
		font-weight: 500 !important;
		border-radius: 26rpx !important;
		display: inline-flex !important;
		align-items: center !important;
		justify-content: center !important;
		box-sizing: border-box !important;
		white-space: nowrap !important;
		border: 1rpx solid transparent !important;
		transition: all 0.2s ease;
	}

	.agent-card__actions .agent-card__btn + .agent-card__btn {
		margin-left: 12rpx !important;
	}

	.agent-card__btn::after,
	.chat-evaluation__btn::after,
	uni-button.agent-card__btn::after,
	uni-button.chat-evaluation__btn::after {
		border: none !important;
	}

	.agent-card__btn--intro {
		background: #ffffff !important;
		color: #2b73f8 !important;
		border-color: #c9dbff !important;
	}

	.agent-card__btn--intro:active {
		background: #f0f5ff !important;
	}

	.agent-card__btn--primary {
		background: #2b73f8 !important;
		color: #ffffff !important;
		border-color: #2b73f8 !important;
		box-shadow: 0 2rpx 8rpx rgba(43, 115, 248, 0.25) !important;
	}

	.agent-card__btn--primary:active {
		background: #2062d6 !important;
	}

	.agent-card__btn[disabled],
	.chat-evaluation__btn[disabled] {
		opacity: 0.5 !important;
		cursor: not-allowed !important;
		box-shadow: none !important;
	}

	.chat-evaluation__btn {
		margin-top: 14rpx !important;
		background: #ffffff !important;
		color: #2b73f8 !important;
		border-color: #c9dbff !important;
	}

	.chat-evaluation__btn:active {
		background: #f0f5ff !important;
	}
	page {
		height: 100%;
		overflow: hidden;
	}

	.page {
		height: 100%;
		display: flex;
		flex-direction: column;
		background-color: #f5f6f8;
		box-sizing: border-box;
		overflow: hidden;
	}

	.coming-soon-page {
		flex: 1;
		min-height: 100%;
		display: flex;
		flex-direction: column;
	}

	.coming-soon {
		flex: 1;
		display: flex;
		flex-direction: column;
		align-items: center;
		justify-content: center;
		padding: 48rpx;
		box-sizing: border-box;
	}

	.coming-soon__title {
		font-size: 36rpx;
		font-weight: 600;
		color: #1a1a1a;
	}

	.coming-soon__desc {
		margin-top: 16rpx;
		font-size: 26rpx;
		color: #888888;
		line-height: 1.5;
		text-align: center;
	}

	.header {
		flex: 0 0 auto;
		padding: 24rpx 28rpx 16rpx;
		background: #ffffff;
		border-bottom: 1rpx solid #eef1f5;
	}

	.header__top {
		display: flex;
		align-items: center;
		gap: 20rpx;
	}

	.header__intro {
		flex: 1;
		min-width: 0;
	}

	.header .header__clear {
		display: flex;
		flex: 0 0 auto;
		align-items: center;
		gap: 9rpx;
		min-height: 64rpx;
		margin: 0;
		padding: 0 16rpx;
		border: 1rpx solid #dde5f0;
		border-radius: 12rpx;
		background: #f7f9fc;
		color: #475569;
		font-size: 23rpx;
		font-weight: 500;
		line-height: 1.4;
		white-space: nowrap;
	}

	.header__clear::after { border: 0; }
	.header .header__clear--pressed {
		border-color: #c5d5ec;
		background: #eaf1fb;
		color: #2658ac;
	}

	.header__clear-icon {
		position: relative;
		width: 16rpx;
		height: 15rpx;
		margin: 5rpx 3rpx 0;
		box-sizing: border-box;
		border: 2rpx solid currentColor;
		border-top: 0;
		border-radius: 0 0 4rpx 4rpx;
	}

	.header__clear-icon::before,
	.header__clear-icon::after {
		position: absolute;
		left: 50%;
		border-radius: 2rpx;
		background: currentColor;
		content: '';
		transform: translateX(-50%);
	}

	.header__clear-icon::before { top: -4rpx; width: 22rpx; height: 2rpx; }
	.header__clear-icon::after { top: -7rpx; width: 8rpx; height: 2rpx; }

	.header__title {
		display: block;
		font-size: 32rpx;
		font-weight: 600;
		color: #1a1a1a;
	}

	.header__desc {
		display: block;
		margin-top: 8rpx;
		font-size: 24rpx;
		color: #888888;
		line-height: 1.45;
	}

	.header__mark {
		margin-top: 16rpx;
	}

	.header__scope {
		display: block;
		margin-top: 12rpx;
		font-size: 24rpx;
		line-height: 1.6;
		color: #64748b;
	}

	.reply-rich-text {
		display: block;
		font-size: 28rpx;
		color: #334155;
		line-height: 1.85;
		overflow-wrap: anywhere;
	}

	.panel__reply {
		margin-bottom: 16rpx;
	}

	.chat-scroll {
		flex: 1 1 auto;
		height: 0;
		min-height: 0;
		padding: 24rpx 24rpx 8rpx;
		box-sizing: border-box;
	}

	.msg {
		display: flex;
		margin-bottom: 20rpx;
	}

	.msg--user {
		justify-content: flex-end;
	}

	.msg--bot {
		flex-direction: column;
		align-items: flex-start;
		justify-content: flex-start;
	}

	.msg--block {
		width: 100%;
	}

	.bubble {
		max-width: 82%;
		padding: 20rpx 24rpx;
		border-radius: 20rpx;
		box-sizing: border-box;
	}

	.bubble--bot {
		max-width: 100%;
		background: #ffffff;
		border: 1rpx solid #e8ecf2;
		border-top-left-radius: 8rpx;
	}

	.bubble--user {
		background: #2b73f8;
		border-top-right-radius: 8rpx;
	}

	.bubble--typing {
		opacity: 0.85;
	}

	.bubble__text {
		font-size: 28rpx;
		line-height: 1.55;
		white-space: pre-wrap;
		word-break: break-word;
	}

	.bubble--bot .bubble__text {
		color: #333333;
	}

	.bubble--user .bubble__text {
		color: #ffffff;
	}

	/* 斜杠命令消息：⚡ 命令标签 + 淡蓝底 + 等宽字体，与普通文本气泡视觉区分 */
	.bubble--command {
		background: #eaf2ff;
		border: 1rpx solid #b9d4ff;
		font-family: Menlo, Consolas, 'Courier New', monospace;
	}

	.bubble--command .bubble__text {
		color: #1d4ed8;
		font-family: Menlo, Consolas, 'Courier New', monospace;
		font-size: 26rpx;
	}

	.bubble__command-tag {
		display: block;
		margin-bottom: 6rpx;
		font-size: 20rpx;
		font-weight: 600;
		letter-spacing: 1rpx;
		color: #2b73f8;
	}

	.panel {
		width: 100%;
		background: #ffffff;
		border: 1rpx solid #e8ecf2;
		border-radius: 16rpx;
		padding: 24rpx;
		box-sizing: border-box;
	}

	.panel__text {
		display: block;
		font-size: 28rpx;
		color: #333333;
		line-height: 1.55;
		margin-bottom: 16rpx;
	}

	.panel__hint {
		display: block;
		font-size: 24rpx;
		color: #888888;
		line-height: 1.55;
	}

	.panel__actions {
		margin-top: 8rpx;
	}

	.pick-item {
		padding: 20rpx 0;
		border-top: 1rpx solid #eef1f5;
	}

	.pick-item:first-child {
		border-top: none;
		padding-top: 0;
	}

	.pick-item__title {
		display: block;
		font-size: 28rpx;
		font-weight: 600;
		color: #1a1a1a;
	}

	.pick-item__meta {
		display: block;
		margin-top: 6rpx;
		font-size: 22rpx;
		color: #888888;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	.task-head {
		display: flex;
		flex-direction: row;
		align-items: center;
		justify-content: space-between;
		margin-bottom: 12rpx;
	}

	.task-label {
		font-size: 26rpx;
		font-weight: 600;
		color: #333333;
	}

	.task-status {
		font-size: 22rpx;
		border-radius: 8rpx;
		padding: 4rpx 12rpx;
	}

	.task-status--queued {
		color: #c47b1a;
		background: #fff4e5;
	}

	.task-status--running {
		color: #2b73f8;
		background: rgba(43, 115, 248, 0.1);
	}

	.task-status--succeeded {
		color: #1f9d63;
		background: #e8f7f0;
	}

	.task-status--failed {
		color: #d9534f;
		background: #fdecec;
	}

	.match-item {
		background: #f7f9fc;
		border-radius: 12rpx;
		padding: 20rpx;
		margin-top: 16rpx;
	}

	.match-item__head {
		display: flex;
		flex-direction: row;
		align-items: flex-start;
		justify-content: space-between;
	}

	.match-item__title {
		flex: 1;
		font-size: 28rpx;
		font-weight: 600;
		color: #1a1a1a;
		line-height: 1.4;
		padding-right: 12rpx;
	}

	.match-item__score {
		flex-shrink: 0;
		font-size: 26rpx;
		font-weight: 600;
		color: #2b73f8;
	}

	.match-item__org {
		display: block;
		margin-top: 8rpx;
		font-size: 24rpx;
		color: #666666;
	}

	.match-item__reasons {
		margin-top: 12rpx;
		display: flex;
		flex-direction: row;
		flex-wrap: wrap;
	}

	.reason-chip {
		font-size: 22rpx;
		color: #555555;
		background: #ffffff;
		border-radius: 8rpx;
		padding: 4rpx 12rpx;
		margin: 0 8rpx 8rpx 0;
	}

	.agent-card {
		background: #f7f9fc;
		border-radius: 12rpx;
		padding: 20rpx;
		margin-top: 16rpx;
	}

	.agent-card:first-child {
		margin-top: 0;
	}

	.agent-card__head {
		display: flex;
		flex-direction: row;
		align-items: flex-start;
	}

	.agent-card__tag {
		flex-shrink: 0;
		font-size: 20rpx;
		color: #2b73f8;
		background: rgba(43, 115, 248, 0.1);
		border-radius: 6rpx;
		padding: 4rpx 10rpx;
		margin-right: 12rpx;
		line-height: 1.4;
	}

	.agent-card__tag--demand {
		color: #c47b1a;
		background: #fff4e5;
	}

	.agent-card__title {
		flex: 1;
		font-size: 28rpx;
		font-weight: 600;
		color: #1a1a1a;
		line-height: 1.4;
	}

	.agent-card__org {
		display: block;
		margin-top: 8rpx;
		font-size: 24rpx;
		color: #666666;
	}

	.agent-card__desc {
		display: block;
		margin-top: 8rpx;
		font-size: 24rpx;
		color: #888888;
		line-height: 1.5;
		display: -webkit-box;
		-webkit-box-orient: vertical;
		-webkit-line-clamp: 2;
		overflow: hidden;
	}

	.agent-card__meta {
		margin-top: 12rpx;
		display: flex;
		flex-direction: row;
		flex-wrap: wrap;
	}

	.meta-chip {
		font-size: 22rpx;
		color: #555555;
		background: #ffffff;
		border-radius: 8rpx;
		padding: 4rpx 12rpx;
		margin: 0 8rpx 8rpx 0;
	}

	.agent-card__fields {
		margin-top: 4rpx;
		display: flex;
		flex-direction: row;
		flex-wrap: wrap;
	}

	.agent-card__reasons {
		margin-top: 12rpx;
		display: flex;
		flex-direction: row;
		flex-wrap: wrap;
	}

	.field-chip {
		font-size: 22rpx;
		color: #2b73f8;
		background: #ffffff;
		border: 1rpx solid #dce6f8;
		border-radius: 8rpx;
		padding: 4rpx 12rpx;
		margin: 8rpx 8rpx 0 0;
	}

	.primary-btn {
		background-color: #2b73f8 !important;
		color: #ffffff !important;
		font-size: 26rpx !important;
		border-radius: 8rpx !important;
		margin: 0;
		padding: 0 28rpx;
		line-height: 60rpx;
	}

	.suggest-wrap {
		margin-top: 8rpx;
		margin-bottom: 12rpx;
	}

	.suggest-label {
		display: block;
		font-size: 22rpx;
		color: #999999;
		margin-bottom: 12rpx;
	}

	.suggest-item {
		display: inline-flex;
		margin: 0 12rpx 12rpx 0;
		padding: 12rpx 20rpx;
		background: #ffffff;
		border: 1rpx solid #dce6f8;
		border-radius: 28rpx;
	}

	.suggest-text {
		font-size: 24rpx;
		color: #2b73f8;
	}

	.scroll-pad {
		height: 24rpx;
	}

	.history-fold {
		margin: 0 0 20rpx;
		padding: 16rpx 20rpx;
		background: #ffffff;
		border: 1rpx dashed #dce6f8;
		border-radius: 16rpx;
		text-align: center;
	}

	.history-fold--open {
		border-style: solid;
	}

	.history-fold__text {
		font-size: 24rpx;
		color: #2b73f8;
	}

	.queue-dock {
		flex: 0 0 auto;
		margin: 0 20rpx 8rpx;
		background: #f7f9fc;
		border: 1rpx solid #dce6f8;
		border-radius: 16rpx;
		padding: 12rpx 16rpx 8rpx;
	}

	.queue-dock__head {
		display: flex;
		flex-direction: row;
		align-items: center;
		justify-content: space-between;
		margin-bottom: 8rpx;
	}

	.queue-dock__title {
		flex: 1;
		font-size: 22rpx;
		color: #666666;
		padding-right: 12rpx;
	}

	.queue-dock__toggle {
		flex-shrink: 0;
		font-size: 22rpx;
		color: #2b73f8;
	}

	.queue-item {
		display: flex;
		flex-direction: row;
		align-items: center;
		padding: 10rpx 0;
	}

	.queue-item__text {
		flex: 1;
		min-width: 0;
		font-size: 24rpx;
		color: #333333;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	.queue-item__remove {
		flex-shrink: 0;
		margin-left: 16rpx;
		font-size: 22rpx;
		color: #999999;
	}

	.queue-item--more .queue-item__text {
		color: #2b73f8;
	}

	.skill-sheet {
		flex: 0 0 auto;
		margin: 0 20rpx 8rpx;
		max-height: 520rpx;
		overflow-y: auto;
		background: rgba(255, 255, 255, 0.92);
		backdrop-filter: blur(20rpx);
		border: 1rpx solid rgba(232, 236, 242, 0.9);
		border-radius: 24rpx;
		padding: 12rpx 8rpx;
		box-shadow: 0 12rpx 40rpx rgba(31, 41, 55, 0.14);
	}

	.skill-sheet__head {
		display: flex;
		flex-direction: row;
		align-items: center;
		justify-content: space-between;
		padding: 8rpx 16rpx 4rpx;
	}

	.skill-sheet__label {
		display: block;
		font-size: 22rpx;
		color: #999999;
	}

	.skill-sheet__hint {
		font-size: 20rpx;
		color: #b0b6c0;
	}

	.skill-item {
		display: flex;
		flex-direction: row;
		align-items: center;
		padding: 16rpx 16rpx;
		border-radius: 16rpx;
	}

	.skill-item--active {
		background: rgba(43, 115, 248, 0.06) !important;
		border-color: rgba(43, 115, 248, 0.2) !important;

		background: rgba(43, 115, 248, 0.04);
	}

	.skill-item--active .skill-item__cmd {
		color: #4a6fa5;
	}

	.skill-item__icon {
		flex-shrink: 0;
		margin-right: 16rpx;
		padding: 10rpx;
		font-size: 30rpx;
		background: rgba(43, 115, 248, 0.04);
		border-radius: 14rpx;
	}

	.skill-item__cmd {
		flex-shrink: 0;
		font-size: 26rpx;
		font-weight: 600;
		color: #2b73f8;
		margin-right: 16rpx;
	}

	.skill-item__row {
		display: flex;
		flex-direction: row;
		align-items: center;
	}

	.skill-item__meta {
		flex: 1;
		min-width: 0;
		display: flex;
		flex-direction: column;
	}

	.skill-item__label {
		font-size: 26rpx;
		color: #222222;
	}

	.skill-item__desc {
		margin-top: 4rpx;
		font-size: 22rpx;
		color: #999999;
	}

	.skill-item__usage {
		flex-shrink: 0;
		margin-left: 12rpx;
		font-size: 20rpx;
		color: #9aa3b1;
		white-space: nowrap;
	}

	.composer {
		flex: 0 0 auto;
		padding: 12rpx 20rpx 16rpx;
		background: #ffffff;
		border-top: 1rpx solid #eef1f5;
	}

	.composer__hint {
		display: block;
		margin-bottom: 10rpx;
		font-size: 22rpx;
		color: #64748b;
	}

	.composer__disclosure {
		display: flex;
		flex-direction: row;
		align-items: center;
		justify-content: center;
		margin-top: 10rpx;
	}

	.composer__disclosure-tag {
		flex-shrink: 0;
		padding: 2rpx 10rpx;
		border-radius: 6rpx;
		background: #eaf2ff;
		color: #1d5fe6;
		font-size: 20rpx;
		font-weight: 700;
		line-height: 1.4;
	}

	.composer__disclosure-text {
		margin-left: 8rpx;
		font-size: 22rpx;
		color: #64748b;
		line-height: 1.4;
	}

	.composer__row {
		display: flex;
		align-items: center;
		width: 100%;
		display: flex;
		flex-direction: row;
		align-items: center;
	}

	.composer__input {
		flex: 1;
		height: 72rpx;
		padding: 0 24rpx;
		background: #f5f6f8;
		border-radius: 36rpx;
		font-size: 28rpx;
		color: #333333;
	}

	.composer__btn {
		margin-left: 16rpx;
		margin-right: 0;
		background: #2b73f8 !important;
		color: #ffffff !important;
		border-radius: 12rpx;
	}

	.composer__btn[disabled] {
		opacity: 0.45;
	}
	/* 卡片列表滚动容器：超过3个卡片时限制高度内滚动 */
	.agent-cards-scroll {
		max-height: 60vh;
		overflow-y: auto;
		-webkit-overflow-scrolling: touch;
		scrollbar-width: thin;
		scrollbar-color: #c9d4e6 transparent;
	}

	.agent-cards-scroll::-webkit-scrollbar {
		width: 6rpx;
	}

	.agent-cards-scroll::-webkit-scrollbar-thumb {
		background: #c9d4e6;
		border-radius: 3rpx;
	}

	.agent-cards-scroll::-webkit-scrollbar-track {
		background: transparent;
	}
	/* 输入框高亮覆盖层 */
	/* 输入框包裹层 */
	.composer__input-wrap {
		position: relative;
		flex: 1;
		min-width: 0;
	}

	/* 命令模式：input文字透明（覆盖层显示），光标蓝色 */
	.composer__input--hidden {
		color: transparent !important;
		caret-color: #2b73f8 !important;
	}

	/* 命令高亮覆盖层：与聊天气泡.bubble--command同款蓝色 */
	.composer__overlay {
		position: absolute;
		top: 0;
		left: 24rpx;
		right: 24rpx;
		bottom: 0;
		display: flex;
		align-items: center;
		pointer-events: none;
		overflow: hidden;
	}

	.composer__overlay-text {
		font-size: 28rpx;
		font-weight: 600;
		color: #2b73f8;
		background: rgba(43, 115, 248, 0.08);
		padding: 4rpx 16rpx;
		border-radius: 10rpx;
		white-space: nowrap;
	}

	/* 命令高亮标签 */
	.composer__command-tag {
		display: inline-flex;
		align-items: center;
		background: linear-gradient(135deg, #eaf2ff, #f0f7ff);
		border: 1rpx solid rgba(43, 115, 248, 0.2);
		border-radius: 8rpx;
		padding: 4rpx 16rpx;
		margin-bottom: 12rpx;
		gap: 8rpx;
	}

	.composer__command-icon {
		font-size: 22rpx;
	}

	.composer__command-text {
		font-size: 22rpx;
		color: #2b73f8;
		font-weight: 600;
	}
	/* 帮助命令卡片 */
	.chat-evaluation {
		margin: 16rpx 0;
		padding: 20rpx;
		border: 1rpx solid #dce8ff;
		border-radius: 12rpx;
		background: #fff;
		overflow-wrap: anywhere;
	}
	.chat-evaluation__status, .chat-evaluation__score, .chat-evaluation__heading, .chat-evaluation__text {
		display: block;
		margin-bottom: 12rpx;
		font-size: 24rpx;
		line-height: 1.6;
		white-space: pre-wrap;
	}
	.chat-evaluation__status, .chat-evaluation__score {
		color: #2b73f8;
	}
	.chat-evaluation__heading, .chat-evaluation__score {
		font-weight: 600;
	}
	.help-commands {
		padding: 20rpx;
	}

	.help-commands__title {
		font-size: 32rpx;
		font-weight: 600;
		color: #333;
		margin-bottom: 20rpx;
	}

	.help-cmd-card {
		background: #f8faff;
		border: 1rpx solid #e4edff;
		border-radius: 16rpx;
		padding: 24rpx;
		margin-bottom: 16rpx;
		transition: all 0.2s;
	}

	.help-cmd-card:active {
		background: #e8f0ff;
		transform: scale(0.98);
	}

	.help-cmd-card__row {
		display: flex;
		align-items: center;
		margin-bottom: 8rpx;
	}

	.help-cmd-card__icon {
		font-size: 32rpx;
		margin-right: 12rpx;
	}

	.help-cmd-card__label {
		font-size: 28rpx;
		font-weight: 600;
		color: #2b73f8;
		flex: 1;
	}

	.help-cmd-card__try {
		font-size: 22rpx;
		color: #2b73f8;
		opacity: 0.7;
	}

	.help-cmd-card__desc {
		font-size: 24rpx;
		color: #666;
		margin-bottom: 8rpx;
	}

	.help-cmd-card__sample {
		font-size: 22rpx;
		color: #4a6fa5;
		font-family: monospace;
		background: #eef2ff;
		padding: 6rpx 16rpx;
		border-radius: 8rpx;
		display: inline-block;
	}

	.help-commands__hint {
		font-size: 24rpx;
		color: #999;
		margin-top: 12rpx;
	}
	/* 输入框包裹层 */
	.composer__input-wrap {
		position: relative;
		flex: 1;
		min-width: 0;
	}

	/* 命令模式：input文字透明（覆盖层显示），光标蓝色 */
	.composer__input--hidden {
		color: transparent !important;
		caret-color: #2b73f8 !important;
	}

	/* 命令高亮覆盖层：与聊天气泡.bubble--command同款蓝色 */
	.composer__overlay {
		position: absolute;
		top: 0;
		left: 24rpx;
		right: 24rpx;
		bottom: 0;
		display: flex;
		align-items: center;
		pointer-events: none;
		overflow: hidden;
	}

	.composer__overlay-text {
		font-size: 28rpx;
		font-weight: 600;
		color: #2b73f8;
		background: rgba(43, 115, 248, 0.08);
		padding: 4rpx 16rpx;
		border-radius: 10rpx;
		white-space: nowrap;
	}

	/* 命令高亮标签 */
	.composer__cmd-badge {
		display: inline-flex;
		align-items: center;
		background: linear-gradient(135deg, #2b73f8, #5aa0ff);
		color: #fff;
		border-radius: 20rpx;
		padding: 6rpx 20rpx;
		margin-bottom: 12rpx;
		gap: 8rpx;
	}

	.composer__cmd-badge__icon {
		font-size: 22rpx;
	}

	.composer__cmd-badge__text {
		font-size: 22rpx;
		font-weight: 600;
		color: #fff;
	}
</style>
