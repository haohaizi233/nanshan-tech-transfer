<script setup>
defineProps({
  activeLead: {
    type: Object,
    default: null,
  },
  leadFollowups: {
    type: Array,
    default: () => [],
  },
  stageLabels: {
    type: Object,
    required: true,
  },
  transitionForm: {
    type: Object,
    required: true,
  },
  assignManagerUserId: {
    type: String,
    default: '',
  },
  convertTitle: {
    type: String,
    default: '',
  },
})

const emit = defineEmits([
  'update:assignManagerUserId',
  'update:convertTitle',
  'transition',
  'assign',
  'convert',
])
</script>

<template>
  <div v-if="activeLead" class="wb-card">
    <h3>线索 #{{ activeLead.id }} 操作面板（当前：{{ stageLabels[activeLead.stage] || activeLead.stage }}）</h3>
    <div class="wb-form-row">
      <select v-model="transitionForm.toStage">
        <option v-for="(label, code) in stageLabels" :key="code" :value="code">{{ label }}</option>
      </select>
      <input v-model="transitionForm.note" placeholder="填写跟进记录（必填）" />
      <button type="button" @click="emit('transition')">推进阶段</button>
    </div>
    <div class="wb-form-row">
      <input
        :value="assignManagerUserId"
        type="number"
        min="1"
        placeholder="指派技术经理人用户 ID"
        @input="emit('update:assignManagerUserId', $event.target.value)"
      />
      <button type="button" @click="emit('assign')">指派负责人</button>
      <input
        :value="convertTitle"
        placeholder="立项项目标题"
        @input="emit('update:convertTitle', $event.target.value)"
      />
      <button type="button" @click="emit('convert')">转为转化项目</button>
    </div>
    <ul v-if="leadFollowups.length" class="wb-list">
      <li v-for="f in leadFollowups" :key="f.id">
        <span>{{ f.fromStage }} → {{ f.toStage }}：{{ f.note }}</span>
        <small>{{ f.createdAt }}</small>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.wb-card { background: #fff; padding: 16px; border-radius: 8px; border: 1px solid #e5e7eb; }
.wb-form-row { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin-top: 10px; }
.wb-form-row input, .wb-form-row select { padding: 6px 10px; border: 1px solid #d1d5db; border-radius: 6px; }
.wb-form-row button { padding: 6px 12px; border-radius: 6px; border: 1px solid #cbd5e1; background: #f8fafc; cursor: pointer; }
.wb-list { list-style: none; padding: 0; margin: 10px 0 0; display: flex; flex-direction: column; gap: 8px; }
.wb-list li { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 8px 10px; background: #f9fafb; border-radius: 6px; }
</style>
