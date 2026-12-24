export type Certificate = {
  id: string;
  name: string;
  domains: string[];
  cert_path: string;
  key_path: string | null;
  provider_id: number | null;
  created_at: string;
  issued_at: string | null;
  expires_at: string | null;
  issuer: string | null;
  days_left: number | null;
  expired: boolean | null;
  available: boolean;
  managed: boolean;
  /** Set up for renewal, but Let's Renew has not issued it yet: the existing files are in use. */
  pending_issue?: boolean;
  /** The connection the existing files are on, when they are remote and nothing was issued yet. */
  source_connection_id?: number | null;
  automation_id?: string | null;
  automation_enabled?: boolean;
  deploy_path: string | null;
  serves_app: boolean;
  /** Local certificates are on this machine; remote ones are copied to, or read from, another. */
  location: CertificateLocation;
  remote_connection_id: number | null;
  remote_connection_name: string | null;
  remote_deploy_path: string | null;
};

export type RenewalAutomation = {
  id: string;
  certificate_id: string;
  enabled: boolean;
  created_at: string;
  certificate: Certificate;
};

export type CertificateLocation = "local" | "remote";

export type Provider = {
  id: number;
  name: string;
  plugin: string;
  package: string;
  enabled: boolean;
  has_credentials: boolean;
  /** The names of the credentials that are saved. Their values are never sent. */
  configured_fields: string[];
  /** The saved settings that are not secret, such as an endpoint, so a form can show them. */
  values: Record<string, string>;
  options: Record<string, string>;
};

export type CatalogField = { key: string; label: string; secret: boolean; optional: boolean };

export type CatalogItem = {
  name: string;
  plugin: string;
  package: string;
  fields: CatalogField[];
};

export type Settings = {
  acme_email: string;
  acme_staging: boolean;
  renew_before_days: number;
  /** Where browsing a remote machine starts: usually Certbot's live directory. */
  remote_certificate_directory: string;
  /** Hooks that run a command over SSH after a renewal are off until this is on. */
  allow_remote_commands: boolean;
  hook_timeout_seconds: number;
};

export type RemoteConnection = {
  id: number;
  name: string;
  host: string;
  port: number;
  username: string;
  auth_method: "password" | "key";
  key_path: string | null;
  has_password: boolean;
  has_private_key: boolean;
  has_passphrase: boolean;
  host_key_type: string | null;
  host_key_fingerprint: string | null;
};

/** The answer to testing a connection whose host key has not been trusted yet. */
export type HostKeyPrompt = { status: "untrusted_host_key"; key_type: string; fingerprint: string };

/** Where a certificate's copies go, as the copy wizards edit them. */
export type DestinationForm = {
  location: CertificateLocation;
  deploy_path: string;
  serve_app: boolean;
  remote_connection_id: number;
  remote_deploy_path: string;
};

/** One certificate's outcome from renewing several at once. */
export type RenewResult = {
  id: string;
  name?: string;
  status: "renewed" | "failed";
  detail: string;
};

/** What the browser shows for a certificate, read from the certificate file itself. */
export type BrowseCertificateDetails = {
  common_name: string;
  domains: string[];
  issued_at: string;
  expires_at: string;
  issuer: string;
};

export type BrowseEntry = {
  name: string;
  path: string;
  is_directory: boolean;
  /** Present on a certificate file, and on a folder that holds one. */
  details?: BrowseCertificateDetails;
};

export type BrowseResult = {
  path: string;
  parent: string;
  entries: BrowseEntry[];
};

export type CertificateInspection = {
  name: string;
  domains: string[];
  issued_at: string;
  expires_at: string;
  issuer: string;
};

export type CertificateAdoption = CertificateInspection & {
  location: CertificateLocation;
  remote_connection_id: number | null;
  /** The folder the certificate was chosen in, offered as the destination of the new one. */
  source_directory?: string;
  /** The files of the certificate that is already tracked, kept as they are. */
  cert_path?: string;
  key_path?: string | null;
};

/** What a step after a renewal does: copy the files, link to them, or run a command over SSH. */
export type HookKind = "copy" | "symlink" | "command";

export type HookStatus = "ok" | "failed";

/** What a hook does, which is the same for every certificate that uses it. */
export type HookDefinition = {
  id: number;
  name: string;
  kind: HookKind;
  remote_connection_id: number | null;
  remote_connection_name: string | null;
  directory: string | null;
  link_target_directory: string | null;
  command: string | null;
  all_files: boolean;
  enabled: boolean;
  created_at: string;
};

/** A hook as one certificate uses it: with how it last went for that certificate. */
export type DeployHook = HookDefinition & {
  certificate_id: string;
  last_run_at: string | null;
  last_status: HookStatus | null;
  last_detail: string | null;
  /** How many other certificates use the same hook. */
  other_certificates: number;
};

export type HookCertificate = { id: string; name: string };

/** A hook on the Hooks page, with every certificate that uses it. */
export type SharedHook = HookDefinition & { certificates: HookCertificate[] };

/** A hook as the dialog edits it; a connection id of 0 means this machine's deployment mount. */
export type HookForm = {
  name: string;
  kind: HookKind;
  remote_connection_id: number;
  directory: string;
  link_target_directory: string;
  command: string;
  all_files: boolean;
  enabled: boolean;
};

export type HookResult = { id: number; name: string; status: HookStatus; detail: string };

export type DiscoveredCertificate = CertificateInspection & {
  cert_path: string;
  key_path: string | null;
  /** Issued by Let's Encrypt (or its staging service). */
  letsencrypt: boolean;
};

export type DiscoveryResult = {
  path: string;
  certificates: DiscoveredCertificate[];
  /** Folders the scan ran out of time or room to look in. */
  unchecked_directories: number;
};

export type ImportOutcome = { name: string; status: "imported" | "failed"; detail: string };

export type LogLevel = "info" | "warning" | "error";

/** One line of the Logs page: something that happened to a certificate. */
export type LogEntry = {
  id: number;
  /** The certificate's name; it stays even after the certificate is no longer tracked. */
  certificate: string;
  level: LogLevel;
  message: string;
  detail: string | null;
  created_at: string;
};

export type LogPage = { logs: LogEntry[]; has_more: boolean };

/** The private keys in the key folder that is mounted into the container. */
export type KeyFiles = { directory: string; files: string[]; encrypted: string[] };

export type ComponentState = "operational" | "degraded" | "down" | "unavailable";

export type StatusComponent = {
  name: string;
  slug: string;
  status: ComponentState;
  version: string | null;
  detail: string;
};

export type StatusReport = {
  overall_status: "operational" | "degraded";
  checked_at: string;
  components: StatusComponent[];
};

/** One component of the status page, with what it does and the facts that explain it. */
export type StatusDetail = StatusComponent & {
  about: string;
  checked_at: string;
  facts: { label: string; value: string | null }[];
};

export type ProgressStage = "plugin" | "certbot" | "copy" | "hooks";

/** What a request that issues or renews is doing, as the server last saw it. */
export type ProgressSnapshot = {
  certificate: string;
  stage: ProgressStage;
  completed: number;
  lines: string[];
};
