<template>
  <section class="recheck-panel" data-testid="recheck-panel">
    <header class="recheck-head">
      <div>
        <h3>外队复勘凭证与交接</h3>
        <p class="page-desc">
          凭证绑定项目、合作机构和授权区块；同名地点不等于同一区块。撤权后原队不得再发起新的调查写入。
        </p>
      </div>
      <button class="btn" type="button" data-testid="recheck-refresh" @click="refresh">刷新</button>
    </header>

    <div v-if="message" class="recheck-message" :class="{ error: hasError }" data-testid="recheck-message">
      {{ message }}
    </div>

    <div class="recheck-grid">
      <article class="recheck-card">
        <h4>发放凭证</h4>
        <form class="recheck-form" @submit.prevent="submitIssue">
          <label v-for="field in issueFields" :key="field" class="create-field">
            <span>{{ field }}</span>
            <input v-model="issueValues[field]" :data-testid="`issue-${field}`" required />
          </label>
          <button class="btn primary" type="submit" data-testid="issue-submit" :disabled="busy">发放</button>
        </form>
      </article>

      <article class="recheck-card">
        <h4>撤回 / 换班</h4>
        <form class="recheck-form" @submit.prevent="submitRevoke">
          <label class="create-field">
            <span>复勘凭证号</span>
            <input v-model="revokeValues.credential" data-testid="revoke-credential" required />
          </label>
          <label class="create-field">
            <span>接办队凭证号（可空，自动找同区块另一队）</span>
            <input v-model="revokeValues.successor" data-testid="revoke-successor" />
          </label>
          <button class="btn primary" type="submit" data-testid="revoke-submit" :disabled="busy">有效撤回</button>
        </form>
      </article>
    </div>

    <table class="data-table" data-testid="recheck-credentials">
      <thead>
        <tr>
          <th>凭证号</th><th>项目</th><th>机构</th><th>调查人</th><th>授权区块</th><th>状态</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in credentials" :key="row.凭证号" :data-testid="`credential-${row.凭证号}`">
          <td>{{ row.凭证号 }}</td>
          <td>{{ row.项目编号 }}</td>
          <td>{{ row.合作机构 }}</td>
          <td>{{ row.调查人 }}</td>
          <td>{{ row.授权区块 }}</td>
          <td>{{ row.status }}</td>
        </tr>
        <tr v-if="!credentials.length">
          <td colspan="6" class="empty-state">暂无复勘凭证</td>
        </tr>
      </tbody>
    </table>

    <article class="recheck-card">
      <h4>按样线核对接办</h4>
      <form class="recheck-form" @submit.prevent="lookupRound">
        <label v-for="field in roundFields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="roundValues[field]" :data-testid="`round-${field}`" />
        </label>
        <button class="btn" type="submit" data-testid="round-lookup" :disabled="busy">核对本轮</button>
      </form>

      <div v-if="round" class="round-result" data-testid="round-result">
        <p>
          <strong>有效签认：</strong>
          <span v-if="round.effective_signoff" data-testid="round-signoff">
            {{ round.effective_signoff.签认机构 }}（回执 {{ round.effective_signoff.回执号 }}）
          </span>
          <span v-else data-testid="round-signoff">暂无</span>
        </p>
        <p>
          <strong>可进入下一轮复查：</strong>
          <span>{{ round.next_round_ready ? '是' : '否' }}</span>
        </p>
        <table v-if="round.in_transit_handlers.length" class="data-table" data-testid="round-in-transit">
          <thead>
            <tr><th>回执号</th><th>原队</th><th>补件接办人</th><th>材料</th><th>状态</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in round.in_transit_handlers" :key="item.receipt_no">
              <td>{{ item.receipt_no }}</td>
              <td>{{ item.origin_institution }}</td>
              <td>{{ item.handler ?? '待指定' }}</td>
              <td>{{ item.material }}</td>
              <td>{{ item.status }}</td>
              <td>
                <button
                  v-if="handlerCredential(item.handler)"
                  class="link"
                  type="button"
                  data-testid="handover-submit"
                  :disabled="busy"
                  @click="handover(item.receipt_no, handlerCredential(item.handler)!)"
                >
                  接办补齐
                </button>
                <span v-else class="page-desc">待接办队发凭证</span>
              </td>
            </tr>
          </tbody>
        </table>
        <p v-else class="page-desc">本轮没有在途成果需要补件。</p>
      </div>
    </article>

    <table class="data-table" data-testid="recheck-receipts">
      <thead>
        <tr>
          <th>回执号</th><th>样线</th><th>轮次</th><th>机构</th><th>受理结果</th><th>签认状态</th>
          <th>补件接办人</th><th>复查轮次</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in receipts" :key="row.回执号" :data-testid="`receipt-${row.回执号}`">
          <td>{{ row.回执号 }}</td>
          <td>{{ row.样线编号 }}</td>
          <td>{{ row.轮次 }}</td>
          <td>{{ row.调查机构 }}</td>
          <td>{{ row.受理结果 }}</td>
          <td>{{ row.签认状态 }}</td>
          <td>{{ row.补件接办人 || '—' }}</td>
          <td>{{ row.复查轮次 }}</td>
        </tr>
        <tr v-if="!receipts.length">
          <td colspan="8" class="empty-state">暂无复勘回执</td>
        </tr>
      </tbody>
    </table>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  completeRecheckHandover,
  issueRecheckCredential,
  listRecheckCredentials,
  listRecheckReceipts,
  loadRecheckRound,
  revokeRecheckCredential,
} from '@/api/backend-service'

const issueFields = ['项目编号', '区域代码', '区域名称', '合作机构', '调查人']
const DEFAULT_ROUND = { 项目编号: 'DEMO-P-01', 区域代码: 'DEMO-NR-01', 轮次: '1' }
const roundFields = ['项目编号', '区域代码', '样线编号', '轮次']

const credentials = ref<any[]>([])
const receipts = ref<any[]>([])
const round = ref<any | null>(null)
const message = ref('')
const hasError = ref(false)
const busy = ref(false)

const issueValues = ref<Record<string, string>>(Object.fromEntries(issueFields.map((field) => [field, ''])))
const revokeValues = ref({ credential: '', successor: '' })
const roundValues = ref<Record<string, string>>({
  ...DEFAULT_ROUND,
  样线编号: '',
})

function flash(text: string, error = false) {
  message.value = text
  hasError.value = error
}

async function refresh() {
  try {
    const [credentialPayload, receiptPayload] = await Promise.all([
      listRecheckCredentials(),
      listRecheckReceipts(),
    ])
    credentials.value = credentialPayload.items
    receipts.value = receiptPayload.items
  } catch (error) {
    flash(error instanceof Error ? error.message : '复勘数据读取失败', true)
  }
}

async function submitIssue() {
  busy.value = true
  try {
    const payload = await issueRecheckCredential(issueValues.value)
    if (!payload.ok) throw new Error(payload.error ?? '发放失败')
    flash(`已发放凭证 ${payload.credential.凭证号}`)
    await refresh()
  } catch (error) {
    flash(error instanceof Error ? error.message : '发放失败', true)
  } finally {
    busy.value = false
  }
}

async function submitRevoke() {
  busy.value = true
  try {
    const payload = await revokeRecheckCredential(
      revokeValues.value.credential.trim(),
      revokeValues.value.successor.trim() || undefined,
    )
    if (!payload.ok) throw new Error(payload.error ?? '撤回失败')
    flash(payload.message)
    await refresh()
  } catch (error) {
    flash(error instanceof Error ? error.message : '撤回失败', true)
  } finally {
    busy.value = false
  }
}

async function lookupRound() {
  busy.value = true
  try {
    round.value = await loadRecheckRound(
      roundValues.value['项目编号'],
      roundValues.value['区域代码'],
      roundValues.value['样线编号'],
      Number(roundValues.value['轮次'] || 1),
    )
    if (!round.value.receipts?.length) flash('该样线本轮还没有复勘回执', true)
    else flash('已核对本轮签认与在途成果')
  } catch (error) {
    flash(error instanceof Error ? error.message : '核对失败', true)
  } finally {
    busy.value = false
  }
}

function handlerCredential(handler: string | null): string | null {
  if (!handler) return null
  const active = credentials.value.find(
    (row) => row.合作机构 === handler && row.status === '有效',
  )
  return active ? active.凭证号 : null
}

async function handover(receiptNo: string, credentialNo: string) {
  busy.value = true
  try {
    const payload = await completeRecheckHandover(receiptNo, credentialNo)
    if (!payload.ok) throw new Error(payload.error ?? '接办失败')
    flash(payload.message)
    await Promise.all([refresh(), lookupRound()])
  } catch (error) {
    flash(error instanceof Error ? error.message : '接办失败', true)
  } finally {
    busy.value = false
  }
}

onMounted(refresh)
</script>
