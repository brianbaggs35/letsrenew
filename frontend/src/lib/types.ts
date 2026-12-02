export type Certificate = {
  id: number;
  name: string;
  domains: string[];
  cert_path: string;
  expires_at: string | null;
  days_left: number | null;
  expired: boolean | null;
  available: boolean;
  managed: boolean;
  deploy_path: string | null;
  serves_app: boolean;
};

export type Provider = {
  id: number;
  name: string;
  plugin: string;
  package: string;
  has_credentials: boolean;
};

export type CatalogItem = { name: string; plugin: string; package: string };
