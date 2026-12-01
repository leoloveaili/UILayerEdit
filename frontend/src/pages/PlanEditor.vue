<script setup lang="ts">
import { computed, ref } from 'vue'
import { X } from 'lucide-vue-next'
import { api, type Asset, type Layer, type Work } from '../services'

const props=defineProps<{
  run:string; assets:Asset[]; layers:Layer[]; version:number; categories:Record<string,string>; pending:boolean
}>()
const emit=defineEmits<{updated:[work:Work]}>()
type Part = {label:string; description:string; category:string; sourceRegion:number[]; opaque:boolean}
const dialog=ref<HTMLDialogElement>()
const kind=ref<'merge'|'split'>('merge'), target=ref(''), items=ref<string[]>([])
const editingVersion=ref(0), drawingPart=ref(0)
let drag:{pointer:number; part:number; start:[number,number]}|undefined
const parts=ref<Part[]>([]), saving=ref(false), error=ref('')
const selectedAsset=computed(()=>props.assets.find(a=>a.id===target.value))
const original=computed(()=>selectedAsset.value?.sourceRegion??[0,0,0,0])
const referenceWidth=computed(()=>Math.min(560,160*(original.value[2]??1)/Math.max(1,original.value[3]??1)))
const preservesInteractive=computed(()=>!!selectedAsset.value?.sliceInsetsPx ||
  props.layers.some(layer=>layer.asset===target.value &&
    (layer.control!==undefined||layer.mask!==undefined||layer.role!==undefined||layer.fraction!==undefined)))
const axes=['X','Y','宽','高']

function resetTarget() {
  items.value=[]
  error.value=''
  const asset=selectedAsset.value
  if(!asset || kind.value==='merge')return
  const [x=0,y=0,w=1,h=1]=asset.sourceRegion
  const half=Math.ceil(w/2)
  const vertical=Math.ceil(h/2)
  const a=w>1?[x,y,half,h]:[x,y,w,vertical]
  const b=w>1?[x+half,y,w-half,h]:[x,y+vertical,w,h-vertical]
  const make=(index:number,box:number[]):Part=>({
    label:asset.label.slice(0,75)+' '+index,description:'',category:asset.category,sourceRegion:box,opaque:asset.opaque,
  })
  drawingPart.value=preservesInteractive.value?1:0
  parts.value=[make(1,preservesInteractive.value?[x,y,w,h]:a),make(2,w===1&&h===1?[x,y,w,h]:b)]
}
function open(mode:'merge'|'split') {
  kind.value=mode
  editingVersion.value=props.version
  target.value=props.assets[0]?.id??''
  resetTarget()
  dialog.value?.showModal()
}
function rectangle(part:Part) {
  const [x=0,y=0,w=1,h=1]=original.value
  const [px=0,py=0,pw=0,ph=0]=part.sourceRegion
  return {left:100*(px-x)/w+'%',top:100*(py-y)/h+'%',width:100*pw/w+'%',height:100*ph/h+'%'}
}
function pointerPosition(event:PointerEvent):[number,number] {
  const frame=(event.currentTarget as HTMLElement).getBoundingClientRect()
  const [x=0,y=0,w=1,h=1]=original.value
  const ratio=(value:number)=>Math.min(1,Math.max(0,value))
  return [x+Math.round(w*ratio((event.clientX-frame.left)/frame.width)),
          y+Math.round(h*ratio((event.clientY-frame.top)/frame.height))]
}
function startBox(event:PointerEvent) {
  if(saving.value||event.button!==0||(drawingPart.value===0&&preservesInteractive.value))return
  drag={pointer:event.pointerId,part:drawingPart.value,start:pointerPosition(event)}
  const frame=event.currentTarget as HTMLElement
  frame.setPointerCapture(event.pointerId)
}
function drawBox(event:PointerEvent) {
  if(!drag||drag.pointer!==event.pointerId)return
  const [sx,sy]=drag.start
  const [x,y]=pointerPosition(event)
  if(x!==sx&&y!==sy){
    const part=parts.value[drag.part]
    if(part)part.sourceRegion=[Math.min(sx,x),Math.min(sy,y),Math.abs(x-sx),Math.abs(y-sy)]
  }
}
function endBox(event:PointerEvent) {
  if(drag?.pointer===event.pointerId)drag=undefined
}
async function save() {
  if(saving.value)return
  saving.value=true
  error.value=''
  try {
    const edit=kind.value==='merge'
      ? {operation:kind.value,target:target.value,sources:items.value}
      : {operation:kind.value,asset:target.value,parts:parts.value}
    const result=await api<Work>('/runs/'+props.run+'/plan/edit',{version:editingVersion.value,...edit})
    dialog.value?.close()
    emit('updated',result)
  }catch(e){error.value=(e as Error).message}
  finally{saving.value=false}
}
</script>

<template>
  <div class="plan-controls">
    <button class="dark-btn" type="button" :disabled="pending||assets.length<2" @click="open('merge')">合并重复资产</button>
    <button class="dark-btn" type="button" :disabled="pending||!assets.length" @click="open('split')">拆分资产区域</button>
    <dialog ref="dialog" aria-labelledby="plan-editor-title" @cancel.prevent="!saving&&dialog?.close()">
      <div class="dialog-head">
        <h2 id="plan-editor-title">{{kind==='merge'?'合并重复资产':'拆分资产区域'}}</h2>
        <button class="icon-btn" type="button" aria-label="关闭计划编辑" :disabled="saving" @click="dialog?.close()"><X :size="20"/></button>
      </div>
      <form @submit.prevent="save">
        <label>{{kind==='merge'?'保留的资产':'待拆分资产'}}
          <select v-model="target" :disabled="saving" @change="resetTarget">
            <option v-for="asset in assets" :key="asset.id" :value="asset.id">{{asset.label}} · {{asset.id}}</option>
          </select>
        </label>
        <template v-if="kind==='merge'">
          <p>勾选外观相同的资产。所有勾选项的图层将复用保留资产，各自的摆放位置和顺序会保留。</p>
          <fieldset class="merge-options">
            <legend>重复资产</legend>
            <label v-for="asset in assets.filter(a=>a.id!==target)" :key="asset.id">
              <input v-model="items" type="checkbox" :value="asset.id" :disabled="saving">{{asset.label}} · {{asset.id}}
            </label>
          </fieldset>
        </template>
        <template v-else-if="selectedAsset">
          <p>在参考图上拖动框选，也可以输入原图像素坐标。子资产 2 会叠在子资产 1 上方。</p>
          <p v-if="preservesInteractive">子资产 1 保留完整参考区和原交互设置。可调整子资产 2 的范围。</p>
          <div class="drawing-options" role="group" aria-label="选择参考框">
            <button v-for="(_, index) in parts" :key="index" type="button" class="dark-btn"
                    :disabled="saving||(index===0&&preservesInteractive)" :aria-pressed="drawingPart===index"
                    @click="drawingPart=index">框选子资产 {{index+1}}</button>
          </div>
          <div class="reference" @pointerdown="startBox" @pointermove="drawBox" @pointerup="endBox"
               @pointercancel="endBox" @lostpointercapture="endBox">
            <img draggable="false" :style="{width:'min('+referenceWidth+'px,75vw)'}"
                 :src="'/api/runs/'+run+'/assets/'+target+'/reference'" alt="原图参考区">
            <span v-for="(part,index) in parts" :key="index" :style="rectangle(part)">{{index+1}}</span>
          </div>
          <div class="parts">
            <fieldset v-for="(part,index) in parts" :key="index">
              <legend>子资产 {{index+1}}</legend>
              <label>名称<input v-model.trim="part.label" required maxlength="80" :aria-label="'子资产 '+(index+1)+' 名称'"></label>
              <label>分类<select v-model="part.category">
                <option v-for="(label,id) in categories" :key="id" :value="id">{{label}}</option>
              </select></label>
              <div class="coordinates">
                <label v-for="(axis,n) in axes" :key="axis">{{axis}}
                  <input v-model.number="part.sourceRegion[n]" type="number" step="1" :min="n>1?1:0"
                         :disabled="index===0&&preservesInteractive" required :aria-label="'子资产 '+(index+1)+' '+axis">
                </label>
              </div>
              <label>生图说明（选填）<input v-model.trim="part.description" maxlength="500" placeholder="例如只保留宝石高光"></label>
              <label class="opaque"><input v-model="part.opaque" type="checkbox">不透明背景</label>
            </fieldset>
          </div>
        </template>
        <p v-if="error" class="edit-error" role="alert">{{error}}</p>
        <button class="primary" :disabled="saving||!target||(kind==='merge'&&!items.length)">
          {{saving?'正在保存…':kind==='merge'?'保存合并':'保存拆分'}}
        </button>
      </form>
    </dialog>
  </div>
</template>

<style scoped>
.plan-controls{display:flex;flex-wrap:wrap;gap:8px;padding:10px 12px 0}
dialog{width:min(680px,calc(100vw - 26px));max-height:calc(100dvh - 26px);overflow:auto;border:1px solid #555a70;border-radius:11px;background:#272b37;color:#f0f2fa;padding:16px}
dialog::backdrop{background:#151825bd}.dialog-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px}
dialog form{display:grid;gap:10px;padding:0}dialog form label{display:grid;gap:4px;font-size:14px}
dialog form>button{justify-self:start}dialog p{color:#c8cde2;font-size:13px}
dialog :is(input:not([type=checkbox]),select){width:100%;min-height:32px;margin:0;padding:5px 7px;border:1px solid #565e74;border-radius:5px;background:#303746;color:#fff}
.merge-options{display:grid;gap:5px;max-height:210px;overflow:auto}
.merge-options label,dialog .opaque{display:flex;align-items:center;gap:7px}
.drawing-options{display:flex;flex-wrap:wrap;gap:8px;justify-content:center}
.drawing-options [aria-pressed=true]{border-color:#a492ff}
.reference{position:relative;justify-self:center;max-width:100%;display:inline-block;overflow:hidden;cursor:crosshair;touch-action:none}
.reference img{display:block;max-width:min(580px,75vw);max-height:160px;object-fit:contain}
.reference span{position:absolute;border:2px solid #78daff;background:#78daff22;color:white;text-shadow:0 1px 2px #000;padding:0 3px;pointer-events:none}
.reference span:nth-of-type(2){border-color:#ffc788;background:#ffc78822}
.parts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
.parts fieldset{display:grid;gap:7px;border:1px solid #4b5266;border-radius:6px;padding:8px;min-width:0}
.coordinates{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:4px}
dialog .edit-error{color:#ffc1cc}
@media(max-width:550px){.parts{grid-template-columns:1fr}}
</style>
