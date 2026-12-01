<script setup lang="ts">
import { onMounted,ref } from 'vue'
import { Sparkles, FolderOpen } from 'lucide-vue-next'
import { api,type Project } from '../services'
import backpack from '../assets/case-backpack.webp'

type RecentProject=Project&{sourceRun:string|null}
const projects=ref<RecentProject[]>([]), error=ref(''), loading=ref(true)
async function load(){
  loading.value=true
  error.value=''
  try{projects.value=await api<RecentProject[]>('/studio/recent-projects')}
  catch(e){error.value=(e as Error).message}
  finally{loading.value=false}
}
onMounted(load)
</script>

<template>
  <main class="light-main studio">
    <h1>开启你的游戏美术创作</h1>
    <p class="subtitle">从高保真设计图到可交付的独立美术资源。</p>
    <section class="card creation-card">
      <div>
        <h2>UI 智能分层</h2>
        <p>自动规划、生成、校验和导出。</p>
        <RouterLink class="primary" to="/decompose/new"><Sparkles/>开始创作</RouterLink>
      </div>
      <img :src="backpack" alt="背包布局演示图" width="1160" height="653">
    </section>
    <div class="section-head recent">
      <h2>最近项目</h2><RouterLink to="/projects">查看全部</RouterLink>
    </div>
    <p v-if="error" class="error-line" role="alert">{{error}} <button type="button" class="plain" @click="load">重试</button></p>
    <p v-else-if="loading" class="muted">正在读取项目…</p>
    <div v-else-if="projects.length" class="recent-grid">
      <RouterLink v-for="project in projects" :key="project.id" class="card recent-project" :to="'/projects/'+project.id">
        <strong>{{project.name}}</strong>
        <img v-if="project.sourceRun" :src="'/api/runs/'+project.sourceRun+'/source'" :alt="project.name+' 最近任务原图'" loading="lazy">
        <div v-else class="empty-preview"><FolderOpen :size="30"/><span>暂无设计图</span></div>
      </RouterLink>
    </div>
    <p v-else class="muted">还没有项目，可以在新建分层任务时一起创建。</p>
  </main>
</template>

<style scoped>
.studio .subtitle{margin-bottom:22px}.creation-card{display:grid;grid-template-columns:1fr minmax(0,1.05fr);align-items:center;gap:22px;padding:20px clamp(18px,3vw,40px)}
.creation-card h2{font-size:clamp(24px,2.2vw,32px);border:0;margin:0 0 8px;padding:0}
.creation-card p{margin:0 0 25px;color:var(--muted);font-size:16px}
.creation-card img{border-radius:5px;width:100%;height:auto;max-height:300px;object-fit:contain}
.recent{margin-top:27px}.recent-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}
.recent-project{min-width:0;display:grid;gap:8px;padding:12px;color:#20232b}
.recent-project:hover{border-color:#a398f4}.recent-project strong{overflow-wrap:anywhere}
.recent-project img,.empty-preview{width:100%;aspect-ratio:16/9;object-fit:contain;background:#efedf8;border-radius:5px}
.empty-preview{display:flex;align-items:center;justify-content:center;gap:8px;color:var(--muted);font-size:13px}
@media(max-width:790px){.creation-card{grid-template-columns:1fr}.recent-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:500px){.recent-grid{grid-template-columns:1fr}}
</style>
