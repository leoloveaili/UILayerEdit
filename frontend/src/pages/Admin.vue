<script setup lang="ts">
import Billing from './Billing.vue'
import { ref, reactive, computed, onMounted } from 'vue'
import { ArrowLeft, Database, KeyRound, Layers3, LogOut, RefreshCw, Users, ShieldCheck, UserRound } from 'lucide-vue-next'

type Provider = { enabled:boolean; kind:'ark'|'compatible'; base_url:string; image_api:'seedream'|'edits'; video:string; vision:string|null; image:string|null; analysis_cost:number|null; image_cost:number|null; review_cost:number|null }
type Overview = {
  counts:{users:number;projects:number;runs:number;jobs:number}; source:string; provider:Provider|null
  runs:{id:string;project:string;name:string;status:string}[]
  jobs:{id:number;screen:string;kind:string;status:string}[]; queue:{status:string;total:number}[]
  projects:{id:string;name:string;owner:string|null;runs:number}[]; accounts:{email:string;created:string;activated:boolean}[]
}
type UguiStructure = {
  fixedLayout:boolean; imagePrefix:string; textPrefix:string; canvasMode:'expand'|'width'|'height'
  fontScale:number; projectTmpFont:string
}
type UguiExport = { includePreview:boolean; includeGuides:boolean }
type Rules = { revision:number; splitting:string; generation:string; structure:UguiStructure; export:UguiExport }
type SkillDocuments = Record<'splitting'|'structure'|'export',string>
type AdminSession = {admin:{username:string}|null}
const sections = [{name:'运行概览', icon:Database}, {name:'模型接入', icon:KeyRound}, {name:'Skill 规则', icon:Layers3}, {name:'用户目录', icon:Users}, {name:'费用台账', icon:Database}, {name:'管理员账号', icon:UserRound}]
const tab=ref('运行概览'), admin=ref<AdminSession['admin']>(null), busy=ref(false), checkingSession=ref(true)
const loginForm=reactive({username:'admin',password:''})
const credentials=reactive({username:'',currentPassword:'',newPassword:''})
const data = ref<Overview>(), key = ref(''), email = ref(''), error = ref(''), notice = ref('')
const arkUrl='https://ark.cn-beijing.volces.com/api/v3'
const imageIds=['Doubao-Seedream-5-5','Doubao-Seedream-5.0-pro','Doubao-Seedream-5.0-lite','Doubao-Seedream-4.5']
const videoIds=['Doubao-Seedance-2.0-fast','Doubao-Seedance-2.0','Doubao-Seedance-2.0-mini','Doubao-Seedance-2.5']
const model = reactive({kind:'ark', base_url:arkUrl, image_api:'seedream', video:'', vision:'',image:'',analysis_cost:null as number|null,image_cost:null as number|null,review_cost:null as number|null})
const draft = ref<Rules>(), skillDocuments = ref<SkillDocuments>(), history = ref<{revision:number;created:string}[]>([])
const active = ref(0), selected = ref(0), confirmDisable = ref(false)
const owners = reactive<Record<string,string>>({})
const metrics = computed(() => data.value ? [['已建档用户',data.value.counts.users],['项目',data.value.counts.projects],['整屏任务',data.value.counts.runs],['队列任务',data.value.counts.jobs]] : [])
const sources:Record<string,string>={database:'管理后台',environment:'服务端环境变量',none:'未配置'}
const statuses:Record<string,string>={unavailable:'模型未配置',analyzing:'分析中',awaiting_confirmation:'待确认',producing:'生成中',regenerating:'重做中',completed:'已完成',partial:'部分完成',queued:'排队中',working:'执行中',done:'已完成',uncertain:'待核实',quota_paused:'额度暂停',cancelled:'已取消',failed:'失败'}
const time = (value:string) => new Date(value).toLocaleString('zh-CN',{hour12:false})
function clearSession() {
  admin.value=null;loginForm.password='';key.value='';email.value='';data.value=undefined;history.value=[]
  credentials.currentPassword='';credentials.newPassword=''
  draft.value=undefined;skillDocuments.value=undefined;notice.value='';error.value='';tab.value='运行概览';confirmDisable.value=false
}
async function api<T>(path:string, method='GET', body?:unknown):Promise<T> {
  const res = await fetch('/api/admin/'+path,{method,cache:'no-store',headers:{'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)})
  if (!res.ok) {
    if(res.status===401 && path!=='auth/login')clearSession()
    const info=await res.json().catch(()=>({}))
    throw new Error(typeof info.detail === 'string' ? info.detail : '管理服务暂不可用。')
  }
  return res.json()
}
async function act(fn:()=>Promise<void>) {
  if(busy.value) return
  busy.value=true;error.value='';notice.value=''
  try { await fn() } catch(e) {error.value=e instanceof Error?e.message:'操作失败。'} finally {busy.value=false}
}
function useSession(session:AdminSession) {
  admin.value=session.admin
  if(session.admin)loginForm.username=credentials.username=session.admin.username
}
onMounted(async()=>{
  await act(async()=>{
    useSession(await api<AdminSession>('auth/session'))
    if(admin.value)await refresh()
  })
  checkingSession.value=false
})
function login() {
  act(async()=>{
    try {
      useSession(await api<AdminSession>('auth/login','POST',loginForm))
      await refresh()
    } finally { loginForm.password='' }
  })
}
function logout() {
  act(async()=>{await api('auth/logout','POST');clearSession()})
}
function saveCredentials() {
  act(async()=>{
    useSession(await api<AdminSession>('auth/credentials','PUT',{
      username:credentials.username,currentPassword:credentials.currentPassword,
      ...(credentials.newPassword?{newPassword:credentials.newPassword}:{}),
    }))
    credentials.currentPassword=''
    credentials.newPassword=''
    notice.value='管理员账号设置已保存。'
  })
}
async function refresh() {
  data.value=await api<Overview>('overview')
  const p=data.value.provider
  Object.assign(model,{kind:p?.kind??'ark',base_url:p?.base_url??arkUrl,image_api:p?.image_api??'seedream',video:p?.video??'',vision:p?.vision??'',image:p?.image??'doubao-seedream-5-5-261028',analysis_cost:p?.analysis_cost??null,image_cost:p?.image_cost??null,review_cost:p?.review_cost??null})
}
async function loadRules() {
  const s=await api<{active:Rules;history:{revision:number;created:string}[];modules:SkillDocuments}>('skill')
  draft.value=s.active;skillDocuments.value=s.modules
  active.value=s.active.revision;selected.value=active.value;history.value=s.history
}
function openTab(name:string) {
  act(async()=>{
    key.value='';confirmDisable.value=false
    credentials.currentPassword='';credentials.newPassword=''
    if(name==='Skill 规则')await loadRules()
    else if(name==='管理员账号')credentials.username=admin.value?.username??''
    else await refresh()
    tab.value=name
  })
}
function checkout() {
  act(async()=>{draft.value=await api<Rules>('skill/'+selected.value)})
}
function publish() {
  act(async()=>{
    const rules=draft.value
    if(!rules)return
    await api('skill','POST',{base:active.value,splitting:rules.splitting,generation:rules.generation,
      structure:rules.structure,export:rules.export})
    await loadRules()
    notice.value='规则已发布。接下来的新任务和 Unity 下载会读取新配置。'
  })
}
const keepKey=computed(()=>{
  const saved=data.value?.provider
  return !!saved?.enabled && data.value?.source==='database' && model.kind===saved.kind &&
    model.base_url.replace(/\/+$/,'')===saved.base_url
})
function changeProvider(){
  key.value=''
  const ark=model.kind==='ark'
  Object.assign(model,{base_url:ark?arkUrl:'',image_api:ark?'seedream':'edits',vision:'',
    image:ark?'doubao-seedream-5-5-261028':'',video:''})
}
function save() {
  act(async()=>{await api('provider','PUT',{...model,...(key.value?{key:key.value}:{})});key.value='';await refresh();notice.value='配置已保存，将用于后续任务。供应商连通性需通过实际调用验证。'})
}
function disable() {
  act(async()=>{await api('provider','DELETE');key.value='';confirmDisable.value=false;await refresh();notice.value='已停用并移除数据库密钥。在途任务可能继续完成。'})
}
function assign(id:string) {
  act(async()=>{await api('projects/'+id+'/assign','POST',{email:owners[id]?.trim()});delete owners[id];await refresh();notice.value='项目归属已保存。'})
}
function recovery(address:string){
  act(async()=>{const r=await api<{code:string}>('accounts/recovery','POST',{email:address});notice.value=address+' 的一次性凭证（15 分钟内有效）：'+r.code})
}
function addAccount() {
  act(async()=>{await api('accounts','POST',{email:email.value.trim()});email.value='';await refresh();notice.value='用户已建档。'})
}
</script>
<template>
  <div class="ops">
    <header><RouterLink to="/studio" class="brand"><span class="brand-g">G</span>Game UI Studio</RouterLink><span class="ops-label">运营后台</span><button v-if="admin" class="plain" :disabled="busy" @click="logout"><LogOut :size="16"/>退出</button></header>
    <main v-if="checkingSession" class="ops-login card"><p role="status">正在检查管理员会话…</p></main>
    <main v-else-if="!admin" class="ops-login card">
      <ShieldCheck :size="32"/><h1>管理员登录</h1>
      <form @submit.prevent="login">
        <label>管理员账号<input class="input" v-model.trim="loginForm.username" autocomplete="username" maxlength="64" required></label>
        <label>管理员密码<input class="input" type="password" v-model="loginForm.password" autocomplete="current-password" maxlength="256" required></label>
        <button class="primary" :disabled="busy">{{busy?'正在登录…':'进入管理后台'}}</button>
      </form>
      <p v-if="error" role="alert" class="error-line">{{error}}</p><RouterLink to="/studio"><ArrowLeft :size="14"/> 返回工作台</RouterLink>
    </main>
    <div v-else class="ops-body"><nav aria-label="管理导航"><button v-for="s in sections" :key="s.name" :disabled="busy" :aria-current="tab===s.name?'page':undefined" @click="openTab(s.name)"><component :is="s.icon" :size="18"/>{{s.name}}</button></nav>
    <main><div class="ops-heading"><h1>{{tab}}</h1><button v-if="tab==='运行概览'||tab==='用户目录'" class="neutral" :disabled="busy" @click="act(refresh)"><RefreshCw :size="15"/>刷新</button></div>
      <p v-if="error" role="alert" class="error-line">{{error}}</p><p v-if="notice" role="status" class="ops-notice">{{notice}}</p>
      <Billing v-if="tab==='费用台账'" :admin-request="api"/>
      <section v-if="tab==='管理员账号'" class="card credentials-card">
        <h2>登录凭据</h2>
        <p class="helper">保存后此窗口继续登录，其他管理员会话需要重新登录。</p>
        <form @submit.prevent="saveCredentials">
          <label>新账号<input class="input" v-model.trim="credentials.username" autocomplete="username" maxlength="64" required></label>
          <label>当前密码<input class="input" type="password" v-model="credentials.currentPassword" autocomplete="current-password" maxlength="256" required></label>
          <label>新密码（选填）<input class="input" type="password" v-model="credentials.newPassword" autocomplete="new-password" minlength="6" maxlength="256" placeholder="留空保留当前密码"></label>
          <button class="primary" :disabled="busy">保存管理员账号</button>
        </form>
      </section>
      <template v-if="tab==='运行概览' && data">
        <div class="ops-metrics"><article v-for="m in metrics" :key="m[0]" class="card"><small>{{m[0]}}</small><strong>{{m[1]}}</strong></article></div>
        <section class="card"><h2>执行队列</h2><p v-if="!data.queue.length" class="helper">尚无队列任务。</p><div v-else class="ops-states"><span v-for="q in data.queue" :key="q.status">{{statuses[q.status]||q.status}} · {{q.total}}</span></div>
        <table v-if="data.jobs.length"><caption>最近 40 条队列记录</caption><thead><tr><th>ID</th><th>界面</th><th>任务</th><th>状态</th></tr></thead><tbody><tr v-for="j in data.jobs" :key="j.id"><td>{{j.id}}</td><td>{{j.screen}}</td><td>{{j.kind==='analysis'?'截图分析':'资产生成'}}</td><td>{{statuses[j.status]||j.status}}</td></tr></tbody></table></section>
        <section class="card"><h2>整屏任务</h2><p v-if="!data.runs.length" class="helper">尚无整屏任务。</p><table v-else><caption>最近创建的 40 个任务</caption><thead><tr><th>界面</th><th>项目</th><th>状态</th></tr></thead><tbody><tr v-for="r in data.runs" :key="r.id"><td>{{r.name}}</td><td>{{r.project}}</td><td>{{statuses[r.status]||r.status}}</td></tr></tbody></table></section>
        <section class="card"><h2>项目记录</h2><p v-if="!data.projects.length" class="helper">尚无项目。</p><table v-else><caption>按名称排列，最多 40 条</caption><thead><tr><th>项目</th><th>整屏任务</th><th>所属账号</th></tr></thead><tbody><tr v-for="(p,i) in data.projects" :key="i"><td>{{p.name}}</td><td>{{p.runs}}</td><td><span v-if="p.owner">{{p.owner}}</span><form v-else @submit.prevent="assign(p.id)"><input type="email" v-model="owners[p.id]" aria-label="项目所属账号邮箱" placeholder="已激活账号邮箱" required><button class="neutral" :disabled="busy">确认归属</button></form></td></tr></tbody></table></section>
      </template>
      <section v-if="tab==='模型接入' && data" class="card"><h2>供应商配置</h2>
        <p class="helper">{{data.provider?.enabled?'已启用':'尚未启用'}} · 配置来源为{{sources[data.source]}}。费用上限单位为人民币分。</p>
        <form @submit.prevent="save">
          <label>接口类型<select v-model="model.kind" @change="changeProvider"><option value="ark">火山方舟 Ark</option><option value="compatible">通用 OpenAI 兼容</option></select></label>
          <template v-if="model.kind==='compatible'">
            <label>接口地址<input class="input" type="url" v-model.trim="model.base_url" placeholder="https://…/v1" required @input="key=''"></label>
            <label>参考图接口<select v-model="model.image_api"><option value="edits">OpenAI 图片编辑 · /images/edits</option><option value="seedream">Seedream 参考图 · /images/generations</option></select></label>
          </template>
          <label>API Key<input v-model="key" class="input" type="password" autocomplete="new-password" maxlength="4096" :required="!keepKey" :placeholder="keepKey?'留空保留当前密钥':'输入供应商密钥'"></label>
        <div class="ops-fields"><label>视觉模型 ID<input v-model.trim="model.vision" class="input" list="vision-models" required maxlength="160"></label><label>生图模型 ID<input v-model.trim="model.image" list="image-models" class="input" required maxlength="160"></label></div>
        <template v-if="model.kind==='compatible'">
          <datalist id="vision-models"><option value="your-vision-model"/></datalist>
          <datalist id="image-models"><option v-for="id in imageIds" :key="id" :value="id"/></datalist>
          <label>视频模型 ID（可选，仅保存）<input class="input" list="video-models" v-model.trim="model.video" maxlength="160"></label>
          <datalist id="video-models"><option v-for="id in videoIds" :key="id" :value="id"/></datalist>
        </template>
        <div class="ops-fields"><label>分析上限<input type="number" v-model.number="model.analysis_cost" class="input" min="1" max="100000" required></label><label>生图上限<input type="number" v-model.number="model.image_cost" class="input" min="1" max="100000" required></label><label>审核上限<input type="number" v-model.number="model.review_cost" class="input" min="1" max="100000" required></label></div>
        <div class="ops-actions"><button class="primary" :disabled="busy">保存模型配置</button><button v-if="data.provider?.enabled" type="button" class="neutral" :disabled="busy" @click="confirmDisable=true">停用模型</button></div></form>
        <div v-if="confirmDisable" class="ops-actions"><span>停用会移除已保存的密钥。</span><button class="neutral" :disabled="busy" @click="disable">确认停用</button><button class="plain" @click="confirmDisable=false">取消</button></div>
      </section>
      <section v-if="tab==='Skill 规则' && draft && skillDocuments" class="card"><h2>Skill 规则</h2><p class="helper">当前版本 {{active}}。可载入历史配置，检查后重新发布。</p>
        <form @submit.prevent="publish"><label>载入版本<select v-model.number="selected" @change="checkout" :disabled="busy"><option :value="0">内置规则 · 0</option><option v-for="v in history" :key="v.revision" :value="v.revision">版本 {{v.revision}} · {{time(v.created)}}</option></select></label>
        <fieldset class="skill-module">
          <legend>截图拆分标准</legend>
          <p class="helper">发布后在新任务创建时生效。已创建的任务继续使用创建时的拆分和生图规则。</p>
          <details><summary>查看 Skill 说明</summary><pre>{{skillDocuments.splitting}}</pre></details>
          <label>拆分标准<textarea v-model="draft.splitting" rows="9" maxlength="40000" required/></label>
          <label>独立生图提示<textarea v-model="draft.generation" rows="9" maxlength="40000" required/></label>
        </fieldset>
        <fieldset class="skill-module">
          <legend>UGUI 命名与逻辑结构</legend>
          <p class="helper">下次下载 Unity 包时写入清单，Unity 导入时使用。输入的字体路径须已存在于目标项目中。</p>
          <details><summary>查看 Skill 说明</summary><pre>{{skillDocuments.structure}}</pre></details>
          <div class="ops-fields">
            <label>排列方式<select v-model="draft.structure.fixedLayout"><option :value="false">按测量推断布局组</option><option :value="true">固定坐标</option></select></label>
            <label>画布匹配<select v-model="draft.structure.canvasMode"><option value="expand">保持全画面可见</option><option value="width">匹配宽度</option><option value="height">匹配高度</option></select></label>
          </div>
          <div class="ops-fields">
            <label>默认图片节点前缀<input v-model="draft.structure.imagePrefix" class="input" required pattern="[A-Za-z][A-Za-z0-9]{0,15}" maxlength="16"></label>
            <label>默认文字节点前缀<input v-model="draft.structure.textPrefix" class="input" required pattern="[A-Za-z][A-Za-z0-9]{0,15}" maxlength="16"></label>
            <label>Unity 字号倍率<input v-model.number="draft.structure.fontScale" class="input" type="number" min="0.75" max="1.25" step="0.01" required></label>
          </div>
          <label>项目 TMP 字体路径<input v-model="draft.structure.projectTmpFont" class="input" maxlength="240" placeholder="留空使用随包 Noto Serif SC"></label>
        </fieldset>
        <fieldset class="skill-module">
          <legend>UGUI 导出规则</legend>
          <p class="helper">下次下载 Unity 包时生效。PNG、清单、导入器、字体及许可证随包交付。</p>
          <details><summary>查看 Skill 说明</summary><pre>{{skillDocuments.export}}</pre></details>
          <label class="skill-check"><input v-model="draft.export.includePreview" type="checkbox">附带整屏预览</label>
          <label class="skill-check"><input v-model="draft.export.includeGuides" type="checkbox">附带导入说明和层级标准</label>
        </fieldset>
        <button class="primary" :disabled="busy">发布此版本</button></form></section>
      <section v-if="tab==='用户目录' && data" class="card"><h2>已建档用户 · {{data.counts.users}}</h2><p class="helper">统计自助注册与管理员建档的唯一账号。核实身份后可签发凭证，供用户激活账号或重设密码。</p>
        <form @submit.prevent="addAccount"><label>用户邮箱<input v-model="email" class="input" type="email" maxlength="254" required></label><button class="primary" :disabled="busy">创建用户档案</button></form>
        <table v-if="data.accounts.length"><caption>最近 40 个账号</caption><thead><tr><th>邮箱</th><th>建档时间</th><th>状态</th><th>账号恢复</th></tr></thead><tbody><tr v-for="a in data.accounts" :key="a.email"><td>{{a.email}}</td><td>{{time(a.created)}}</td><td>{{a.activated?'已激活':'待激活'}}</td><td><button class="plain" :disabled="busy" @click="recovery(a.email)">签发凭证</button></td></tr></tbody></table>
      </section>
    </main></div>
  </div>
</template>
<style scoped>
.ops{min-height:100vh;background:#f5f6fa}.ops header{height:64px;background:white;display:flex;align-items:center;gap:24px;padding:0 32px;border-bottom:1px solid var(--line)}.ops header button{margin-left:auto}.ops-label{font-weight:650;color:var(--muted);font-size:15px}
.ops-login{max-width:440px;margin:9vh auto;padding:32px;display:grid;gap:15px}.ops-login>svg,.ops nav [aria-current]{color:var(--brand-strong)}.ops h1{font-size:29px}.ops form,.ops label{display:grid;gap:8px}.ops form{gap:17px;margin:16px 0}.ops label{font-size:14px;font-weight:600}.ops form>button{justify-self:start}
.ops-body{display:grid;grid-template-columns:198px minmax(0,1fr);min-height:calc(100vh - 64px)}.ops nav{padding:24px 12px;border-right:1px solid var(--line);background:#fbfbfe}.ops nav button{display:flex;gap:11px;align-items:center;background:none;border:0;border-radius:7px;padding:12px 15px;color:#4b5363;width:100%;margin:4px 0;font-weight:600}.ops nav [aria-current]{background:var(--brand-light)}.ops-body main{padding:32px;width:100%;max-width:1180px;margin-inline:auto}.ops-heading,.ops-actions,.ops-states{display:flex;align-items:center;gap:12px;flex-wrap:wrap}.ops-heading{justify-content:space-between;margin-bottom:24px}.ops-body section,.ops-metrics article{padding:20px;margin-bottom:16px}.ops-metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}.ops-metrics strong{display:block;font-size:30px;margin-top:6px}.ops-metrics small,.ops caption{color:var(--muted)}.ops-fields{display:flex;gap:15px;flex-wrap:wrap}.ops-fields label{flex:1;min-width:115px}.ops textarea{resize:vertical;line-height:1.55}.ops table{border-collapse:collapse;width:100%;text-align:left;font-size:14px;table-layout:fixed}.ops th,.ops td{overflow-wrap:anywhere;padding:10px 6px;border-bottom:1px solid var(--line)}.ops caption{text-align:left;padding:12px 0}.ops-notice{color:#226247;background:#edf7f1;padding:11px}.ops .error-line,.ops-notice{margin-bottom:12px}
@media(max-width:760px){.ops-body{display:block}.ops nav{display:flex;flex-wrap:wrap;padding:6px}.ops nav button{width:auto}.ops-body main{padding:16px}.ops-metrics{grid-template-columns:repeat(2,1fr)}.ops-login{margin:5vh 15px}.ops header{padding-inline:16px}}
.ops-login,.credentials-card{border-radius:20px}.credentials-card{max-width:560px}.ops-login .input,.credentials-card .input{border-radius:11px;min-height:44px}
.skill-module{min-inline-size:0;display:grid;gap:12px;border:1px solid var(--line);border-radius:10px;padding:14px}.skill-module legend{font-weight:700;padding-inline:6px}.skill-module details{font-size:14px}.skill-module pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;line-height:1.6}.ops .skill-check{display:flex;align-items:center;gap:8px}
</style>
