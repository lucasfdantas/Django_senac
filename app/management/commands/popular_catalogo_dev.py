from decimal import Decimal
from uuid import uuid4

from django.core.management.base import BaseCommand
from django.db import transaction

from app.models import Categoria, Produto
from app.estoque import Tipo, movimentar
from sistema.management.usuarios_dev import exigir_ambiente_de_desenvolvimento


# SKU, nome, categoria, descrição, venda, custo, estoque inicial.
AMOSTRAS = [
    ('DEMO-001', 'Caderno Horizonte', 'Papelaria', 'Caderno pautado de capa azul.', '24.90', '12.00', 18),
    ('DEMO-002', 'Estojo Aurora', 'Papelaria', 'Estojo compacto com fecho.', '18.00', '8.50', 2),
    ('DEMO-003', 'Bloco Brisa', 'Papelaria', 'Bloco de folhas para desenho.', '12.90', '5.00', 9),
    ('DEMO-004', 'Caneca Órbita', 'Casa', 'Caneca de cerâmica fosca.', '34.00', '16.00', 0),
    ('DEMO-005', 'Bandeja Duna', 'Casa', 'Bandeja pequena para a mesa.', '39.90', '19.00', 14),
    ('DEMO-006', 'Luminária Eclipse', 'Casa', 'Luminária de leitura de mesa.', '69.90', '32.00', 7),
]


class Command(BaseCommand):
    help = 'Adiciona amostras fictícias de catálogo ao banco de desenvolvimento.'

    def handle(self, *args, **options):
        exigir_ambiente_de_desenvolvimento()
        criados = 0
        with transaction.atomic():
            for sku, nome, grupo, descricao, venda, custo, estoque in AMOSTRAS:
                categoria, _ = Categoria.objects.get_or_create(nome=grupo)
                produto, novo = Produto.objects.get_or_create(
                    sku__iexact=sku,
                    defaults={
                        'sku': sku, 'nome': nome, 'categoria': categoria, 'descricao': descricao,
                        'preco_venda': Decimal(venda), 'preco_custo': Decimal(custo),
                        'estoque_minimo': 3,
                    },
                )
                if novo and estoque:
                    movimentar(
                        produto_id=produto.pk, tipo=Tipo.ENTRADA, quantidade=estoque,
                        chave=uuid4(), motivo='Carga de demonstração.',
                    )
                criados += int(novo)
        self.stdout.write(self.style.SUCCESS(f'{criados} produto(s) de demonstração criado(s).'))
