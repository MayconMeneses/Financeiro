// Permite instalar como aplicativo e avisar quando o sistema está fechado.
// O endereço parte do manifesto, porque o sistema pode não estar na raiz do domínio.
const manifesto = document.querySelector("link[rel=manifest]");
if ("serviceWorker" in navigator && manifesto) {
  navigator.serviceWorker.register(new URL("servico.js", manifesto.href)).catch(() => {});
}
