// Configuración pública (sin secretos). DATA_BASE: de dónde lee la app los JSON del ciclo automático.
// En local (tools/serve) se usa ../data/out/ automáticamente.
window.STATSIA_CONFIG = {
  DATA_BASE: location.hostname.endsWith("github.io") ? "https://raw.githubusercontent.com/Raulangel21614-tech/stats-ia/data/" : null,
  // avisos de la cesta con la app cerrada. Las dos claves son públicas por diseño: solo permiten guardar la propia cesta.
  PUSH_URL: null,  // apagado hasta crear la tabla (parley-ia/supabase/003): "https://eoxrreozojhnjqevvwtv.supabase.co"
  PUSH_KEY: "sb_publishable_WzWr0EPdB5c6pgSyD_KQQw_CssHSNgq",
  VAPID_PUBLIC: "BF9sNdUGjTIn-p-MPWnufFtW7X-lIH8dUCrZwe2AtcdoKyd13PAS6AZ21zeqV49vtxIKH3ll7DX9QFEIPWngzbI",
  NTFY_PREFIX: "statsia-069740fadb",  // mismo valor que NTFY_PREFIX en .github/workflows/cycle.yml
};
