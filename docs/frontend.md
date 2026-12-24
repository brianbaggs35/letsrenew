# Frontend guide

The web app is Vue 3 and Vite, styled with Tailwind CSS 4 and built from
[shadcn/vue](https://www.shadcn-vue.com) components. Everything lives in `frontend/`.

## How it is put together

| Path                                    | What it is                                                                                                                                                                                                                                                                                                                  |
| --------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `frontend/src/main.ts`                  | Mounts the app, installs the router and loads the styles.                                                                                                                                                                                                                                                                   |
| `frontend/src/App.vue`                  | Shows the first-run setup wizard, the sign-in page or, once signed in, the app shell around the current page. Owns the session and workspace.                                                                                                                                                                               |
| `frontend/src/router.ts`                | The pages and their addresses (hash URLs such as `/#/settings/profile`). Add a page here. A certificate's address ends in its UUID; an old numeric address redirects to the list.                                                                                                                                           |
| `frontend/src/navigation.ts`            | The sidebar menu entries. Add a line here and the page appears in the menu.                                                                                                                                                                                                                                                 |
| `frontend/src/style.css`                | Tailwind, the colour tokens for the light and dark themes, and base styles. Change colours here.                                                                                                                                                                                                                            |
| `frontend/src/views/`                   | One file per page (`DashboardView`, `CertificatesView` for the index, `NewCertificateView`, `CertificateDetailView`, `ProvidersView` and `ProviderDetailView`, `AutomationsView` and `AutomationDetailView`, `LogsView` and `LogDetailView`, `StatusView` and `StatusDetailView`, `SettingsView`). A view only arranges components.             |
| `frontend/src/components/shared/`       | The shared components below. Build pages from these before writing new markup.                                                                                                                                                                                                                                              |
| `frontend/src/components/layout/`       | Page chrome: `AppShell` (collapsible sidebar, top bar), `AppSidebar`, `LoginLayout`, `LoginPanel` (username and password), `StatsOverview`, `ThemeToggle`.                                                                                                                                                                  |
| `frontend/src/components/dashboard/`    | The dashboard's panels: `ExpiryList` (soonest expirations), `HealthSummary` (breakdown and renewal facts), `GettingStarted` (first-run steps).                                                                                                                                                                              |
| `frontend/src/components/certificates/` | `CertificateFilters` and `CertificateTable` for the index, the issue/import/adoption forms, the reusable local/remote `FilePicker`, and `DiscoverDialog`, which scans a folder and adds what it finds (adding only watches a certificate; renewal is set up later from its page).                                           |
| `frontend/src/components/automations/`  | `RecentActivity`, the latest log events for one automation's certificate.                                                                                                                                                                                                                                                   |
| `frontend/src/components/hooks/`        | `DeployHooksSection` (a certificate's post-renewal hooks, with run, change, use an existing hook and stop using one), `UseHookDialog` (the hooks a certificate can start using), `HookCertificatesDialog` (which certificates use a hook) and `HookDialog`, the form for one hook. `views/HooksView.vue` is the Hooks page. |
| `frontend/src/components/providers/`    | The DNS Providers pages' parts: the DNS provider list, the guided provider form, `ProviderEditDialog`, which changes a saved provider, and `PluginStatus`, which installs a plugin. Credentials use `shared/SecretInput`, hidden as they are typed.                                                                         |
| `frontend/src/components/setup/`        | `SetupWizard`, the four first-run steps (setup code, admin account, Let's Encrypt test, remote machines) shown until setup is complete.                                                                                                                                                                                     |
| `frontend/src/components/settings/`     | The Settings tabs: `LetsEncryptSettings`, `ProfileSettings`, `RemoteConnectionsSettings`, `DeploymentSettings`.                                                                                                                                                                                                             |
| `frontend/src/components/ui/`           | The shadcn/vue primitives, listed below.                                                                                                                                                                                                                                                                                    |
| `frontend/src/composables/`             | `useSession` (sign-in, the first-run setup state and the API client), `useWorkspace` (certificates, providers, settings, remote connections and their actions), `workspace-context` (hands the workspace to pages), `useTheme` (light and dark).                                                                            |
| `frontend/src/lib/`                     | `utils.ts` (`cn`, the class-name helper every component uses), `types.ts` (API shapes), `certificate-status.ts` (expiry labels and colours), `certificate-filters.ts` (filtering and sorting the index).                                                                                                                    |
| `frontend/components.json`              | shadcn/vue settings, so its CLI knows where to put components.                                                                                                                                                                                                                                                              |

## Shared components (`frontend/src/components/shared/`)

Reusable pieces built from the primitives. Each has its own tests in `shared.test.ts` and is used
by more than one page; if you find yourself copying markup between pages, add one here.

| Component       | File                         | Used for                                                                                                 |
| --------------- | ---------------------------- | -------------------------------------------------------------------------------------------------------- |
| PageHeader      | `shared/PageHeader.vue`      | The top of a page: small label, heading, description, and an `actions` slot for buttons.                 |
| SectionCard     | `shared/SectionCard.vue`     | A titled panel (h2 with description) with an `actions` slot beside the title. Every page section is one. |
| StatCard        | `shared/StatCard.vue`        | A headline number with an icon and label; shows a skeleton while loading.                                |
| EmptyState      | `shared/EmptyState.vue`      | The message and icon for a list with nothing in it, with an optional `action` slot.                      |
| ItemRow         | `shared/ItemRow.vue`         | One bordered row in a list: title, subtitle, a `meta` slot for badges and an `actions` slot for buttons. |
| StatusBadge     | `shared/StatusBadge.vue`     | A coloured status label; `tone` is success, warning, danger, neutral or brand.                           |
| FormField       | `shared/FormField.vue`       | A label, control, hint and error tied together. The control takes the slot's `id` and `label`.           |
| ConfirmDialog   | `shared/ConfirmDialog.vue`   | "Are you sure?" before something that can't be undone. `v-model:open`, emits `confirm`.                  |
| PageBreadcrumb  | `shared/PageBreadcrumb.vue`  | The path to a nested page; every item but the last links back.                                           |
| DescriptionList | `shared/DescriptionList.vue` | Labels with their values, such as the facts about one certificate; an empty value shows a dash.          |
| ProgressDialog  | `shared/ProgressDialog.vue`  | The window that follows issuing and renewing (`composables/useProgress` asks the server each second).    |

Wizards (multi-step flows) share `wizard/WizardProgress.vue`: a progress bar, the current step's
name and the list of steps. Each wizard keeps its own step checks, and its Back and Next buttons
sit below the step's fields. The certificate wizard (`certificates/CertificateWizard.vue`) is the
first one; new wizards should use the same progress component so they look the same.

Certificate-specific pieces (`certificates/CertificateRow.vue`, `lib/certificate-status.ts`) build
on these and live with their feature.

## The shadcn/vue primitives (`frontend/src/components/ui/`)

These are the building blocks. Use them instead of raw HTML controls so the app looks and behaves
the same everywhere. Add more with the CLI, from `frontend/`:

```sh
npx shadcn-vue@latest add <component>
```

The CLI copies source into `src/components/ui/`, so the files are ours to read and change. Two
things to know after running it: change any import of `"cn"` to `"@/lib/utils"`, and run
`npx prettier --write src`. That folder is excluded from SonarQube because it is generated.

| Component     | Folder              | Used for                                                                                                                |
| ------------- | ------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| Alert         | `ui/alert/`         | Inline messages, such as a failed sign-in or the plugin security notice.                                                |
| Alert dialog  | `ui/alert-dialog/`  | The dialog behind `ConfirmDialog`.                                                                                      |
| Badge         | `ui/badge/`         | Small status labels. Variants `success`, `warning` and `danger` were added for certificate status.                      |
| Breadcrumb    | `ui/breadcrumb/`    | The path to the current page, through `PageBreadcrumb`.                                                                 |
| Button        | `ui/button/`        | Every action. Variants: default, secondary, outline, ghost, destructive, link. Sizes include `icon` and `icon-sm`.      |
| Card          | `ui/card/`          | The panels every page is made of. `CardTitle` takes `as` to pick h2 or h3.                                              |
| Checkbox      | `ui/checkbox/`      | On/off choices in forms.                                                                                                |
| Dialog        | `ui/dialog/`        | Modal forms and windows, such as the progress window.                                                                   |
| Dropdown menu | `ui/dropdown-menu/` | Row action menus (not yet used).                                                                                        |
| Field         | `ui/field/`         | A label, control and help text laid out together. Use for every form input.                                             |
| Input         | `ui/input/`         | Single-line text.                                                                                                       |
| Label         | `ui/label/`         | Form labels (`FieldLabel` wraps it).                                                                                    |
| Native select | `ui/native-select/` | Drop-down lists. It is the browser's own select, so it works well on phones and with a keyboard.                        |
| Progress      | `ui/progress/`      | Progress bars, such as the one in the progress window.                                                                  |
| Select        | `ui/select/`        | A custom drop-down for when a native one is not enough (not yet used).                                                  |
| Separator     | `ui/separator/`     | A divider line.                                                                                                         |
| Sidebar       | `ui/sidebar/`       | The collapsible menu in `AppSidebar` (icons only when collapsed, a slide-in sheet on phones; Ctrl or Cmd+B toggles it). |
| Sheet         | `ui/sheet/`         | Slide-in panels, such as a mobile menu (not yet used).                                                                  |
| Skeleton      | `ui/skeleton/`      | Loading placeholders.                                                                                                   |
| Sonner        | `ui/sonner/`        | The toast host, mounted once in `App.vue`. Call `toast.success` or `toast.error` from `vue-sonner`.                     |
| Switch        | `ui/switch/`        | On/off settings, such as the staging environment.                                                                       |
| Table         | `ui/table/`         | Data tables, such as the certificate index. Hide less important columns on phones with `hidden sm:table-cell`.          |
| Tabs          | `ui/tabs/`          | The sections of the Settings page.                                                                                      |
| Textarea      | `ui/textarea/`      | Multi-line text.                                                                                                        |
| Tooltip       | `ui/tooltip/`       | Short hints on hover and focus (not yet used).                                                                          |

## Rules for new UI

- Colours come from the tokens in `style.css` (`bg-primary`, `text-muted-foreground`,
  `text-destructive`, and so on), never fixed colours, so the dark theme keeps working.
- Icons come from `@lucide/vue`. Give a decorative icon `aria-hidden="true"`, and an icon-only
  button an `aria-label`.
- Every input has a visible label tied to it by `for` and `id`.
- Lay out with Tailwind's responsive prefixes and check 320px wide; the end-to-end tests fail on
  sideways scrolling and on accessibility violations in both themes.
- Report the outcome of an action with a toast; keep errors that belong to a form next to it.

## Checks

From `frontend/`: `npm run lint`, `npm run format:check`, `npm run typecheck`,
`npm run test:coverage` (90% minimum), `npm run test:e2e`, or `npm run test:e2e:coverage` to
generate a separate Playwright HTML and LCOV coverage report in `coverage/playwright/report/`.
