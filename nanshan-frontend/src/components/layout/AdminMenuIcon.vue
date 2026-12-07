<script setup>
defineProps({
  name: { type: String, required: true },
  size: { type: Number, default: 20 },
})
</script>

<template>
  <svg
    :width="size"
    :height="size"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.75"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
  >
    <!-- 技术经理工作台：公文包/工作台 -->
    <template v-if="name === 'workbench'">
      <rect x="3" y="7" width="18" height="13" rx="2.5" />
      <path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
      <path d="M3 12.5h18" />
      <path d="M10.5 12.5v2h3v-2" />
    </template>

    <!-- AI推荐管理：智能星芒 -->
    <template v-else-if="name === 'ai'">
      <path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z" />
      <path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8L19 15z" />
      <path d="M5 4l.6 1.4L7 6l-1.4.6L5 8l-.6-1.4L3 6l1.4-.6L5 4z" />
    </template>

    <!-- 科技知识图谱：三节点关联网络 -->
    <template v-else-if="name === 'knowledgeGraph'">
      <circle cx="12" cy="5.5" r="2.5" />
      <circle cx="5.5" cy="17.5" r="2.5" />
      <circle cx="18.5" cy="17.5" r="2.5" />
      <path d="M10.7 7.7L6.8 15.3" />
      <path d="M13.3 7.7l3.9 7.6" />
      <path d="M8 17.5h8" />
    </template>

    <!-- 内容生态治理：展开书册/内容审核 -->
    <template v-else-if="name === 'content'">
      <path d="M12 6.5c-1.8-1.3-4.3-1.8-7.5-1.5v13c3.2-.3 5.7.2 7.5 1.5" />
      <path d="M12 6.5c1.8-1.3 4.3-1.8 7.5-1.5v13c-3.2-.3-5.7.2-7.5 1.5" />
      <path d="M12 6.5v13" />
    </template>

    <!-- 操作日志：历史时钟 -->
    <template v-else-if="name === 'log'">
      <path d="M3.5 12a8.5 8.5 0 1 0 2.5-6" />
      <path d="M3.5 4.5v4h4" />
      <path d="M12 7.5v4.5l3 1.8" />
    </template>
  </svg>
</template>
