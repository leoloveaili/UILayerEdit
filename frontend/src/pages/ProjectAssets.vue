<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { Download, X } from 'lucide-vue-next'
import SimilarityBadge from '../components/SimilarityBadge.vue'
import { api, apiResponse, generatedAsset, type Project } from '../services'

type Asset = {
  id: string; run: string; label: string; screen: string; category: string;
  size: [number, number]; version: number; instances: number; fixture: boolean; provenance: string; similarity?: number | null;
}
const groups = [
  { name:'全部', categories:[] },
  { name:'背景与面板', categories:['Background','Panel','Popup'] },
  { name:'按钮与标签', categories:['Button','Tab'] },
  { name:'图标', categories:['UI_Icon','Item','Skill'] },
  { name:'人物与头像', categories:['Portrait','Avatar_Frame'] },
  { name:'槽位与卡牌', categories:['Slot','Card'] },
  { name:'状态与 HUD', categories:['Bar','HUD'] },
  { name:'装饰与特效', categories:['Decoration','Effect'] },
]
const sources:Record<string,string> = {independent:'独立生成',uploaded:'用户上传',fixture:'测试素材'}
const projectPath = '/projects/'+String(useRoute().params.id)
const project = ref<Project>(), assets = ref<Asset[]>([])
const search = ref(''), group = ref(0), selected = ref<string[]>([])
const loading = ref(true), downloading = ref(false), error = ref('')
const inspection = ref<Asset>(), dialog = ref<HTMLDialogElement>()
const key = (a:Asset) => a.run+'/'+a.id
const visible = computed(()=>{
  const categories = groups[group.value]?.categories ?? []
  const term = search.value.trim().toLowerCase()
  return assets.value.filter(a => (!categories.length || categories.includes(a.category)) &&
    (!term || [a.label,a.id,a.screen].some(value=>value.toLowerCase().includes(term))))
})
const instances = computed(()=>visible.value.reduce((count,a)=>count+a.instances,0))
const source = (a:Asset) => a.fixture ? '测试素材' : sources[a.provenance] ?? '来源未记录'
const pngPath = (a:Asset) => '/runs/'+a.run+'/assets/'+a.id+'.png?asset_version='+a.version

async function load() {
  loading.value=true
  error.value=''
  selected.value=[]
  try {
    [project.value,assets.value] = await Promise.all([
      api<Project>(projectPath),api<Asset[]>(projectPath+'/assets'),
    ])
  } catch (e) { error.value=(e as Error).message }
  finally { loading.value=false }
}
function show(a:Asset) {
  inspection.value=a
  dialog.value?.showModal()
}
async function download(asset?:Asset) {
  downloading.value=true
  error.value=''
  try {
    const selectedAssets = new Set(selected.value)
    const response = asset
      ? await apiResponse(pngPath(asset)+'&download=true')
      : await apiResponse(projectPath+'/assets/export', {
          assets:assets.value.filter(a=>selectedAssets.has(key(a)))
            .map(a=>({run:a.run,asset:a.id,version:a.version})),
        })
    const url=URL.createObjectURL(await response.blob())
    const link=document.createElement('a')
    link.href=url
    link.download=asset ? (asset.fixture?'test-fixture-':'')+asset.id+'-v'+asset.version+'.png' : 'project-assets.zip'
    link.click()
    window.setTimeout(()=>URL.revokeObjectURL(url),1000)
  } catch(e) { error.value=(e as Error).message }
  finally { downloading.value=false }
}
onMounted(load)
</script>

<template>
  <main class="light-main library">
    <RouterLink :to="projectPath" class="back">返回项目</RouterLink>
    <header class="section-head">
      <h1>美术资产 / {{project?.name??'项目'}}</h1>
      <button class="primary" :disabled="!selected.length||downloading||loading" @click="download()">
        <Download/>批量导出<span v-if="selected.length">（{{selected.length}}）</span>
      </button>
    </header>
    <p v-if="error" class="error-line" role="alert">
      {{error}} <button class="plain" @click="load">刷新资产</button>
    </p>
    <div class="categories" role="group" aria-label="资产分类">
      <button v-for="(entry,index) in groups" :key="entry.name" type="button"
              :aria-pressed="index===group" @click="group=index">{{entry.name}}</button>
    </div>
    <div class="asset-tools">
      <input class="input" v-model="search" type="search" placeholder="搜索资产或来源界面…" aria-label="搜索资产">
      <p v-if="!loading&&!error" class="muted" role="status">{{visible.length}} 个唯一资产 · {{instances}} 个图层实例</p>
      <button v-if="selected.length" class="plain" @click="selected=[]">清空选择</button>
    </div>
    <p v-if="loading" class="muted">正在读取资产…</p>
    <p v-else-if="!error&&!visible.length" class="muted">{{assets.length?'没有匹配资产。':'该项目暂无已交付资产。'}}</p>
    <div class="library-grid">
      <article v-for="a in visible" :key="key(a)" class="card library-card" :class="{checked:selected.includes(key(a))}">
        <button class="checker thumb similarity-preview" type="button" :aria-label="'查看 '+a.label" @click="show(a)">
          <img :src="'/api'+pngPath(a)" :alt="a.label" loading="lazy">
          <SimilarityBadge v-if="generatedAsset(a)" :score="a.similarity"/>
        </button>
        <div class="asset-name">
          <label><input type="checkbox" v-model="selected" :value="key(a)" :aria-label="'选择 '+a.label"> {{a.label}}</label>
          <button class="plain" :disabled="downloading" :aria-label="'下载 '+a.label" @click="download(a)">
            <Download :size="17"/>
          </button>
        </div>
        <p class="helper">PNG · v{{a.version}} · {{a.instances}} 个实例<span v-if="a.fixture"> · 测试素材</span></p>
        <RouterLink class="origin" :to="'/tasks/'+a.run">{{a.screen}}</RouterLink>
      </article>
    </div>
    <dialog ref="dialog" aria-labelledby="asset-title" @close="inspection=undefined">
      <template v-if="inspection">
        <header class="section-head">
          <h2 id="asset-title">{{inspection.label}}</h2>
          <button class="plain" aria-label="关闭预览" @click="dialog?.close()"><X :size="20"/></button>
        </header>
        <div class="checker similarity-preview">
          <img class="detail-image" :src="'/api'+pngPath(inspection)" :alt="inspection.label">
          <SimilarityBadge v-if="generatedAsset(inspection)" :score="inspection.similarity"/>
        </div>
        <p class="helper">{{inspection.size?.join(' × ')}} · {{source(inspection)}} · {{inspection.instances}} 个图层实例</p>
        <p v-if="error" class="error-line" role="alert">{{error}}</p>
        <div class="library-downloads">
          <button class="neutral" :disabled="downloading" @click="download(inspection)"><Download/>下载 PNG</button>
          <a v-if="generatedAsset(inspection)" class="neutral" :href="'/api'+pngPath(inspection)+'&marked=true&download=true'"><Download/>下载标注 PNG</a>
        </div>
      </template>
    </dialog>
  </main>
</template>

<style scoped>
.library{min-width:0}.back{display:inline-block;margin-bottom:10px;font-size:14px}
.library h1{display:block;overflow-wrap:anywhere}.categories{display:flex;flex-wrap:wrap;gap:5px 13px;margin:18px 0 12px}
.categories button{border:0;border-radius:6px;background:transparent;color:var(--muted);padding:6px 8px}
.categories [aria-pressed=true]{color:var(--brand-strong);background:#e7e4fc;font-weight:650}
.asset-tools{display:flex;align-items:center;flex-wrap:wrap;gap:10px 16px;margin-bottom:16px;font-size:14px}
.asset-tools input{max-width:275px}.library-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px}
.library-card{padding:10px;min-width:0}.library-card.checked{border-color:#8272ec;background:#faf8ff}
.thumb{width:100%;aspect-ratio:10/9;border:0;border-radius:5px;display:grid;place-items:center;overflow:hidden}
.thumb img{width:90%;height:90%;object-fit:contain;min-height:0}
.asset-name{display:flex;align-items:center;justify-content:space-between;gap:5px;margin-top:6px}
.asset-name label{display:flex;align-items:center;gap:5px;overflow-wrap:anywhere;font-weight:650;cursor:pointer}
.asset-name input{flex:none;accent-color:var(--brand-strong)}.origin{display:block;font-size:13px;overflow-wrap:anywhere}
dialog{width:min(530px,calc(100vw - 28px));border:1px solid var(--line);border-radius:12px;background:#fbfbff;color:#20232b;padding:18px}
dialog::backdrop{background:#17142999}.detail-image{width:100%;height:min(420px,50vh);object-fit:contain;border-radius:5px}
dialog p{margin:10px 0}.library-downloads{display:flex;gap:8px;flex-wrap:wrap}
@media(max-width:1000px){.library-grid{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media(max-width:700px){.library-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.library>.section-head{flex-wrap:wrap}}
</style>
