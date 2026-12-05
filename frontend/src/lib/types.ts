export type Certificate = {
  id: number;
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
  automation_id?: number | null;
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
  id: number;
  certificate_id: number;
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
  id: number;
  name?: string;
  status: "renewed" | "failed";
  detail: string;
};

export type BrowseEntry = {
  name: string;
  path: string;
  is_directory: boolean;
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
};
