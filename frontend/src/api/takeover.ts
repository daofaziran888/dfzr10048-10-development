/** 分段接班接口：接班单认领、分段回执、任务交接视图与版本正文来源核对。 */
import { request } from './client'

export type ReceiptRow = {
  回执编号: string
  提交班次: string
  执行轮次: string
  采纳结论: string
  采纳版本: string
  拒绝原因: string
  回执时间: string
}

export type SegmentRow = {
  id: number
  分段编号: string
  关联接班单: string
  关联任务: string
  分段序号: string
  起止毫秒: string
  归属班次: string
  执行轮次: string
  原片标识: string
  声道号: string
  分段状态: string
  可提交班次: string
  可提交执行轮次: string
  采纳版本: string
  采纳回执: string
  正文是否采纳: string
  最近回执: string
  最近回执结论: string
  文本来源: string
  文本摘要: string
  写入次数: string
  移交前轮次: string
  回执: ReceiptRow[]
}

export type TicketRow = {
  id: number
  status: string
  接班单编号: string
  关联任务: string
  关联版本: string
  转出班次: string
  接手班次: string
  接班权限: string
  已完成音轨毫秒: string
  分段范围: string
  承接人标识: string
  转出人标识: string
  认领时间: string
  分段数?: number
  已确认分段数?: number
  待续办分段数?: number
  可提交班次?: string[]
  回执数?: number
}

export type TicketSide = { 班次: string; 分段: SegmentRow[] }

export type TicketView = {
  接班单: TicketRow
  转出班次: TicketSide
  接手班次: TicketSide
  分段: SegmentRow[]
}

export type TaskView = {
  关联任务: string
  接班单: TicketView[]
  仍可提交班次: string[]
  已采纳分段数: number
  未采纳回执数: number
  分段: SegmentRow[]
}

export type VersionSourceRow = {
  分段编号: string
  执行轮次: string
  实际执行轮次: string
  文本来源: string
  采纳回执: string
  采纳版本: string
  写入次数: string
  原片标识: string
  声道号: string
  回执: { 回执编号: string; 提交班次: string; 执行轮次: string; 采纳结论: string }[]
  存在: boolean
}

export type VersionSource = {
  版本编号: string
  关联任务: string | null
  采用分段: VersionSourceRow[]
}

export type ActionResult = { ok: boolean; message: string; entry?: unknown }

async function readAction(response: Response): Promise<ActionResult> {
  const payload = (await response.json()) as ActionResult
  if (!response.ok) throw new Error(payload.message || `接口返回 ${response.status}`)
  return payload
}

export async function getTaskHandover(taskId: string): Promise<TaskView> {
  const response = await request(`/api/takeover/tasks/${encodeURIComponent(taskId)}`)
  if (!response.ok) throw new Error('任务交接视图读取失败')
  return (await response.json()) as TaskView
}

export async function getTicketView(ticketCode: string): Promise<TicketView> {
  const response = await request(`/api/takeover/tickets/${encodeURIComponent(ticketCode)}`)
  if (!response.ok) throw new Error('接班单详情读取失败')
  return (await response.json()) as TicketView
}

export async function getVersionSource(versionCode: string): Promise<VersionSource> {
  const response = await request(
    `/api/takeover/versions/${encodeURIComponent(versionCode)}/source`,
  )
  if (!response.ok) throw new Error('版本正文来源读取失败')
  return (await response.json()) as VersionSource
}

export async function claimTicket(
  ticketCode: string,
  operator: string,
  permission: string,
  shift?: string,
): Promise<ActionResult> {
  const response = await request(`/api/takeover/tickets/${encodeURIComponent(ticketCode)}/claim`, {
    method: 'POST',
    body: JSON.stringify({ operator, permission, shift }),
  })
  return await readAction(response)
}

export async function submitSegmentReceipt(
  ticketCode: string,
  payload: {
    segment: string
    shift: string
    round: string
    text: string
    channel?: string
    original_id?: string
  },
): Promise<ActionResult> {
  const response = await request(`/api/takeover/tickets/${encodeURIComponent(ticketCode)}/receipts`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return await readAction(response)
}
