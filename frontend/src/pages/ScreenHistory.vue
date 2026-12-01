<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { Download, Plus } from 'lucide-vue-next'
import { api, states, type PublishedVersion, type RunSummary, type ScreenDetails } from '../services'

const route=useRoute()
const project=String(route.params.id)
const root='/projects/'+project
const screen=ref<ScreenDetails>(), active=ref<RunSummary>()
const versions=ref<PublishedVersion[]>([]), current=ref<PublishedVersion>()
const busy=ref(true), error=ref('')
const versionPath=computed(()=>active.value&&current.value
  ? '/api/runs/'+active.value.id+'/versions/'+current.value.revision : '')
const date=(value:string|null)=>value ? new Date(value).toLocaleString('zh-CN',{hour12:false}) : '时间未记录'

async function select(run:RunSummary) {
  active.value=run
  current.value=undefined
  versions.value=[]
  error.value=''
  busy.value=true
  try {
    const list=await api<PublishedVersion[]>('/runs/'+run.id+'/versions')
    if(active.value?.id===run.id){
      versions.value=list
      current.value=list[0]
    }
  } catch(e) {if(active.value?.id===run.id) error.value=(e as Error).message}
  finally {if(active.value?.id===run.id) busy.value=false}
}
async function load() {
  busy.value=true
  error.value=''
  try {
    screen.value=await api<ScreenDetails>(root+'/screens/'+String(route.params.screen))
    await select(screen.value.latest)
  } catch(e) {error.value=(e as Error).message;busy.value=false}
}
onMounted(load)
</script>

<template>
  <main class="light-main history">
    <RouterLink :to="root" class="back">返回项目</RouterLink>
    <header class="section-head">
      <h1>{{screen?.name??'界面'}} / 历史记录</h1>
      <RouterLink v-if="screen" class="primary" :to="{path:'/decompose/new',query:{project,screen:screen.id}}">
        <Plus/>新建生产任务
      </RouterLink>
    </header>
    <p v-if="error" class="error-line" role="alert">{{error}} <button class="plain" @click="load">重试</button></p>
    <p v-if="!screen&&busy" class="muted">正在读取历史记录…</p>
    <div v-if="screen" class="history-grid">
      <section class="card task-list">
        <h2>生产任务</h2>
        <button v-for="run in screen.runs" :key="run.id" type="button" :aria-pressed="active?.id===run.id"
                :disabled="busy" @click="select(run)">
          <strong>{{run.name}}</strong>
          <small>{{date(run.createdAt)}} · {{states[run.status]??run.status}}</small>
          <small v-if="run.fixture">测试任务</small>
        </button>
        <a :href="'/api/runs/'+screen.originalRun+'/source'" target="_blank" rel="noopener">查看初始设计图</a>
      </section>
      <section v-if="active" class="card versions">
        <header class="section-head">
          <h2>交付版本</h2>
          <RouterLink :to="'/tasks/'+active.id">打开工作台</RouterLink>
        </header>
        <p v-if="busy" class="helper">正在读取版本…</p>
        <p v-else-if="!error&&!versions.length" class="helper">该任务尚未发布交付版本。</p>
        <div v-if="versions.length" class="version-controls">
          <label>选择版本
            <select v-model="current">
              <option v-for="entry in versions" :key="entry.revision" :value="entry">
                版本 {{entry.revision}}{{entry.revision===active.revision?'（当前）':''}}
              </option>
            </select>
          </label>
          <span v-if="current?.reviewedAt" class="review">已复核</span>
        </div>
        <template v-if="current">
          <p class="helper">{{date(current.publishedAt)}}<template v-if="current.assets!==null"> · {{current.assets}} 个资产</template></p>
          <img class="checker preview" :src="versionPath+'/preview'" :alt="'版本 '+current.revision+' 重组预览'"
               @error="error='无法读取该版本的预览。'">
          <div class="version-actions">
            <a class="primary" :href="versionPath+'/export?format=unity'"><Download/>下载 Unity 包</a>
            <a :href="versionPath+'/export?format=png'">下载 PNG 包</a>
            <a :href="versionPath+'/export?format=manifest'">下载 Manifest</a>
          </div>
        </template>
      </section>
    </div>
  </main>
</template>

<style scoped>
.history{min-width:0}.back{display:inline-block;margin-bottom:10px;font-size:14px}
.history h1{display:block;overflow-wrap:anywhere}
.history-grid{display:grid;grid-template-columns:minmax(230px,.8fr) minmax(0,2fr);align-items:start;gap:16px}
.history-grid .card{min-width:0;padding:16px}.versions h2{margin:0;padding:0;border:0}
.task-list{display:grid;gap:8px}.task-list h2{margin:0 0 5px}
.task-list button{display:grid;gap:4px;text-align:left;border:1px solid var(--line);padding:9px;border-radius:7px;background:#faf9fd;color:inherit;overflow-wrap:anywhere}
.task-list [aria-pressed=true]{background:#efedff;border-color:#9d91ee}
.task-list small{color:var(--muted);line-height:1.5}.task-list a{font-size:14px;margin-top:5px}
.version-controls,.version-actions{display:flex;align-items:center;flex-wrap:wrap;gap:9px 14px;margin-bottom:9px}
.version-controls label{display:flex;align-items:center;gap:8px;font-size:14px}
.version-controls select{width:auto}.review{color:#1f645b;font-size:14px}
.preview{width:100%;max-height:410px;object-fit:contain;margin:10px 0 14px;border-radius:6px}
.version-actions{margin-bottom:0;font-size:14px}
@media(max-width:800px){.history-grid{grid-template-columns:1fr}.history>.section-head{flex-wrap:wrap}}
</style>
