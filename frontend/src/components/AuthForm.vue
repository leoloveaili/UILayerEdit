<script setup lang="ts">
import { computed, ref } from 'vue'
import { LoaderCircle } from 'lucide-vue-next'
import { api } from '../services'
import { sessionChanged } from '../session'

const props=defineProps<{continueTask?:boolean}>()
const emit=defineEmits<{authenticated:[]}>()
const mode=ref<'login'|'register'|'recover'>('login')
const email=ref(''), password=ref(''), code=ref(''), error=ref(''), busy=ref(false)
const action=computed(()=>{
  if(mode.value==='recover')return '设置新密码'
  if(mode.value==='register')return props.continueTask?'创建账号并继续':'创建账号'
  return props.continueTask?'登录并继续':'登录'
})

function switchMode(next:typeof mode.value) {
  mode.value=next
  password.value=''
  code.value=''
  error.value=''
}

async function submit() {
  if(busy.value)return
  busy.value=true
  error.value=''
  try {
    await api('/auth/'+mode.value,{
      email:email.value.trim(), password:password.value,
      ...(mode.value==='recover'?{code:code.value.trim()}:{}),
    })
    password.value=''
    code.value=''
    sessionChanged()
    emit('authenticated')
  } catch(e) {
    error.value=(e as Error).message
  } finally {
    busy.value=false
  }
}
</script>

<template>
  <div class="account-form">
    <nav class="account-modes" aria-label="账号操作">
      <button type="button" :aria-pressed="mode==='login'" :disabled="busy" @click="switchMode('login')">登录</button>
      <button type="button" :aria-pressed="mode==='register'" :disabled="busy" @click="switchMode('register')">注册</button>
    </nav>
    <form @submit.prevent="submit">
      <label>邮箱<input type="email" v-model.trim="email" autocomplete="username" maxlength="254" placeholder="name@example.com" required></label>
      <template v-if="mode==='recover'">
        <p class="helper">请向管理员获取有效期为 15 分钟的一次性凭证。</p>
        <label>一次性凭证<input type="password" v-model="code" autocomplete="one-time-code" maxlength="128" required></label>
      </template>
      <label>{{mode==='recover'?'新密码':'密码'}}<input type="password" v-model="password" :autocomplete="mode==='login'?'current-password':'new-password'" :minlength="mode==='login'?1:10" maxlength="256" :placeholder="mode==='login'?'输入密码':'至少 10 个字符'" required></label>
      <p v-if="error" class="error-line" role="alert">{{error}}</p>
      <button class="primary auth-submit" :disabled="busy"><LoaderCircle v-if="busy" aria-hidden="true"/>{{busy?'正在提交…':action}}</button>
    </form>
    <footer class="account-links">
      <button v-if="mode!=='recover'" type="button" class="plain" :disabled="busy" @click="switchMode('recover')">忘记密码</button>
      <button v-else type="button" class="plain" :disabled="busy" @click="switchMode('login')">返回登录</button>
    </footer>
  </div>
</template>

<style scoped>
.account-form{display:grid;gap:17px}
.account-modes{display:grid;grid-template-columns:repeat(2,1fr);gap:4px;padding:4px;background:#eeeff6;border-radius:15px}
.account-modes button{min-height:40px;background:transparent;border:0;border-radius:11px;color:#636b7b;font-weight:650}
.account-modes button[aria-pressed=true]{color:#252638;background:#fff;box-shadow:0 1px 5px #24243b13}
form{display:grid;gap:13px}label{display:grid;gap:5px;color:#495264;font-size:14px;font-weight:650}
input{width:100%;min-height:46px;padding:10px 13px;border:1px solid #e0e2ed;border-radius:13px;background:#f7f8fc;color:#20232b;font-size:16px;font-weight:400}
input::placeholder{color:#778096}
.auth-submit{min-height:48px;border-radius:14px;margin-top:4px;font-size:16px}
.auth-submit svg{animation:turn .85s linear infinite}
.account-links{display:flex;justify-content:center;color:var(--brand-strong)}.account-links .plain{min-height:40px}
@keyframes turn{to{transform:rotate(360deg)}}
@media(prefers-reduced-motion:reduce){.auth-submit svg{animation:none}}
</style>
