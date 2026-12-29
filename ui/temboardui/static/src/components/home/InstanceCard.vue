<script setup>
import { vBTooltip } from "bootstrap-vue-next";
import Dygraph from "dygraphs";
import "dygraphs/dist/dygraph.css";
import $ from "jquery";
import _ from "lodash";
import { computed, onMounted, ref, watch } from "vue";

import Checks from "./Checks.vue";
import Sparkline from "./Sparkline.vue";

const load1_data = ref(null);
const load1_last = ref("N/A");
const tps_data = ref(null);
const tps_last = ref("N/A");

const props = defineProps(["end", "refreshInterval", "start", "status_value", "instance"]);

const dashboard_url = computed(() => {
  return ["/server", props.instance.agent_address, props.instance.agent_port, "dashboard"].join("/");
});

const hasMonitoring = computed(() => {
  return props.instance.plugins.indexOf("monitoring") != -1;
});

onMounted(() => {
  fetchTPS();
  fetchLoad1();
});

function fetchLoad1() {
  fetchMetric("load1").done((data) => {
    if (data) {
      load1_data.value = data;
    }
  });
}

function fetchTPS() {
  fetchMetric("tps").done((data) => {
    if (data) {
      tps_data.value = data;
    }
  });
}

function fetchMetric(metric) {
  var url = ["/server", props.instance.agent_address, props.instance.agent_port, "monitoring/data", metric].join("/");
  var params = "?start=" + props.start.toISOString() + "&end=" + props.end.toISOString();
  return $.get(url + params);
}

function setLastLoad1(last_value) {
  // Use Dygraphs to parse CSV and report last point in VueJS context.
  load1_last.value = last_value || "N/A";
}

function setLastTPS(last_value) {
  // Use Dygraphs to parse CSV and report last point in VueJS context.
  tps_last.value = last_value || "N/A";
}

function formatBytes(bytes) {
  const sizes = ["B", "KB", "MB", "GB", "TB"];
  if (bytes == 0) {
    return "0 B";
  }
  const i = parseInt(Math.floor(Math.log(bytes) / Math.log(1024)));
  return Math.round(bytes / Math.pow(1024, i), 2) + " " + sizes[i];
}

defineExpose({ fetchLoad1, fetchTPS });
</script>

<template>
  <div
    :class="[
      'card',
      {
        'border-danger bg-danger-light border-2': status_value >= 1000000,
        'border-warning bg-warning-light': status_value >= 1000,
      },
    ]"
  >
    <div class="card-body p-2" style="min-height: 150px">
      <div class="row">
        <div class="col-md-12">
          <p class="mb-0 overflow-ellipsis">
            <strong>
              <i class="fa" :class="instance.is_standby ? 'fa-clone' : 'fa-database'"></i>
              <a
                :href="dashboard_url"
                v-b-tooltip.body="
                  instance.pg_version_summary + ' listening on ' + [instance.hostname, instance.pg_port].join(':')
                "
                class="instance-link"
              >
                {{ instance.cluster_name }}
              </a>
            </strong>
          </p>
          <p class="mb-0 small">
            <span class="pg_version me-1" :class="{ 'text-body-secondary': !instance.pg_version_summary }">{{
              instance.pg_version_summary || "Unknown version"
            }}</span>
            <span
              v-if="instance.is_standby"
              class="badge text-bg-secondary me-1"
              v-b-tooltip.body="
                `Replication lag:
              ${formatBytes(instance.replication_lag_bytes)}`
              "
              >standby</span
            >
            <span v-else class="badge text-bg-primary me-1">primary</span>
            <span class="badge border text-body-secondary" :title="'Instance in environment ' + instance.environment">{{
              instance.environment
            }}</span>
          </p>
          <Checks :instance="instance"></Checks>
        </div>
      </div>
      <div class="row" v-if="hasMonitoring">
        <div class="col-6 mt-2 small text-center text-nowrap">
          <span class="text-body-secondary" v-if="tps_last">TPS: </span>
          <span class="badge text-bg-secondary" v-if="tps_last">
            {{ tps_last }}
          </span>
          <Sparkline
            :data="tps_data"
            :start="start"
            :end="end"
            :colors="['rgba(0, 188, 18, 0.4)', 'rgba(188, 0, 0, 1)']"
            @chart-rendered="setLastTPS"
            ref="tps_chart"
            class="sparkline-container"
            v-b-tooltip.bottom.body="'Transations / sec (last hour)'"
          >
          </Sparkline>
        </div>
        <div class="col-6 mt-2 small text-center text-nowrap">
          <span class="text-body-secondary" v-if="load1_last">Loadavg: </span>
          <span class="badge text-bg-secondary" v-if="load1_last">
            {{ load1_last }}
          </span>
          <div ref="chart" v-b-tooltip.bottom.body="'Load average (last hour)'"></div>
          <Sparkline
            :data="load1_data"
            :start="start"
            :end="end"
            :colors="['#FAA43A']"
            @chart-rendered="setLastLoad1"
            ref="load1_chart"
            class="sparkline-container"
            v-b-tooltip.bottom.body="'Load average (last hour)'"
          >
          </Sparkline>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.sparkline-container {
  height: 30px;
}
</style>
