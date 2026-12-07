import re

from django.core.exceptions import ValidationError


def normalizar_documento(valor):
    if not valor:
        return ''
    texto = re.sub(r'[./\- ]', '', valor.upper())
    if re.fullmatch(r'[0-9]{11}', texto) and len(set(texto)) > 1:
        base = [int(digito) for digito in texto]
        primeiro = (sum(a * b for a, b in zip(base[:9], range(10, 1, -1))) * 10 % 11) % 10
        segundo = (sum(a * b for a, b in zip([*base[:9], primeiro], range(11, 1, -1))) * 10 % 11) % 10
        if base[-2:] == [primeiro, segundo]:
            return texto
    if re.fullmatch(r'[0-9A-Z]{12}[0-9]{2}', texto) and len(set(texto)) > 1:
        base = [ord(caractere) - 48 for caractere in texto[:12]]
        primeiro = digito_cnpj(base, [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
        segundo = digito_cnpj([*base, primeiro], [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
        if texto[-2:] == f'{primeiro}{segundo}':
            return texto
    raise ValidationError('Informe um CPF ou CNPJ válido.')


def digito_cnpj(base, pesos):
    resto = sum(a * b for a, b in zip(base, pesos, strict=True)) % 11
    return 0 if resto < 2 else 11 - resto
