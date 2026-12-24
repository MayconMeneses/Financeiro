// Permite instalar como aplicativo e avisar quando o sistema está fechado.
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/servico.js").catch(() => {});
}
