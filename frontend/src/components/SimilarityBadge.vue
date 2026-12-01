<script setup lang="ts">
defineProps<{ score?: number | null }>()
</script>

<template>
  <span class="similarity-badge" :title="score==null?'该图尚无相似度评分':'视觉模型估算 · 相似度 '+score+'%'">
    {{score==null?'未评分':'相似度 '+score+'%'}}
  </span>
</template>

<style scoped>
.similarity-badge {
  position: absolute;
  right: 4px;
  bottom: 4px;
  max-width: calc(100% - 8px);
  padding: 2px 5px;
  background: #211e34ef;
  color: #faf9ff;
  border-radius: 4px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 11px;
  font-weight: 650;
  line-height: 1.45;
  font-variant-numeric: tabular-nums;
  pointer-events: none;
}
</style>
