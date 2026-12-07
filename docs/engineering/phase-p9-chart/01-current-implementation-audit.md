# 01. 改造前源码问题审计

基于提交 `1ddadaddd1ac1852139b1d8fc371bb0cdcbe8063` 及当前 `HEAD (ae6d684)` 对重点文件的源码审计结果如下：

| 编号 | 文件 | 问题类别 | 源码证据与影响 |
|---|---|---|---|
| A1 | `RecommendationOverview.vue`、`OverviewView.vue` | SVG 非等比例拉伸 | `<svg viewBox="0 0 540 230" preserveAspectRatio="none">` 配合 `width: 100%; height: 230px;`，在宽屏中横向拉伸接近 3 倍，坐标轴刻度、日期标签与折线全部变形。 |
| A2 | `RecommendationOverview.vue` | 全零曲线被红线覆盖 | 总请求、执行完成、返回结果、失败/超时四条 `<path>` 依次绘制；当全为 `0` 时，最后绘制的 `#ef4444` 失败线完全覆盖前三条曲线，导致无请求周期出现醒目的红色横线。 |
| A3 | `RecommendationOverview.vue`、`OverviewView.vue` | Y 轴刻度失真 | `Math.ceil(Math.max(10, ...all) / 10) * 10` 强制最小最大值为 `10`，再用 `[1, 0.75, 0.5, 0.25, 0]` 四舍五入，导致等距网格对应不等数值间隔（如 `10 / 8 / 5 / 3 / 0`）。 |
| A4 | `RecommendationOverview.vue`、`OverviewView.vue` | 代码重复与能力缺失 | 两处页面各自维护几乎相同的 `trendMax`、`yLabels`、`createPointList`、`createSmoothPath`；均缺少 Tooltip、图例筛选、十字准线、90 天缩放、`ResizeObserver` 及骨架屏/空状态/错误恢复。 |
| A5 | `RecommendationOverview.vue` | 竞态与状态覆盖 | 仅用单一 `loading` 布尔值，快速切换 7/30/90 天时旧请求 `finally` 可能提前清除新请求的 loading 状态，且标题直接使用 `days` 而非已完成窗口。 |
| A6 | `tech-transfer-service/modules/recommendation_ops/service.py` | 异常吞噬与性能隐患 | `get_ai_overview()` 使用 `except Exception: pass` 静默吞噬数据库异常并返回伪装成功的零值；全量 `fetchall()` 拉取 `cards` 在 Python 中逐条解析，在大数据量下内存开销大。 |
| A7 | `tech-transfer-service/modules/admin/dashboard.py` | 时间窗口边界偏差 | `dashboard_trend()` 使用 `CURRENT_TIMESTAMP - make_interval(days => days - 1)` 与 `MM-DD` 字符串分组，首日会丢失当天当前时刻之前的记录，且跨年同月日会冲突。 |
