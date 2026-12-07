from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

from django.test import TestCase
from django.urls import reverse

from .models import Categoria, Produto


class Elementos(HTMLParser):
    def __init__(self, resposta):
        super().__init__()
        self.tags = []
        self.feed(resposta.content.decode(resposta.charset))

    def handle_starttag(self, tag, atributos):
        self.tags.append((tag, dict(atributos)))

    def atributos(self, tag):
        return [atributos for nome, atributos in self.tags if nome == tag]


class InterfaceCatalogoTestes(TestCase):
    def setUp(self):
        self.categoria = Categoria.objects.create(nome="Categoria fictícia")
        for numero in range(13):
            Produto.objects.create(
                categoria=self.categoria, nome=f"Produto azul {numero:02}",
                sku=f"UI-{numero:02}", descricao="Produto fictício",
                preco_custo=2, preco_venda=5, estoque=numero,
            )

    def test_filtros_acompanham_link_da_pagina_seguinte(self):
        resposta = self.client.get(reverse("catalogo"), {"categoria": self.categoria.pk, "q": "azul"})
        links = Elementos(resposta).atributos("a")
        destino = next(link["href"] for link in links if link["href"].startswith("?") and "page=2" in link["href"])
        self.assertEqual(parse_qs(urlsplit(destino).query), {
            "q": ["azul"], "categoria": [str(self.categoria.pk)], "page": ["2"],
        })
        self.assertContains(self.client.get(reverse("catalogo") + destino), "Produto azul 12")

    def test_formularios_disponiveis_sem_javascript_com_csrf_e_sem_preco(self):
        resposta = self.client.get(reverse("catalogo"))
        elementos = Elementos(resposta)
        formularios = [form for form in elementos.atributos("form") if form["method"] == "post"]
        # Doze cartões na primeira página, dos quais um está esgotado.
        self.assertEqual(len(formularios), 11)
        self.assertTrue(all(form["action"] == reverse("loja_carrinho") for form in formularios))
        nomes = [campo.get("name") for campo in elementos.atributos("input")]
        self.assertEqual(nomes.count("csrfmiddlewaretoken"), 11)
        self.assertEqual(nomes.count("produto_id"), 11)
        self.assertEqual(nomes.count("quantidade"), 11)
        self.assertNotIn("preco_produto", nomes)
        self.assertContains(resposta, "Esgotado")
