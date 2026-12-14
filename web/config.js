// Configuración pública (sin secretos). DATA_BASE: de dónde lee la app los JSON del ciclo automático.
// En local (tools/serve) se usa ../data/out/ automáticamente.
window.STATSIA_CONFIG = {
  DATA_BASE: location.hostname.endsWith("github.io") ? "https://raw.githubusercontent.com/Raulangel21614-tech/stats-ia/data/" : null,
  NTFY_PREFIX: "statsia-069740fadb",  // mismo valor que NTFY_PREFIX en .github/workflows/cycle.yml
};
