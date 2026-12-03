<template>
	<!-- 加载失败：错误态 + 重试按钮，避免根 v-if 失败时整页空白 -->
	<view v-if="loadError && !detail" class="page error-page">
		<view class="error-card">
			<text class="error-title">加载失败</text>
			<text class="error-desc">{{ loadError }}</text>
			<button class="error-retry-btn" @click="onRetryLoad">重新加载</button>
		</view>
	</view>
	<view class="page" v-else-if="detail">
		<!-- 管理员修改：顶部提示条 + 字段级对比卡片 -->
		<view v-if="adminChanges.length" :class="adminUnreadCount > 0 ? 'admin-changes-wrap' : 'admin-changes-wrap read'">
			<view class="admin-change-bar" @click="toggleAdminChanges">
				<view class="admin-change-bar-main">
					<text v-if="adminUnreadCount > 0" class="admin-change-dot"></text>
					<text :class="adminUnreadCount > 0 ? 'admin-change-bar-text' : 'admin-change-bar-text read'">{{ adminBarText }}</text>
				</view>
				<view class="admin-change-bar-btn">
					<text>{{ adminChangesExpanded ? '收起' : '查看修改' }}</text>
					<text class="admin-change-arrow">{{ adminChangesExpanded ? '▲' : '▼' }}</text>
				</view>
			</view>
			<view v-if="adminChangesExpanded" class="admin-change-list">
				<view v-for="(item, index) in adminChanges" :key="item.id || index" class="admin-change-card">
					<view class="admin-change-card-head">
						<text class="admin-change-field">{{ item.fieldLabel }}</text>
						<text :class="'admin-change-tag ' + (item.changeKind === 'created' ? 'tag-created' : 'tag-updated')">{{ item.changeKind === 'created' ? '新增' : '修改' }}</text>
					</view>
					<view class="admin-change-values">
						<view class="admin-change-value-row row-old">
							<text class="admin-change-value-label">修改前</text>
							<text class="admin-change-value-text">{{ item.changeKind === 'created' ? '未填写' : (item.oldValue || '未填写') }}</text>
						</view>
						<view class="admin-change-value-row row-new">
							<text class="admin-change-value-label">修改后</text>
							<text class="admin-change-value-text">{{ item.newValue || '未填写' }}</text>
						</view>
					</view>
					<text class="admin-change-meta">{{ item.operatorName || '管理员' }}修改 · {{ formatChangeTime(item.createdAt) }}</text>
				</view>
			</view>
		</view>
		<!-- 上方：业务信息 -->
		<view class="section">
			<view class="section-head">
				<text class="section-title">{{ type === 'demand' ? '需求信息' : '成果信息' }}</text>
			</view>

			<!-- 需求详情 -->
			<block v-if="type === 'demand'">
				<text class="main-title">{{ detail.title }}</text>
				<view v-if="detail.isMine && detail.statusLabel" class="mine-status-row">
					<text class="mine-status-text">状态：{{ detail.statusLabel }}</text>
				</view>
				<view v-if="detail.company || detail.location" class="meta-row">
					<view v-if="detail.company" :class="['meta-item', { 'meta-full': !detail.location }]">
						<text class="meta-label">公司名称</text>
						<view class="meta-value-row">
							<text class="meta-value">{{ detail.company }}</text>
							<view v-if="detail.orgCertified" class="cert-badge cert-badge-with-icon">
								<image class="cert-badge-icon-inline" src="/static/icons/mine/certification-badge.png" mode="aspectFit"></image>
								<text>认证</text>
							</view>
						</view>
					</view>
					<view v-if="detail.location" :class="['meta-item', { 'meta-full': !detail.company }]">
						<text class="meta-label">地点</text>
						<text class="meta-value">{{ detail.location }}</text>
					</view>
				</view>
				<view v-if="detail.budget || detail.deadline" class="meta-row">
					<view v-if="detail.budget" :class="['meta-item', { 'meta-full': !detail.deadline }]">
						<text class="meta-label">预算</text>
						<text class="meta-value meta-em">{{ detail.budget }}</text>
					</view>
					<view v-if="detail.deadline" :class="['meta-item', { 'meta-full': !detail.budget }]">
						<text class="meta-label">期望周期</text>
						<text class="meta-value">{{ detail.deadline }}</text>
					</view>
				</view>
				<view v-if="detail.industry" class="field">
					<text class="field-label">所属行业</text>
					<text class="field-value">{{ detail.industry }}</text>
				</view>
				<view v-if="detail.cooperationType" class="field">
					<text class="field-label">合作方式</text>
					<text class="field-value">{{ detail.cooperationType }}</text>
				</view>
				<view v-if="detail.demandDesc" class="field">
					<text class="field-label">需求说明</text>
					<formatted-text :text="detail.demandDesc" text-class="field-value field-value-user-text" />
				</view>
                                <view v-if="detail.companyIntro" class="field">
                                        <text class="field-label">公司简介</text>
                                        <formatted-text :text="detail.companyIntro" :muted="true" text-class="field-value field-value-user-text" />
                                </view>
                                <view v-if="demandImages.length" class="field">
                                        <text class="field-label">需求图片</text>
                                        <view :class="['media-grid', demandImages.length === 1 ? 'single' : '']">
                                                <image v-for="media in demandImages" :key="media.fileId" class="media-thumb" :src="media.displayUrl" mode="aspectFill" @click="previewDemandImage(media)" />
                                        </view>
                                </view>
                                <view v-if="demandFiles.length" class="field">
                                        <text class="field-label">需求附件</text>
                                        <view v-for="attachment in demandFiles" :key="attachment.fileId" class="attachment-row" @click="openAttachment(attachment)">
                                                <text class="attachment-name">{{ attachment.name }}</text><text class="attachment-arrow">›</text>
                                        </view>
                                </view>
			</block>

			<!-- 成果详情 -->
			<block v-else>
				<text class="main-title">{{ detail.title }}</text>
				<text v-if="detail.titleEn" class="title-en">{{ detail.titleEn }}</text>
				<view v-if="detail.isMine && detail.statusLabel" class="mine-status-row">
					<text class="mine-status-text">状态：{{ detail.statusLabel }}</text>
				</view>
				<view v-if="detail.source" class="meta-row">
					<view class="meta-item meta-full">
						<text class="meta-label">来源</text>
						<view class="meta-value-row">
							<text class="meta-value">{{ detail.source }}</text>
							<view v-if="detail.orgCertified" class="cert-badge cert-badge-with-icon">
								<image class="cert-badge-icon-inline" src="/static/icons/mine/certification-badge.png" mode="aspectFit"></image>
								<text>认证</text>
							</view>
						</view>
					</view>
				</view>
				<view v-if="detail.price" class="price-box">
					<text class="price-label">期望报价</text>
					<text class="price-value">{{ detail.price }}</text>
				</view>
				<view v-if="detail.techIntro" class="field">
					<text class="field-label">技术简介</text>
					<formatted-text :text="detail.techIntro" linkify text-class="field-value field-value-user-text" @open-link="openLink" />
				</view>
				<view v-if="detail.purpose" class="field">
					<text class="field-label">成果用途</text>
					<formatted-text :text="detail.purpose" linkify text-class="field-value field-value-user-text" @open-link="openLink" />
				</view>
				<view v-if="detail.techPath" class="field">
					<text class="field-label">技术路径</text>
					<formatted-text :text="detail.techPath" linkify text-class="field-value field-value-user-text" @open-link="openLink" />
				</view>
				<view v-if="detail.patentHolder" class="field">
					<text class="field-label">专利持有人</text>
					<text class="field-value">{{ detail.patentHolder }}</text>
				</view>
				<view v-if="detail.patentNo" class="field">
					<text class="field-label">专利号</text>
					<text class="field-value">{{ detail.patentNo }}</text>
				</view>
				<view v-if="detail.maturity" class="field">
					<text class="field-label">成熟度</text>
					<text class="field-value">{{ detail.maturity }}</text>
				</view>
				<view v-if="resultMedia.length" class="field">
					<text class="field-label">成果图片</text>
					<view :class="['media-grid', resultMedia.length === 1 ? 'single' : '']"><image v-for="media in resultMedia" :key="media.fileId" class="media-thumb" :src="media.displayUrl" mode="aspectFill" @click="previewMedia(media)" /></view>
				</view>
				<view v-for="section in detail.sections" :key="section.code + section.sortOrder" class="field">
					<text class="field-label">{{ section.title }}</text>
					<formatted-text
						:text="section.content"
						:mode="section.title === '补充说明' ? 'list' : 'paragraphs'"
						:text-class="section.title === '补充说明' ? '' : 'field-value field-value-user-text'"
						linkify
						@open-link="openLink"
					/>
				</view>
				<view v-if="detail.patents && detail.patents.length" class="field">
					<text class="field-label">关联专利</text>
					<text v-for="patent in detail.patents" :key="patent.patentNo" class="field-value link-value" @click="openPatent(patent)">{{ patent.patentNo }}{{ patent.patentTitle ? ' · ' + patent.patentTitle : '' }}</text>
				</view>
				<view v-if="detail.links && detail.links.length" class="field">
					<text class="field-label">相关链接</text>
					<text v-for="link in detail.links" :key="link.url" class="field-value link-value" @click="openLink(link)">{{ link.label }}</text>
				</view>
				<view v-if="detail.inventors && detail.inventors.length" class="field">
					<text class="field-label">成果完成人</text>
					<view v-for="inventor in detail.inventors" :key="inventor.id" class="inventor-row"><image v-if="inventor.avatarUrl" class="inventor-avatar" :src="mediaSrc({ url: inventor.avatarUrl })" mode="aspectFill" @click="previewInventorAvatar(inventor.avatarUrl)" /><text class="field-value">{{ inventor.name }}{{ inventor.title ? ' · ' + inventor.title : '' }}{{ inventor.orgName ? ' · ' + inventor.orgName : '' }}</text></view>
				</view>
			</block>
		</view>

		<!-- 下方：联系方式 -->
		<contact-card
			:title="contactSectionTitle"
			:counterpart-name="(intention && intention.counterpartDisplayName) || ''"
			:contact="displayContact"
			:tip="contactTip"
			interactive
			@call="onCall"
			@copy="onCopy($event.value, $event.label)"
		/>

		<!-- 底部操作区 -->
			<view class="confirm-wrap">
				<view v-if="intention && intentionIntentLabel" class="intent-type-bar">
					<text class="intent-type-label">合作意向</text>
					<text class="intent-type-value">{{ intentionIntentLabel }}</text>
				</view>
				<!-- 本人发布内容：下架 -->
				<button
					v-if="actionMode === 'offline'"
					class="confirm-btn confirm-btn-green"
					@click="openConfirm('offline')"
				>下架</button>

				<!-- 发起对接 / 取消待定 -->
				<button
					v-else-if="actionMode === 'propose'"
					class="confirm-btn"
					@click="onProposeDock"
				>申请对接</button>
				<button
					v-else-if="actionMode === 'cancel_pending'"
					class="confirm-btn confirm-btn-cancel"
					@click="onCancelPending"
				>取消对接</button>

				<!-- 接收方：同意 / 拒绝 -->
				<view v-else-if="actionMode === 'receiver_decide'" class="btn-row">
					<button class="confirm-btn half accept" @click="openConfirm('accept')">同意</button>
					<button class="confirm-btn half reject" @click="openConfirm('reject')">拒绝</button>
				</view>

				<!-- 已同意：双方均可确认 / 取消 -->
				<view v-else-if="actionMode === 'confirm_or_cancel'" class="btn-row">
					<button class="confirm-btn half accept" @click="openConfirm('confirm')">确认对接</button>
					<button class="confirm-btn half reject" @click="openConfirm('cancel')">取消对接</button>
				</view>

				<!-- 已确认：标记完成 -->
				<button
					v-else-if="actionMode === 'complete'"
					class="confirm-btn"
					@click="openConfirm('complete')"
				>完成对接</button>

				<!-- 终态展示 / 不可对接提示 -->
				<view v-else-if="actionMode === 'status' || actionMode === 'blocked'" class="status-bar">
					<text
						v-if="actionMode === 'status'"
						:class="'status-text status-' + statusCls"
					>{{ statusLabel }}</text>
					<text v-else class="status-text status-rejected">不可对接</text>
					<text class="status-hint">{{ actionMode === 'blocked' ? blockHint : statusHint }}</text>
				</view>

				<!-- 举报入口：置于页面流内，H5/小程序均可见（固定浮动按钮在 H5 会被裁切） -->
				<view v-if="detail" class="report-inline" @click="reportVisible = true">
					<text>举报该内容</text>
				</view>
			</view>

		<!-- 5 秒不可撤销确认弹层 -->
		<view v-if="confirmVisible" class="mask" @click.stop="closeConfirm">
			<view class="dialog" @click.stop="stopBubble">
				<text class="dialog-title">{{ confirmTitle }}</text>
				<text class="dialog-desc">确认后不可撤销，请慎重选择</text>
				<button
					:class="confirmReady ? 'dialog-btn ready' : 'dialog-btn'"
					:disabled="!confirmReady"
					@click="onConfirmAction"
				>{{ confirmReady ? '确认' : ('请等待 ' + confirmLeft + ' 秒') }}</button>
				<button class="dialog-cancel" @click="closeConfirm">取消</button>
			</view>
		</view>

		<!-- 合作意向选择弹层：每次对接的角色由当次选择决定 -->
		<view v-if="intentDialogVisible" class="mask" @click.stop="closeIntentDialog">
			<view class="sheet" @click.stop="stopBubble">
				<text class="sheet-title">{{ type === 'demand' ? '您希望以什么方式参与？' : '您的合作意向' }}</text>
				<text class="sheet-sub">针对「{{ detail ? detail.title : '' }}」</text>
				<scroll-view scroll-y class="sheet-scroll">
					<view
						v-for="opt in intentOptions"
						:key="opt.value"
						:class="selectedIntentType === opt.value ? 'sheet-option active' : 'sheet-option'"
						@click="selectedIntentType = opt.value"
					>
						<text class="sheet-option-text">{{ opt.label }}</text>
						<text class="sheet-option-check">{{ selectedIntentType === opt.value ? '✓' : '' }}</text>
					</view>
				</scroll-view>
				<view class="sheet-msg">
					<text class="sheet-msg-label">留言（选填）</text>
					<textarea
						class="sheet-textarea"
						:value="intentMessage"
						maxlength="200"
						placeholder="补充说明您的合作诉求…"
						@input="onIntentMsgInput"
					></textarea>
				</view>
				<text class="sheet-consent">提交即同意将您的联系方式提供给接收方，用于本次对接。</text>
				<button
					:class="selectedIntentType ? 'sheet-btn ready' : 'sheet-btn'"
					:disabled="!selectedIntentType"
					@click="onSubmitIntent"
				>提交对接意向</button>
				<button class="sheet-cancel" @click="closeIntentDialog">取消</button>
			</view>
		</view>
	</view>
	<!-- 浮动收藏按钮 - 右下角 -->
	<view
		v-if="detail"
		class="floating-star-btn"
		@click="onToggleFavorite"
	>
		<text :class="favorited ? 'star-on' : ''">{{ favorited ? '★' : '☆' }}</text>
	</view>

	<!-- 举报弹窗：入口在底部操作区 -->
	<report-dialog
		:visible="reportVisible"
		:target-type="reportTargetType"
		:target-id="detail ? detail.id : ''"
		@close="reportVisible = false"
		@submitted="onReportSubmitted"
	/>
</template>

<script>
	import { getDemandDetail, toDemandCard, closeDemand } from '../../api/demand.js'
        import { getAchievementDetail, offlineAchievement } from '../../api/achievement.js'
        import HostBridge from '../../../../host/host-bridge.js'
        import { apiRequest } from '../../api/client.js'
        import { toAchievementDockCard } from '../../api/achievement-dock-card.mjs'
	import { isImageMedia, mediaDisplayUrl, splitDemandAttachments } from '../../api/media-url.mjs'
	import { safeBackWithToast } from '../../utils/nav.mjs'
	import FormattedText from '../../components/formatted-text.vue'
	import ContactCard from '../../components/contact-card.vue'
	import ReportDialog from '../../components/report-dialog.vue'
	import { previewImageUrls, previewSingleImage } from '../../utils/image-preview.mjs'
	import { ensureLoginForDock, canProposeDock, getDockBlockMessage } from '../../api/user.js'
	import { createPageStateMixin, invalidatePageStateKeys } from '../../api/page-state-cache.mjs'
	import {
		addFavorite,
		removeFavorite,
		getFavoriteIdSet,
		createCooperation,
		getCooperationDetail,
		getMyActiveIntentForTarget,
		getIntentTypeOptions,
		getIntentTypeLabel,
		acceptCooperation,
		rejectCooperation,
		confirmCooperation,
		cancelCooperation,
		completeCooperation,
		getCooperationDisplayLabel,
		getCooperationDisplayCls,
		getAssistedHint
	} from '../../api/interaction.js'

	const ACTION_TIPS = {
		accepted: '已同意，等待双方确认对接',
		rejected: '已拒绝',
		confirmed: '对接已确认',
		cancelled: '已取消',
		completed: '对接已完成'
	}

	export default {
		components: { FormattedText, ContactCard, ReportDialog },
		mixins: [createPageStateMixin({
			route: 'pages/dock-detail/dock-detail',
			groups: [{ name: 'detail', dataClass: 'detail', fields: ['detail'] }],
		})],
	data() {
		return {
			type: 'demand',
			detail: null,
			loadError: '',
			favorited: false,
			intentId: '',
			intention: null,
			confirmVisible: false,
			confirmOp: '',
			confirmLeft: 5,
			confirmReady: false,
			confirmTimer: null,
			intentDialogVisible: false,
			selectedIntentType: '',
			intentMessage: '',
			submitting: false,
			intentRefreshTimer: null,
			intentRefreshing: false,
			loadedId: '',
			adminChanges: [],
			adminUnreadCount: 0,
			adminChangesExpanded: false,
			adminReadSubmitting: false,
			reportVisible: false
		}
	},
		computed: {
			reportTargetType() {
				return this.type === 'result' ? 'achievement' : 'demand'
			},
			statusLabel() {
				if (!this.intention) return ''
				return getCooperationDisplayLabel(
					this.intention.status,
					this.intention.handlingMode,
					this.intention.assistStatus
				)
			},
			statusCls() {
				if (!this.intention) return 'pending'
				return getCooperationDisplayCls(
					this.intention.status,
					this.intention.handlingMode,
					this.intention.assistStatus
				)
			},
			intentionIntentLabel() {
				return this.intention
					? getIntentTypeLabel(this.type, this.intention.intentType)
					: ''
			},
			intentOptions() {
				return getIntentTypeOptions(this.type)
			},
			isAssisted() {
				return this.intention && this.intention.handlingMode === 'assisted'
			},
			displayContact() {
				if (this.intention && this.intention.counterpartContact) {
					return this.intention.counterpartContact
				}
				return {
					displayName: this.detail && this.detail.contactName,
					orgTitle: this.detail && this.detail.contactTitle,
					phone: this.detail && this.detail.phone,
					email: this.detail && this.detail.email,
					wechat: this.detail && this.detail.wechat,
					masked: this.detail && this.detail.contactMasked
				}
			},
			contactSectionTitle() {
				return this.intention ? '对方联系方式' : '联系方式'
			},
			demandImages() {
				return splitDemandAttachments((this.detail && this.detail.attachments) || []).images.map((item) => ({
					...item,
					displayUrl: this.mediaSrc(item),
				}))
			},
			demandFiles() {
				return splitDemandAttachments((this.detail && this.detail.attachments) || []).files
			},
			resultMedia() {
				return ((this.detail && this.detail.media) || []).map((item) => ({
					...item,
					displayUrl: this.mediaSrc(item),
				}))
			},
			contactTip() {
				if (this.intention && this.displayContact.masked) {
					return this.displayContact.reason || '联系方式已脱敏，正式对接后可见'
				}
				if (!this.intention && this.type === 'result' && this.detail &&
					(this.detail.contactMasked === false || this.detail.isMine)) return ''
				return this.intention
					? '对方联系方式已按当前对接状态更新'
					: '为保护发布方隐私，对接被接受前联系方式已脱敏'
			},
			statusHint() {
				const row = this.intention
				if (!row) return ''
				// assisted 模式：使用平台协助状态提示
				if (row.handlingMode === 'assisted') {
					const hint = getAssistedHint(row.status, row.assistStatus)
					if (hint) return hint
				}
				const isInitiator = row.myRole === 'initiator'
				if (row.status === 'pending') {
					return isInitiator ? '等待对方处理' : '请选择同意或拒绝'
				}
				if (row.status === 'accepted') return '对方已同意，双方均可确认或取消对接'
				if (row.status === 'confirmed') return '双方已确认对接，可标记完成'
				if (row.status === 'completed') return '本次对接已完成'
				if (row.status === 'rejected') return '该对接已被拒绝'
				if (row.status === 'cancelled') return '该对接已取消'
				return ''
			},
			actionMode() {
				const row = this.intention
				if (row) {
					if (row.handlingMode === 'assisted') {
						if (row.status === 'pending' && row.myRole === 'initiator') {
							return 'cancel_pending'
						}
						return 'status'
					}
					if (row.status === 'pending') {
						return row.myRole === 'target_owner' ? 'receiver_decide' : 'cancel_pending'
					}
					if (row.status === 'accepted') return 'confirm_or_cancel'
					if (row.status === 'confirmed') return 'complete'
					return 'status'
				}
				if (this.detail && this.detail.isMine) {
					const canOffline = this.detail.status === 'published'
						|| (this.type === 'demand' && this.detail.status === 'matched')
					return canOffline ? 'offline' : 'blocked'
				}
				if (this.detail && !canProposeDock(this.type, this.detail)) return 'blocked'
				return 'propose'
			},
			blockHint() {
				return getDockBlockMessage(this.type, this.detail)
			},
			confirmTitle() {
				const titles = {
					accept: '确认同意该对接意向？',
					reject: '确认拒绝该对接意向？',
					confirm: '确认与对方建立对接？',
					cancel: '确认取消该对接？',
					complete: '确认本次对接已完成？',
					offline: '确认下架这条内容？'
				}
				return titles[this.confirmOp] || '确认操作？'
			},
			adminBarText() {
				if (this.adminUnreadCount > 0) return '管理员修改了' + this.adminUnreadCount + '处内容'
				return '管理员修改记录（共' + this.adminChanges.length + '条）'
			}
		},
	onLoad(options) {
		const type = options.type || 'demand'
		const id = options.id || ''
		this.type = type
		this.loadedId = id
		this.recommendationId = options.recommendationId || ''
		this.intentId = options.intentId || ''

		uni.setNavigationBarTitle({
			title: type === 'result' ? '成果对接' : '需求对接'
		})

		this.loadFavoriteState(id)
		this.refreshDockState(id)
		this.loadAdminChanges(id)
	},
		onUnload() {
			this.clearConfirmTimer()
			this.stopIntentRefresh()
		},
		onShow() {
			if (this.detail) this.refreshDockState(this.detail.id)
		},
		async onPullDownRefresh() {
			try {
				await this.refreshDockState(this.loadedId)
				await this.loadAdminChanges(this.loadedId)
			} finally {
				uni.stopPullDownRefresh()
			}
		},
		onHide() {
			this.stopIntentRefresh()
		},
		methods: {
			onReportSubmitted() {
				uni.showToast({ title: '举报已提交，平台将尽快复核', icon: 'none' })
			},
		async loadDemandDetail(id) {
			if (!id) {
				this.loadError = '未找到对应信息'
				safeBackWithToast('未找到对应信息', 1200)
				return
			}
			try {
				const data = await getDemandDetail(id)
				this.detail = toDemandCard(data)
				this.loadError = ''
				this.markPageStateFresh('detail')
			} catch (e) {
				console.error('[dock-detail] loadDemand failed:', e)
				this.loadError = (e && e.message) || '加载失败，请稍后重试'
				if (!this.detail) safeBackWithToast(this.loadError, 1200)
			}
		},
		async loadResultDetail(id) {
			if (!id) {
				this.loadError = '未找到对应信息'
				safeBackWithToast('未找到对应信息', 1200)
				return
			}
			try {
				const data = await getAchievementDetail(id)
				if (!data) throw new Error('未找到对应信息')
				this.detail = { ...toAchievementDockCard(data), titleEn: data.titleEn, sections: data.sections || [], patents: data.patents || [], links: data.links || [], media: data.media || [], inventors: data.inventors || [] }
				this.loadError = ''
				this.markPageStateFresh('detail')
			} catch (e) {
				console.error('[dock-detail] loadResult failed:', e)
				this.loadError = (e && e.message) || '加载失败，请稍后重试'
				if (!this.detail) safeBackWithToast(this.loadError, 1200)
			}
		},
		onRetryLoad() {
			const id = this.loadedId || (this.detail && this.detail.id)
			if (!id) return
			this.loadError = ''
			this.refreshDockState(id)
		},
			async loadFavoriteState(id) {
				if (!id) return
				try {
					const set = await getFavoriteIdSet(this.type)
					this.favorited = set.has(String(parseInt(id, 10)))
				} catch (e) {
					this.favorited = false
				}
			},
			async loadIntent(id) {
				try {
					if (this.intentId) {
						this.intention = await getCooperationDetail(this.intentId)
						this.intentId = String(this.intention.id)
						return
					}
					if (!id) return
					this.intention = await getMyActiveIntentForTarget(this.type, id)
					this.intentId = this.intention ? String(this.intention.id) : ''
				} catch (e) {
					// 网络失败不能把已展示的意向清空，否则会错误露出“申请对接”。
					console.error('[dock-detail] loadIntent failed:', e)
					if (!this.intention) this.intentId = ''
				}
			},
			async refreshDockState(id, { force = true } = {}) {
				const targetId = id || (this.detail && this.detail.id)
				if (!targetId || this.intentRefreshing) return
				this.intentRefreshing = true
				try {
					if (!this.detail || this.shouldRevalidatePageState('detail', force)) {
						if (this.type === 'demand') {
							await this.loadDemandDetail(targetId)
						} else {
							await this.loadResultDetail(targetId)
						}
					}
					await this.loadIntent(targetId)
				} finally {
					this.intentRefreshing = false
					this.startIntentRefresh()
				}
			},
			startIntentRefresh() {
				const status = this.intention && this.intention.status
				const active = ['pending', 'accepted', 'confirmed'].indexOf(status) >= 0
				if (!active) {
					this.stopIntentRefresh()
					return
				}
				if (this.intentRefreshTimer) return
				this.intentRefreshTimer = setInterval(() => {
					this.refreshDockState(undefined, { force: false })
				}, 10000)
			},
			stopIntentRefresh() {
				if (this.intentRefreshTimer) {
					clearInterval(this.intentRefreshTimer)
					this.intentRefreshTimer = null
				}
			},
			clearConfirmTimer() {
				if (this.confirmTimer) {
					clearInterval(this.confirmTimer)
					this.confirmTimer = null
				}
			},
			openConfirm(op) {
				if (!ensureLoginForDock()) return
				if (!this.intention && op !== 'offline') return
				this.clearConfirmTimer()
				this.confirmOp = op
				this.confirmLeft = 5
				this.confirmReady = false
				this.confirmVisible = true
				this.confirmTimer = setInterval(() => {
					if (this.confirmLeft <= 1) {
						this.confirmLeft = 0
						this.confirmReady = true
						this.clearConfirmTimer()
						return
					}
					this.confirmLeft -= 1
				}, 1000)
			},
			closeConfirm() {
				this.clearConfirmTimer()
				this.confirmVisible = false
				this.confirmReady = false
				this.confirmLeft = 5
			},
			stopBubble() {},
			async onConfirmAction() {
				if (!this.confirmReady || (!this.intention && this.confirmOp !== 'offline')) return
				const intentId = this.intention && this.intention.id
				const version = this.intention && this.intention.version
				const op = this.confirmOp
				this.closeConfirm()
				try {
					let next = null
					if (op === 'offline') {
						if (this.type === 'demand') {
							await closeDemand(this.detail.id, this.detail.version)
							invalidatePageStateKeys(['pages/home/home:list', 'pages/my-list/my-list:list', 'pages/search/search:demands'])
							await this.loadDemandDetail(this.detail.id)
						} else {
							await offlineAchievement(this.detail.id, this.detail.version)
							invalidatePageStateKeys([
								'pages/home/home:list', 'pages/achievement-list/achievement-list:list',
								'pages/my-list/my-list:list', 'pages/search/search:results',
								'pages/achievement-detail/achievement-detail:detail*',
							])
							await this.loadResultDetail(this.detail.id)
						}
						uni.showToast({ title: '已下架', icon: 'success' })
					} else if (op === 'accept') {
						next = await acceptCooperation(intentId, version)
					} else if (op === 'reject') {
						next = await rejectCooperation(intentId, version, '对方拒绝了该对接意向')
					} else if (op === 'confirm') {
						next = await confirmCooperation(intentId, version)
					} else if (op === 'cancel') {
						next = await cancelCooperation(intentId, version, '取消对接')
					} else if (op === 'complete') {
						next = await completeCooperation(intentId, version)
					}
					if (next) {
						invalidatePageStateKeys(['pages/mine/mine:dashboard', 'pages/my-list/my-list:list'])
						this.intention = next
						this.intentId = String(next.id)
						await this.refreshDockState(this.detail.id)
						uni.showToast({ title: ACTION_TIPS[next.status] || '操作成功', icon: 'none' })
					}
				} catch (e) {
					console.error('[dock-detail] onConfirmAction failed:', e)
					uni.showToast({ title: (e && e.message) || '操作失败', icon: 'none' })
					this.loadIntent(this.detail.id)
				}
			},
			onCall() {
				if (!ensureLoginForDock()) return
				const phone = this.displayContact.phone
				if (!phone) return
				if (this.displayContact.masked || phone.indexOf('*') >= 0) {
					uni.showToast({ title: '联系方式已脱敏，正式对接后可见', icon: 'none' })
					return
				}
				uni.makePhoneCall({
					phoneNumber: phone
				})
			},
                        onCopy(text, label) {
				if (!ensureLoginForDock()) return
				if (!text) {
					uni.showToast({ title: '暂无' + label, icon: 'none' })
					return
				}
				if (this.displayContact.masked || text.indexOf('*') >= 0) {
					uni.showToast({ title: '联系方式已脱敏，正式对接后可见', icon: 'none' })
					return
				}
				uni.setClipboardData({
					data: text,
					success() {
						uni.showToast({
							title: label + '已复制',
							icon: 'none'
						})
					}
                                })
                        },
			splitParagraphs(text) {
				return String(text || '')
					.replace(/\r\n?/g, '\n')
					.split(/\n+/)
					.map((s) => s.trim())
					.filter(Boolean)
			},
			mediaSrc(item) {
				return mediaDisplayUrl(
					item,
					HostBridge.getEnvironment() || {},
					HostBridge.getStorage('tt_access_token') || '',
				)
			},
			previewImageList(items, current) {
				const urls = (items || []).map((item) => this.mediaSrc(item)).filter(Boolean)
				const active = this.mediaSrc(current) || urls[0]
				previewImageUrls(urls, active)
			},
			previewInventorAvatar(avatarUrl) {
				if (!avatarUrl) return
				previewSingleImage(this.mediaSrc({ url: avatarUrl }))
			},
			previewDemandImage(media) {
				this.previewImageList(this.demandImages, media)
			},
			openAttachment(attachment) {
				if (!attachment) return
				if (isImageMedia(attachment)) {
					this.previewDemandImage(attachment)
					return
				}
				const url = this.mediaSrc(attachment)
				if (!url) return
				HostBridge.navigate('pages/web-view/web-view', { url })
			},
			previewMedia(media) {
				this.previewImageList(this.resultMedia, media)
			},
			openPatent(patent) {
				if (!patent) return
				if (patent.patentNo) HostBridge.navigate('pages/patent-detail/patent-detail', { publicationNo: patent.patentNo })
				else if (patent.externalUrl) HostBridge.navigate('pages/web-view/web-view', { url: patent.externalUrl })
			},
			openLink(link) {
				if (link && link.url) HostBridge.navigate('pages/web-view/web-view', { url: link.url })
			},
			async onToggleFavorite() {
				if (!ensureLoginForDock()) return
				if (!this.detail) return
				const next = !this.favorited
				this.favorited = next
				try {
					if (next) {
						await addFavorite(this.type, this.detail.id)
					} else {
						await removeFavorite(this.type, this.detail.id)
					}
					invalidatePageStateKeys(['pages/mine/mine:dashboard', 'pages/my-list/my-list:list'])
					uni.showToast({ title: next ? '已收藏' : '已取消收藏', icon: 'none' })
				} catch (e) {
					this.favorited = !next
					uni.showToast({ title: (e && e.message) || '操作失败', icon: 'none' })
				}
			},
			async onCancelPending() {
				if (!ensureLoginForDock()) return
				if (!this.intention) return
				try {
					const next = await cancelCooperation(this.intention.id, this.intention.version, '发起方取消对接')
					invalidatePageStateKeys(['pages/mine/mine:dashboard', 'pages/my-list/my-list:list'])
					this.intention = next
					this.intentId = String(next.id)
					await this.refreshDockState(this.detail.id)
					uni.showToast({ title: '已取消对接', icon: 'none' })
				} catch (e) {
					console.error('[dock-detail] onCancelPending failed:', e)
					uni.showToast({ title: (e && e.message) || '取消失败', icon: 'none' })
					this.loadIntent(this.detail.id)
				}
			},
			/** 发起对接：先选合作意向（每次对接的角色由当次选择决定，与账号画像无关） */
			onProposeDock() {
				if (!ensureLoginForDock()) return
				if (!this.detail) return
				if (!canProposeDock(this.type, this.detail)) {
					uni.showToast({
						title: getDockBlockMessage(this.type, this.detail) || '无法对接',
						icon: 'none'
					})
					return
				}
				this.selectedIntentType = ''
				this.intentMessage = ''
				this.intentDialogVisible = true
			},
			closeIntentDialog() {
				this.intentDialogVisible = false
			},
			onIntentMsgInput(e) {
				this.intentMessage = (e.detail.value || '').slice(0, 200)
			},
			async onSubmitIntent() {
				if (!this.selectedIntentType || !this.detail || this.submitting) return
				this.submitting = true
				const message = (this.intentMessage || '').trim()
				try {
					const intention = await createCooperation({
						type: this.type,
						id: this.detail.id,
						intentType: this.selectedIntentType,
						recommendationId: this.recommendationId || undefined,
						message: message || '希望就「' + this.detail.title + '」与您对接，盼回复。'
					})
					invalidatePageStateKeys(['pages/mine/mine:dashboard', 'pages/my-list/my-list:list'])
					this.intention = intention
					this.intentId = String(intention.id)
					this.intentDialogVisible = false
					await this.refreshDockState(this.detail.id)
					uni.showToast({ title: '对接意向已提交', icon: 'success' })
				} catch (e) {
					console.error('[dock-detail] onSubmitIntent failed:', e)
					uni.showToast({ title: (e && e.message) || '提交失败，请稍后重试', icon: 'none' })
					this.intentDialogVisible = false
					// 已有进行中意向等场景：刷新为意向态展示
					this.loadIntent(this.detail.id)
				} finally {
					this.submitting = false
				}
			},
			/** 管理员修改记录：需求/成果共用同一组接口，按 type 区分路径 */
			adminChangesPath(id) {
				return this.type === 'demand'
					? '/demands/' + id + '/admin-changes'
					: '/achievements/' + id + '/admin-changes'
			},
			async loadAdminChanges(id) {
				if (!id) return
				try {
					const data = await apiRequest('GET', this.adminChangesPath(id))
					const changes = (data && data.changes) || []
					this.adminChanges = changes.map((item) => ({
						id: item.id,
						fieldLabel: item.fieldLabel || '字段',
						oldValue: item.oldValue == null ? '' : String(item.oldValue),
						newValue: item.newValue == null ? '' : String(item.newValue),
						changeKind: item.changeKind === 'created' ? 'created' : 'updated',
						operatorName: item.operatorName || '',
						createdAt: item.createdAt || ''
					}))
					this.adminUnreadCount = Number(data && data.unreadCount) || 0
				} catch (e) {
					// 未登录/网络失败不阻断详情页展示
					console.error('[dock-detail] loadAdminChanges failed:', e)
				}
			},
			/** 展开/折叠对比区域；展开即视为已查看，自动标记已读 */
			toggleAdminChanges() {
				this.adminChangesExpanded = !this.adminChangesExpanded
				if (this.adminChangesExpanded) this.markAdminChangesRead()
			},
			async markAdminChangesRead() {
				if (this.adminUnreadCount <= 0 || this.adminReadSubmitting) return
				const id = this.loadedId || (this.detail && this.detail.id)
				if (!id) return
				this.adminReadSubmitting = true
				// 先本地清零，避免重复点击重复上报
				this.adminUnreadCount = 0
				try {
					await apiRequest('POST', this.adminChangesPath(id) + '/read')
				} catch (e) {
					console.error('[dock-detail] markAdminChangesRead failed:', e)
				} finally {
					this.adminReadSubmitting = false
				}
			},
			formatChangeTime(value) {
				if (!value) return ''
				const d = new Date(value)
				if (isNaN(d.getTime())) return String(value)
				const pad = (n) => (n < 10 ? '0' + n : '' + n)
				return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes())
			}
		}
	}
</script>

<style>
	@import '../../../../styles/common.css';

	.page {
		min-height: 100vh;
		background-color: #f5f6f8;
		padding: 24rpx;
		padding-bottom: 60rpx;
	}

	.section-head {
		display: flex;
		flex-direction: row;
		align-items: center;
		justify-content: space-between;
		margin-bottom: 20rpx;
	}

	.star-btn {
		font-size: 52rpx;
		color: #cccccc;
		line-height: 1;
		padding: 4rpx 8rpx;
		flex-shrink: 0;
	}

	.star-on {
		color: #f5a623;
	}

	.section-title {
		font-size: 36rpx;
		color: #1a1a1a;
		font-weight: 600;
	}

	.main-title {
		display: block;
		font-size: 32rpx;
		color: #1a1a1a;
		font-weight: 600;
		line-height: 1.4;
		margin-bottom: 20rpx;
	}

	.mine-status-row {
		display: inline-flex;
		background: rgba(43, 115, 248, 0.1);
		border-radius: 8rpx;
		padding: 6rpx 16rpx;
		margin-bottom: 20rpx;
	}

	.mine-status-text {
		font-size: 24rpx;
		color: #2b73f8;
	}

	.meta-row {
		display: flex;
		flex-direction: row;
		background-color: #f7f9fc;
		border-radius: 12rpx;
		padding: 18rpx 20rpx;
		margin-bottom: 20rpx;
	}

	.meta-item {
		flex: 1;
		min-width: 0;
		display: flex;
		flex-direction: column;
	}

	.meta-full {
		flex: 1;
		min-width: 0;
		flex-direction: row;
		align-items: center;
		justify-content: space-between;
		gap: 16rpx;
	}

	.meta-label {
		font-size: 30rpx;
		color: #333333;
		font-weight: 600;
		margin-bottom: 8rpx;
	}

	.meta-full .meta-label {
		margin-bottom: 0;
		flex-shrink: 0;
		white-space: nowrap;
		font-size: 28rpx;
		color: #333333;
		font-weight: 600;
	}

	.meta-value {
		min-width: 0;
		font-size: 26rpx;
		color: #555555;
		font-weight: 400;
		word-break: break-word;
		overflow-wrap: anywhere;
	}

	.meta-value-row {
		display: flex;
		flex-direction: row;
		align-items: center;
		flex-wrap: wrap;
		gap: 8rpx;
	}

	.meta-full .meta-value-row {
		flex: 1;
		min-width: 0;
		flex-wrap: nowrap;
		justify-content: flex-end;
		gap: 10rpx;
	}

	.meta-full .meta-value {
		min-width: 0;
		color: #304157;
		font-weight: 500;
		text-align: right;
	}

	.meta-full .meta-value.meta-em {
		color: #2b73f8;
	}

	.meta-value-row .cert-badge {
		flex-shrink: 0;
		white-space: nowrap;
	}

	.meta-em {
		color: #2b73f8;
		font-weight: 500;
	}

	.price-box {
		display: flex;
		flex-direction: row;
		align-items: center;
		justify-content: space-between;
		background-color: #fff8f0;
		border-radius: 12rpx;
		padding: 18rpx 20rpx;
		margin-bottom: 20rpx;
	}

	.price-label {
		font-size: 30rpx;
		color: #a67c52;
		font-weight: 600;
	}

	.price-value {
		font-size: 26rpx;
		color: #e67e22;
		font-weight: 500;
	}

	.floating-star-btn {
		position: fixed;
		right: 32rpx;
		bottom: 120rpx;
		width: 96rpx;
		height: 96rpx;
		border-radius: 50%;
		background: #ffffff;
		box-shadow: 0 4rpx 20rpx rgba(0, 0, 0, 0.15);
		display: flex;
		align-items: center;
		justify-content: center;
		z-index: 999;
		font-size: 44rpx;
		color: #cccccc;
	}

	.floating-star-btn .star-on {
		color: #ffb800;
	}

	.report-inline {
		margin-top: 18rpx;
		height: 72rpx;
		line-height: 72rpx;
		text-align: center;
		border: 1rpx solid #dce3ec;
		border-radius: 12rpx;
		background: #ffffff;
		font-size: 28rpx;
		color: #637287;
	}

	.field {
		margin-bottom: 22rpx;
	}

	.field:last-child {
		margin-bottom: 0;
	}

	.field-label {
		display: block;
		font-size: 30rpx;
		color: #222222;
		font-weight: 600;
		margin-bottom: 12rpx;
		line-height: 1.4;
	}

	.field-value {
		display: block;
		font-size: 26rpx;
		color: #555555;
		line-height: 1.78;
		text-indent: 2em;
		word-break: break-word;
		overflow-wrap: break-word;
		white-space: pre-wrap;
		text-align: justify;
	}

	.field-value-user-text {
		text-indent: 2em;
		line-height: 1.8;
		text-align: justify;
		word-break: break-word;
		overflow-wrap: break-word;
		white-space: pre-wrap;
	}

	.text-paragraph {
		display: block;
		text-indent: 2em;
		margin-bottom: 14rpx;
	}

	.text-paragraph:last-child {
		margin-bottom: 0;
	}

	.title-en { display: block; margin: -4rpx 0 16rpx; color: #7c8798; font-size: 24rpx; line-height: 1.4; }
	.media-grid { display: flex; flex-wrap: wrap; gap: 12rpx; justify-content: center; }
	.media-thumb { width: 196rpx; height: 148rpx; border-radius: 10rpx; background: #eef3fa; cursor: pointer; }
	.media-grid.single .media-thumb { width: 560rpx; height: 420rpx; max-width: 100%; }
	.link-value { color: #2b73f8; margin-bottom: 8rpx; }
	.inventor-row { display: flex; align-items: center; min-height: 58rpx; padding-left: 2em; }
	.inventor-avatar { width: 52rpx; height: 52rpx; flex-shrink: 0; border-radius: 50%; margin-right: 14rpx; cursor: pointer; }
	.inventor-row .field-value { text-indent: 0; }

        .field {
		margin-bottom: 24rpx;
	}

	.field-muted {
                color: #666666;
        }

        .attachment-row { display: flex; align-items: center; min-height: 68rpx; border-bottom: 1rpx solid #edf1f5; }
        .attachment-name { flex: 1; color: #2b73f8; font-size: 26rpx; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .attachment-arrow { color: #8fa0b5; font-size: 38rpx; }

	.confirm-wrap {
		margin-top: 8rpx;
		padding-bottom: calc(20rpx + env(safe-area-inset-bottom));
	}

	.confirm-btn {
		background: #2b73f8 !important;
		color: #ffffff !important;
		border-radius: 12rpx;
		font-size: 32rpx;
		font-weight: 600;
	}

	.confirm-btn-cancel {
		background: #c8c8c8 !important;
		color: #ffffff !important;
		font-weight: 500;
	}

	/* 下架：绿色主行动按钮 */
	.confirm-btn-green {
		background: #0f9d58 !important;
		color: #ffffff !important;
		font-weight: 600;
	}

	.btn-row {
		display: flex;
		flex-direction: row;
		gap: 20rpx;
	}

	.half {
		flex: 1;
	}

	.accept {
		background: #2b73f8 !important;
	}

	.reject {
		background: #e74c3c !important;
	}

	.status-bar {
		background: #ffffff;
		border-radius: 12rpx;
		border: 1rpx solid #e8ecf2;
		padding: 28rpx;
		text-align: center;
	}

	.status-text {
		display: block;
		font-size: 34rpx;
		font-weight: 600;
		margin-bottom: 8rpx;
	}

	.status-pending {
		color: #f5a623;
	}

	.status-accepted {
		color: #2b73f8;
	}

	.status-rejected {
		color: #999999;
	}

	.status-success {
		color: #0f9d58;
	}

	.status-hint {
		display: block;
		font-size: 24rpx;
		color: #999999;
	}

	.mask {
		position: fixed;
		left: 0;
		top: 0;
		right: 0;
		bottom: 0;
		background: rgba(0, 0, 0, 0.45);
		display: flex;
		align-items: center;
		justify-content: center;
		z-index: 1000;
	}

	.dialog {
		width: 560rpx;
		background: #ffffff;
		border-radius: 16rpx;
		padding: 40rpx 36rpx 28rpx;
		box-sizing: border-box;
	}

	.dialog-title {
		display: block;
		font-size: 32rpx;
		font-weight: 600;
		color: #1a1a1a;
		text-align: center;
		margin-bottom: 12rpx;
	}

	.dialog-desc {
		display: block;
		font-size: 26rpx;
		color: #888888;
		text-align: center;
		margin-bottom: 32rpx;
	}

	.dialog-btn {
		background: #c8c8c8 !important;
		color: #ffffff !important;
		border-radius: 12rpx;
		font-size: 30rpx;
		margin-bottom: 16rpx;
	}

	.dialog-btn.ready {
		background: #2b73f8 !important;
	}

	.dialog-cancel {
		background: transparent !important;
		color: #888888 !important;
		font-size: 28rpx;
	}

	.intent-type-bar {
		display: flex;
		flex-direction: row;
		align-items: center;
		background: #ffffff;
		border: 1rpx solid #e8ecf2;
		border-radius: 12rpx;
		padding: 20rpx 28rpx;
		margin-bottom: 16rpx;
	}

	.intent-type-label {
		font-size: 24rpx;
		color: #999999;
		margin-right: 16rpx;
	}

	.intent-type-value {
		font-size: 26rpx;
		color: #2b73f8;
		font-weight: 600;
	}

	/* 合作意向选择弹层（底部弹出） */
	.sheet {
		position: absolute;
		left: 0;
		right: 0;
		bottom: 0;
		background: #ffffff;
		border-radius: 24rpx 24rpx 0 0;
		padding: 32rpx 32rpx calc(24rpx + env(safe-area-inset-bottom));
		box-sizing: border-box;
	}

	/* #ifdef H5 */
	.sheet {
		width: 680rpx;
		max-width: calc(100vw - 48rpx);
		left: 50%;
		right: auto;
		bottom: 24rpx;
		transform: translateX(-50%);
		border-radius: 24rpx;
		box-shadow: 0 16rpx 48rpx rgba(0, 0, 0, 0.18);
	}
	/* #endif */

	.sheet-title {
		display: block;
		font-size: 32rpx;
		font-weight: 600;
		color: #1a1a1a;
		margin-bottom: 8rpx;
	}

	.sheet-sub {
		display: block;
		font-size: 24rpx;
		color: #999999;
		margin-bottom: 24rpx;
		overflow: hidden;
		white-space: nowrap;
		text-overflow: ellipsis;
	}

	.sheet-scroll {
		max-height: 420rpx;
	}

	.sheet-option {
		display: flex;
		flex-direction: row;
		align-items: center;
		justify-content: space-between;
		height: 88rpx;
		padding: 0 24rpx;
		background: #f7f9fc;
		border-radius: 12rpx;
		margin-bottom: 12rpx;
	}

	.sheet-option.active {
		background: rgba(43, 115, 248, 0.12);
	}

	.sheet-option-text {
		font-size: 28rpx;
		color: #333333;
	}

	.sheet-option.active .sheet-option-text {
		color: #2b73f8;
		font-weight: 600;
	}

	.sheet-option-check {
		font-size: 30rpx;
		color: #2b73f8;
		font-weight: 600;
	}

	.sheet-msg {
		margin-top: 8rpx;
		margin-bottom: 24rpx;
	}

	.sheet-msg-label {
		display: block;
		font-size: 24rpx;
		color: #999999;
		margin-bottom: 10rpx;
	}

	.sheet-consent {
		display: block;
		margin: -8rpx 0 16rpx;
		font-size: 22rpx;
		line-height: 1.5;
		color: #8a8f99;
	}

	.sheet-textarea {
		width: 100%;
		height: 120rpx;
		background: #f7f9fc;
		border-radius: 12rpx;
		padding: 16rpx 20rpx;
		font-size: 26rpx;
		box-sizing: border-box;
	}

	.sheet-btn {
		background: #c8c8c8 !important;
		color: #ffffff !important;
		border-radius: 12rpx;
		font-size: 30rpx;
		margin-bottom: 12rpx;
	}

	.sheet-btn.ready {
		background: #2b73f8 !important;
	}

	.sheet-cancel {
		background: transparent !important;
		color: #888888 !important;
		font-size: 28rpx;
	}

	/* ── 管理员修改提示条 + 对比卡片（手机端竖排） ── */
	.admin-changes-wrap {
		margin-bottom: 24rpx;
	}

	.admin-change-bar {
		display: flex;
		flex-direction: row;
		align-items: center;
		justify-content: space-between;
		background: #fff7e6;
		border: 1rpx solid #f3ddb0;
		border-radius: 16rpx;
		padding: 22rpx 24rpx;
	}

	.admin-changes-wrap.read .admin-change-bar {
		background: #f7f9fc;
		border-color: #e8ecf2;
	}

	.admin-change-bar-main {
		display: flex;
		flex-direction: row;
		align-items: center;
		flex: 1;
		min-width: 0;
	}

	.admin-change-dot {
		width: 14rpx;
		height: 14rpx;
		border-radius: 50%;
		background: #f5a623;
		margin-right: 14rpx;
		flex-shrink: 0;
	}

	.admin-change-bar-text {
		font-size: 26rpx;
		color: #8a5a00;
		font-weight: 600;
		line-height: 1.5;
	}

	.admin-change-bar-text.read {
		color: #666666;
		font-weight: 500;
	}

	.admin-change-bar-btn {
		display: flex;
		flex-direction: row;
		align-items: center;
		flex-shrink: 0;
		margin-left: 18rpx;
		font-size: 26rpx;
		color: #2b73f8;
		font-weight: 600;
	}

	.admin-change-arrow {
		margin-left: 8rpx;
		font-size: 22rpx;
		color: #2b73f8;
	}

	.admin-change-list {
		margin-top: 16rpx;
	}

	.admin-change-card {
		background: #ffffff;
		border: 1rpx solid #e8ecf2;
		border-radius: 16rpx;
		padding: 24rpx;
		margin-bottom: 16rpx;
	}

	.admin-change-card:last-child {
		margin-bottom: 0;
	}

	.admin-change-card-head {
		display: flex;
		flex-direction: row;
		align-items: center;
		justify-content: space-between;
		margin-bottom: 16rpx;
	}

	.admin-change-field {
		flex: 1;
		min-width: 0;
		font-size: 28rpx;
		color: #1a1a1a;
		font-weight: 600;
		line-height: 1.5;
	}

	.admin-change-tag {
		flex-shrink: 0;
		margin-left: 16rpx;
		font-size: 22rpx;
		line-height: 1.4;
		padding: 4rpx 16rpx;
		border-radius: 8rpx;
	}

	.tag-created {
		background: rgba(15, 157, 88, 0.12);
		color: #0f9d58;
	}

	.tag-updated {
		background: rgba(245, 166, 35, 0.16);
		color: #c98a00;
	}

	.admin-change-values {
		border-radius: 12rpx;
		overflow: hidden;
		margin-bottom: 14rpx;
	}

	.admin-change-value-row {
		display: flex;
		flex-direction: row;
		align-items: flex-start;
		padding: 14rpx 18rpx;
	}

	.row-old {
		background: #fdf3f2;
	}

	.row-new {
		background: #f1f9f3;
	}

	.admin-change-value-label {
		width: 110rpx;
		flex-shrink: 0;
		font-size: 24rpx;
		line-height: 1.6;
		color: #888888;
	}

	.row-old .admin-change-value-label {
		color: #c0392b;
	}

	.row-new .admin-change-value-label {
		color: #0f9d58;
	}

	.admin-change-value-text {
		flex: 1;
		min-width: 0;
		font-size: 26rpx;
		color: #333333;
		line-height: 1.6;
		word-break: break-all;
	}

	.row-old .admin-change-value-text {
		color: #8a6662;
	}

	.admin-change-meta {
		display: block;
		font-size: 22rpx;
		color: #999999;
		text-align: right;
		line-height: 1.5;
	}

	.error-page {
		display: flex;
		align-items: center;
		justify-content: center;
	}

	.error-card {
		display: flex;
		flex-direction: column;
		align-items: center;
		background: #ffffff;
		border-radius: 16rpx;
		border: 1rpx solid #e8ecf2;
		padding: 56rpx 40rpx;
		width: 100%;
		max-width: 560rpx;
	}

	.error-title {
		font-size: 34rpx;
		font-weight: 600;
		color: #1a1a1a;
		margin-bottom: 16rpx;
	}

	.error-desc {
		font-size: 26rpx;
		color: #888888;
		text-align: center;
		line-height: 1.6;
		margin-bottom: 32rpx;
	}

	.error-retry-btn {
		background: #2b73f8 !important;
		color: #ffffff !important;
		border-radius: 12rpx;
		font-size: 30rpx;
		font-weight: 600;
		width: 320rpx;
	}
</style>
