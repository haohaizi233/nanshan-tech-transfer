<script setup>
defineProps({
  title: {
    type: String,
    required: true,
  },
  subtitle: {
    type: String,
    default: '',
  },
  dateRangeText: {
    type: String,
    default: '',
  },
})
</script>

<template>
  <section class="panel ns-chart-panel">
    <header class="ns-chart-panel__head">
      <div class="ns-chart-panel__title-group">
        <div class="ns-chart-panel__title-row">
          <h2 class="ns-chart-panel__title">{{ title }}</h2>
          <span
            v-if="dateRangeText"
            class="ns-chart-panel__range"
          >
            {{ dateRangeText }}
          </span>
        </div>
        <p
          v-if="subtitle"
          class="ns-chart-panel__subtitle"
        >
          {{ subtitle }}
        </p>
      </div>
      <div
        v-if="$slots.actions"
        class="ns-chart-panel__actions"
      >
        <slot name="actions"></slot>
      </div>
    </header>

    <div
      v-if="$slots.meta"
      class="ns-chart-panel__meta"
    >
      <slot name="meta"></slot>
    </div>

    <div class="ns-chart-panel__body">
      <slot></slot>
    </div>

    <footer
      v-if="$slots.footer"
      class="ns-chart-panel__footer"
    >
      <slot name="footer"></slot>
    </footer>
  </section>
</template>

<style scoped>
.ns-chart-panel {
  margin-bottom: 16px;
  padding: 18px 22px;
  border: 1px solid var(--admin-border, #dce8fb);
  border-radius: 16px;
  background: var(--admin-surface, #ffffff);
  box-shadow: var(--admin-shadow, 0 10px 20px -12px #729ce17d);
}

.ns-chart-panel__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 12px;
}

.ns-chart-panel__title-group {
  min-width: 0;
  flex: 1 1 280px;
}

.ns-chart-panel__title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.ns-chart-panel__title {
  margin: 0;
  font-size: 15.5px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--admin-ink, #101d3b);
}

.ns-chart-panel__range {
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border-radius: 999px;
  border: 1px solid #d5e4fa;
  background: #f2f7ff;
  color: #3b5a8a;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.5;
}

.ns-chart-panel__subtitle {
  margin: 4px 0 0;
  font-size: 12.5px;
  line-height: 1.5;
  color: #64748b;
}

.ns-chart-panel__actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.ns-chart-panel__meta {
  margin-bottom: 10px;
}

.ns-chart-panel__body {
  position: relative;
  min-width: 0;
}

.ns-chart-panel__footer {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid #edf3fc;
}
</style>
