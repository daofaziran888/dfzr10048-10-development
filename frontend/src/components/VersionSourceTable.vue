<template>
  <table class="source-table" data-testid="version-source">
    <thead>
      <tr>
        <th>分段</th><th>执行轮次</th><th>文本来源</th><th>采纳回执</th>
        <th>写入次数</th><th>原片/声道</th><th>回执轨迹</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="row in rows" :key="row.分段编号" :data-testid="`source-${row.分段编号}`">
        <td>{{ row.分段编号 }}</td>
        <td>
          <span :class="row.执行轮次 === row.实际执行轮次 ? 'source-ok' : 'source-bad'">
            {{ row.执行轮次 }}
          </span>
        </td>
        <td>{{ row.文本来源 ?? '—' }}</td>
        <td>{{ row.采纳回执 ?? '—' }}</td>
        <td>{{ row.写入次数 ?? '—' }}</td>
        <td>{{ row.原片标识 ?? '—' }} / {{ row.声道号 ?? '—' }}</td>
        <td>
          <div v-for="receipt in row.回执" :key="receipt.回执编号" class="takeover-receipt">
            {{ receipt.提交班次 }}/{{ receipt.执行轮次 }} · {{ receipt.采纳结论 }}
          </div>
        </td>
      </tr>
      <tr v-if="!rows.length">
        <td colspan="7" class="empty-state">该版本还没有登记采用分段</td>
      </tr>
    </tbody>
  </table>
</template>

<script setup lang="ts">
import type { VersionSourceRow } from '@/api/takeover'

defineProps<{ rows: VersionSourceRow[] }>()
</script>
