<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, yuan } from '../services'

type Entry = { seq:number; attempt_id:string; run_id:string; screen:string; kind:string; asset:string|null;
  fixture:boolean; max_fen:number; outcome:string; created:string|null; actual_fen:number|null;
  provider_name:string|null; model_name:string|null; provider_request:string|null; bill_line:string|null; settled:string|null }
type Report = { email:string; limitFen:number; availableFen:number; heldFen:number; spentFen:number;
  entries:Entry[]; next:number|null }
const props=defineProps<{adminRequest?: <T>(path:string,method?:string,body?:unknown)=>Promise<T>}>()
const report=ref<Report>(), email=ref(''), limit=ref<number>(), actual=ref<number>(), bill=ref('')
const target=ref<Entry>(), busy=ref(false), error=ref(''), notice=ref('')
const kinds:Record<string,string>={analysis:'界面分析',generation:'资产生成',review:'视觉复核'}
const outcomes:Record<string,string>={submitted:'请求已提交',returned:'已响应 · 待对账',failed:'调用失败 · 待对账',uncertain:'结果待核实'}
function date(value:string|null){return value?new Date(value).toLocaleString('zh-CN',{hour12:false}):'历史时间未记录'}
async function load(address:string,more=false) {
  const params=new URLSearchParams()
  if(more && report.value?.next)params.set('before',String(report.value.next))
  let result:Report
  if(props.adminRequest){
    params.set('email',address)
    result=await props.adminRequest<Report>('billing?'+params)
  }else result=await api<Report>('/account/billing?'+params)
  if(more && report.value)result.entries=[...report.value.entries,...result.entries]
  report.value=result
  limit.value=result.limitFen/100
}
async function act(fn:()=>Promise<void>){
  if(busy.value)return
  busy.value=true;error.value='';notice.value=''
  try{await fn()}catch(e){error.value=(e as Error).message}finally{busy.value=false}
}
function lookup(){
  act(async()=>{target.value=undefined;report.value=undefined;await load(email.value.trim())})
}
function refresh(){
  act(async()=>{target.value=undefined;await load(report.value?.email??'')})
}
function changeLimit(){
  act(async()=>{
    const r=report.value!
    await props.adminRequest!('billing/quota','PUT',{email:r.email,previousFen:r.limitFen,limitFen:Math.round(limit.value!*100)})
    await load(r.email);notice.value='账号额度已保存。'
  })
}
function startSettlement(row:Entry){
  target.value=row;actual.value=undefined;bill.value='';error.value='';notice.value=''
}
function settle(){
  act(async()=>{
    await props.adminRequest!('billing/attempts/'+target.value!.attempt_id+'/settle','POST',
      {actualFen:Math.round(actual.value!*100),billLine:bill.value.trim()})
    target.value=undefined;await load(report.value!.email);notice.value='已按账单结算。'
  })
}
onMounted(()=>{if(!props.adminRequest)refresh()})
</script>
<template>
  <component :is="adminRequest?'div':'main'" class="billing" :class="{member:!adminRequest}">
    <h1 v-if="!adminRequest">个人中心</h1>
    <form v-if="adminRequest" class="card lookup" @submit.prevent="lookup"><label>账户邮箱<input class="input" type="email" v-model.trim="email" required></label><button class="primary" :disabled="busy">查询台账</button></form>
    <p v-if="error" role="alert" class="error-line">{{error}} <button v-if="!adminRequest" type="button" class="plain" @click="refresh">重新加载</button></p>
    <p v-if="notice" role="status">{{notice}}</p>
    <template v-if="report">
      <section class="card identity"><div><h2>账户信息</h2><p>{{report.email}}</p></div><button class="neutral" :disabled="busy" @click="refresh">刷新</button></section>
      <div class="columns">
        <section class="card"><h2>可用额度</h2><strong class="balance">{{yuan(report.availableFen)}}</strong><dl><div><dt>账号上限</dt><dd>{{yuan(report.limitFen)}}</dd></div><div><dt>预留中</dt><dd>{{yuan(report.heldFen)}}</dd></div><div><dt>已结算</dt><dd>{{yuan(report.spentFen)}}</dd></div></dl>
          <form v-if="adminRequest" @submit.prevent="changeLimit"><label>账号总上限（元）<input type="number" class="input" min="0" max="1000000" step=".01" v-model.number="limit" required></label><button class="neutral" :disabled="busy">保存额度</button></form>
        </section>
        <section class="card"><h2>使用帮助</h2><p>同一账号下的项目共享额度。每次模型调用先按单次上限预留，核对供应商账单后，按实际金额结算。</p><p>结果待核实时继续保留额度。需要调整账号上限或核查账目，请联系管理员并提供调用编号。</p></section>
      </div>
      <section class="card"><h2>任务消耗记录</h2><p v-if="!report.entries.length">暂无调用记录。</p>
        <div v-else class="scroll"><table><thead><tr><th>任务 / 调用</th><th>时间</th><th>状态</th><th>预留上限</th><th>实扣</th></tr></thead><tbody>
          <tr v-for="row in report.entries" :key="row.seq"><td><span v-if="adminRequest">{{row.screen}}</span><RouterLink v-else :to="'/tasks/'+row.run_id">{{row.screen}}</RouterLink><small>{{kinds[row.kind]??row.kind}} {{row.asset}}</small>
            <details><summary>调用详情</summary><small>调用编号 {{row.attempt_id}}</small><small v-if="row.provider_name">{{row.provider_name}} {{row.model_name}}</small><small v-if="row.provider_request">供应商请求 {{row.provider_request}}</small><small v-if="row.bill_line">账单行 {{row.bill_line}}</small><small v-if="row.settled">结算于 {{date(row.settled)}}</small></details></td>
            <td>{{date(row.created)}}</td><td>{{row.fixture?'测试调用':row.actual_fen!==null?'已结算':outcomes[row.outcome]}}</td><td>{{row.fixture?'—':yuan(row.max_fen)}}</td>
            <td>{{row.actual_fen===null?'—':yuan(row.actual_fen)}} <button v-if="adminRequest && !row.fixture && row.actual_fen===null && row.outcome!=='submitted'" class="plain" :disabled="busy" @click="startSettlement(row)">录入账单</button></td></tr>
        </tbody></table></div>
        <button v-if="report.next" class="neutral" :disabled="busy" @click="act(()=>load(report!.email,true))">加载更早记录</button>
        <form v-if="target" class="settlement" @submit.prevent="settle"><h3>核对 {{target.screen}} · {{kinds[target.kind]}}</h3><small>调用编号 {{target.attempt_id}}</small><label>供应商账单行唯一编号<input class="input" v-model.trim="bill" maxlength="160" required></label>
          <label>账单实扣（元）<input class="input" v-model.number="actual" type="number" min="0" max="1000000" step=".01" required></label>
          <div><button class="primary" :disabled="busy">确认结算</button> <button type="button" class="neutral" :disabled="busy" @click="target=undefined">取消</button></div>
        </form>
      </section>
    </template>
  </component>
</template>
<style scoped>
.billing{min-width:0;width:100%;display:grid;align-content:start;gap:18px}.member{max-width:1500px;margin-inline:auto;padding:36px clamp(18px,3vw,48px)}.billing h1{margin:2px 0 9px}.billing .card{padding:22px;margin:0;min-width:0}.billing h2{padding:0;border:0;margin:0 0 12px}.billing p{line-height:1.65;color:#596678;margin:6px 0}.columns{display:grid;grid-template-columns:1fr 1fr;gap:18px}.identity,.lookup{display:flex;align-items:center;justify-content:space-between;gap:12px}.billing form label{display:grid;gap:6px;font-size:14px}.billing .lookup{justify-content:flex-start;align-items:end}.balance{font-size:30px}.billing dl{display:flex;gap:20px;flex-wrap:wrap;margin:14px 0 0}.billing dt,.billing small{font-size:13px;color:var(--muted)}.billing dd{margin:3px 0}.billing table{min-width:590px;width:100%;border-collapse:collapse;text-align:left;font-size:14px}.billing th,.billing td{padding:10px 6px;border-bottom:1px solid var(--line);overflow-wrap:anywhere}.billing small{display:block}.billing summary{cursor:pointer;color:var(--brand-strong);font-size:13px}.scroll{overflow-x:auto}.settlement{padding:14px;background:#f5f5fb;border-radius:9px}.billing .card form{display:grid;gap:12px;max-width:460px;margin-top:15px}.billing .card form>button{justify-self:start}@media(max-width:800px){.columns{grid-template-columns:1fr}.member{padding:22px 12px}.billing .card{padding:15px}}
</style>
