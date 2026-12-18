/** 子视图消费统一容器提供的共享上下文，避免重复请求基础配置。 */
import { inject } from 'vue'

export function useAiManagementContext() {
  const ctx = inject('aiManagement')
  if (!ctx) throw new Error('AI 管理子视图必须在 AiManagementLayout 下使用')
  return ctx
}
