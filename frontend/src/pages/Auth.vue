<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router'
import AuthForm from '../components/AuthForm.vue'
import { returnPath } from '../session'
import artwork from '../assets/auth-backpack.webp'

const route=useRoute(), router=useRouter()
</script>

<template>
  <main class="auth-page">
    <RouterLink to="/" class="brand auth-home"><span class="brand-g">G</span>Game UI Studio</RouterLink>
    <div class="auth-layout">
      <figure class="auth-art"><img :src="artwork" alt="游戏背包界面设计示例"><figcaption>把游戏 UI 拆成可编辑素材</figcaption></figure>
      <section class="auth-card" aria-labelledby="auth-title">
        <h1 id="auth-title">欢迎使用 Game UI Studio</h1>
        <AuthForm @authenticated="router.replace(returnPath(route.query.next))"/>
      </section>
    </div>
  </main>
</template>

<style scoped>
.auth-page{min-height:100svh;padding:clamp(20px,4vw,54px);background:radial-gradient(ellipse at 12% 10%,#ede9ff,transparent 48%),#f7f8fc}
.auth-home{width:max-content}.auth-home .brand-g{border-radius:12px}
.auth-layout{width:min(1050px,100%);margin:clamp(30px,9vh,90px) auto 0;display:grid;grid-template-columns:1.15fr .85fr;align-items:center;gap:clamp(24px,5vw,72px)}
.auth-art{padding:15px;border:1px solid #fff;border-radius:28px;background:#ffffffa8;box-shadow:0 14px 55px #32285a15}
.auth-art img{width:100%;border-radius:17px}
.auth-art figcaption{font-size:17px;font-weight:650;padding:15px 8px 4px}
.auth-card{padding:clamp(24px,3.3vw,39px);border:1px solid #fff;border-radius:29px;background:#fffefc;box-shadow:0 20px 60px #30245714}
.auth-card h1{font-size:26px;margin-bottom:22px}
@media(max-width:760px){.auth-layout{grid-template-columns:1fr;max-width:440px;margin-top:42px}.auth-art{display:none}}
</style>
