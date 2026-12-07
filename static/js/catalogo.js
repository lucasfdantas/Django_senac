// O formulário também funciona por POST tradicional quando o JavaScript está desativado.
const formularios = document.querySelectorAll(".adicionar");
const botoes = [...formularios].map(formulario => formulario.querySelector("button"));
const contador = document.querySelector("#carrinho-contador");

for (const formulario of formularios) {
    formulario.addEventListener("submit", async evento => {
        evento.preventDefault();
        if (formulario.querySelector("button").disabled) return;
        // Evita duas escritas concorrentes na mesma sessão a partir desta página.
        botoes.forEach(botao => { botao.disabled = true; });
        const retorno = formulario.nextElementSibling;
        retorno.textContent = "Adicionando…";
        try {
            const resposta = await fetch(formulario.action, {
                method: "POST",
                body: new FormData(formulario),
                headers: { Accept: "application/json" },
                mode: "same-origin"
            });
            const dados = await resposta.json();
            if (resposta.ok && dados.sucesso) {
                contador.textContent = dados.total_itens > 99 ? "99+" : String(dados.total_itens);
                retorno.textContent = dados.mensagem;
            } else {
                retorno.textContent = dados.erro || "Não foi possível adicionar o item.";
            }
        } catch {
            retorno.textContent = "Confira o carrinho antes de tentar novamente.";
        } finally {
            botoes.forEach(botao => { botao.disabled = false; });
        }
    });
}
