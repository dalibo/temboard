<script setup>
defineProps(["pg_host", "pg_port", "pg_data", "pg_version_summary", "cpu", "mem_gb"]);
</script>

<template>
  <div class="alert text-body-secondary mx-auto pa-6">
    <h2 class="text-center">
      <span>{{ pg_host }}</span
      >:<span>{{ pg_port }}</span>
    </h2>
    <p class="text-center">
      <span v-if="cpu && mem_gb"
        ><span>{{ cpu }}</span> CPU - <span>{{ mem_gb }}</span> GB memory<br
      /></span>
      <strong v-if="pg_version_summary && pg_data"
        ><span>{{ pg_version_summary }}</span> serving <span>{{ pg_data }}</span
        >.</strong
      ><br />
    </p>
  </div>
</template>
