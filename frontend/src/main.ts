import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import App from './App.vue'
import { readSession, returnPath } from './session'
import NewTask from './pages/NewTask.vue'
import Workspace from './pages/Workspace.vue'
import Projects from './pages/Projects.vue'
import Studio from './pages/Studio.vue'
import './styles/tokens.css'
import './styles/workspace.css'

const router = createRouter({history:createWebHistory(),routes:[
  {path:'/auth',component:()=>import('./pages/Auth.vue')},
  {path:'/account',component:()=>import('./pages/Billing.vue')},
  {path:'/admin',component:()=>import('./pages/Admin.vue')},
  {path:'/',component:()=>import('./pages/Home.vue')},
  {path:'/studio',component:Studio},
  {path:'/projects',component:Projects},
  {path:'/projects/:id',component:Projects},
  {path:'/projects/:id/screens/:screen',component:()=>import('./pages/ScreenHistory.vue')},
  {path:'/projects/:id/assets',component:()=>import('./pages/ProjectAssets.vue')},
  {path:'/decompose/new',component:NewTask},
  {path:'/tasks/:id',component:Workspace},
]})
router.beforeEach(async to => {
  if(to.path==='/' || to.path==='/admin') return true
  try {
    const state=await readSession()
    if(to.path==='/account' && !state.required)return '/studio'
    if(to.path==='/auth') return !state.required || state.user ? returnPath(to.query.next) : true
    if(state.required && !state.user) return {path:'/auth',query:{next:to.fullPath}}
  } catch {
    if(to.path!=='/auth') return {path:'/auth',query:{next:to.fullPath}}
  }
  return true
})
window.addEventListener('gameui-sign-in',()=>{
  const here=router.currentRoute.value
  if(here.path!=='/' && here.path!=='/auth' && here.path!=='/admin') void router.replace({path:'/auth',query:{next:here.fullPath}})
})
window.addEventListener('storage',event=>{
  if(event.key!=='gameui-session-change' || location.pathname==='/admin')return
  if(location.pathname==='/')void readSession().catch(()=>{})
  else location.reload()
})
window.addEventListener('pageshow',event=>{if(event.persisted) location.reload()})
createApp(App).use(router).mount('#app')
