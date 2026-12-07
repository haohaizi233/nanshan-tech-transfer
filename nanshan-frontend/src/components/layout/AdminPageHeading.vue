<script setup>
import AdminMenuIcon from './AdminMenuIcon.vue'

defineProps({
  title: { type: String, required: true },
  description: { type: String, default: '' },
  icon: { type: [Number, String], required: true },
})
</script>

<template>
  <header class="admin-page-heading">
    <div class="heading-copy">
      <span
        v-if="typeof icon === 'string'"
        class="heading-icon heading-icon-svg"
        aria-hidden="true"
      >
        <AdminMenuIcon :name="icon" :size="28" />
      </span>
      <span
        v-else
        class="heading-icon"
        :style="{ '--heading-icon': icon }"
        aria-hidden="true"
      ></span>
      <div>
        <h1>{{ title }}</h1>
        <p v-if="description">{{ description }}</p>
      </div>
    </div>
    <div v-if="$slots.default" class="heading-actions"><slot /></div>
  </header>
</template>

<style scoped>
.admin-page-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 16px 28px;
  margin-bottom: 16px;
  padding: 18px 22px;
  border: 1px solid #f4f9ff;
  border-radius: 18px;
  background: radial-gradient(ellipse at 95% -100%, #c3e1ff, transparent 68%),
    linear-gradient(115deg, #f8fbff, #deebff);
  box-shadow: var(--admin-shadow);
}

.heading-copy {
  display: flex;
  align-items: center;
  gap: 16px;
}

.heading-icon {
  display: grid;
  flex: 0 0 52px;
  height: 52px;
  place-items: center;
  border-radius: 14px;
  background: var(--admin-primary);
  box-shadow: 0 5px 12px #3679eb42, inset 0 1px 1px #b9e1ff99;
}

.heading-icon::before {
  width: 30px;
  height: 30px;
  background: url('../../assets/integrations/sidebar-icons.png') calc(var(--heading-icon) * -30px) 0 / 390px 30px no-repeat;
  content: '';
}

.heading-icon.heading-icon-svg {
  color: #ffffff;
}

.heading-icon.heading-icon-svg::before {
  display: none;
}

.admin-page-heading h1 {
  margin: 0;
  color: var(--admin-ink);
  font-size: 25px;
  line-height: 1.25;
}

.admin-page-heading p {
  margin: 5px 0 0;
  color: var(--admin-muted);
  font-size: 13px;
  line-height: 1.5;
}

.heading-actions {
  max-width: 100%;
}
</style>
