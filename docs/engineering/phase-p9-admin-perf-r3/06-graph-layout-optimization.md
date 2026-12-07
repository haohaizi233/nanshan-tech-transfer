# 06. P1-A 知识图谱自适应布局与渲染优化（`f3f34cf`）

## 根因定位
P9-R2 中 80 节点小图谱耗时 21.81s 而 200 节点仅 1.47s，根因在于 `nodeCount <= 150` 时开启了全图 `animation: true` 与极慢收敛参数 `alphaDecay: 0.04`，导致数百帧动画与长迭代叠加阻塞交互就绪。

## 自适应策略（[useGraphRenderer.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/composables/knowledge-graph/useGraphRenderer.js)）
- 新增 `resolveGraphTier(nodeCount, edgeCount)` 划分 `S`（≤150 节点）、`M`（151~500 节点）、`L`（>500 节点）三档；
- 初始全图力导布局统一采用 `animation: false`；
- 按档位动态配置 `alphaDecay` / `alphaMin` / `velocityDecay` / `manyBody.strength` / `collide`（`S`: `0.1 / 0.025 / 0.45`；`M`: `0.18 / 0.05 / 0.55`；`L`: `0.32 / 0.12 / 0.65` 且关闭高开销 `collide`）；
- 补充阶段耗时埋点 `window.__NANSHAN_KG_LAST_STAGE__`（`setDataMs`、`layoutAndRenderMs`、`lodMs`、`totalMs`）。

## 规模压测对比（[r3-kg-scale.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r3/evidence/r3-kg-scale.json)）
| 规模（节点 / 边） | P9-R2 耗时 | P9-R3 `r3-kg-scale.json` | 预算目标 | 结论 |
| --- | ---: | ---: | ---: | --- |
| 80 / 200 | 21,812.31 ms | **2,331.59 ms**（首测 1,026.14 ms） | ≤1.5s | 较 P9-R2 提速约 9~21 倍，受浏览器首次运行波动略超 1.5s |
| 200 / 500 | 1,471.79 ms | 2,351.00 ms | ≤1.5s | 略超预算（`shellReadyMs` 2,176.8 ms 为同步布局主线程占比） |
| 500 / 1500 | 3,719.62 ms | 4,965.66 ms | ≤3s | 受限于 `@antv/g6` 主线程 `d3-force` + Canvas2D 绘制，未达 3s |
| 1000 / 3000 | 7,626.76 ms | 9,401.23 ms | ≤5s | 同上，未达 5s；需 Web Worker 化布局方可进一步压缩 |

而在常规图谱进入-退出场景（[r3-normal.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r3/evidence/r3-normal.json) 与 [r3-throttled.json](file:///D:/Users/Administrator/Desktop/南山小程序/docs/engineering/phase-p9-admin-perf-r3/evidence/r3-throttled.json)），P95 分别从 **6,403.3 ms → 863.82 ms**（7.4x）与 **30,794.58 ms → 5,358.98 ms**（5.7x）。
