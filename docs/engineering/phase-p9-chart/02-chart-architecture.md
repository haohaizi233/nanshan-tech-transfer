# 02. 公共图表组件架构（Batch A / H）

## 1. 技术选型与按需引入
- 图表引擎：**Apache ECharts `6.1.0`**（Apache-2.0 许可证），与 `vue@^3.5.41`、`vite@^8.2.2`（Rolldown）完全兼容。
- 职责隔离：`@antv/g6` 保留用于科技知识图谱；ECharts 仅用于后台统计图表。
- 按需注册（`src/utils/charts/chartRegistry.js`）：仅导入 `echarts/core`、`LineChart`、`GridComponent`、`TooltipComponent`、`LegendComponent`、`DataZoomComponent`、`CanvasRenderer`。
- 分包隔离（`vite.config.js`）：通过 `build.rolldownOptions.output.manualChunks` 将 `echarts` / `zrender` 独立拆分至 `charts-vendor` 异步 chunk，`@antv/g6` 拆分至 `kg-vendor` 异步 chunk。

## 2. 目录结构与职责
```text
nanshan-frontend/src/
├── components/charts/
│   ├── BaseChart.vue       # ECharts DOM 容器、实例挂载与自适应尺寸转发
│   ├── ChartPanel.vue      # 统一卡片外壳、标题、统计口径说明、日期范围徽章与插槽
│   ├── TrendChart.vue      # 统一时间序列组件（状态机、图例交互、全隐藏提示、陈旧数据保留）
│   ├── FunnelChart.vue     # 横向阶梯转化漏斗组件（同口径群体阶段 + 独立行为量）
│   ├── ChartSkeleton.vue   # 高度匹配的加载骨架屏
│   ├── ChartEmpty.vue      # 浅蓝科技风空数据插图与刷新入口
│   └── ChartError.vue      # 异常提示与重试（支持整卡与紧凑刷新失败横幅）
├── composables/
│   └── useChart.js         # shallowRef + markRaw 实例治理、ResizeObserver + rAF、KeepAlive 兼容
└── utils/charts/
    ├── chartTheme.js       # 统一语义色板、排版字号、线宽与动画参数
    ├── chartRegistry.js    # ECharts 模块按需注册与活跃实例计数
    ├── chartFormatters.js  # HTML 转义、数值/紧凑轴/百分比/耗时/日期格式化
    ├── chartDataAdapter.js # computeNiceScale、adaptTrendData、adaptFunnelData
    └── chartOptions.js     # buildTrendOption（刻度、Tooltip、抽样与 90 天 dataZoom）
```

## 3. 生命周期与响应式性能治理
- 实例保存在 `shallowRef` 并经 `markRaw` 包装，避免 Vue 深度代理 ECharts 内部对象。
- 仅在容器 `clientWidth > 0 && clientHeight > 0` 时初始化；数据更新复用实例 `setOption(opt, { notMerge: true, lazyUpdate: true })`。
- `ResizeObserver` 配合 `requestAnimationFrame` 节流，并在侧边栏折叠动画期间（`dataset.sidebarAnimating === '1'`）延后触发，待 `nanshan-sidebar-settled` 事件后零动画完成重绘。
- `onBeforeUnmount` 完整执行 `dispose()`、`ResizeObserver.disconnect()`、`cancelAnimationFrame` 与事件解绑。
