<script setup lang="ts">
import { computed,onMounted,ref } from 'vue'
import { useRoute } from 'vue-router'
import { FolderOpen, Plus } from 'lucide-vue-next'
import { api,states,type Project,type ScreenSummary } from '../services'
const route=useRoute(), id=String(route.params.id??'')
const project=ref<Project>(), projects=ref<Project[]>([]), screens=ref<ScreenSummary[]>([])
const name=ref(''), search=ref(''), error=ref(''), creating=ref(false), loading=ref(true)
const filtered=computed(()=>projects.value.filter(p=>p.name.toLowerCase().includes(search.value.toLowerCase())))
const visibleScreens=computed(()=>screens.value.filter(row=>row.name.toLowerCase().includes(search.value.trim().toLowerCase())))
async function load(){loading.value=true;try{
  error.value=''
  if(id){
    [project.value,screens.value]=await Promise.all([api<Project>('/projects/'+id),api<ScreenSummary[]>('/projects/'+id+'/screens')])
  }else projects.value=await api('/projects')
}catch(e){error.value=(e as Error).message}finally{loading.value=false}}
onMounted(load)
async function add(){try{projects.value.unshift(await api('/projects',{name:name.value}));name.value='';creating.value=false}catch(e){error.value=(e as Error).message}}
</script>
<template><main class="light-main">
  <div class="section-head"><h1><FolderOpen/>{{id ? (project?.name??'项目')+' / 项目详情' : '我的项目'}}</h1>
    <RouterLink v-if="id" class="primary" :to="'/decompose/new?project='+id"><Plus/>新建界面</RouterLink>
    <button v-if="!id" class="primary" @click="creating=!creating"><Plus/>新建项目</button>
  </div>
  <p v-if="error" class="error-line" role="alert">{{error}} <button class="plain" @click="load">重试</button></p>
  <form v-if="creating" class="card inline-form" @submit.prevent="add"><input class="input" v-model="name" required maxlength="100" placeholder="项目名称" aria-label="项目名称"><button class="primary">创建</button></form>
  <div v-if="!id" class="project-search"><input class="input" v-model="search" placeholder="搜索项目…" aria-label="搜索"></div>
  <div v-if="!id" class="project-cards"><RouterLink v-for="p in filtered" :key="p.id" class="card project-card" :to="'/projects/'+p.id"><FolderOpen/>{{p.name}}</RouterLink><p v-if="!filtered.length" class="muted">暂无匹配项目。</p></div>
  <div v-else>
    <div class="section-head subheading">
      <div class="project-search"><input v-model="search" type="search" class="input" placeholder="搜索界面…" aria-label="搜索界面"></div>
      <RouterLink :to="'/projects/'+id+'/assets'">项目美术资产</RouterLink>
    </div>
    <p v-if="loading" class="muted">正在读取界面…</p>
    <p v-else-if="!error&&!visibleScreens.length" class="muted">{{screens.length?'没有匹配界面。':'还没有界面，点击新建界面开始。'}}</p>
    <div class="screen-grid">
      <article v-for="screen in visibleScreens" :key="screen.id" class="card screen-card">
        <RouterLink :to="'/tasks/'+screen.latest.id" :aria-label="'打开 '+screen.name+' 工作台'">
          <img :src="'/api/runs/'+screen.latest.id+'/source'" :alt="screen.name+' 原图'" loading="lazy">
        </RouterLink>
        <h2>{{screen.name}}</h2>
        <p class="helper">{{states[screen.latest.status]??screen.latest.status}} · {{screen.runCount}} 次任务</p>
        <div class="screen-actions">
          <RouterLink :to="'/tasks/'+screen.latest.id">打开工作台</RouterLink>
          <RouterLink :to="'/projects/'+id+'/screens/'+screen.id">历史记录</RouterLink>
        </div>
      </article>
    </div>
  </div>
</main></template>

<style scoped>
.subheading .project-search{margin:0;flex:1}
.screen-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:18px}
.screen-card{padding:10px;min-width:0}
.screen-card img{width:100%;aspect-ratio:16/9;object-fit:contain;background:#efedf8;border-radius:5px}
.screen-card h2{margin:12px 0 3px;padding:0;border:0;overflow-wrap:anywhere}
.screen-actions{display:flex;flex-wrap:wrap;gap:6px 18px;padding-top:7px;font-size:14px;font-weight:650}
@media(max-width:910px){.screen-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:540px){.screen-grid{grid-template-columns:1fr}.light-main>.section-head{flex-wrap:wrap}}
</style>
