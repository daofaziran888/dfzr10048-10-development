<template>
  <section class="page" data-module="shift_takeover">
    <header class="page-head">
      <div>
        <h2>分段接班</h2>
        <p class="page-desc">
          按已完成音轨进度拆后半段接班单：原班与接手人分开查询各自归属，同一分段只允许一个执行轮次继续写，
          服务端按确认回执登记版本实际采用的分段。
        </p>
      </div>
      <button class="btn" data-testid="refresh-takeover" type="button" @click="reloadAll">刷新交接状态</button>
    </header>

    <div class="takeover-panel">
      <div class="takeover-head">
        <label>
          <span>任务编号</span>
          <input v-model="taskId" data-testid="task-input" placeholder="如 T1" @keyup.enter="reloadAll" />
        </label>
        <label>
          <span>接班单编号（可留空）</span>
          <input v-model="ticketCode" data-testid="ticket-input" placeholder="如 TOVR-0002" />
        </label>
        <label>
          <span>版本编号（可留空）</span>
          <input v-model="versionCode" data-testid="version-input" placeholder="如 TRSV-0005" />
        </label>
        <button class="btn primary" data-testid="load-takeover" type="button" @click="reloadAll">查询交接</button>
        <label>
          <span>当前操作班次</span>
          <select v-model="currentShift" data-testid="current-shift">
            <option v-for="shift in allShifts" :key="shift" :value="shift">{{ shift }}</option>
          </select>
        </label>
        <span v-if="errorMessage" class="error-text" data-testid="error">{{ errorMessage }}</span>
      </div>
      <p v-if="notice" class="takeover-summary" data-testid="notice">
        <span class="takeover-chip">{{ notice }}</span>
      </p>
      <p class="takeover-summary" v-if="task">
        <span class="takeover-chip">任务 {{ task.关联任务 }}</span>
        <span class="takeover-chip">已采纳分段 {{ task.已采纳分段数 }}</span>
        <span class="takeover-chip">未采纳回执 {{ task.未采纳回执数 }}</span>
        <span data-testid="open-shifts">
          仍可提交班次：
          {{ task.仍可提交班次.length ? task.仍可提交班次.join('、') : '无（全部已确认）' }}
        </span>
      </p>
    </div>

    <template v-if="task">
      <article
        v-for="view in task.接班单"
        :key="view.接班单.接班单编号"
        class="takeover-ticket"
        :data-testid="`ticket-${view.接班单.接班单编号}`"
      >
        <div class="takeover-ticket-head">
          <div>
            <strong>{{ view.接班单.接班单编号 }}</strong>
            <div class="takeover-seg-meta">
              任务 {{ view.接班单.关联任务 }} · 版本 {{ view.接班单.关联版本 }} ·
              {{ view.接班单.转出班次 }} → {{ view.接班单.接手班次 }} ·
              已确认 {{ confirmedCount(view) }}/{{ view.分段.length }} ·
              状态 {{ view.接班单.status }} · 分段范围 {{ view.接班单.分段范围 }}
            </div>
          </div>
          <div class="takeover-claim" v-if="view.接班单.status === '待认领'">
            <select v-model="claimPermission" data-testid="claim-permission">
              <option value="接班编辑">接班编辑</option>
              <option value="只读查询">只读查询</option>
            </select>
            <button class="btn primary" type="button" data-testid="claim-ticket" @click="claim(view)">
              以{{ currentShift }}认领接班单
            </button>
          </div>
        </div>

        <div class="takeover-flow">
          <section class="takeover-side" :data-testid="`side-out-${view.接班单.接班单编号}`">
            <h4>{{ view.接班单.转出班次 }}（原班）· {{ view.转出班次.分段.length }} 段</h4>
            <div v-if="!view.转出班次.分段.length" class="takeover-empty">原班没有保留分段</div>
            <TakeoverSegmentCard
              v-for="segment in view.转出班次.分段"
              :key="segment.分段编号"
              :segment="segment"
              :ticket="view.接班单.接班单编号"
              :shifts="[view.接班单.转出班次, view.接班单.接手班次]"
              :default-shift="currentShift"
              @submit="onSubmit"
            />
          </section>

          <section class="takeover-side" :data-testid="`side-in-${view.接班单.接班单编号}`">
            <h4>{{ view.接班单.接手班次 }}（接手）· {{ view.接手班次.分段.length }} 段</h4>
            <div v-if="!view.接手班次.分段.length" class="takeover-empty">接手班次暂无可续办分段</div>
            <TakeoverSegmentCard
              v-for="segment in view.接手班次.分段"
              :key="segment.分段编号"
              :segment="segment"
              :ticket="view.接班单.接班单编号"
              :shifts="[view.接班单.转出班次, view.接班单.接手班次]"
              :default-shift="currentShift"
              @submit="onSubmit"
            />
          </section>
        </div>
      </article>

      <p v-if="!task.接班单.length" class="takeover-empty">该任务没有接班单</p>
    </template>

    <section class="takeover-panel" v-if="source">
      <div class="takeover-head">
        <h3 style="margin: 0; font-size: 14px">版本 {{ source.版本编号 }} · 正文来源核对</h3>
        <span class="takeover-chip">关联任务 {{ source.关联任务 ?? '—' }}</span>
      </div>
      <VersionSourceTable :rows="source.采用分段" />
    </section>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import {
  claimTicket,
  getTaskHandover,
  getTicketView,
  getVersionSource,
  submitSegmentReceipt,
} from '@/api/takeover'
import type { SegmentRow, TaskView, TicketView, VersionSource } from '@/api/takeover'
import TakeoverSegmentCard from '@/components/TakeoverSegmentCard.vue'
import VersionSourceTable from '@/components/VersionSourceTable.vue'

const route = useRoute()
const taskId = ref('T1')
const ticketCode = ref('')
const versionCode = ref('')
const task = ref<TaskView | null>(null)
const source = ref<VersionSource | null>(null)
const errorMessage = ref('')
const notice = ref('')
const currentShift = ref('乙班')
const claimPermission = ref('接班编辑')

const allShifts = ['甲班', '乙班', '丙班', '丁班']

const confirmedById = computed(() => {
  const map: Record<string, number> = {}
  for (const segment of task.value?.分段 ?? []) {
    if (segment.分段状态 === '已确认') map[segment.关联接班单] = (map[segment.关联接班单] ?? 0) + 1
  }
  return map
})

function confirmedCount(view: TicketView): number {
  return confirmedById.value[view.接班单.接班单编号] ?? 0
}

async function reloadAll() {
  errorMessage.value = ''
  try {
    const ticket = ticketCode.value.trim()
    let taskCode = taskId.value.trim() || 'T1'
    if (ticket) {
      // 用接班单反查所属任务，保证两班打开的是同一张单。
      const view = await getTicketView(ticket)
      taskCode = view.接班单.关联任务
    }
    task.value = await getTaskHandover(taskCode)
    const code = versionCode.value.trim() || defaultVersion()
    source.value = code ? await getVersionSource(code) : null
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '交接状态读取失败'
    task.value = null
    source.value = null
  }
}

function defaultVersion(): string {
  return task.value?.接班单?.[0]?.接班单.关联版本 ?? ''
}

async function claim(view: TicketView) {
  errorMessage.value = ''
  notice.value = ''
  try {
    const result = await claimTicket(
      view.接班单.接班单编号, currentShift.value, claimPermission.value, currentShift.value)
    notice.value = result.message
    versionCode.value = view.接班单.关联版本
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '认领失败'
  }
}

async function onSubmit(payload: {
  ticket: string
  segment: SegmentRow
  shift: string
  round: string
  text: string
  channel: string
}) {
  errorMessage.value = ''
  notice.value = ''
  try {
    const result = await submitSegmentReceipt(payload.ticket, {
      segment: payload.segment.分段编号,
      shift: payload.shift,
      round: payload.round,
      text: payload.text,
      channel: payload.channel || payload.segment.声道号,
    })
    notice.value = result.message
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '回执提交失败'
  }
}

watch(
  () => route.query,
  (query) => {
    if (query.task) taskId.value = String(query.task)
    if (query.version) versionCode.value = String(query.version)
    void reloadAll()
  },
)

onMounted(() => {
  if (route.query.task) taskId.value = String(route.query.task)
  if (route.query.version) versionCode.value = String(route.query.version)
  void reloadAll()
})
</script>
