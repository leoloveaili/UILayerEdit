<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowDownRight, ArrowRight, CloudUpload, FileImage, Layers3, LoaderCircle, PackageOpen, X } from 'lucide-vue-next'
import AuthForm from '../components/AuthForm.vue'
import { api, type Project } from '../services'
import { user, readSession } from '../session'
import { createImageTask, imageInputError, imageTaskName } from '../taskInput'
import backpack from '../assets/case-backpack.webp'
import peach from '../assets/case-icon_item_peach.webp'
import crystal from '../assets/case-icon_item_crystal.webp'

const router=useRouter()
const file=ref<File>(), preview=ref(''), dimensions=ref('')
const input=ref<HTMLInputElement>(), sheet=ref<HTMLDialogElement>()
const busy=ref(false), dragging=ref(false), error=ref('')
const loginIntent=ref<'account'|'split'>()
const projectName='快速拆分'
const examples=[{name:'琥珀道具图标',image:peach},{name:'蓝色水晶道具图标',image:crystal}]

onMounted(()=>{
  void readSession().catch(()=>{})
  window.addEventListener('gameui-sign-in', requestLogin)
})
onBeforeUnmount(()=>{
  if(preview.value)URL.revokeObjectURL(preview.value)
  window.removeEventListener('gameui-sign-in', requestLogin)
})

function remove(){
  if(preview.value)URL.revokeObjectURL(preview.value)
  file.value=undefined
  preview.value=''
  dimensions.value=''
}
function select(incoming?:File){
  if(!incoming||busy.value)return
  error.value=imageInputError(incoming)
  if(error.value)return
  remove()
  file.value=incoming
  preview.value=URL.createObjectURL(incoming)
}
function fromInput(event:Event){
  const element=event.target as HTMLInputElement
  select(element.files?.[0])
  element.value=''
}
function drop(event:DragEvent){
  dragging.value=false
  select(event.dataTransfer?.files[0])
}
function imageLoaded(event:Event){
  const image=event.target as HTMLImageElement
  if(image.getAttribute('src')===preview.value)dimensions.value=image.naturalWidth+' × '+image.naturalHeight
}
function imageFailed(event:Event){
  if((event.target as HTMLImageElement).getAttribute('src')!==preview.value)return
  remove()
  error.value='这张图片无法读取，请选择其他文件。'
}

async function openLogin(intent:'account'|'split'){
  loginIntent.value=intent
  await nextTick()
  if(sheet.value&&!sheet.value.open)sheet.value.showModal()
  sheet.value?.querySelector('input')?.focus()
}
function requestLogin(){
  if(busy.value&&file.value)void openLogin('split')
}
async function signedIn(){
  const intent=loginIntent.value
  loginIntent.value=undefined
  sheet.value?.close()
  if(intent==='split')await start()
  else if(intent==='account')await router.push('/studio')
}
async function start(){
  if(!file.value||!dimensions.value||busy.value)return
  const selected=file.value
  busy.value=true
  error.value=''
  try{
    const session=await readSession()
    if(session.required&&!session.user){
      await openLogin('split')
      return
    }
    const projects=await api<Project[]>('/projects')
    const project=projects.find(item=>item.name===projectName)??await api<Project>('/projects',{name:projectName})
    const task=await createImageTask(project.id,selected,imageTaskName(selected),'professional')
    await router.push('/tasks/'+task.id)
  }catch(e){
    error.value=(e as Error).message
  }finally{
    busy.value=false
  }
}
</script>

<template>
  <div class="home">
    <header class="public-header">
      <RouterLink class="brand" to="/"><span class="brand-g">G</span>Game UI Studio</RouterLink>
      <nav aria-label="产品导航">
        <a class="section-link" href="#features">功能</a>
        <a class="section-link" href="#example">案例</a>
        <button v-if="!user" class="nav-login" type="button" @click="openLogin('account')">登录</button>
        <RouterLink class="studio-link" to="/studio">创作中心 <ArrowRight :size="16"/></RouterLink>
      </nav>
    </header>

    <main class="home-main">
      <section class="hero" aria-labelledby="home-title">
        <div class="hero-entry">
          <h1 id="home-title">把游戏 UI 拆成<br class="desktop-break"><span>可编辑素材</span></h1>
          <p class="hero-description">上传完整界面，得到分层透明 PNG 和可导入 Unity 的 UGUI 工程。</p>

          <form class="upload-card" @submit.prevent="start">
            <input ref="input" type="file" hidden accept="image/png,image/jpeg,image/webp" @change="fromInput" aria-label="上传游戏 UI 图片">
            <div class="upload-zone" :class="{dragging,selected:!!file}" @dragover.prevent="dragging=true" @dragleave.prevent="dragging=false" @drop.prevent="drop">
              <button v-if="!file" class="pick-image" type="button" @click="input?.click()">
                <span class="upload-symbol"><CloudUpload :size="24" :stroke-width="1.8"/></span>
                <span><strong>选择图片或拖到这里</strong><small>PNG、JPG、WebP · 最大 16 MB</small></span>
              </button>
              <div v-else class="selected-image">
                <img :src="preview" alt="已选游戏 UI 原图" @load="imageLoaded" @error="imageFailed">
                <div><strong :title="file.name">{{file.name}}</strong><small>{{dimensions||'正在读取图片…'}}</small></div>
                <button type="button" class="remove-file" aria-label="移除图片" :disabled="busy" @click="remove"><X :size="18"/></button>
              </div>
            </div>
            <div class="home-upload-actions">
              <button v-if="file" type="button" class="change-image" :disabled="busy" @click="input?.click()">更换图片</button>
              <button class="split-button primary" type="submit" :disabled="!file||!dimensions||busy">
                <LoaderCircle v-if="busy" class="spin" aria-hidden="true"/><Layers3 v-else aria-hidden="true"/>
                {{busy?'正在创建任务…':'拆分'}}
              </button>
            </div>
            <p v-if="error" class="error-line" role="alert">{{error}}</p>
            <p v-else class="upload-note">先分析原图，在工作台确认拆分计划。</p>
          </form>
        </div>

        <figure id="example" class="hero-example">
          <figcaption class="example-heading">
            <span class="example-icon"><FileImage :size="18"/></span>
            <div><strong>背包界面</strong><small>布局演示</small></div>
          </figcaption>
          <img class="source-art" :src="backpack" alt="演示背包界面，包含道具槽与进度条" width="1160" height="653">
          <div class="sample-results">
            <p><Layers3 :size="17"/>独立透明素材</p>
            <div class="sample-list">
              <div v-for="sample in examples" :key="sample.name" class="sample">
                <div class="checker"><img :src="sample.image" :alt="sample.name" width="480" height="480"></div>
                <span>{{sample.name}}</span>
              </div>
            </div>
          </div>
        </figure>
      </section>

      <section id="features" class="features" aria-label="交付内容">
        <article><span><FileImage :size="20"/></span><div><h2>透明 PNG</h2><p>独立导出图标、边框、背景和特效。</p></div></article>
        <article><span><Layers3 :size="20"/></span><div><h2>可编辑图层</h2><p>保留坐标、层级、复用和文字数据。</p></div></article>
        <article><span><PackageOpen :size="20"/></span><div><h2>Unity UGUI</h2><p>在 Unity Editor 中生成可编辑 Prefab。</p></div></article>
      </section>
    </main>
    <footer class="public-footer">
      <span>Game UI Studio</span>
      <RouterLink to="/decompose/new">专业任务设置 <ArrowDownRight :size="15"/></RouterLink>
    </footer>

    <dialog ref="sheet" class="login-sheet" aria-labelledby="login-title" @close="loginIntent=undefined">
      <div class="sheet-heading">
        <div><h2 id="login-title">{{loginIntent==='split'?'登录后继续拆分':'登录 Game UI Studio'}}</h2>
          <p v-if="loginIntent==='split'&&file" class="sheet-file" :title="file.name"><FileImage :size="16"/>{{file.name}}</p>
        </div>
        <button class="remove-file" type="button" aria-label="关闭登录窗口" @click="sheet?.close()"><X :size="21"/></button>
      </div>
      <AuthForm v-if="loginIntent" :continue-task="loginIntent==='split'" @authenticated="signedIn"/>
    </dialog>
  </div>
</template>

<style scoped>
.home{min-height:100svh;color:#202332;background:radial-gradient(ellipse at 84% 8%,#eae7ff 0,transparent 52rem),linear-gradient(150deg,#fbfbff,#f2f3f9 68%,#f8f8fc);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",system-ui,sans-serif}
.public-header,.home-main,.public-footer{width:min(1240px,calc(100% - 72px));margin-inline:auto}
.public-header{position:relative;z-index:1;top:18px;display:flex;align-items:center;justify-content:space-between;gap:16px;min-height:62px;padding:8px 14px 8px 18px;border:1px solid #fff;border-radius:23px;background:#ffffffbc;box-shadow:0 9px 32px #3329580b;backdrop-filter:blur(16px)}
.public-header .brand{gap:10px;font-size:18px}.public-header .brand-g{width:34px;height:34px;border-radius:11px;font-size:22px}
.public-header nav{display:flex;align-items:center;gap:clamp(10px,1.9vw,27px);font-size:14px}
.public-header .section-link,.nav-login{color:#485164;font-weight:650}.public-header .section-link:hover{color:var(--brand-strong)}
.nav-login{min-height:44px;padding:0 9px;background:none;border:0}.studio-link{min-height:43px;display:flex;align-items:center;gap:8px;padding:0 13px;border-radius:15px;background:#eeecff;color:var(--brand-strong);font-weight:700;white-space:nowrap}
.studio-link:hover,.change-image:hover{background:#e3dfff}
.hero{min-width:0;display:grid;grid-template-columns:minmax(0,.9fr) minmax(0,1.1fr);align-items:center;gap:clamp(35px,5vw,77px);padding:clamp(74px,8vw,124px) 0 clamp(42px,5vw,70px)}
.hero-entry{min-width:0}.hero h1{font-size:clamp(42px,5.1vw,73px);letter-spacing:-.065em;line-height:1.08;font-weight:800}
.hero h1 span{color:var(--brand-strong)}
.hero-description{color:#566074;font-size:clamp(16px,1.35vw,19px);line-height:1.64;margin:18px 0 25px;max-width:34ch}
.upload-card{padding:14px;background:#ffffffdc;border:1px solid #fff;border-radius:25px;box-shadow:0 12px 45px #32285813}
.upload-zone{background:#f7f6ff;border:1px dashed #b8b0ea;border-radius:17px;transition:background .16s,border-color .16s}
.upload-zone.dragging{background:#eeebff;border-color:var(--brand-strong);outline:2px solid #a597f9;outline-offset:3px}
.upload-zone.selected{border-style:solid;border-color:#e3dff2}
.pick-image,.selected-image{width:100%;min-height:99px;display:flex;align-items:center;text-align:left;gap:13px;padding:13px}
.pick-image{border:0;border-radius:17px;background:transparent;color:#25283b}
.pick-image:hover{background:#efecff}
.upload-symbol{width:48px;height:48px;border-radius:15px;background:#ebe7ff;color:var(--brand-strong);display:grid;place-items:center;flex:none}
.pick-image strong,.selected-image strong{display:block;font-size:15px}
.pick-image small,.selected-image small,.upload-note{color:#636b7c;font-size:13px;line-height:1.5}
.pick-image small,.selected-image small{display:block;margin-top:3px}
.selected-image>img{width:62px;height:54px;border-radius:10px;object-fit:contain;background:#ebe8fb;flex:none}
.selected-image>div{flex:1;min-width:0}.selected-image strong,.sheet-file{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.remove-file{width:44px;height:44px;display:grid;place-items:center;border-radius:50%;border:0;background:#eeedf6;color:#555d70;flex:none}
.remove-file:hover{background:#e4e1f4;color:#28243c}
.home-upload-actions{display:flex;gap:8px;margin-top:10px}.split-button{min-height:49px;width:100%;border-radius:14px;font-size:16px}
.split-button:not(:disabled):active,.studio-link:active{transform:scale(.985)}
.split-button:disabled{opacity:.58}
.change-image{min-height:49px;white-space:nowrap;border:0;border-radius:14px;padding:0 12px;background:#eeecff;color:var(--brand-strong);font-weight:650}
.upload-card .error-line,.upload-note{padding:9px 4px 0}
.spin{animation:spin .8s linear infinite}@keyframes spin{to{transform:rotate(360deg)}}
.hero-example{min-width:0;border:1px solid #fff;border-radius:29px;background:linear-gradient(150deg,#ffffffdb,#f9f8ffb5);box-shadow:0 18px 70px #35275c1f;padding:16px;scroll-margin-top:24px}
.example-heading{display:flex;gap:9px;align-items:center;padding:0 2px 12px}.example-icon{width:39px;height:39px;border-radius:12px;display:grid;place-items:center;background:#eeeaff;color:var(--brand-strong)}
.example-heading strong{display:block;font-size:15px;font-weight:750}.example-heading small{font-size:12px;color:#657087}
.source-art{width:100%;height:auto;aspect-ratio:1160/653;border-radius:17px;object-fit:contain;background:#282537}
.sample-results{display:flex;align-items:center;gap:15px;justify-content:space-between;margin-top:12px;padding:9px 12px;border:1px solid #fff;border-radius:17px;background:#ffffffba}
.sample-results>p{display:flex;align-items:center;gap:6px;font-size:13px;font-weight:700;color:#555076;white-space:nowrap}
.sample-list{display:flex;gap:13px;min-width:0}
.sample{display:flex;align-items:center;gap:6px;font-size:12px;color:#50576a;white-space:nowrap}
.sample .checker{width:40px;height:40px;border-radius:8px;overflow:hidden;background-size:12px 12px}.sample img{width:100%;height:100%;object-fit:contain}
.features{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;scroll-margin-top:24px}
.features article{display:flex;align-items:center;gap:12px;min-width:0;padding:17px;background:#fffffff0;border:1px solid #fff;border-radius:19px;box-shadow:0 3px 16px #2e234d09}
.features article>span{width:41px;height:41px;border-radius:12px;flex:none;display:grid;place-items:center;background:#efedff;color:var(--brand-strong)}
.features h2{font-size:15px}.features p{font-size:13px;line-height:1.45;margin-top:3px;color:#616a7e}
.public-footer{display:flex;justify-content:space-between;align-items:center;margin-top:39px;padding:15px 2px 24px;font-size:13px;color:#687183;border-top:1px solid #e1e1ec}
.public-footer a{display:flex;align-items:center;gap:4px;min-height:38px}
.login-sheet{box-sizing:border-box;width:min(440px,calc(100% - 36px));max-height:calc(100dvh - 36px);overflow:auto;border:1px solid #fff;border-radius:28px;padding:24px;background:#fcfbff;color:#202332;box-shadow:0 26px 100px #1b163855}
.login-sheet::backdrop{background:#22203d61;backdrop-filter:blur(8px)}
.sheet-heading{display:flex;justify-content:space-between;gap:9px;align-items:flex-start;margin-bottom:18px}.sheet-heading>div{min-width:0}
.sheet-heading h2{font-size:23px;line-height:1.25;margin-top:4px}.sheet-file{margin-top:7px;font-size:13px;color:#626c80}.sheet-file svg{margin-right:6px;color:var(--brand-strong)}
@media(max-width:1030px){.sample-results{gap:7px;padding-inline:8px}.sample-list{gap:9px}.sample>span{display:none}}
@media(max-width:760px){
  .public-header,.home-main,.public-footer{width:calc(100% - 32px)}
  .hero{grid-template-columns:1fr;padding-top:67px;gap:26px}
  .hero h1{font-size:clamp(38px,8vw,58px)}
  .hero-description{margin:13px 0 19px}.desktop-break{display:none}
  .public-header{top:11px;min-height:55px;padding:6px 8px 6px 10px;border-radius:19px}.public-header nav{gap:4px}.public-header .section-link{display:none}
  .public-header .brand{font-size:16px;gap:7px}.public-header .brand-g{width:30px;height:30px}
  .studio-link{gap:5px;padding:0 8px}.studio-link svg{display:none}
  .features{grid-template-columns:1fr;gap:8px}.features article{padding:12px}
  .sample-results{display:grid;gap:7px}.sample-list{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
  .sample>span{display:inline}.sample{gap:5px;min-width:0;white-space:normal}.sample .checker{width:30px;height:30px;flex:none}
  .login-sheet{width:100%;max-width:100%;max-height:calc(100dvh - 22px);margin:auto 0 0;border-radius:28px 28px 0 0;padding:21px 20px max(22px,env(safe-area-inset-bottom))}
}
@media(max-width:380px){.sample>span{display:none}.public-header .brand{font-size:15px}}
@media(prefers-reduced-motion:reduce){.upload-zone{transition:none}.spin{animation:none}}
</style>
