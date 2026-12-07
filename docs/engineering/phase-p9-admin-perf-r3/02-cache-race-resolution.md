# 02. P0-A 查询缓存降级路径竞态修复（`8b0af66`）

## 根因
1. `adminQueryCache.js` 在超过 `MAX_INFLIGHT = 24` 时直接回退调用 `api(path, { params, signal, skipErrorToast })`，但 `client.js` 会对未传 `signal` 的同 URL GET 请求做 `inflightGets` 合并，导致新请求 B 可能加入旧请求 A 的底层 Promise 并绕过 Tag generation。
2. 降级路径缺少失败分支的 `isFlightStillValid(meta)` 转换，旧请求失败可能污染新 Observer。
3. 共享请求所有消费者取消后，若未将 `flight.aborted = true` 并从 `inflightQueries` 移除，后续订阅者可能复用已中止的 Promise。

## 修复内容
- [client.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/api/client.js)：`api()` 新增 `dedupe = true` 参数，仅在 `isGet && !signal && dedupe` 时合并 `inflightGets`。
- [adminQueryCache.js](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/src/api/adminQueryCache.js)：
  - `fetchCachedQuery` 常规路径与 `MAX_INFLIGHT` 降级路径统一传 `dedupe: false`，由查询缓存层唯一负责去重与 Tag 失效隔离。
  - `MAX_INFLIGHT` 降级路径对 resolve 与 reject 双分支均校验 `isFlightStillValid(meta)`，失效统一抛出 `StaleQueryError`。
  - `attachConsumerSignal` 在 `consumers === 0` 时标记 `flight.aborted = true`、移出 `inflightQueries` 并调用 `abortController.abort()`；`revalidate()` 复用前检查 `!existingFlight.aborted`。
  - 缓存命中返回前校验当前会话与权限 epoch 有效性。

## 回归测试
[admin-query-cache.test.mjs](file:///D:/Users/Administrator/Desktop/南山小程序/nanshan-frontend/tests/admin-query-cache.test.mjs) 新增 `P9-R3 P0-A` 测试，覆盖 24 挂起 + 第 25 个降级请求、Tag 失效、正乱序返回、A 失败/B 成功、A 成功/B 失败、会话与权限切换以及全消费者取消后重新订阅（110/110 全部通过）。
