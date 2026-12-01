<template>
  <view v-if="visible" class="report-mask" @click.stop="close">
    <view class="report-sheet" @click.stop>
      <view class="report-head">
        <text class="report-title">举报内容</text>
        <text class="report-close" @click="close">×</text>
      </view>
      <text class="report-sub">请选择举报原因并补充说明，平台将在后台人工复核</text>

      <view class="report-reasons">
        <view
          v-for="opt in reasonOptions"
          :key="opt.value"
          :class="reason === opt.value ? 'report-reason active' : 'report-reason'"
          @click="reason = opt.value"
        >
          <text>{{ opt.label }}</text>
        </view>
      </view>

      <textarea
        class="report-detail"
        :value="detail"
        maxlength="1000"
        placeholder="请描述具体问题（至少填写 1 个字）"
        @input="onDetailInput"
      ></textarea>

      <button class="report-submit" :disabled="submitting" @click="submit">
        {{ submitting ? '提交中…' : '提交举报' }}
      </button>
      <button class="report-cancel" @click="close">取消</button>
    </view>
  </view>
</template>

<script>
import { REPORT_REASON_OPTIONS, submitContentReport } from '../api/content-governance.js'

export default {
  name: 'ReportDialog',
  props: {
    visible: { type: Boolean, default: false },
    targetType: { type: String, default: '' },
    targetId: { type: [String, Number], default: '' }
  },
  data() {
    return {
      reasonOptions: REPORT_REASON_OPTIONS,
      reason: 'spam',
      detail: '',
      submitting: false,
    }
  },
  methods: {
    close() {
      this.$emit('close')
    },
    onDetailInput(event) {
      this.detail = event.detail.value
    },
    async submit() {
      if (this.submitting) return
      const text = String(this.detail || '').trim()
      if (!text) {
        uni.showToast({ title: '请填写举报说明', icon: 'none' })
        return
      }
      this.submitting = true
      try {
        await submitContentReport({
          targetType: this.targetType,
          targetId: this.targetId,
          reason: this.reason,
          detail: text,
        })
        this.detail = ''
        this.reason = 'spam'
        this.$emit('submitted')
        this.close()
      } catch (error) {
        uni.showToast({ title: (error && error.message) || '举报提交失败', icon: 'none' })
      } finally {
        this.submitting = false
      }
    },
  },
}
</script>

<style scoped>
.report-mask {
  position: fixed;
  left: 0;
  right: 0;
  top: 0;
  bottom: 0;
  z-index: 1200;
  display: flex;
  align-items: flex-end;
  background: rgba(15, 23, 38, 0.45);
}

/* H5 超宽屏：与 index.html 的 414px 手机容器对齐，避免底部弹窗铺满整个浏览器窗口 */
/* #ifdef H5 */
@media screen and (min-width: 500px) {
  .report-mask {
    left: 50% !important;
    right: auto !important;
    width: 414px !important;
    transform: translateX(-50%);
  }
}
/* #endif */

.report-sheet {
  width: 100%;
  padding: 32rpx 32rpx calc(32rpx + env(safe-area-inset-bottom));
  border-radius: 28rpx 28rpx 0 0;
  background: #ffffff;
}

.report-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.report-title {
  font-size: 34rpx;
  font-weight: 600;
  color: #1f2d3d;
}

.report-close {
  font-size: 44rpx;
  line-height: 1;
  color: #8b97a5;
}

.report-sub {
  display: block;
  margin-top: 12rpx;
  font-size: 24rpx;
  color: #8b97a5;
}

.report-reasons {
  display: flex;
  flex-wrap: wrap;
  gap: 16rpx;
  margin-top: 28rpx;
}

.report-reason {
  padding: 12rpx 22rpx;
  border: 1rpx solid #dce3ec;
  border-radius: 999rpx;
  font-size: 26rpx;
  color: #46576b;
}

.report-reason.active {
  border-color: #2b73f8;
  background: #edf4ff;
  color: #2b73f8;
}

.report-detail {
  box-sizing: border-box;
  width: 100%;
  height: 180rpx;
  margin-top: 24rpx;
  padding: 20rpx;
  border: 1rpx solid #dce3ec;
  border-radius: 14rpx;
  font-size: 26rpx;
  color: #1f2d3d;
}

.report-submit {
  margin-top: 24rpx;
  height: 84rpx;
  line-height: 84rpx;
  border-radius: 14rpx;
  background: #2b73f8 !important;
  color: #ffffff !important;
  font-size: 30rpx;
  font-weight: 600;
}

.report-submit[disabled] {
  opacity: 0.6;
}

.report-cancel {
  margin-top: 12rpx;
  height: 76rpx;
  line-height: 76rpx;
  border: 0;
  background: transparent;
  color: #8b97a5;
  font-size: 28rpx;
}
</style>
