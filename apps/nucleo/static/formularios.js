// Impede o envio duplo e leva o foco ao primeiro erro.
document.addEventListener("submit", (evento) => {
  const botao = evento.target.querySelector("button");
  if (botao) setTimeout(() => { botao.disabled = true; }, 0);
});
// Ao voltar pelo histórico, o botão precisa funcionar de novo.
window.addEventListener("pageshow", () => {
  document.querySelectorAll("button:disabled").forEach((b) => { b.disabled = false; });
});
document.querySelector("[aria-invalid=true]")?.focus();

// Sugere categoria e forma a partir da última despesa com a mesma descrição.
const comSugestao = document.querySelector("form[data-sugestao]");
comSugestao?.elements.descricao.addEventListener("change", async (evento) => {
  const { categoria, forma } = comSugestao.elements;
  if (categoria.value) return;
  const busca = new URLSearchParams({ descricao: evento.target.value });
  const resposta = await fetch(`${comSugestao.dataset.sugestao}?${busca}`);
  if (!resposta.ok) return;
  const dados = await resposta.json();
  if (dados.categoria && !categoria.value) {
    categoria.value = dados.categoria;
    forma.value = dados.forma;
  }
});

// O menu "Mais" fecha com Esc ou ao clicar fora.
const menu = document.querySelector("details.mais");
document.addEventListener("click", (e) => { if (menu && !menu.contains(e.target)) menu.open = false; });
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && menu?.open) { menu.open = false; menu.querySelector("summary").focus(); }
});

// Avisa sobre arquivo grande antes de enviar. O servidor confere de novo.
document.querySelector("input[type=file]")?.addEventListener("change", (e) => {
  const maximo = Number(e.target.dataset.maximo || 10);
  const grande = e.target.files[0]?.size > maximo * 1024 * 1024;
  e.target.setCustomValidity(grande ? `O arquivo passa de ${maximo} MB.` : "");
  if (grande) e.target.reportValidity();
});
