import { ref } from 'vue'
import { api } from './services'

export const user = ref<{ id:number; email:string } | null>(null)

export async function readSession() {
  const state = await api<{required:boolean;user:typeof user.value}>('/auth/session')
  user.value = state.user
  return state
}

export function returnPath(value:unknown) {
  if (typeof value !== 'string') return '/studio'
  const path = value.split(/[?#]/,1)[0]
  const allowed = /^\/(studio|account|decompose\/new|projects(?:\/[a-f0-9]{32}(?:\/assets|\/screens\/[a-f0-9]{32})?)?|tasks\/[a-f0-9]{32})$/
  return allowed.test(path) ? value : '/studio'
}

export function sessionChanged() {
  localStorage.setItem('gameui-session-change', crypto.randomUUID())
}
