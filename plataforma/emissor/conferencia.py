"""Erros do contrato de emissão em formato próprio para orientar o formulário."""
from pydantic import ValidationError


def erros_campos(ex: ValidationError) -> list[dict]:
    erros = []
    for erro in ex.errors(include_url=False, include_input=False):
        tipo, ctx = erro["type"], erro.get("ctx", {})
        mensagem = {
            "missing": "Preencha este campo.",
            "string_too_short": f"Informe pelo menos {ctx.get('min_length', 1)} caractere(s).",
            "string_too_long": f"Use no máximo {ctx.get('max_length', '')} caracteres.",
            "decimal_parsing": "Informe um número válido.",
            "decimal_type": "Informe um número válido.",
            "finite_number": "Informe um número finito.",
            "greater_than": f"Informe um valor maior que {ctx.get('gt', '')}.",
            "greater_than_equal": f"Informe um valor igual ou maior que {ctx.get('ge', '')}.",
            "less_than": f"Informe um valor menor que {ctx.get('lt', '')}.",
            "less_than_equal": f"Informe um valor igual ou menor que {ctx.get('le', '')}.",
        }.get(tipo)
        if tipo.startswith("date_"):
            mensagem = "Informe uma data válida."
        if mensagem is None:
            mensagem = (erro["msg"].removeprefix("Value error, ") if tipo == "value_error"
                        else "Confira o formato deste campo.")
        erros.append({"campo": ".".join(str(x) for x in erro["loc"]), "mensagem": mensagem})
    return erros
