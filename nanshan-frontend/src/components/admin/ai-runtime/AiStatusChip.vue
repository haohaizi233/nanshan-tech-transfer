<script setup>
/**
 * 状态徽标（纯色语义，admin-theme.css 的 .status-chip 提供配色）。
 * tone: success / warning / danger / neutral
 */
defineProps({
  label: { type: String, required: true },
  tone: { type: String, default: 'neutral' },
  title: { type: String, default: '' },
})
</script>

<template>
  <span class="status-chip" :class="`is-${tone}`" :title="title || undefined">{{ label }}</span>
</template>
