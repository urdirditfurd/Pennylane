/** Textes FR regroupés pour i18n ultérieur. */
export const fr = {
  appName: "TVA Facile",
  tagline: "Vos factures, votre TVA — sans friction.",
  disclaimer:
    "Outil d'aide à la préparation. Vérifier avec la notice officielle du formulaire en vigueur ou avec votre expert-comptable.",
  nav: {
    capture: "Capturer",
    review: "À vérifier",
    list: "Suivi",
    declaration: "CA3",
    manual: "Saisie",
    settings: "Paramètres",
  },
  declaration: {
    title: "Déclaration CA3",
    period: "Période",
    declare: "Marquer comme déclarée",
    unlock: "Déverrouiller",
    unlockReason: "Motif du déverrouillage",
    exports: "Exports",
    trace: "Factures composant ce montant",
    netDue: "TVA nette à payer",
    netCredit: "Crédit de TVA",
  },
  auth: {
    login: "Connexion",
    email: "E-mail",
    password: "Mot de passe",
    totp: "Code 2FA",
    logout: "Déconnexion",
  },
  capture: {
    photo: "Prendre en photo",
    import: "Importer un fichier",
    drop: "Glissez vos factures ici",
    dropHint: "JPG, PNG, HEIC, PDF — plusieurs fichiers acceptés",
  },
  invoice: {
    date: "Date",
    party: "Tiers",
    nature: "Nature",
    ht: "HT",
    tva: "TVA",
    ttc: "TTC",
    status: "Statut",
    validate: "Valider",
    save: "Enregistrer",
    paymentDate: "Date d'encaissement",
    immobilisation: "Immobilisation",
    suggestedAsset: "Suggestion immobilisation (≥ seuil HT)",
  },
  status: {
    processing: "Extraction…",
    to_review: "À vérifier",
    validated: "Validée",
    declared: "Déclarée",
  },
  settings: {
    regime: "Régime de TVA",
    threshold: "Seuil de confiance",
    asset: "Seuil immobilisation (centimes)",
    manualOnly: "Validation manuelle obligatoire",
    password: "Mot de passe",
    currentPassword: "Mot de passe actuel",
    newPassword: "Nouveau mot de passe",
    confirmPassword: "Confirmer",
    changePassword: "Changer le mot de passe",
  },
} as const;

export type Messages = typeof fr;

export function t(): Messages {
  return fr;
}
