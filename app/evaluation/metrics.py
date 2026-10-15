"""Cálculos quantitativos locais; preços devem vir da configuração do experimento."""

from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from decimal import Decimal
from math import isfinite
from numbers import Real


def _validar_tokens(valor: int, nome: str) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise TypeError(f"{nome} deve ser um inteiro.")
    if valor < 0:
        raise ValueError(f"{nome} não pode ser negativo.")
    return valor


def calcular_duracao(*, inicio=None, fim=None, duracao=None) -> float:
    """Retorna segundos como float a partir de duração ou dois datetime.

    Forneça somente duracao (Real ou Decimal), ou inicio e fim. Horários
    devem ser ambos sem fuso ou ambos com fuso; neste último caso, calcula
    o tempo decorrido em UTC. Uma diferença de time.perf_counter() pode
    ser fornecida como duracao. Tipos inadequados geram TypeError;
    combinações inválidas, valores não finitos ou negativos geram ValueError.
    """
    if duracao is not None:
        if inicio is not None or fim is not None:
            raise ValueError("Forneça duração ou horários, não ambos.")
        if isinstance(duracao, bool) or not isinstance(duracao, (Real, Decimal)):
            raise TypeError("duracao deve ser numérica, em segundos.")
        if isinstance(duracao, Decimal) and not duracao.is_finite():
            raise ValueError("duracao deve ser finita.")
        try:
            segundos = float(duracao)
        except OverflowError as erro:
            raise ValueError("duracao deve ser representável como float finito.") from erro
    else:
        if inicio is None or fim is None:
            raise ValueError("Forneça inicio e fim ou uma duração.")
        if not isinstance(inicio, datetime) or not isinstance(fim, datetime):
            raise TypeError("inicio e fim devem ser datetime.")
        inicio_com_fuso = inicio.utcoffset() is not None
        fim_com_fuso = fim.utcoffset() is not None
        if inicio_com_fuso != fim_com_fuso:
            raise ValueError("Os horários devem ser compatíveis quanto ao fuso.")
        if inicio_com_fuso:
            inicio = inicio.astimezone(timezone.utc)
            fim = fim.astimezone(timezone.utc)
        segundos = (fim - inicio).total_seconds()
    if not isfinite(segundos) or segundos < 0:
        raise ValueError("A duração deve ser finita e não negativa.")
    return segundos


def _somar_tokens(chamadas: Iterable[Mapping[str, int]], campo: str) -> int:
    total = 0
    for indice, chamada in enumerate(chamadas):
        if not isinstance(chamada, Mapping):
            raise TypeError(f"Chamada {indice} deve ser um mapeamento.")
        if campo not in chamada:
            raise ValueError(f"Chamada {indice} não contém {campo}.")
        total += _validar_tokens(chamada[campo], f"Chamada {indice}: {campo}")
    return total


def somar_tokens_entrada(chamadas: Iterable[Mapping[str, int]]) -> int:
    """Soma tokens_entrada inteiros de todas as chamadas, incluindo iterações.

    Recebe um iterável de dicionários; vazio retorna 0. Tipo inadequado
    gera TypeError; campo ausente ou tokens negativos geram ValueError.
    """
    return _somar_tokens(chamadas, "tokens_entrada")


def somar_tokens_saida(chamadas: Iterable[Mapping[str, int]]) -> int:
    """Soma tokens_saida inteiros de todas as chamadas, incluindo iterações.

    Recebe um iterável de dicionários; vazio retorna 0. Tipo inadequado
    gera TypeError; campo ausente ou tokens negativos geram ValueError.
    """
    return _somar_tokens(chamadas, "tokens_saida")


def calcular_total_tokens(tokens_entrada: int, tokens_saida: int) -> int:
    """Retorna a soma dos totais inteiros de entrada e saída, em tokens.

    Tipos inadequados (inclusive bool) geram TypeError; negativos geram
    ValueError. Ambos os valores podem ser zero.
    """
    return (_validar_tokens(tokens_entrada, "tokens_entrada")
            + _validar_tokens(tokens_saida, "tokens_saida"))


def calcular_custo(
    tokens_entrada: int,
    tokens_saida: int,
    preco_entrada_por_token: Decimal,
    preco_saida_por_token: Decimal,
) -> Decimal:
    """Retorna custo Decimal na moeda dos preços fornecidos, sem quantização.

    Tokens são inteiros não negativos; preços devem ser Decimal finitos,
    não negativos, por token e na mesma moeda. Preços por milhão devem
    ser divididos por Decimal('1000000') pelo chamador. A versão do modelo
    e a moeda devem ser conferidas na configuração. A aritmética usa o
    contexto Decimal vigente. Tipo inadequado gera TypeError; valor
    negativo ou preço não finito gera ValueError.
    """
    calcular_total_tokens(tokens_entrada, tokens_saida)
    for nome, preco in (
        ("preco_entrada_por_token", preco_entrada_por_token),
        ("preco_saida_por_token", preco_saida_por_token),
    ):
        if not isinstance(preco, Decimal):
            raise TypeError(f"{nome} deve ser Decimal.")
        if not preco.is_finite() or preco < 0:
            raise ValueError(f"{nome} deve ser finito e não negativo.")
    return (tokens_entrada * preco_entrada_por_token
            + tokens_saida * preco_saida_por_token)
