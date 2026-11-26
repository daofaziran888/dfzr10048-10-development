<template>
  <div class="takeover-seg" :data-testid="`seg-${segment.分段编号}`">
    <div class="takeover-seg-line">
      <span>
        <strong>{{ segment.分段编号 }}</strong> · {{ segment.起止毫秒 }}ms
      </span>
      <span :class="`takeover-state-${segment.分段状态}`">{{ segment.分段状态 }}</span>
    </div>
    <div class="takeover-seg-meta">
      归属 {{ segment.归属班次 }} · 执行轮次 {{ segment.执行轮次 }} ·
      原片 {{ segment.原片标识 }} / 声道 {{ segment.声道号 }}
    </div>
    <div class="takeover-seg-meta">
      可提交 {{ segment.可提交班次 }} · 正文{{ segment.正文是否采纳 }}
      <template v-if="segment.采纳版本 !== '-'"> · 采纳版本 {{ segment.采纳版本 }}</template>
    </div>
    <div v-if="segment.文本来源 !== '-'" class="takeover-seg-meta">
      文本来源 {{ segment.文本来源 }} · 写入 {{ segment.写入次数 }} 次
    </div>
    <div v-if="segment.移交前轮次 !== '-'" class="takeover-seg-meta takeover-regress">
      移交前轮次 {{ segment.移交前轮次 }} 已停止写入
    </div>
    <div v-if="segment.回执.length" class="takeover-receipts">
      <div
        v-for="receipt in segment.回执"
        :key="receipt.回执编号"
        class="takeover-receipt"
        :class="{ 'takeover-regress': receipt.采纳结论 !== '已采纳' }"
      >
        {{ receipt.回执编号 }} · {{ receipt.提交班次 }}/{{ receipt.执行轮次 }} ·
        {{ receipt.采纳结论 }}<template v-if="receipt.拒绝原因 !== '-'">（{{ receipt.拒绝原因 }}）</template>
      </div>
    </div>
    <form
      v-if="segment.分段状态 !== '已确认'"
      class="takeover-claim"
      style="margin-top: 6px"
      @submit.prevent="emitSubmit"
    >
      <select v-model="shift" :data-testid="`shift-${segment.分段编号}`">
        <option v-for="option in shifts" :key="option" :value="option">{{ option }}</option>
      </select>
      <input
        v-model="text"
        :data-testid="`text-${segment.分段编号}`"
        placeholder="续办文字"
      />
      <input
        v-model="channel"
        :data-testid="`channel-${segment.分段编号}`"
        placeholder="声道"
        style="width: 60px"
      />
      <button class="btn" type="submit" :data-testid="`submit-${segment.分段编号}`">提交回执</button>
    </form>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import type { SegmentRow } from '@/api/takeover'

const props = defineProps<{
  segment: SegmentRow
  ticket: string
  shifts: string[]
  defaultShift: string
}>()

const emit = defineEmits<{
  submit: [
    payload: {
      ticket: string
      segment: SegmentRow
      shift: string
      round: string
      text: string
      channel: string
    },
  ]
}>()

const shift = ref(props.defaultShift)
const text = ref('')
const channel = ref(props.segment.声道号)
const round = computed(() =>
  props.segment.可提交执行轮次 !== '-' ? props.segment.可提交执行轮次 : props.segment.执行轮次,
)

watch(
  () => props.defaultShift,
  (value) => {
    shift.value = value
  },
)

function emitSubmit() {
  emit('submit', {
    ticket: props.ticket,
    segment: props.segment,
    shift: shift.value,
    round: round.value,
    text: text.value,
    channel: channel.value,
  })
  text.value = ''
}
</script>
