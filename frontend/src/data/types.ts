/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type InsuranceAttributionPolicy = {
  id: number
  保险公司?: string
  保险金额?: number
  status?: string
  匹配依据?: string[]
  covered?: boolean
}

export type InsuranceAttribution = {
  exhibit: { id?: number; 展览名称?: string; status?: string }
  loans: string[]
  policies: InsuranceAttributionPolicy[]
  policy_count: number
  covered: InsuranceAttributionPolicy[]
  covered_count: number
  coverage_statuses: string[]
  source: string
  needs_supplement: boolean
  renewal_policy: InsuranceAttributionPolicy | null
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
