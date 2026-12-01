import { api } from './services'

export function imageInputError(file:File) {
  if(!file.size || file.size>16*1024*1024 || !['image/png','image/jpeg','image/webp'].includes(file.type))
    return '请选择不超过 16 MB 的 PNG、JPG 或 WebP 图片。'
  return ''
}

export function imageTaskName(file:File) {
  return file.name.replace(/\.[^.]+$/,'').trim().slice(0,100) || '未命名界面'
}

export function createImageTask(project:string, file:File, name:string, mode:string, notes='', screen='') {
  const form=new FormData()
  form.append('image',file)
  form.append('name',name)
  form.append('mode',mode)
  form.append('notes',notes)
  if(screen)form.append('screen',screen)
  return api<{id:string}>('/projects/'+project+'/runs',form)
}
