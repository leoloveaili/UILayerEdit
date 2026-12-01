<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Sparkles, FolderOpen, Layers, UserRound } from 'lucide-vue-next'
import { api } from './services'
import { user, sessionChanged } from './session'
const route=useRoute(), router=useRouter(), signoutError=ref('')
async function logout(){
  try{await api('/auth/logout',{});user.value=null;sessionChanged();await router.replace('/auth')}
  catch(e){signoutError.value=(e as Error).message}
}
const standalone=computed(()=>route.path==='/'||route.path==='/auth'||route.path==='/admin'||route.path.startsWith('/tasks/'))
const creating=computed(()=>route.path==='/decompose/new')
const projects=computed(()=>route.path.startsWith('/projects')&&!route.path.endsWith('/assets'))
const assetRoute=computed(()=>route.path.startsWith('/projects/')&&route.params.id ? '/projects/'+route.params.id+'/assets' : '')
</script>
<template>
  <RouterView v-if="standalone" :key="route.path"/>
  <div v-else class="light-app">
    <header class="site-header"><RouterLink class="brand" to="/studio"><span class="brand-g">G</span>Game UI Studio</RouterLink>
      <span class="header-label">{{creating?'新建 UI 分层任务':projects?'项目管理':route.path.endsWith('/assets')?'项目美术资产库':route.path==='/account'?'个人中心':'创作中心'}}</span>
      <div v-if="user" class="account-tools"><RouterLink to="/account" title="个人中心">{{user.email}}</RouterLink><button class="plain" @click="logout">退出登录</button></div>
    </header>
    <p v-if="signoutError" role="alert" class="error-line">{{signoutError}}</p>
    <div class="app-body"><nav class="side-nav" aria-label="平台导航">
      <RouterLink to="/studio" :class="{current:!projects&&!route.path.endsWith('/assets')&&route.path!=='/account'}"><Sparkles :size="21"/>创作中心</RouterLink>
      <RouterLink to="/projects" :class="{current:projects}"><FolderOpen :size="21"/>我的项目</RouterLink>
      <RouterLink v-if="user" to="/account" :class="{current:route.path==='/account'}"><UserRound :size="21"/>个人中心</RouterLink>
      <RouterLink v-if="assetRoute" :to="assetRoute" :class="{current:route.path===assetRoute}"><Layers :size="21"/>美术资产</RouterLink>
    </nav>
    <RouterView :key="route.path"/>
    </div>
  </div>
</template>
<style scoped>.account-tools{margin-left:auto;display:flex;align-items:center;gap:12px;font-size:14px}.account-tools a{max-width:20vw;overflow:hidden;text-overflow:ellipsis}@media(max-width:620px){.account-tools a{display:none}}</style>
