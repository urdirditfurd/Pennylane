export type User = {
  id: string;
  email: string;
  totp_enabled: boolean;
  organization_id: string;
  organization_name: string;
  must_change_password?: boolean;
};

export type VatLine = {
  id?: string;
  rate_bp: number;
  base_ht_cents: number;
  vat_cents: number;
};

export type Invoice = {
  id: string;
  document_id: string | null;
  direction: "charge" | "produit";
  goods_or_services: "goods" | "services";
  third_party_id: string | null;
  third_party_name: string | null;
  nature_id: string | null;
  nature_label: string | null;
  invoice_number: string | null;
  invoice_date: string | null;
  payment_date: string | null;
  payment_method: string | null;
  currency: string;
  total_ht_cents: number;
  total_tva_cents: number;
  total_ttc_cents: number;
  deduction_coef_milli: number;
  autoliquidation: boolean;
  is_immobilisation: boolean;
  immobilisation_suggested: boolean;
  status: string;
  locked: boolean;
  duplicate_suspect: boolean;
  regularization_needed?: boolean;
  field_confidences: Record<string, number>;
  vat_lines: VatLine[];
  notes: string | null;
  created_at: string;
  validated_at: string | null;
  document_filename: string | null;
};

export type Nature = {
  id: string;
  code: string;
  label: string;
  default_direction: string;
  default_deduction_coef_milli: number;
  goods_or_services: string;
  is_asset_hint: boolean;
};

export type VatSettings = {
  regime: string;
  debit_option: boolean;
  activity_start: string | null;
  franchise_base: boolean;
  confidence_threshold: number;
  asset_threshold_cents: number;
  require_manual_validation: boolean;
  gift_annual_ceiling_cents: number;
  declaration_priority: string[];
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    credentials: "include",
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...init?.headers,
    },
  });
  if (!res.ok) {
    let detail: unknown = await res.text();
    try {
      detail = JSON.parse(detail as string);
    } catch {
      /* plain text */
    }
    throw new Error(
      typeof detail === "object" && detail && "detail" in detail
        ? JSON.stringify((detail as { detail: unknown }).detail)
        : String(detail)
    );
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<{ status: string; disclaimer: string }>("/health"),
  login: (email: string, password: string, totp_code?: string) =>
    request<User>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password, totp_code }),
    }),
  logout: () => request<{ message: string }>("/auth/logout", { method: "POST" }),
  me: () => request<User>("/auth/me"),
  changePassword: (current_password: string, new_password: string) =>
    request<{ message: string }>("/auth/change-password", {
      method: "POST",
      body: JSON.stringify({ current_password, new_password }),
    }),
  listInvoices: (params?: Record<string, string>) => {
    const q = params ? `?${new URLSearchParams(params)}` : "";
    return request<{ items: Invoice[]; totals: Record<string, number>; count: number }>(
      `/invoices${q}`
    );
  },
  getInvoice: (id: string) => request<Invoice>(`/invoices/${id}`),
  updateInvoice: (id: string, body: Record<string, unknown>) =>
    request<Invoice>(`/invoices/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  validateInvoice: (id: string) =>
    request<Invoice>(`/invoices/${id}/validate`, { method: "POST" }),
  createManual: (body: Record<string, unknown>) =>
    request<Invoice>("/invoices/manual", { method: "POST", body: JSON.stringify(body) }),
  upload: async (files: FileList | File[], source: "upload" | "photo" = "upload") => {
    const fd = new FormData();
    Array.from(files).forEach((f) => fd.append("files", f));
    const res = await fetch(`/api/documents/upload?source=${source}`, {
      method: "POST",
      credentials: "include",
      body: fd,
    });
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  },
  natures: () => request<Nature[]>("/settings/natures"),
  getVatSettings: () => request<VatSettings>("/settings/vat"),
  patchVatSettings: (body: Partial<VatSettings>) =>
    request<VatSettings>("/settings/vat", { method: "PATCH", body: JSON.stringify(body) }),
  declarationPeriods: (year: number) =>
    request<PeriodOption[]>(`/declarations/periods?year=${year}`),
  getDeclaration: (period: string) =>
    request<Declaration>(`/declarations/${encodeURIComponent(period)}`),
  declarePeriod: (period: string) =>
    request<Declaration>(`/declarations/${encodeURIComponent(period)}/declare`, {
      method: "POST",
    }),
  unlockPeriod: (period: string, reason: string) =>
    request<{ message: string }>(
      `/declarations/${encodeURIComponent(period)}/unlock`,
      { method: "POST", body: JSON.stringify({ reason }) }
    ),
  exportUrl: (period: string, kind: "pdf" | "csv" | "xlsx" | "zip") =>
    `/api/declarations/${encodeURIComponent(period)}/export/${kind}`,
};

export type PeriodOption = {
  label: string;
  start: string;
  end: string;
  declared: boolean;
};

export type DeclarationLine = {
  code: string;
  form_line: string;
  label: string;
  kind: string;
  rate_bp: number | null;
  amount_cents: number;
  invoice_ids: string[];
  contributions: Array<{
    invoice_id: string;
    amount_cents: number;
    third_party_name: string | null;
    invoice_number: string | null;
    document_id: string | null;
  }>;
};

export type Declaration = {
  vat_return_id: string | null;
  status: string;
  period_label: string;
  period_start: string;
  period_end: string;
  regime: string;
  form_year: number;
  carried_credit_cents: number;
  collected_total_cents: number;
  deductible_assets_cents: number;
  deductible_other_cents: number;
  net_cents: number;
  to_review_count: number;
  line_numbers_warning: string;
  disclaimer: string;
  alerts: string[];
  lines: DeclarationLine[];
  invoice_ids: string[];
};

export function euros(cents: number): string {
  return (cents / 100).toLocaleString("fr-FR", {
    style: "currency",
    currency: "EUR",
  });
}

export function rateLabel(bp: number): string {
  return `${(bp / 100).toLocaleString("fr-FR", { maximumFractionDigits: 2 })} %`;
}
