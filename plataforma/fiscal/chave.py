"""Chave de acesso da NFS-e nacional (50 dígitos) — decomposição sem consultar o XML.

Posições (conferidas contra XMLs reais autorizados pelo SEFIN Nacional em 2026):

    cMunEmi(7) ambGer(1) tpInsc(1) inscFed(14) nNFSe(13) AnoMes(4: AAMM) codNum(9) DV(1)

Exemplo omitido nesta publicação para preservar identificadores fiscais reais.

Usada para derivar a pasta ``storage/<cnpj>/<AAAA>/<MM>/`` de uma nota ou de um
evento a partir apenas da chave — assim um evento que chega ANTES da nota já cai
na pasta certa.
"""
from dataclasses import dataclass

TAMANHO = 50


class ChaveInvalida(ValueError):
    pass


@dataclass(frozen=True)
class ChaveNfse:
    chave: str
    codigo_municipio: str       # cMunEmi (IBGE, 7 dígitos)
    ambiente_gerador: str       # ambGer: 1=prefeitura, 2=Sistema Nacional
    tipo_inscricao: str         # 1=CPF, 2=CNPJ
    inscricao_federal: str      # 14 dígitos (CPF com zeros à esquerda)
    numero_nfse: int            # nNFSe
    ano: int                    # AAAA (2000 + AA)
    mes: int
    codigo_numerico: str        # 9 dígitos
    dv: str

    @property
    def documento(self) -> str:
        """CPF (11) ou CNPJ (14) sem os zeros de preenchimento."""
        return self.inscricao_federal[-11:] if self.tipo_inscricao == "1" else self.inscricao_federal


def normalizar(chave: str) -> str:
    """Aceita a chave com ou sem o prefixo 'NFS' do atributo Id e com separadores."""
    s = "".join(ch for ch in (chave or "") if ch.isdigit())
    if len(s) != TAMANHO:
        raise ChaveInvalida(f"Chave de acesso deve ter {TAMANHO} dígitos (recebido {len(s)})")
    return s


def decompor(chave: str) -> ChaveNfse:
    s = normalizar(chave)
    aamm = s[36:40]
    return ChaveNfse(
        chave=s,
        codigo_municipio=s[0:7],
        ambiente_gerador=s[7],
        tipo_inscricao=s[8],
        inscricao_federal=s[9:23],
        numero_nfse=int(s[23:36]),
        ano=2000 + int(aamm[:2]),
        mes=int(aamm[2:]),
        codigo_numerico=s[40:49],
        dv=s[49],
    )


def ano_mes(chave: str) -> tuple[int, int]:
    c = decompor(chave)
    return c.ano, c.mes
