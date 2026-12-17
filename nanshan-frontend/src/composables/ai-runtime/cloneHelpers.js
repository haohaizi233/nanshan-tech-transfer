/** 结构化深拷贝（配置对象均为纯 JSON 数据） */
export function cloneDeep(value) {
  return JSON.parse(JSON.stringify(value))
}
