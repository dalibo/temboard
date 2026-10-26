import { Tooltip } from "bootstrap";
import DataTablesLib from "datatables.net-bs5";
import "datatables.net-buttons-bs5";
import DataTable from "datatables.net-vue3";
import $ from "jquery";
import { createApp } from "vue";

import DeleteDialog from "./components/DeleteDialog.vue";
import InstanceDetails from "./components/settings/InstanceDetails.vue";
import NewInstanceWizard from "./components/settings/NewInstanceWizard.vue";
import UpdateInstanceDialog from "./components/settings/UpdateInstanceDialog.vue";

DataTable.use(DataTablesLib);

createApp({
  components: {
    "new-instance-wizard": NewInstanceWizard,
    "update-instance-dialog": UpdateInstanceDialog,
    deletedialog: DeleteDialog,
    instancedetails: InstanceDetails,
  },
  created() {
    this.$nextTick(() => {
      const table = new DataTablesLib("#tableInstances", {
        pageLength: 50,
        stateSave: true,
        columns: [
          { width: "auto" }, // server
          { width: "auto" }, // postgresql
          { width: "auto" }, // agent
          { width: "6rem" }, // notify
          { width: "6rem", orderable: false }, // actions
        ],
        layout: {
          topStart: "search",
          topEnd: [
            {
              buttons: [
                {
                  attr: {
                    title: "Download inventory as CSV",
                    id: "buttonDownload",
                    "data-bs-toggle": "tooltip",
                  },
                  className: "btn btn-sm btn-secondary",
                  text: `<i class="fa-solid fa-download"></i>`,
                  action: function () {
                    /**
                     * Use temBoard UI API instead of datatable export. UI export includes
                     * more data and has reordered column.
                     */
                    const filter = $(".dt-search input", table.table().container()).val();
                    const url = new URLSearchParams({ filter });
                    window.location.replace("/instances.csv?" + url.toString());
                  },
                },
              ],
            },
            {
              buttons: [
                {
                  text: "New instance",
                  className: "btn btn-sm btn-success ms-1",
                  attr: {
                    id: "buttonNewInstance",
                    "data-bs-toggle": "modal",
                    "data-bs-target": "#modalNewInstance",
                  },
                },
              ],
            },
          ],
        },
      });
      document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach((el) => new Tooltip(el));
    });
  },
  methods: {
    openEditDialog(event) {
      const dataset = event.currentTarget.dataset;
      this.$refs.update_modal.open(dataset.agentAddress, dataset.agentPort);
    },
    openDeleteDialog(event) {
      const dataset = event.currentTarget.dataset;
      this.$refs.delete_modal.open(`/json/instances/${dataset.agentAddress}/${dataset.agentPort}`);
    },
  },
}).mount("#vue-app");
