// Guarda só a página de aviso e os arquivos visuais. Nenhuma página com dados é armazenada.
const CAIXA = "financeiro-{{ versao }}";
const AVISO = "{{ aviso }}";
const ARQUIVOS = [AVISO{% for a in arquivos %}, "{{ a }}"{% endfor %}];

self.addEventListener("install", (evento) => {
  const pedidos = ARQUIVOS.map((a) => new Request(a, { credentials: "omit", cache: "reload" }));
  evento.waitUntil(caches.open(CAIXA).then((c) => c.addAll(pedidos)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (evento) => {
  const velhas = (nomes) => nomes.filter((n) => n !== CAIXA).map((n) => caches.delete(n));
  evento.waitUntil(caches.keys().then((n) => Promise.all(velhas(n))).then(() => self.clients.claim()));
});

self.addEventListener("fetch", (evento) => {
  const pedido = evento.request;
  if (pedido.method !== "GET") return;
  if (pedido.mode === "navigate") {
    evento.respondWith(fetch(pedido).catch(() => caches.match(AVISO)));
  } else if (ARQUIVOS.includes(new URL(pedido.url).pathname)) {
    evento.respondWith(fetch(pedido).catch(() => caches.match(pedido)));
  }
});
