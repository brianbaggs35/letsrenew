import { createRouter, createWebHashHistory, type RouterHistory } from "vue-router";
import DashboardView from "@/views/DashboardView.vue";
import CertificatesView from "@/views/CertificatesView.vue";
import CertificateDetailView from "@/views/CertificateDetailView.vue";
import NewCertificateView from "@/views/NewCertificateView.vue";
import AutomationDetailView from "@/views/AutomationDetailView.vue";
import NewAutomationView from "@/views/NewAutomationView.vue";
import RenewCertificatesView from "@/views/RenewCertificatesView.vue";
import AutomationsView from "@/views/AutomationsView.vue";
import HooksView from "@/views/HooksView.vue";
import ProvidersView from "@/views/ProvidersView.vue";
import ProviderDetailView from "@/views/ProviderDetailView.vue";
import SettingsView from "@/views/SettingsView.vue";
import LogsView from "@/views/LogsView.vue";
import LogDetailView from "@/views/LogDetailView.vue";
import StatusDetailView from "@/views/StatusDetailView.vue";
import StatusView from "@/views/StatusView.vue";
import DeploymentSettings from "@/components/settings/DeploymentSettings.vue";
import LetsEncryptSettings from "@/components/settings/LetsEncryptSettings.vue";
import RemoteConnectionsSettings from "@/components/settings/RemoteConnectionsSettings.vue";
import ProfileSettings from "@/components/settings/ProfileSettings.vue";

/** A certificate's or automation's id in the address: a random UUID that can't be guessed from another one. */
const UUID_PATTERN = "[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}";

/**
 * The app's pages. Hash URLs (`/#/settings`) keep every address working without the web server
 * having to know about them. A history can be passed in for tests.
 */
export function createAppRouter(history: RouterHistory = createWebHashHistory()) {
  return createRouter({
    history,
    routes: [
      { path: "/", name: "dashboard", component: DashboardView },
      { path: "/certificates", name: "certificates", component: CertificatesView },
      { path: "/certificates/new", name: "certificate-new", component: NewCertificateView },
      { path: "/automations", name: "automations", component: AutomationsView },
      { path: "/automations/new", name: "automation-new", component: NewAutomationView },
      {
        path: `/automations/:id(${UUID_PATTERN})`,
        name: "automation",
        component: AutomationDetailView,
      },
      { path: "/hooks", name: "hooks", component: HooksView },
      { path: "/providers", name: "providers", component: ProvidersView },
      { path: String.raw`/providers/:id(\d+)`, name: "provider", component: ProviderDetailView },
      // The providers used to be a section of the settings; old bookmarks still open them.
      { path: "/settings/dns-providers", redirect: "/providers" },
      { path: "/logs", name: "logs", component: LogsView },
      { path: String.raw`/logs/:id(\d+)`, name: "log", component: LogDetailView },
      { path: "/status", name: "status", component: StatusView },
      { path: "/status/:slug([a-z]+)", name: "status-component", component: StatusDetailView },
      { path: "/certificates/renew", name: "certificates-renew", component: RenewCertificatesView },
      {
        path: `/certificates/:id(${UUID_PATTERN})`,
        name: "certificate",
        component: CertificateDetailView,
      },
      // Certificates used to be numbered; an old bookmark opens the list instead of the dashboard.
      { path: String.raw`/certificates/:number(\d+)`, redirect: "/certificates" },
      {
        path: "/settings",
        component: SettingsView,
        redirect: "/settings/letsencrypt",
        children: [
          { path: "letsencrypt", name: "settings-letsencrypt", component: LetsEncryptSettings },
          { path: "profile", name: "settings-profile", component: ProfileSettings },
          { path: "deployment", name: "settings-deployment", component: DeploymentSettings },
          {
            path: "remote-connections",
            name: "settings-remote-connections",
            component: RemoteConnectionsSettings,
          },
        ],
      },
      { path: "/:pathMatch(.*)*", redirect: "/" },
    ],
  });
}
